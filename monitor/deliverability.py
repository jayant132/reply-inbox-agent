"""Checks Brevo stats and returns whether it's safe to keep sending."""

from sender.brevo_client import get_stats

MAX_BOUNCE_RATE = 0.05     # 5%
MAX_COMPLAINT_RATE = 0.003  # 0.3% — Gmail's own threshold


def is_safe_to_send() -> tuple[bool, str]:
    stats = get_stats(days=3)
    sent = stats.get("requests", 0)
    if sent == 0:
        return True, "No recent send history — proceeding."

    bounce_rate = stats.get("hardBounces", 0) / sent
    complaint_rate = stats.get("spamReports", 0) / sent

    if bounce_rate > MAX_BOUNCE_RATE:
        return False, f"Bounce rate too high: {bounce_rate:.1%}"
    if complaint_rate > MAX_COMPLAINT_RATE:
        return False, f"Complaint rate too high: {complaint_rate:.2%}"
    return True, "Deliverability healthy."
