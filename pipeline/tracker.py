"""Fetch today's batch of pending contacts and update their status after sending."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "contacts.db"


def get_batch(limit: int = 300) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT email, name FROM contacts WHERE status = 'pending' LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def mark(email: str, status: str):
    """status: 'sent' | 'failed'"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE contacts SET status = ?, sent_at = CURRENT_TIMESTAMP WHERE email = ?",
        (status, email),
    )
    conn.commit()
    conn.close()


def counts() -> dict:
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT status, COUNT(*) FROM contacts GROUP BY status").fetchall()
    conn.close()
    return dict(rows)
