"""Loads the saved invitation (set via the UI) and merges the recipient's name."""

import json
from pathlib import Path

INVITATION_PATH = Path(__file__).parent.parent / "data" / "invitation.json"


def load_invitation() -> dict:
    if not INVITATION_PATH.exists():
        raise FileNotFoundError("No invitation saved yet. Open the UI and save one first.")
    return json.loads(INVITATION_PATH.read_text())


def build_email(name: str) -> tuple[str, str]:
    """Returns (subject, html_body) with {name} merged in."""
    inv = load_invitation()
    display_name = name.strip() if name and name.strip() else "there"
    subject = inv["subject"].replace("{name}", display_name)
    body = inv["body"].replace("{name}", display_name)
    return subject, body
