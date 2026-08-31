"""Reads Excel, validates/dedupes emails, stores in SQLite with send-status tracking."""

import re
import sqlite3
import pandas as pd
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "contacts.db"
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)*\.[a-zA-Z]{2,}$")
ROLE_PREFIXES = {"admin", "info", "support", "noreply", "no-reply", "webmaster", "postmaster"}
EMPTY_VALUES = {"nan", "", "none", "nat"}


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            email TEXT PRIMARY KEY,
            name TEXT,
            status TEXT DEFAULT 'pending',
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            sent_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS removed_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            reason TEXT,
            removed_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    return conn


def get_removed_log(limit: int = 50) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT email, reason, removed_at FROM removed_contacts ORDER BY removed_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def is_valid(email: str) -> bool:
    return bool(EMAIL_RE.match(email.strip().lower())) and email.split("@")[0].lower() not in ROLE_PREFIXES


def load_excel(path: str) -> pd.DataFrame:
    try:
        df = pd.read_excel(path, engine="openpyxl")
    except Exception:
        try:
            df = pd.read_csv(path)
        except Exception:
            raise ValueError("Could not read this file. Open it in Excel, use File > Save As > Excel Workbook (.xlsx), then upload the new file.")
    cols = {c.lower().strip(): c for c in df.columns}
    email_col = next((cols[c] for c in cols if "email" in c or "mail" in c), None)
    name_col = next((cols[c] for c in cols if "name" in c), None)
    if not email_col:
        raise ValueError("No email column found in Excel file.")
    df = df.rename(columns={email_col: "email"})
    df["name"] = df[name_col] if name_col else ""
    return df[["email", "name"]]


def clean_and_store(excel_path: str) -> dict:
    conn = init_db()
    df = load_excel(excel_path)
    df["email"] = df["email"].astype(str).str.strip().str.lower()
    df = df[~df["email"].isin(EMPTY_VALUES)]

    seen = set()
    removed = []
    to_insert = []

    for _, row in df.iterrows():
        email, name = row["email"], row.get("name", "")
        if email in seen:
            removed.append((email, "duplicate in file"))
            continue
        seen.add(email)
        if not EMAIL_RE.match(email):
            removed.append((email, "invalid format"))
            continue
        if email.split("@")[0] in ROLE_PREFIXES:
            removed.append((email, "role-based address"))
            continue
        to_insert.append((email, name))

    inserted = 0
    for email, name in to_insert:
        try:
            conn.execute("INSERT INTO contacts (email, name) VALUES (?, ?)", (email, name))
            inserted += 1
        except sqlite3.IntegrityError:
            removed.append((email, "already in list from earlier upload"))

    for email, reason in removed:
        conn.execute("INSERT INTO removed_contacts (email, reason) VALUES (?, ?)", (email, reason))

    conn.commit()
    conn.close()

    return {"total_rows": len(df), "valid": len(to_insert), "new_inserted": inserted, "removed_count": len(removed)}


if __name__ == "__main__":
    import sys
    result = clean_and_store(sys.argv[1] if len(sys.argv) > 1 else "data/contacts_raw.xlsx")
    print(result)