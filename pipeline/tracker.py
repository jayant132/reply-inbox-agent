"""Fetch today's batch of pending contacts and update their status."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from pipeline import db

MAX_ATTEMPTS = 3


def get_batch(limit: int = 300) -> list[dict]:
    conn = db.connect()
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT email, name FROM contacts
           WHERE status = 'pending' AND COALESCE(attempts, 0) < ?
             AND email NOT IN (SELECT email FROM suppressions)
           ORDER BY added_at, rowid LIMIT ?""",
        (MAX_ATTEMPTS, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def mark(email: str, status: str, error: str | None = None):
    """status: 'sent' | 'failed' | 'unsubscribed' | 'bounced' | 'complained' | 'pending'"""
    conn = db.connect()
    conn.execute(
        "UPDATE contacts SET status = ?, sent_at = CURRENT_TIMESTAMP, last_error = ? WHERE email = ?",
        (status, error, email),
    )
    conn.commit()
    conn.close()


def bump_attempt(email: str, error: str) -> int:
    """A temporary failure: keep the contact pending and retry later, up to MAX_ATTEMPTS."""
    conn = db.connect()
    conn.execute(
        "UPDATE contacts SET attempts = COALESCE(attempts, 0) + 1, last_error = ? WHERE email = ?",
        (error[:300], email),
    )
    row = conn.execute("SELECT attempts FROM contacts WHERE email = ?", (email,)).fetchone()
    attempts = row[0] if row else 0
    if attempts >= MAX_ATTEMPTS:
        conn.execute("UPDATE contacts SET status = 'failed' WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    return attempts


def counts() -> dict:
    conn = db.connect()
    rows = conn.execute("SELECT status, COUNT(*) FROM contacts GROUP BY status").fetchall()
    conn.close()
    return dict(rows)


def requeue_failed() -> int:
    """Puts 'failed' contacts back to 'pending' (never touches suppressed ones)."""
    conn = db.connect()
    cur = conn.execute(
        "UPDATE contacts SET status = 'pending', attempts = 0, last_error = NULL "
        "WHERE status = 'failed' AND email NOT IN (SELECT email FROM suppressions)"
    )
    conn.commit()
    n = cur.rowcount
    conn.close()
    return n


# ---------------------------------------------------------------- per-email send log
NOT_SENT = ("failed", "retry", "skipped")


def log_event(email: str, name: str | None, status: str, detail: str = "", run_id: str = "") -> None:
    """One row per send attempt, so the dashboard can show exactly what went out and what didn't."""
    now = datetime.now()
    conn = db.connect()
    conn.execute(
        "INSERT INTO send_log (ts, day, email, name, status, detail, run_id) VALUES (?,?,?,?,?,?,?)",
        (now.isoformat(timespec="seconds"), now.date().isoformat(), email, name or "", status, (detail or "")[:300], run_id),
    )
    conn.commit()
    conn.close()


def _like(q: str) -> str:
    return "%" + q.replace("%", "").replace("_", "").strip().lower() + "%"


def get_activity(kind: str = "all", q: str = "", day: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    """kind: all | sent | notsent | failed | retry | skipped."""
    where, args = [], []
    if kind == "sent":
        where.append("status = 'sent'")
    elif kind == "notsent":
        where.append("status IN ('failed','retry','skipped')")
    elif kind in NOT_SENT:
        where.append("status = ?"); args.append(kind)
    if day:
        where.append("day = ?"); args.append(day)
    if q.strip():
        where.append("(LOWER(email) LIKE ? OR LOWER(COALESCE(name,'')) LIKE ?)"); args += [_like(q)] * 2
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    conn = db.connect()
    conn.row_factory = sqlite3.Row
    total = conn.execute(f"SELECT COUNT(*) FROM send_log {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT id, ts, email, name, status, detail FROM send_log {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        args + [max(1, min(limit, 500)), max(0, offset)],
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def activity_counts(day: str | None = None) -> dict:
    conn = db.connect()
    if day:
        rows = conn.execute("SELECT status, COUNT(*) FROM send_log WHERE day = ? GROUP BY status", (day,)).fetchall()
    else:
        rows = conn.execute("SELECT status, COUNT(*) FROM send_log GROUP BY status").fetchall()
    conn.close()
    out = {"sent": 0, "failed": 0, "retry": 0, "skipped": 0}
    out.update(dict(rows))
    out["notsent"] = out["failed"] + out["retry"] + out["skipped"]
    return out


def get_contacts(status: str = "all", q: str = "", limit: int = 25, offset: int = 0) -> tuple[list[dict], int]:
    where, args = [], []
    if status and status != "all":
        where.append("status = ?"); args.append(status)
    if q.strip():
        where.append("(LOWER(email) LIKE ? OR LOWER(COALESCE(name,'')) LIKE ?)"); args += [_like(q)] * 2
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    conn = db.connect()
    conn.row_factory = sqlite3.Row
    total = conn.execute(f"SELECT COUNT(*) FROM contacts {clause}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT email, name, status, sent_at, attempts, last_error FROM contacts {clause} "
        "ORDER BY rowid LIMIT ? OFFSET ?",
        args + [max(1, min(limit, 200)), max(0, offset)],
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "requeue":
        print(f"Re-queued {requeue_failed()} failed contacts.")
    else:
        print(counts())
