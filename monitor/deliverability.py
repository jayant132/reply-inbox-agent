"""Reads Brevo's stats and decides whether it is safe to keep sending."""

from __future__ import annotations

from sender.brevo_client import get_stats

MAX_BOUNCE_RATE = 0.03      # hard bounces + invalid addresses
MAX_BLOCK_RATE = 0.02       # provider "blocked" responses = we're being rejected / blacklisted
MAX_COMPLAINT_RATE = 0.001  # 0.1% — Gmail's "keep under" line (their hard limit is 0.3%)
SMALL_SAMPLE = 20           # below this, rates are noise: use absolute counts instead


def evaluate(stats: dict) -> tuple[bool, str]:
    sent = int(stats.get("requests", 0) or 0)
    hard = int(stats.get("hardBounces", 0) or 0) + int(stats.get("invalid", 0) or 0)
    blocked = int(stats.get("blocked", 0) or 0)
    spam = int(stats.get("spamReports", 0) or 0)

    if sent < SMALL_SAMPLE:
        if spam >= 2:
            return False, f"{spam} spam complaints on only {sent} emails. Stop and review your list."
        if hard >= 4:
            return False, f"{hard} bad addresses on only {sent} emails. Clean your list first."
        return True, "Not enough recent history to judge — proceeding carefully."

    if hard / sent > MAX_BOUNCE_RATE:
        return False, f"Bounce rate too high: {hard / sent:.1%} (limit {MAX_BOUNCE_RATE:.0%}). Clean your list."
    if blocked / sent > MAX_BLOCK_RATE:
        return False, f"Providers are blocking mail: {blocked / sent:.1%} blocked. Check your domain/IP reputation."
    if spam / sent > MAX_COMPLAINT_RATE:
        return False, f"Spam-complaint rate too high: {spam / sent:.2%} (limit {MAX_COMPLAINT_RATE:.1%})."
    return True, "Deliverability healthy."


def is_safe_to_send() -> tuple[bool, str]:
    try:
        stats = get_stats(days=3)
    except Exception as e:
        return True, f"Couldn't read Brevo's delivery stats ({str(e)[:100]}) — continuing without the health check."
    return evaluate(stats)
