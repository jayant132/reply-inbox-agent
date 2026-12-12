"""Pre-send spam checklist. Rule based: instant, free, no API calls.

analyze() returns {"blocks": [...], "warnings": [...], "risk": "low|medium|high", "ok": bool}.
Any *block* stops the email from being sent. Warnings are shown to you but don't stop sending."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from agent.message import Message
from agent.spam_words import BLOCK_PHRASES, URL_SHORTENERS, WARN_PHRASES

LINK_RE = re.compile(r"""<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", re.I | re.S)
BARE_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
PLACEHOLDER_RE = re.compile(r"\{\{?[^{}\s][^{}]*\}?\}")
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
IP_HOST_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _phrase_regex(phrases):
    return [(p, re.compile(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])")) for p in phrases]


_BLOCK = _phrase_regex(BLOCK_PHRASES)
_WARN = _phrase_regex(WARN_PHRASES)


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def analyze(msg: Message) -> dict:
    blocks: list[str] = []
    warns: list[str] = []
    subject = msg.subject.strip()
    html = msg.html
    body = msg.body_text

    # ---- subject -------------------------------------------------------
    letters = [c for c in subject if c.isalpha()]
    if not subject:
        blocks.append("Subject is empty.")
    else:
        if len(letters) >= 5 and (subject.isupper() or sum(c.isupper() for c in letters) / len(letters) > 0.6):
            blocks.append("Subject is (mostly) ALL CAPS.")
        if subject.count("!") > 1:
            blocks.append("Subject has more than one exclamation mark.")
        elif subject.count("!") == 1:
            warns.append("Subject has an exclamation mark — fine once, but safer without.")
        if re.match(r"^\s*(re|fwd?)\s*:", subject, re.I):
            blocks.append("Subject starts with a fake 'Re:'/'Fwd:' — deceptive subjects are illegal and get flagged.")
        if len(subject) > 70:
            warns.append("Subject is long (over 70 characters) and will be cut off on phones.")
        if len(subject) < 5:
            warns.append("Subject is very short.")
        if subject.count("?") > 2:
            warns.append("Subject has several question marks.")
        if len(EMOJI_RE.findall(subject)) > 1:
            warns.append("Subject has more than one emoji.")
        if re.search(r"[$€£₹]|\d+\s?%|\$\$", subject):
            warns.append("Subject contains money/percentage symbols, which filters dislike.")

    # ---- spam phrases (subject + body) -----------------------------------
    hay = f"{subject} {body}".lower()
    for phrase, rx in _BLOCK:
        if rx.search(hay):
            blocks.append(f"Spam-trigger phrase: “{phrase}”. Rewrite it.")
    seen_warn = [p for p, rx in _WARN if rx.search(hay)]
    if seen_warn:
        shown = ", ".join(f"“{p}”" for p in seen_warn[:6])
        warns.append(f"Wording that raises spam scores: {shown}. Use sparingly or rephrase.")

    # ---- body size / style ------------------------------------------------
    words = re.findall(r"[A-Za-z0-9']+", body)
    if len(words) < 15:
        warns.append("Body is very short — tiny or link-only emails look suspicious. Aim for 40+ words.")
    elif len(words) > 350:
        warns.append("Body is long. Short, plain invitations get fewer spam flags.")
    cap_words = [w for w in re.findall(r"[A-Za-z]{3,}", body) if w.isupper()]
    total_words = max(1, len(re.findall(r"[A-Za-z]{3,}", body)))
    if len(cap_words) >= 6 and len(cap_words) / total_words > 0.35:
        blocks.append("Too many ALL-CAPS words in the body.")
    elif len(cap_words) >= 4 and len(cap_words) / total_words > 0.15:
        warns.append("Several ALL-CAPS words in the body.")
    excl = body.count("!")
    if excl > 6:
        blocks.append("Too many exclamation marks in the body.")
    elif excl > 3:
        warns.append("Several exclamation marks in the body.")
    if body.count("$") + body.count("₹") > 2:
        warns.append("Several currency symbols in the body.")

    # ---- unsafe / sneaky HTML ---------------------------------------------
    if re.search(r"<\s*(script|iframe|form|object|embed)\b|javascript:", html, re.I):
        blocks.append("Email contains script/iframe/form code, which mail providers reject.")
    # Ready-made templates legitimately use a hidden preview line and font-size:0 spacing.
    if not msg.ready_made and re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0\b", html, re.I):
        blocks.append("Email contains hidden text — a classic spam signal.")
    imgs = len(re.findall(r"<img\b", html, re.I))
    if imgs:
        warns.append(f"Email has {imgs} image(s). Text-only invitations land in the inbox far more often.")
    if PLACEHOLDER_RE.search(re.sub(r"<style.*?</style>", "", html, flags=re.S | re.I)) or PLACEHOLDER_RE.search(subject):
        blocks.append("An unfilled {placeholder} is left in the email. Only {name} and {first_name} are supported.")

    # ---- links -------------------------------------------------------------
    unsub = msg.unsubscribe_url
    urls = {m.group(1) for m in LINK_RE.finditer(html)} | set(BARE_URL_RE.findall(body))
    urls = {u.rstrip(".,;:!?)") for u in urls if u and u.rstrip(".,;:!?)") != unsub and not u.startswith("mailto:")}
    if len(urls) > 5:
        blocks.append(f"{len(urls)} links in one email is too many. Keep it to 3 or fewer.")
    elif len(urls) > 3:
        warns.append(f"{len(urls)} links — fewer than 3 is safer.")
    for u in urls:
        host = _host(u)
        if u.lower().startswith("http://"):
            warns.append(f"Link is not secure (http://): {u}")
        if host in URL_SHORTENERS:
            blocks.append(f"Link shortener used ({host}). Shorteners are heavily blacklisted — use the full link.")
        if IP_HOST_RE.match(host):
            blocks.append(f"Link points to a raw IP address: {u}")
        if u.lower().startswith("javascript:") or u.lower().startswith("data:"):
            blocks.append("Link uses javascript:/data: — not allowed.")
    for m in LINK_RE.finditer(html):
        shown = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if re.match(r"(https?://|www\.)", shown, re.I) and _host(shown if "://" in shown else "http://" + shown) != _host(m.group(1)):
            blocks.append(f"Link text shows “{shown[:40]}” but goes somewhere else — looks like phishing.")

    # ---- unsubscribe + identity (CAN-SPAM / Gmail / Yahoo rules) ------------
    if not unsub or unsub not in html:
        blocks.append("Missing the working unsubscribe link.")
    if "unsubscribe" not in html.lower():
        blocks.append("Missing the word 'unsubscribe' in the footer.")
    from shared import config

    addr = config.org_address()
    if addr and addr.split(",")[0].strip().lower() not in html.lower():
        blocks.append("Postal address missing from the footer.")
    if not addr:
        blocks.append("ORG_ADDRESS is not set, so the legally-required postal address can't be added.")
    if re.search(r"unsubscribe", body, re.I) and unsub not in body:
        warns.append("Your own text mentions 'unsubscribe' — delete it, a working link is added automatically.")

    risk = "high" if blocks else ("medium" if len(warns) >= 3 else "low")
    return {"blocks": list(dict.fromkeys(blocks)), "warnings": list(dict.fromkeys(warns)), "risk": risk, "ok": not blocks, "word_count": len(words)}
