"""IEPC Mailer dashboard (FastAPI).

Run locally:  python -m uvicorn ui.dashboard:app --port 8000     then open http://localhost:8000

The page itself is a single static file (ui/static/index.html) that talks to the JSON API below,
so everything on screen — send progress, sent / not-sent emails, replies — updates live without
reloading. Replies are fetched from the always-on service on Render.

Sending limit: 250 emails/day (Brevo's free plan allows 300). The limit is enforced in
sender/engine.py and shared/config.py, so the dashboard, daily_runner.py and the CLI all obey it.
"""

from __future__ import annotations

import csv
import html
import io
import json
import os
import shutil
import time
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

import uvicorn  # noqa: E402
from fastapi import FastAPI, Form, UploadFile  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse, Response  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from agent.invitation import DEFAULT_INVITATION, INVITATION_PATH, build_message, invitation_hash, preflight_report  # noqa: E402
from agent.invitation import save_invitation as save_inv  # noqa: E402
from agent.templates import list_templates  # noqa: E402
from monitor import dns_check  # noqa: E402
from pipeline import email_status, suppression  # noqa: E402
from pipeline.clean_contacts import clean_and_store, get_removed_log  # noqa: E402
from pipeline.clean_contacts import init_db as init_contacts_db  # noqa: E402
from pipeline.tracker import activity_counts, counts, get_activity, get_contacts, requeue_failed  # noqa: E402
from sender import engine  # noqa: E402
from sender.brevo_client import get_stats  # noqa: E402
from shared import config  # noqa: E402

app = FastAPI(title="IEPC Mailer")
init_contacts_db()

ROOT = Path(__file__).parent.parent
STATIC = Path(__file__).parent / "static"
RAW_XLSX = ROOT / "data" / "contacts_raw.xlsx"

REPLIES_BASE_URL = config.service_url()
REPLIES_API_URL = f"{REPLIES_BASE_URL}/replies"
REPLIES_TIMEOUT = 20

_cache = {"replies": [], "connected": False}


def fetch_replies():
    try:
        resp = requests.get(REPLIES_API_URL, timeout=REPLIES_TIMEOUT, headers={"X-API-Key": os.getenv("ADMIN_API_KEY", "")})
        resp.raise_for_status()
        replies = resp.json().get("replies", [])
        replies.sort(key=lambda r: r.get("received_at", ""), reverse=True)
        _cache["replies"], _cache["connected"] = replies, True
    except Exception:
        _cache["connected"] = False
    return _cache["replies"], _cache["connected"]


def _today() -> str:
    return date.today().isoformat()


