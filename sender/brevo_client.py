"""Thin wrapper around Brevo's transactional send API."""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


@dataclass
class SendResult:
    ok: bool
    info: str = ""
    retryable: bool = False   # temporary problem: try this contact again later
    fatal: bool = False       # account/config problem: stop the whole run


def send_email(to_email: str, to_name: str | None, subject: str, html_content: str,
               text_content: str, unsubscribe_url: str) -> SendResult:
    recipient = {"email": to_email}
    if to_name and to_name.strip():
        recipient["name"] = to_name.strip()[:60]
    payload = {
        "sender": {"name": os.environ["FROM_NAME"], "email": os.environ["FROM_EMAIL"]},
        "to": [recipient],
        "subject": subject,
        "htmlContent": html_content,
        "textContent": text_content,
        "replyTo": {"email": os.environ["REPLY_TO_EMAIL"]},
        # RFC 8058 one-click unsubscribe: shows the native "Unsubscribe" button in Gmail/Yahoo/Outlook.
        "headers": {
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        "tags": ["invitation"],
    }
    try:
        resp = requests.post(
            BREVO_API_URL,
            headers={"api-key": os.environ["BREVO_API_KEY"], "Content-Type": "application/json", "accept": "application/json"},
            json=payload,
            timeout=20,
        )
    except requests.RequestException as e:
        return SendResult(False, f"network error: {str(e)[:120]}", retryable=True)

    if resp.status_code in (200, 201):
        try:
            return SendResult(True, resp.json().get("messageId", ""))
        except ValueError:
            return SendResult(True, "")
    body = resp.text[:300]
    low = body.lower()
    if resp.status_code in (401, 402, 403):
        return SendResult(False, f"Brevo refused the request ({resp.status_code}): {body}", fatal=True)
    if resp.status_code == 429:
        return SendResult(False, "rate limited by Brevo", retryable=True)
    if resp.status_code >= 500:
        return SendResult(False, f"Brevo server error {resp.status_code}", retryable=True)
    if any(w in low for w in ("sender", "limit", "quota", "credit", "api key", "api-key")):
        return SendResult(False, f"Brevo account/config problem: {body}", fatal=True)
    return SendResult(False, f"rejected ({resp.status_code}): {body}")


def get_stats(days: int = 7) -> dict:
    """Aggregate delivery stats (requests, delivered, bounces, spam reports...) for the last N days."""
    resp = requests.get(
        "https://api.brevo.com/v3/smtp/statistics/aggregatedReport",
        headers={"api-key": os.environ["BREVO_API_KEY"]},
        params={"days": days},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()
