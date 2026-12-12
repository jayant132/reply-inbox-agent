"""Loads the saved invitation, merges the recipient's name, and wraps it in a clean,
compliant e-mail (plain-text twin, working unsubscribe link, postal-address footer)."""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from pathlib import Path

from agent.message import Message
from shared import config

INVITATION_PATH = Path(__file__).parent.parent / "data" / "invitation.json"

DEFAULT_INVITATION = {
    "subject": "You're invited, {first_name}",
    "body": (
        "Hi {first_name},\n\n"
        "We'd love for you to join us at our upcoming event. Reply to this email if you'd like more details "
        "and we'll be happy to help.\n\n"
        "Warm regards,\nThe Team"
    ),
}

PLACEHOLDER_RE = re.compile(r"\{\s*(name|first_name)\s*\}", re.I)
HTML_HINT_RE = re.compile(r"<\s*(p|br|div|a|b|i|strong|em|ul|ol|li|h[1-6]|table|span)\b", re.I)
URL_RE = re.compile(r"https?://[^\s<>\"']*[^\s<>\"'.,;:!?)]")
TITLES = {"dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "prof", "prof.", "sir", "shri", "smt"}


def load_invitation() -> dict:
    if not INVITATION_PATH.exists():
        raise FileNotFoundError("No invitation saved yet. Open the dashboard and save one first.")
    return json.loads(INVITATION_PATH.read_text(encoding="utf-8"))


def save_invitation(subject: str, body: str) -> None:
    INVITATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    INVITATION_PATH.write_text(json.dumps({"subject": subject.strip(), "body": body}, indent=2), encoding="utf-8")


def invitation_hash(inv: dict) -> str:
    """Changes whenever the subject, body or footer details change (used for 'tested?' tracking)."""
    raw = "\n".join([inv.get("subject", ""), inv.get("body", ""), config.org_name(), config.org_address(), config.footer_reason()])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def split_name(name: str | None) -> tuple[str, str]:
    full = " ".join((name or "").split())
    parts = full.split()
    while len(parts) > 1 and parts[0].lower() in TITLES:
        parts = parts[1:]
    return full, (parts[0] if parts else "")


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


def _merge(text: str, full: str, first: str, escape: bool) -> str:
    def val(v):
        return htmllib.escape(v, quote=False) if escape else v

    def repl(m):
        key = m.group(1).lower()
        if key == "name":
            return val(full or "there")
        return val(first or "there")

    return PLACEHOLDER_RE.sub(repl, text)


def build_message(email: str, name: str | None, inv: dict | None = None, preview: bool = False) -> Message:
    inv = inv or load_invitation()
    from pipeline.email_checks import clean_name

    full, first = split_name(clean_name(name))
    try:
        unsub = unsubscribe_url(email)
    except RuntimeError:
        if not preview:
            raise
        unsub = f"{config.service_url()}/unsubscribe/PREVIEW-TOKEN"

    subject = _merge(inv["subject"], full, first, escape=False).strip()
    raw_body = inv["body"]
    body_html = raw_body if HTML_HINT_RE.search(raw_body) else _plain_to_html(raw_body)
    body_html = _merge(body_html, full, first, escape=True)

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
    footer_text = (
        f"\n\n--\nYou received this email because {config.footer_reason()}.\n"
        f"{config.org_name()}, {config.org_address()}\nUnsubscribe: {unsub}"
    )
    return Message(subject=subject, html=html, text=body_text + footer_text, body_text=body_text, unsubscribe_url=unsub)


def preflight_report(inv: dict | None = None) -> dict:
    """Runs the spam checklist on a sample rendering of the saved invitation."""
    from agent.safety_check import analyze

    if inv is None:
        if not INVITATION_PATH.exists():
            return {"saved": False, "blocks": ["No invitation saved yet."], "warnings": [], "risk": "high", "ok": False}
        inv = load_invitation()
    msg = build_message("sample@example.com", "Alex Sample", inv, preview=True)
    report = analyze(msg)
    report.update(saved=True, subject=msg.subject, preview_text=msg.body_text)
    return report
