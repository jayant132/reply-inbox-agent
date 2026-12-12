"""Loads the saved invitation and wraps it in a clean,
compliant e-mail (plain-text twin, working unsubscribe link, postal-address footer)."""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from pathlib import Path

from agent import templates
from agent.message import Message
from shared import config

INVITATION_PATH = Path(__file__).parent.parent / "data" / "invitation.json"

DEFAULT_INVITATION = {
    "subject": "You're invited",
    "body": (
        "Dear Sir/Madam,\n\n"
        "We'd love for you to join us at our upcoming event. Reply to this email if you'd like more details "
        "and we'll be happy to help.\n\n"
        "Warm regards,\nThe Team"
    ),
}

PLACEHOLDER_RE = re.compile(r"\{\s*(name|first_name)\s*\}", re.I)
HTML_HINT_RE = re.compile(r"<\s*(p|br|div|a|b|i|strong|em|ul|ol|li|h[1-6]|table|span)\b", re.I)
URL_RE = re.compile(r"https?://[^\s<>\"']*[^\s<>\"'.,;:!?)]")
# Every email is worded formally and never uses the contact's name. {name} / {first_name} become this.
SALUTATION = "Sir/Madam"


def load_invitation() -> dict:
    if not INVITATION_PATH.exists():
        raise FileNotFoundError("No invitation saved yet. Open the dashboard and save one first.")
    return json.loads(INVITATION_PATH.read_text(encoding="utf-8"))


def save_invitation(subject: str, body: str, template: str = "") -> None:
    INVITATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {"subject": subject.strip(), "body": body}
    if template:  # only stored for ready-made templates; your own message is kept alongside
        data["template"] = template
    INVITATION_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def invitation_hash(inv: dict) -> str:
    """Changes whenever the subject, body or footer details change (used for 'tested?' tracking)."""
    raw = "\n".join([inv.get("subject", ""), inv.get("body", ""), config.org_name(), config.org_address(), config.footer_reason()])
    if inv.get("template"):
        try:
            raw += "\n" + inv["template"] + templates.load_template(inv["template"])
        except ValueError:  # template file was removed: hash differs, preflight reports it
            raw += "\nmissing:" + inv["template"]
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def unsubscribe_url(email: str) -> str:
    from shared.tokens import make_token

    return f"{config.service_url()}/unsubscribe/{make_token(email)}"


def _plain_to_html(body: str) -> str:
    body = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    esc = htmllib.escape(body, quote=False)
    esc = URL_RE.sub(lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>', esc)
    paras = re.split(r"\n\s*\n", esc)
    return "".join(f'<p style="margin:0 0 14px 0">{p.strip().replace(chr(10), "<br>")}</p>' for p in paras if p.strip())


def _html_to_text(s: str) -> str:
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", s)

    def link(m):
        label = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        href = htmllib.unescape(m.group(1))
        return href if not label or label == href else f"{label} ({href})"

    t = re.sub(r"(?is)<a\b[^>]*href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", link, t)
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</(p|div|h[1-6]|tr|ul|ol)>", "\n\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "- ", t)
    t = re.sub(r"(?i)</li>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = htmllib.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", t)).strip()


def _merge(text: str) -> str:
    return PLACEHOLDER_RE.sub(SALUTATION, text)


def build_message(email: str, name: str | None, inv: dict | None = None, preview: bool = False) -> Message:
    inv = inv or load_invitation()
    try:
        unsub = unsubscribe_url(email)
    except RuntimeError:
        if not preview:
            raise
        unsub = f"{config.service_url()}/unsubscribe/PREVIEW-TOKEN"

    subject = _merge(inv["subject"]).strip()
    if inv.get("template"):
        return _build_from_template(inv["template"], subject, unsub)
    raw_body = inv["body"]
    body_html = raw_body if HTML_HINT_RE.search(raw_body) else _plain_to_html(raw_body)
    body_html = _merge(body_html)

    org = htmllib.escape(config.org_name(), quote=False)
    addr = htmllib.escape(config.org_address(), quote=False)
    reason = htmllib.escape(config.footer_reason(), quote=False)
    footer_html = (
        '<hr style="border:none;border-top:1px solid #dddddd;margin:24px 0 12px 0">'
        '<p style="font-size:12px;color:#666666;line-height:1.5;margin:0">'
        f"You received this email because {reason}.<br>{org}, {addr}<br>"
        f'<a href="{unsub}" style="color:#666666">Unsubscribe</a> &ndash; one click and you will not hear from us again.</p>'
    )
    html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"></head>'
        '<body style="margin:0;padding:16px;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222222">'
        f"{body_html}{footer_html}</body></html>"
    )
    body_text = _html_to_text(body_html)
    footer_text = _footer_text(unsub)
    return Message(subject=subject, html=html, text=body_text + footer_text, body_text=body_text, unsubscribe_url=unsub)


def _footer_text(unsub: str) -> str:
    return (
        f"\n\n--\nYou received this email because {config.footer_reason()}.\n"
        f"{config.org_name()}, {config.org_address()}\nUnsubscribe: {unsub}"
    )


def _build_from_template(template_id: str, subject: str, unsub: str) -> Message:
    esc = lambda v: htmllib.escape(v, quote=False)
    note = (f"You received this email because {esc(config.footer_reason())}.<br>"
            f"{esc(config.org_name())}, {esc(config.org_address())}")
    page = templates.render(template_id, SALUTATION, unsub, note)
    # body_text excludes the added footer line, like the custom-message path
    body_text = _html_to_text(templates.visible_html(page.replace(note, "")))
    return Message(subject=subject, html=page, text=body_text + _footer_text(unsub), body_text=body_text,
                   unsubscribe_url=unsub, ready_made=True)


def preflight_report(inv: dict | None = None) -> dict:
    """Runs the spam checklist on a sample rendering of the saved invitation."""
    from agent.safety_check import analyze

    if inv is None:
        if not INVITATION_PATH.exists():
            return {"saved": False, "blocks": ["No invitation saved yet."], "warnings": [], "risk": "high", "ok": False}
        inv = load_invitation()
    try:
        msg = build_message("sample@example.com", "Alex Sample", inv, preview=True)
    except ValueError as e:
        return {"saved": True, "blocks": [str(e)], "warnings": [], "risk": "high", "ok": False}
    report = analyze(msg)
    report.update(saved=True, subject=msg.subject, preview_text=msg.body_text)
    return report