def _inv() -> dict:
    if INVITATION_PATH.exists():
        try:
            return json.loads(INVITATION_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return dict(DEFAULT_INVITATION)


# ------------------------------------------------------------------ page
@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ overview
@app.get("/api/overview")
def api_overview():
    c = counts()
    plan = engine.todays_plan()
    ready = engine.readiness()
    st = engine.get_state()
    inv_saved = INVITATION_PATH.exists()
    tested = inv_saved and st.get("tested_hash") == invitation_hash(_inv())
    total = sum(c.values())
    steps = [
        {"key": "upload", "label": "Upload contacts", "done": total > 0, "detail": f"{total} loaded" if total else "No list yet"},
        {"key": "invite", "label": "Write invitation", "done": inv_saved, "detail": "Saved" if inv_saved else "Not written yet"},
        {"key": "test", "label": "Send a test", "done": bool(tested), "detail": "Tested" if tested else "Optional (recommended)"},
        {"key": "send", "label": "Send", "done": c.get("sent", 0) > 0, "detail": f"{c.get('sent', 0)} sent" if c.get("sent") else "Ready when you are"},
    ]
    sup = suppression.counts()
    return {
        "counts": c,
        "total": total,
        "plan": plan,
        "ready": ready,
        "steps": steps,
        "today": activity_counts(_today()),
        "alltime": activity_counts(),
        "running": engine.STATE["running"],
        "sender": {"email": config.from_email(), "name": config.get("FROM_NAME"), "org": config.org_name()},
        "suppression": {
            "unsubscribed": sup.get("unsubscribed", 0) + sup.get("manual", 0),
            "bounced": sup.get("hard_bounce", 0) + sup.get("blocked", 0) + sup.get("invalid_email", 0) + sup.get("invalid", 0),
            "complained": sup.get("spam", 0) + sup.get("complaint", 0),
        },
        "sync": {"msg": st.get("last_sync_msg", ""), "ok": st.get("last_sync_ok"), "at": st.get("last_sync", "")},
        "tested_to": st.get("tested_to", ""),
        "tested_at": st.get("tested_at", ""),
        "warmup": plan["warmup"],
    }


# ------------------------------------------------------------------ contacts
@app.get("/api/contacts")
def api_contacts(status: str = "all", q: str = "", limit: int = 25, offset: int = 0):
    rows, total = get_contacts(status, q, limit, offset)
    return {"rows": rows, "total": total, "counts": counts()}


@app.get("/api/removed")
def api_removed(limit: int = 100):
    return {"rows": get_removed_log(limit)}


@app.post("/api/upload")
def api_upload(file: UploadFile, consent: str = Form("")):  # "consent" is accepted but no longer required
    RAW_XLSX.parent.mkdir(exist_ok=True)
    with open(RAW_XLSX, "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = clean_and_store(str(RAW_XLSX))
    except ValueError as e:
        return JSONResponse({"ok": False, "message": str(e)}, status_code=400)
    return {"ok": True, "result": result}


@app.post("/api/requeue")
def api_requeue():
    return {"ok": True, "requeued": requeue_failed()}


# ------------------------------------------------------------------ invitation
class InvitationIn(BaseModel):
    subject: str = ""
    body: str = ""
    template: str = ""  # id of a ready-made template; empty = your own message


def _analyse(subject: str, body: str, template: str = "") -> dict:
    inv = {"subject": subject, "body": body, "template": template}
    if template and template not in {t["id"] for t in list_templates()}:
        inv["template"] = ""  # saved template was removed: show the written message instead
    rep = preflight_report(inv)
    msg = build_message("sample@example.com", "Alex Sample", inv, preview=True)
    return {
        "blocks": rep.get("blocks", []),
        "warnings": rep.get("warnings", []),
        "risk": rep.get("risk", "low"),
        "word_count": rep.get("word_count", 0),
        "subject_preview": msg.subject,
        "html_preview": msg.html,
        "text_preview": msg.text,
    }


@app.get("/api/invitation")
def api_invitation():
    inv = _inv()
    st = engine.get_state()
    saved = INVITATION_PATH.exists()
    out = {"saved": saved, "subject": inv["subject"], "body": inv["body"],
           "tested": bool(saved and st.get("tested_hash") == invitation_hash(inv)),
           "tested_to": st.get("tested_to", ""), "tested_at": st.get("tested_at", "")}
    out["template"] = inv.get("template", "")
    out.update(_analyse(inv["subject"], inv["body"], out["template"]))
    return out


@app.post("/api/invitation/preview")
def api_invitation_preview(data: InvitationIn):
    return _analyse(data.subject, data.body, data.template)


@app.get("/api/templates")
def api_templates():
    return {"templates": list_templates()}


@app.post("/api/invitation")
def api_invitation_save(data: InvitationIn):
    if data.template and data.template not in {t["id"] for t in list_templates()}:
        return JSONResponse({"ok": False, "message": "That email template no longer exists."}, status_code=400)
    if not data.subject.strip() or not (data.body.strip() or data.template):
        return JSONResponse({"ok": False, "message": "Both the subject and the message are required."}, status_code=400)
    save_inv(data.subject, data.body, data.template)
    return {"ok": True, "message": "Saved. Send yourself a fresh test before sending (the wording changed).", **_analyse(data.subject, data.body, data.template)}


class TestIn(BaseModel):
    to_email: str


@app.post("/api/test_send")
def api_test_send(data: TestIn):
    ok, msg = engine.send_test(data.to_email)
    return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 400)


# ------------------------------------------------------------------ sending (live)
@app.post("/api/send")
def api_send():
    ready = engine.readiness()
    if not ready["ok"]:
        bad = next(i for i in ready["items"] if i["status"] == "fail")
        return JSONResponse({"ok": False, "message": f"Not ready — {bad['label']}: {bad['detail']}"}, status_code=400)
    ok, msg = engine.start_background()
    return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 409)


