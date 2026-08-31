"""Flags obviously risky content before sending. Simple rule-based checks — fast, no API cost."""

import re

SPAM_WORDS = {"free money", "act now", "click here now", "guarantee", "100% free", "risk-free", "winner"}


def check(subject: str, body: str) -> list[str]:
    issues = []
    if subject.isupper():
        issues.append("Subject is all caps")
    if subject.count("!") > 1:
        issues.append("Too many exclamation marks in subject")
    text = f"{subject} {body}".lower()
    for phrase in SPAM_WORDS:
        if phrase in text:
            issues.append(f"Contains spam-trigger phrase: '{phrase}'")
    if "unsubscribe" not in body.lower():
        issues.append("Missing unsubscribe link")
    return issues
