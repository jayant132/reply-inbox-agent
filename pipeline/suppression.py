"""The suppression list: addresses we must NEVER email again.

Sources: unsubscribe clicks, hard bounces, spam complaints, blocked/invalid addresses.
They are pulled from the always-on service (Render) before every send and kept
permanently in the local database, so a Render restart can never "un-unsubscribe" anyone."""

from __future__ import annotations

import time

import requests

from pipeline import db
from shared import config

STATUS_FOR = {
    "unsubscribed": "unsubscribed",
    "manual": "unsubscribed",
    "hard_bounce": "bounced",
    "blocked": "bounced",
    "invalid_email": "bounced",
    "invalid": "bounced",
    "spam": "complained",
    "complaint": "complained",
}
SOFT_BOUNCE_LIMIT = 3


def is_suppressed(email: str, conn=None) -> bool:
    own = conn is None
    conn = conn or db.connect()
    row = conn.execute("SELECT 1 FROM suppressions WHERE email = ?", (email.strip().lower(),)).fetchone()
    if own:
        conn.close()
    return row is not None


def suppress(email: str, reason: str, source: str = "local") -> bool:
    """Adds the address to the suppression list. Returns True if it was newly added."""
    email = email.strip().lower()
    if not email:
        return False
    conn = db.connect()
    cur = conn.execute(
        "INSERT OR IGNORE INTO suppressions (email, reason, source) VALUES (?, ?, ?)", (email, reason, source)
    )
    new = cur.rowcount > 0
    status = STATUS_FOR.get(reason, "unsubscribed")
    conn.execute(
        "UPDATE contacts SET status = ? WHERE email = ? AND status NOT IN ('unsubscribed','bounced','complained')",
        (status, email),
    )
    conn.commit()
    conn.close()
    return new


def counts() -> dict:
    conn = db.connect()
    rows = conn.execute("SELECT reason, COUNT(*) FROM suppressions GROUP BY reason").fetchall()
    conn.close()
    return dict(rows)


def sync_remote(timeout: int = 60) -> tuple[bool, str]:
    """Pulls unsubscribes + bounce/complaint events from the public service.

    Returns (ok, message). Callers must treat ok=False as "do NOT send": if we can't be
    sure the unsubscribe list is current, sending could email someone who opted out."""
    key = config.get("ADMIN_API_KEY")
    if not key:
        return False, "ADMIN_API_KEY is not set, so the unsubscribe list can't be checked."
    base = config.service_url()
    headers = {"X-API-Key": key}
    last_err = ""
    unsubs = events = None
    for attempt in range(3):  # Render's free tier can take ~1 minute to wake up
        try:
            r1 = requests.get(f"{base}/api/unsubscribes", headers=headers, timeout=timeout)
            if r1.status_code in (401, 403):
                return False, "The reply service rejected ADMIN_API_KEY — it must be identical in .env and on Render."
            if r1.status_code in (404, 503):
                return False, (
                    "The reply service on Render hasn't been updated yet (or ADMIN_API_KEY isn't set there). "
                    "Redeploy it with the new code — see README step 4."
                )
            r1.raise_for_status()
            r2 = requests.get(f"{base}/api/events", headers=headers, timeout=timeout)
            r2.raise_for_status()
            unsubs, events = r1.json().get("unsubscribes", []), r2.json().get("events", [])
            break
        except requests.RequestException as e:
            last_err = str(e)[:150]
            time.sleep(4)
    if unsubs is None:
        return False, f"Couldn't reach the unsubscribe service ({last_err}). Not sending until it's reachable."

    new = 0
    for u in unsubs:
        new += suppress(u.get("email", ""), "unsubscribed", "remote")
    soft: dict[str, int] = {}
    for ev in events:
        kind, email = (ev.get("event") or "").lower(), (ev.get("email") or "").lower()
        if not email:
            continue
        if kind == "soft_bounce":
            soft[email] = soft.get(email, 0) + 1
        elif kind in STATUS_FOR:
            new += suppress(email, kind, "remote")
    for email, n in soft.items():
        if n >= SOFT_BOUNCE_LIMIT:
            new += suppress(email, "hard_bounce", "remote-soft")
    return True, f"Unsubscribe list is current ({len(unsubs)} unsubscribed, {new} newly suppressed)."
