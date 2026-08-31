"""Run once a day (via Task Scheduler). Sends today's batch safely."""

import os
from dotenv import load_dotenv
load_dotenv()

from pipeline.tracker import get_batch, mark
from agent.invitation import build_email
from agent.safety_check import check
from sender.brevo_client import send_email
from monitor.deliverability import is_safe_to_send

DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT", 300))


def run():
    safe, reason = is_safe_to_send()
    if not safe:
        print(f"PAUSED — {reason}")
        return

    batch = get_batch(DAILY_LIMIT)
    print(f"Sending to {len(batch)} contacts...")

    for contact in batch:
        subject, body = build_email(contact["name"])

        issues = check(subject, body)
        if issues:
            print(f"SKIPPED {contact['email']}: {issues}")
            mark(contact["email"], "failed")
            continue

        success, info = send_email(contact["email"], contact["name"], subject, body)
        mark(contact["email"], "sent" if success else "failed")
        print(f"{'SENT' if success else 'FAILED'}: {contact['email']} ({info})")


if __name__ == "__main__":
    run()
