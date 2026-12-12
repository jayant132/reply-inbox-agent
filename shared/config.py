"""Central configuration helpers. Everything is read from the environment at call
time, so a changed .env is picked up on restart and tests can override values."""

from __future__ import annotations

import os

try:  # .env is optional (Render sets real environment variables instead)
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

DEFAULT_SERVICE_URL = "https://reply-inbox-agent.onrender.com"


def get(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


DEFAULT_DAILY_LIMIT = 250     # Brevo's free plan allows 300/day; 250 leaves room for tests + retries
DEFAULT_CEILING = 250         # hard ceiling, even if .env says more. Raise via DAILY_LIMIT_CEILING when ready.


def daily_ceiling() -> int:
    try:
        return max(1, int(get("DAILY_LIMIT_CEILING") or DEFAULT_CEILING))
    except ValueError:
        return DEFAULT_CEILING


def daily_limit() -> int:
    """Emails allowed per day. Defaults to 250 and can never exceed the ceiling (also 250 for now)."""
    raw = get("DAILY_LIMIT") or get("BREVO_DAILY_LIMIT") or str(DEFAULT_DAILY_LIMIT)
    try:
        n = int(raw)
    except ValueError:
        n = DEFAULT_DAILY_LIMIT
    return max(1, min(n, daily_ceiling(), 500))


def service_url() -> str:
    """Public URL of the always-on service (unsubscribe page, reply inbox, events)."""
    return (get("PUBLIC_BASE_URL") or get("REPLIES_BASE_URL") or DEFAULT_SERVICE_URL).rstrip("/")


def from_email() -> str:
    return get("FROM_EMAIL")


def from_domain() -> str:
    e = from_email()
    return e.split("@", 1)[1].lower() if "@" in e else ""


def org_name() -> str:
    return get("ORG_NAME") or get("FROM_NAME") or "our organization"


def org_address() -> str:
    return " ".join(get("ORG_ADDRESS").split())


def footer_reason() -> str:
    return get("FOOTER_REASON") or f"you are on the contact list of {org_name()}"


def config_problems() -> list[str]:
    """Everything that MUST be set before real sending is allowed."""
    problems: list[str] = []
    hints = {
        "BREVO_API_KEY": "your Brevo API key",
        "FROM_EMAIL": "an address on YOUR domain that is verified in Brevo",
        "FROM_NAME": "the sender name people will see",
        "REPLY_TO_EMAIL": "where replies should go (your inbound-parse address)",
        "ORG_NAME": "your organization's legal/display name (shown in the footer)",
        "ORG_ADDRESS": "a real postal address (required by CAN-SPAM; shown in the footer)",
    }
    for key, hint in hints.items():
        if not get(key):
            problems.append(f"{key} is missing in .env — set {hint}.")
    for key in ("UNSUBSCRIBE_SECRET", "ADMIN_API_KEY"):
        v = get(key)
        if not v:
            problems.append(f"{key} is missing — run `python -m tools.make_secrets`, put the value in .env AND in Render.")
        elif len(v) < 16:
            problems.append(f"{key} is too short (use at least 16 random characters).")
    url = service_url()
    if not (url.startswith("https://") or url.startswith("http://localhost") or url.startswith("http://127.0.0.1")):
        problems.append("PUBLIC_BASE_URL must be an https:// address (the unsubscribe link must be secure).")
    addr = org_address().lower()
    if addr and (len(addr) < 10 or "your address" in addr or "change me" in addr):
        problems.append("ORG_ADDRESS looks like a placeholder — enter a real postal address.")
    return problems
