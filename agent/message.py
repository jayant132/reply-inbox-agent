from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Message:
    subject: str
    html: str
    text: str
    body_text: str          # visible body without the footer (used for word counts etc.)
    unsubscribe_url: str
    ready_made: bool = False  # built from a file in email_templates/
