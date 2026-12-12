"""Creates the Brevo webhook that reports bounces, spam complaints and blocks to your service.

Usage:   python -m webhook.setup_event_webhook https://reply-inbox-agent.onrender.com
Run once. After this, every bad address is suppressed automatically before the next send."""

import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

EVENTS = ["hardBounce", "softBounce", "blocked", "spam", "invalid", "unsubscribed"]


def main(base_url: str):
    key, secret = os.getenv("BREVO_API_KEY"), os.getenv("WEBHOOK_SECRET")
    if not key or not secret:
        sys.exit("BREVO_API_KEY and WEBHOOK_SECRET must be set in .env")
    resp = requests.post(
        "https://api.brevo.com/v3/webhooks",
        headers={"api-key": key, "Content-Type": "application/json"},
        json={
            "url": base_url.rstrip("/") + f"/webhook/events?key={secret}",
            "description": "Bounce / complaint events for the invitation tool",
            "events": EVENTS,
            "type": "transactional",
        },
        timeout=20,
    )
    print("Created." if resp.status_code in (200, 201) else f"Failed ({resp.status_code}): {resp.text}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m webhook.setup_event_webhook <https://your-service-url>")
    main(sys.argv[1])
