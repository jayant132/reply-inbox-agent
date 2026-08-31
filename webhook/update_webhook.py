"""
update_webhook.py

Run this every time you restart cloudflared and get a new tunnel URL.
It updates the existing Brevo inbound webhook to point at the new URL,
so replies keep reaching your local server without recreating the webhook.

Usage:
    python update_webhook.py https://your-new-tunnel-url.trycloudflare.com

Reads BREVO_API_KEY from your .env file (same one dashboard.py already uses).
"""

import sys
import os
import requests
from dotenv import load_dotenv

load_dotenv()

WEBHOOK_ID = 2159745  # the inbound webhook created earlier — update if you ever recreate it
API_KEY = os.getenv("BREVO_API_KEY")


def update_webhook_url(new_tunnel_url: str):
    if not API_KEY:
        print("Error: BREVO_API_KEY not found in .env")
        sys.exit(1)

    full_url = new_tunnel_url.rstrip("/") + "/webhook/inbound"

    response = requests.put(
        f"https://api.brevo.com/v3/webhooks/{WEBHOOK_ID}",
        headers={"api-key": API_KEY, "Content-Type": "application/json"},
        json={"url": full_url},
    )

    if response.status_code == 204:
        print(f"Webhook updated successfully -> {full_url}")
    else:
        print(f"Failed ({response.status_code}): {response.text}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python update_webhook.py <new-tunnel-url>")
        sys.exit(1)

    update_webhook_url(sys.argv[1])