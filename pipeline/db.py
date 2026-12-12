"""One place that opens contacts.db and makes sure the schema (and upgrades) exist."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("CONTACTS_DB") or Path(__file__).parent.parent / "data" / "contacts.db")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS contacts (
            email TEXT PRIMARY KEY,
            name TEXT,
            status TEXT DEFAULT 'pending',
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            sent_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS removed_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            reason TEXT,
            removed_at TEXT DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS suppressions (
            email TEXT PRIMARY KEY,
            reason TEXT,
            source TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS send_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            day TEXT,
            email TEXT,
            name TEXT,
            status TEXT,      -- sent | failed | retry | skipped
            detail TEXT,
            run_id TEXT
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_send_log_status ON send_log(status, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_send_log_day ON send_log(day)")
    # Upgrade databases created by the first version of the tool.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(contacts)")}
    if "attempts" not in cols:
        conn.execute("ALTER TABLE contacts ADD COLUMN attempts INTEGER DEFAULT 0")
    if "last_error" not in cols:
        conn.execute("ALTER TABLE contacts ADD COLUMN last_error TEXT")
    conn.commit()
    return conn
