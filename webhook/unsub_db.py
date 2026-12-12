"""Storage for unsubscribes and Brevo delivery events (runs on the public service)."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("DATA_DIR") or Path(__file__).parent) / "unsubscribes.db"
BAD_EVENTS = {"hard_bounce", "soft_bounce", "blocked", "spam", "invalid_email", "unsubscribed", "complaint"}


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("CREATE TABLE IF NOT EXISTS unsubscribes (email TEXT PRIMARY KEY, source TEXT, created_at TEXT)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, event TEXT, created_at TEXT)"
    )
    return conn


def init_db() -> None:
    _conn().close()


def add_unsub(email: str, source: str = "link") -> bool:
    conn = _conn()
    cur = conn.execute(
        "INSERT OR IGNORE INTO unsubscribes (email, source, created_at) VALUES (?, ?, ?)",
        (email.strip().lower(), source, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def get_unsubs() -> list[dict]:
    conn = _conn()
    rows = conn.execute("SELECT email, source, created_at FROM unsubscribes ORDER BY created_at").fetchall()
    conn.close()
    return [{"email": r[0], "source": r[1], "created_at": r[2]} for r in rows]


def add_event(email: str, event: str) -> None:
    event = (event or "").lower().replace("-", "_").replace(" ", "_")
    if event not in BAD_EVENTS or not email:
        return  # we only keep events that matter for protecting the sender reputation
    conn = _conn()
    conn.execute(
        "INSERT INTO events (email, event, created_at) VALUES (?, ?, ?)",
        (email.strip().lower(), event, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()


def get_events(limit: int = 20000) -> list[dict]:
    conn = _conn()
    rows = conn.execute("SELECT email, event, created_at FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [{"email": r[0], "event": r[1], "created_at": r[2]} for r in rows]
