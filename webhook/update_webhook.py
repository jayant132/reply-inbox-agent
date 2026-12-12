"""Points Brevo's inbound-reply webhook at your service (with the secret key).

Usage:   python -m webhook.update_webhook https://reply-inbox-agent.onrender.com
Run it once after deploying the new service (the webhook now requires ?key=...)."""

import sys
import os

import requests
from dotenv import load_dotenv

load_dotenv()

WEBHOOK_ID = 2159745  # the inbound webhook created earlier — update if you ever recreate it
API_KEY = os.getenv("BREVO_API_KEY")
SECRET = os.getenv("WEBHOOK_SECRET")


def update_webhook_url(base_url: str):
    if not API_KEY or not SECRET:
        print("Error: BREVO_API_KEY and WEBHOOK_SECRET must be set in .env")
        sys.exit(1)
    full_url = base_url.rstrip("/") + f"/webhook/inbound?key={SECRET}"
    response = requests.put(
        f"https://api.brevo.com/v3/webhooks/{WEBHOOK_ID}",
        headers={"api-key": API_KEY, "Content-Type": "application/json"},
        json={"url": full_url},
        timeout=20,
    )
    if response.status_code == 204:
        print(f"Inbound webhook updated -> {base_url.rstrip('/')}/webhook/inbound?key=***")
    else:
        print(f"Failed ({response.status_code}): {response.text}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python -m webhook.update_webhook <https://your-service-url>")
        sys.exit(1)
    update_webhook_url(sys.argv[1])
