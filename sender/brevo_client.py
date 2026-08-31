"""Thin wrapper around Brevo's transactional send API."""

import os
import requests

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def send_email(to_email: str, to_name: str, subject: str, html_content: str) -> tuple[bool, str]:
    """Returns (success, message_id_or_error)."""
    payload = {
        "sender": {"name": os.environ["FROM_NAME"], "email": os.environ["FROM_EMAIL"]},
        "to": [{"email": to_email, "name": to_name or to_email}],
        "subject": subject,
        "htmlContent": html_content,
        "replyTo": {"email": os.environ["REPLY_TO_EMAIL"]},
    }
    resp = requests.post(
        BREVO_API_URL,
        headers={"api-key": os.environ["BREVO_API_KEY"], "Content-Type": "application/json"},
        json=payload,
        timeout=15,
    )
    if resp.status_code == 201:
        return True, resp.json().get("messageId", "")
    return False, resp.text


def get_stats(days: int = 7) -> dict:
    """Pulls aggregate bounce/complaint/delivered stats for the last N days."""
    resp = requests.get(
        "https://api.brevo.com/v3/smtp/statistics/aggregatedReport",
        headers={"api-key": os.environ["BREVO_API_KEY"]},
        params={"days": days},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()
