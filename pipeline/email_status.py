"""Who unsubscribed and who did not get the email, address by address (read-only).

Each address appears in exactly ONE group, and every count is simply the length of its list,
so the numbers always match the addresses shown."""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill

from pipeline import db

GROUPS = [
    ("unsubscribed", "Unsubscribed"),
    ("failed", "Failed to send"),
    ("bounced", "Bounced (not delivered)"),
    ("complained", "Spam complaint"),
    ("removed", "Filtered out at upload"),
    ("waiting", "Not sent yet (waiting)"),
]
NOT_SENT_GROUPS = ("failed", "removed", "waiting")

_SUPPRESSION_GROUP = {
    "unsubscribed": "unsubscribed", "manual": "unsubscribed",
    "hard_bounce": "bounced", "blocked": "bounced", "invalid_email": "bounced", "invalid": "bounced",
    "spam": "complained", "complaint": "complained",
}


def report() -> dict:
    conn = db.connect()
    conn.row_factory = sqlite3.Row
    contacts = {r["email"]: r for r in conn.execute(
        "SELECT email, name, status, sent_at, attempts, last_error FROM contacts ORDER BY rowid")}
    suppressions = {r["email"]: r for r in conn.execute("SELECT email, reason, created_at FROM suppressions")}
    last_log, was_sent = {}, set()
    for r in conn.execute("SELECT email, name, status, detail, ts FROM send_log ORDER BY id"):
        last_log[r["email"]] = r
        if r["status"] == "sent":
            was_sent.add(r["email"])
    removed = {}
    for r in conn.execute("SELECT email, reason, removed_at FROM removed_contacts ORDER BY id"):
        if not r["reason"].startswith(("duplicate", "already in list")):  # those are still on the list
            removed[r["email"]] = r
    conn.close()

    rows: dict[str, list[dict]] = {key: [] for key, _ in GROUPS}

    def add(group, email, reason, at):
        contact, log = contacts.get(email), last_log.get(email)
        name = (contact["name"] if contact else "") or (log["name"] if log else "") or ""
        rows[group].append({"email": email, "name": name, "reason": reason, "at": at or ""})

    for email in dict.fromkeys([*contacts, *suppressions, *last_log, *removed]):
        sup, contact, log = suppressions.get(email), contacts.get(email), last_log.get(email)
        status = contact["status"] if contact else None
        if sup:
            group = _SUPPRESSION_GROUP.get(sup["reason"], "unsubscribed")
            history = "was emailed earlier" if email in was_sent else "no successful send recorded"
            add(group, email, f"{sup['reason'].replace('_', ' ')} - {history}", sup["created_at"])
        elif status in ("unsubscribed", "bounced", "complained"):
            add(status, email, status, contact["sent_at"])
        elif status == "sent" or (not contact and email in was_sent):
            continue
        elif status == "failed":
            add("failed", email, contact["last_error"] or (log["detail"] if log else "") or "send failed",
                log["ts"] if log else contact["sent_at"])
        elif log and log["status"] in ("failed", "retry"):
            add("failed", email, f"{log['detail']} (still queued, will be tried again)", log["ts"])
        elif status == "pending":
            add("waiting", email, "Not attempted yet (daily limit, warm-up, or no send run yet)", "")
        elif email in removed:
            add("removed", email, removed[email]["reason"], removed[email]["removed_at"])

    groups = [{"key": k, "label": label, "count": len(rows[k]), "rows": rows[k]} for k, label in GROUPS]
    return {"groups": groups, "not_sent_total": sum(len(rows[k]) for k in NOT_SENT_GROUPS)}


def excel_report() -> bytes:
    """One workbook for the client: every address first (the sheet that opens), a summary, then one sheet per group."""
    data = report()
    wb = Workbook()

    def sheet(ws, header, rows, widths):
        ws.append(header)
        for row in rows:
            ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in row])
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # always text, never run as a formula
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1A365D")
        for letter, width in zip("ABCDE", widths):
            ws.column_dimensions[letter].width = width
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    fields = ("email", "name", "reason", "at")
    sheet(wb.active, ["Category", "Email", "Name", "Reason", "Date / time"],
          [[g["label"], *(r[k] for k in fields)] for g in data["groups"] for r in g["rows"]], (26, 38, 24, 60, 22))
    wb.active.title = "All"

    summary = wb.create_sheet("Summary")
    sheet(summary, ["Category", "Number of emails"], [[g["label"], g["count"]] for g in data["groups"]], (34, 20))
    summary.append([])
    summary.append([f"Report created {datetime.now():%d %b %Y, %H:%M}"])

    for g in data["groups"]:
        sheet(wb.create_sheet(g["label"][:31]), ["Email", "Name", "Reason", "Date / time"],
              [[r[k] for k in fields] for r in g["rows"]], (38, 24, 60, 22))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
