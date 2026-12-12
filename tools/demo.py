"""Preview the dashboard with FAKE data — nothing is really sent, no internet or Brevo needed.

    python -m tools.demo            then open http://127.0.0.1:8001

Uses a throw-away temp folder, so your real contacts.db / settings are never touched."""

from __future__ import annotations

import os
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="iepc-demo-"))
os.environ.update({
    "BREVO_API_KEY": "demo", "FROM_NAME": "IEPC Events", "FROM_EMAIL": "info@iepcin.com", "REPLY_TO_EMAIL": "hello@reply.iepcin.com",
    "ORG_NAME": "IEPC", "ORG_ADDRESS": "12 Example Street, Mumbai, MH 400001, India",
    "UNSUBSCRIBE_SECRET": "d" * 32, "ADMIN_API_KEY": "a" * 32, "WEBHOOK_SECRET": "w" * 32,
    "PUBLIC_BASE_URL": "https://reply-inbox-agent.onrender.com", "DAILY_LIMIT": "300",   # 300 on purpose: shows it is capped at 250
    "SEND_DELAY_MIN": os.environ.get("DEMO_DELAY_MIN", "0.5"), "SEND_DELAY_MAX": os.environ.get("DEMO_DELAY_MAX", "1.4"),
    "VERIFY_MX": "false", "WARMUP_ENABLED": "false", "CONTACTS_DB": str(TMP / "contacts.db"), "DATA_DIR": str(TMP),
})

from agent import invitation  # noqa: E402
from monitor import dns_check, warmup  # noqa: E402
from pipeline import db, suppression  # noqa: E402
from sender import brevo_client, engine  # noqa: E402

db.DB_PATH = TMP / "contacts.db"
for mod, name, val in [(invitation, "INVITATION_PATH", TMP / "invitation.json"), (engine, "INVITATION_PATH", TMP / "invitation.json"),
                       (engine, "QUOTA_PATH", TMP / "quota.json"), (engine, "STATE_PATH", TMP / "state.json"),
                       (engine, "LOCK_PATH", TMP / "send.lock"), (warmup, "STATE_PATH", TMP / "warmup.json"),
                       (dns_check, "CACHE_PATH", TMP / "dns.json")]:
    setattr(mod, name, val)

FIRST = "Aarav Priya Rohan Sneha Vikram Ananya Karan Meera Arjun Isha Rahul Diya Kabir Tara Nikhil Riya Aditya Kavya Sameer Pooja".split()
LAST = "Sharma Patel Gupta Reddy Iyer Nair Singh Mehta Kapoor Joshi Verma Rao Das Menon Bose".split()
DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "iepcin.org", "company.in"]
random.seed(7)
bad_every = {"bad": 0}


def fake_send(to_email, to_name, subject, html, text, unsub):
    time.sleep(random.uniform(0.15, 0.4))
    r = random.random()
    if not to_name:  # test send
        r = 1.0
    if r < 0.05:
        return brevo_client.SendResult(False, "rejected (400): recipient address looks invalid")
    if r < 0.08:
        return brevo_client.SendResult(False, "network error: timed out", retryable=True)
    return brevo_client.SendResult(True, f"<{random.randint(10**9, 10**10)}@smtp-relay.brevo.com>")


engine.send_email = fake_send
suppression.sync_remote = lambda timeout=60: (True, "Unsubscribe list is current (4 unsubscribed, 0 newly suppressed).")
engine.is_safe_to_send = lambda: (True, "Deliverability healthy.")
_ok = {"status": "ok"}
dns_check.check_domain = lambda d: {"domain": d, "checked_at": "2026-12-12T09:00:00+00:00", "time": time.time(),
    "spf": {"status": "ok", "detail": "SPF present and includes Brevo."}, "dkim": {"status": "ok", "detail": "DKIM record found (selector “brevo1”)."},
    "dmarc": {"status": "warn", "detail": "DMARC present (policy: none)."}}

from ui import dashboard  # noqa: E402

dashboard.get_stats = lambda days=30: {"requests": 412, "delivered": 401, "hardBounces": 4, "softBounces": 3, "spamReports": 0, "opens": 188, "blocked": 1}
_replies = [
    {"id": i, "from_name": n, "from_email": e, "subject": "Re: You're invited", "body_text": b, "received_at": t, "is_read": r}
    for i, (n, e, b, t, r) in enumerate([
        ("Priya Nair", "priya.nair@gmail.com", "Hi! Yes, I'd love to attend. Could you send the schedule and the venue details?", "2026-12-12T08:40:00Z", 0),
        ("Rahul Verma", "rahul@company.in", "Thanks for the invite. I'll be travelling that week, is there a virtual option?", "2026-12-11T17:05:00Z", 0),
        ("Meera Iyer", "meera.iyer@outlook.com", "Count me in, and I'll bring two colleagues.", "2026-12-10T10:00:00Z", 1),
    ], 1)]
dashboard.fetch_replies = lambda: (_replies, True)


def seed():
    from pipeline.clean_contacts import clean_and_store
    import pandas as pd
    rows = [{"email": f"{random.choice(FIRST).lower()}.{random.choice(LAST).lower()}{i}@{random.choice(DOMAINS)}", "name": f"{random.choice(FIRST)} {random.choice(LAST)}"} for i in range(330)]
    rows += [{"email": "info@somewhere.com", "name": "Role Address"}, {"email": "bad-address", "name": "Oops"}, {"email": rows[0]["email"], "name": "Dup"}]
    pd.DataFrame(rows).to_excel(TMP / "seed.xlsx", index=False)
    clean_and_store(str(TMP / "seed.xlsx"), verify_mx=False)
    for e in [rows[3]["email"], rows[9]["email"]]:
        suppression.suppress(e, "unsubscribed", "demo")
    suppression.suppress(rows[20]["email"], "hard_bounce", "demo")


if os.environ.get("DEMO_EMPTY") != "1":
    seed()
    invitation.save_invitation("You're invited, {first_name}", "Hi {first_name},\n\nWe'd love for you to join us at our upcoming event on 20 January. Reply to this email if you'd like more details and we'll be happy to help.\n\nWarm regards,\nThe IEPC Team")

if __name__ == "__main__":
    import uvicorn
    print("\n  DEMO MODE — fake data, nothing is really sent.  Open http://127.0.0.1:8001\n")
    uvicorn.run(dashboard.app, host="127.0.0.1", port=int(os.environ.get("PORT", "8001")), log_level="warning")
