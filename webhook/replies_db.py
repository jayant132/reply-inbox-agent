"""
replies_db.py

Tiny SQLite helper for storing incoming email replies received via
Brevo's Inbound Parsing webhook.

Everything lives in one local file: replies.db
No external database needed.
"""

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("DATA_DIR") or Path(__file__).parent) / "replies.db"


def init_db():
    """Create the replies table if it doesn't exist yet. Safe to call every run."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_email TEXT NOT NULL,
            from_name TEXT,
            subject TEXT,
            body_text TEXT,
            body_html TEXT,
            received_at TEXT NOT NULL,
            raw_payload TEXT,
            is_read INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def save_reply(from_email, from_name, subject, body_text, body_html, raw_payload):
    """Insert one parsed reply into the database."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO replies (from_email, from_name, subject, body_text, body_html, received_at, raw_payload)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            from_email,
            from_name,
            subject,
            body_text,
            body_html,
            datetime.now(timezone.utc).isoformat(),
            raw_payload,
        ),
    )
    conn.commit()
    conn.close()


def get_all_replies(unread_only=False):
    """Fetch replies, most recent first."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM replies"
    if unread_only:
        query += " WHERE is_read = 0"
    query += " ORDER BY received_at DESC"
    rows = conn.execute(query).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def mark_as_read(reply_id):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE replies SET is_read = 1 WHERE id = ?", (reply_id,))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    # Running this file directly just initializes the DB — useful for a first-time setup check.
    init_db()
    print(f"Database ready at: {DB_PATH}")