@app.post("/api/stop")
def api_stop():
    engine.request_stop()
    return {"ok": True}


@app.get("/api/send_status")
def api_send_status():
    return JSONResponse(engine.snapshot())


# ------------------------------------------------------------------ activity: sent vs not sent
@app.get("/api/activity")
def api_activity(kind: str = "all", q: str = "", scope: str = "all", limit: int = 50, offset: int = 0):
    day = _today() if scope == "today" else None
    rows, total = get_activity(kind, q, day, limit, offset)
    return {"rows": rows, "total": total, "counts": activity_counts(day)}


def _safe_cell(v):  # stop spreadsheet programs treating a value as a formula
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def _csv_download(header: list, rows: list, filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([_safe_cell(v) for v in row] for row in rows)
    # The leading BOM makes Excel read non-English names correctly.
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/activity.csv")
def api_activity_csv(kind: str = "all", scope: str = "all"):
    day = _today() if scope == "today" else None
    log, total = get_activity(kind, "", day, 500, 0)
    while len(log) < total:  # every row, not only the first 500
        more, _ = get_activity(kind, "", day, 500, len(log))
        if not more:
            break
        log += more
    rows = [[r["ts"], r["email"], r["name"], r["status"], r["detail"]] for r in log]

    # "All" and "Not sent" also list the addresses that never reach the send log: unsubscribed,
    # bounced, complaints, filtered at upload and still waiting. These are current totals, so they
    # are included for "Today" as well.
    if kind in ("all", "notsent"):
        listed = {r["email"] for r in log if r["status"] != "sent"}
        for g in email_status.report()["groups"]:
            always = g["key"] in ("unsubscribed", "bounced", "complained")
            rows += [[r["at"], r["email"], r["name"], g["label"], r["reason"]]
                     for r in g["rows"] if always or r["email"] not in listed]

    name = kind if kind.isalpha() else "all"
    return _csv_download(["time", "email", "name", "status", "detail"], rows, f"emails-{name}-{_today()}.csv")


# ------------------------------------------------------------------ email status: exact addresses
@app.get("/api/email_status")
def api_email_status():
    return email_status.report()


@app.get("/api/email_report.xlsx")
def api_email_report_xlsx():
    return Response(email_status.excel_report(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="email-report-{_today()}.xlsx"'})


@app.get("/api/email_status.csv")
def api_email_status_csv(group: str = "all"):
    rows = [[g["label"], *(r[k] for k in ("email", "name", "reason", "at"))]
            for g in email_status.report()["groups"] if group in ("all", g["key"]) for r in g["rows"]]
    name = group if group.isalpha() else "all"
    return _csv_download(["category", "email", "name", "reason", "time"], rows, f"email-status-{name}-{_today()}.csv")


# ------------------------------------------------------------------ replies, delivery stats, safety
@app.get("/api/replies")
def api_replies():
    replies, connected = fetch_replies()
    return JSONResponse({"replies": replies, "connected": connected})


@app.get("/api/live")
def api_live():
    try:
        return JSONResponse({"live": get_stats(days=30)})
    except Exception:
        return JSONResponse({"error": "unavailable"})


@app.get("/api/safety")
def api_safety():
    return {"dns": dns_check.cached(24 * 30), "domain": config.from_domain()}


@app.post("/api/dns_check")
def api_dns_check():
    return JSONResponse(dns_check.cached_or_run(config.from_domain(), force=True))


@app.post("/api/sync")
def api_sync():
    ok, msg = suppression.sync_remote()
    engine.set_state(last_sync=time.strftime("%Y-%m-%dT%H:%M:%S"), last_sync_ok=ok, last_sync_msg=msg)
    return JSONResponse({"ok": ok, "message": msg})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
