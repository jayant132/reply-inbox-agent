"""One-page dashboard for the client. Run: python -m uvicorn ui.dashboard:app --port 8000
Then open http://localhost:8000
"""

import json
import shutil
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, UploadFile, Form
from fastapi.responses import HTMLResponse
import uvicorn

from pipeline.clean_contacts import clean_and_store, get_removed_log, init_db as init_contacts_db
from pipeline.tracker import get_batch, mark, counts
from agent.invitation import build_email, INVITATION_PATH
from agent.safety_check import check
from sender.brevo_client import send_email, get_stats
from monitor.deliverability import is_safe_to_send
from webhook.replies_db import init_db as init_replies_db, get_all_replies

app = FastAPI()
init_replies_db()
init_contacts_db()
RAW_XLSX = Path(__file__).parent.parent / "data" / "contacts_raw.xlsx"

STYLE = """
:root{--bg:#F5F6F8;--surface:#FFFFFF;--ink:#1B2430;--muted:#6B7480;--border:#E3E6EB;
--accent:#3D5A80;--accent-dark:#2E4560;--success:#2F9E44;--danger:#D64545;--pending:#C7CCD4}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font-family:'Inter',sans-serif;margin:0;padding:0 20px 60px}
.shell{max-width:920px;margin:0 auto}
.header{display:flex;justify-content:space-between;align-items:center;padding:28px 0 8px;border-bottom:1px solid var(--border);margin-bottom:28px}
.brand{font-family:'Space Grotesk',sans-serif;font-weight:600;font-size:20px;letter-spacing:-0.01em}
.brand span{color:var(--accent)}
.pill{font-size:12px;color:var(--success);background:#EAF6EC;border:1px solid #CBE9CF;padding:4px 10px;border-radius:20px;font-weight:500}

.stepper{display:flex;align-items:center;margin-bottom:32px}
.step{display:flex;align-items:center;gap:10px;flex:1}
.step:last-child{flex:0}
.dot{width:30px;height:30px;border-radius:50%;background:var(--pending);color:#fff;display:flex;align-items:center;justify-content:center;
font-family:'IBM Plex Mono',monospace;font-size:13px;font-weight:600;flex-shrink:0}
.dot.done{background:var(--success)}
.dot.active{background:var(--accent)}
.step-label{font-size:13px;color:var(--muted);font-weight:500}
.step.active .step-label{color:var(--ink)}
.line{height:2px;background:var(--border);flex:1;margin:0 6px}

.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;margin-bottom:16px;overflow:hidden}
.card summary{list-style:none;cursor:pointer;padding:18px 22px;display:flex;align-items:center;gap:14px;font-family:'Space Grotesk',sans-serif}
.card summary::-webkit-details-marker{display:none}
.card summary .num{font-family:'IBM Plex Mono',monospace;font-size:13px;color:var(--muted);width:20px}
.card summary .title{font-weight:600;font-size:15px;flex:1}
.card summary .status{font-size:12px;color:var(--muted);font-family:'IBM Plex Mono',monospace}
.card summary .chev{color:var(--muted);transition:transform .15s}
.card[open] summary .chev{transform:rotate(90deg)}
.card-body{padding:0 22px 22px;border-top:1px solid var(--border)}

label.field-label{font-size:13px;font-weight:500;color:var(--muted);display:block;margin:14px 0 6px}
input[type=text],input[type=file],textarea{width:100%;padding:10px 12px;border:1px solid var(--border);border-radius:6px;font-family:'Inter',sans-serif;font-size:14px}
textarea{resize:vertical}
button{padding:10px 20px;background:var(--accent);color:#fff;border:none;border-radius:6px;font-weight:600;font-size:14px;cursor:pointer;margin-top:14px}
button:hover{background:var(--accent-dark)}

.stats{display:flex;gap:24px;margin:16px 0 4px}
.stat{font-family:'IBM Plex Mono',monospace}
.stat .n{font-size:22px;font-weight:600;display:block}
.stat.pending .n{color:var(--muted)}
.stat.sent .n{color:var(--success)}
.stat.failed .n{color:var(--danger)}
.stat .l{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}

.toggle-row{display:flex;align-items:center;gap:10px;margin:16px 0}
.toggle-in{display:none}
.toggle-lbl{width:38px;height:22px;background:var(--border);border-radius:20px;position:relative;cursor:pointer;flex-shrink:0}
.toggle-lbl::after{content:'';width:16px;height:16px;background:#fff;border-radius:50%;position:absolute;top:3px;left:3px;transition:.15s}
.toggle-in:checked + .toggle-lbl{background:var(--accent)}
.toggle-in:checked + .toggle-lbl::after{left:19px}
.toggle-text{font-size:13px;color:var(--muted)}
.detail-panel{display:none;margin-top:12px}
.toggle-in:checked ~ .detail-panel{display:block}

table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}
td,th{padding:7px 8px;border-bottom:1px solid var(--border);text-align:left}
th{color:var(--muted);font-weight:500;font-size:11px;text-transform:uppercase}
.badge{font-size:11px;padding:2px 8px;border-radius:10px;font-weight:500}
.badge.pending{background:#EEF0F2;color:var(--muted)}
.badge.sent{background:#EAF6EC;color:var(--success)}
.badge.failed{background:#FBEAEA;color:var(--danger)}

.log{background:#1B2430;color:#D7DCE2;font-family:'IBM Plex Mono',monospace;font-size:12px;padding:14px;border-radius:6px;white-space:pre-wrap;line-height:1.6}
.empty{color:var(--muted);font-size:13px;padding:8px 0}
.helper{font-size:12px;color:var(--muted);margin-top:6px}

.panel{background:var(--surface);border:1px solid var(--border);border-radius:10px;margin-bottom:16px;padding:18px 22px}
.panel-title{font-family:'Space Grotesk',sans-serif;font-weight:600;font-size:15px;margin-bottom:4px}
.panel-sub{font-size:12px;color:var(--muted);margin-bottom:14px}
.live-stats{display:flex;gap:28px;flex-wrap:wrap}
.badge.dup{background:#EEF0F2;color:var(--muted)}
.badge.inv{background:#FBEAEA;color:var(--danger)}
.badge.role{background:#FFF4E5;color:#B45F06}
.badge.dbdup{background:#EAF0FB;color:var(--accent)}
"""

HEAD = """<html><head><meta charset="utf-8"><title>IEPC Invitation Panel</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@500;600&display=swap" rel="stylesheet">
<style>{style}</style></head><body>""".replace("{style}", STYLE)


def stepper_html(step_status):
    labels = ["Upload", "Invitation", "Send", "Replies"]
    parts = []
    for i, label in enumerate(labels, 1):
        cls = step_status.get(i, "pending")
        num = "&#10003;" if cls == "done" else str(i)
        parts.append(f'<div class="step {"active" if cls=="active" else ""}"><div class="dot {cls}">{num}</div><div class="step-label">{label}</div></div>')
        if i < len(labels):
            parts.append('<div class="line"></div>')
    return f'<div class="stepper">{"".join(parts)}</div>'


def render(upload_msg="", invitation_msg="", send_result=""):
    inv = json.loads(INVITATION_PATH.read_text(encoding="utf-8")) if INVITATION_PATH.exists() else {
        "subject": "You're invited, {name}",
        "body": "Hi {name},<br><br>You're invited to our event.<br><br>Best,<br>IEPC Team<br><br><small>Don't want these emails? Unsubscribe.</small>"
    }
    c = counts()
    total_contacts = sum(c.values())
    has_invitation = INVITATION_PATH.exists()
    has_sent = c.get("sent", 0) > 0
    replies = get_all_replies()

    step_status = {
        1: "done" if total_contacts else "active",
        2: "done" if has_invitation else ("active" if total_contacts else "pending"),
        3: "done" if has_sent else ("active" if has_invitation else "pending"),
        4: "done" if replies else "pending",
    }

    contacts_table = "<p class='empty'>No contacts loaded yet.</p>"
    if total_contacts:
        rows = ""
        conn_preview = get_batch(20)
        for r in conn_preview[:10]:
            rows += f"<tr><td>{r['email']}</td><td>{r['name'] or '&mdash;'}</td><td><span class='badge pending'>pending</span></td></tr>"
        contacts_table = f"<table><tr><th>Email</th><th>Name</th><th>Status</th></tr>{rows}</table><p class='helper'>Showing up to 10 pending contacts.</p>"

    replies_html = "<p class='empty'>No replies received yet.</p>"
    if replies:
        rows = "".join(f"<tr><td>{r['from_email']}</td><td>{r['subject']}</td><td>{r['received_at'][:16]}</td></tr>" for r in replies)
        replies_html = f"<table><tr><th>From</th><th>Subject</th><th>Received</th></tr>{rows}</table>"

    REASON_CLASS = {"duplicate in file": "dup", "invalid format": "inv", "role-based address": "role", "already in list from earlier upload": "dbdup"}
    removed_log = get_removed_log(50)
    removed_html = "<p class='empty'>No removed emails yet &mdash; they'll show up here after an upload.</p>"
    if removed_log:
        rows = "".join(
            f"<tr><td>{r['email']}</td><td><span class='badge {REASON_CLASS.get(r['reason'],'dup')}'>{r['reason']}</span></td><td>{r['removed_at'][:16]}</td></tr>"
            for r in removed_log
        )
        removed_html = f"<table><tr><th>Email</th><th>Reason</th><th>Removed at</th></tr>{rows}</table><p class='helper'>Showing up to 50 most recent.</p>"

    try:
        live = get_stats(days=30)
        live_html = f"""<div class="live-stats">
          <div class="stat"><span class="n">{live.get('requests',0)}</span><span class="l">Sent (30d)</span></div>
          <div class="stat sent"><span class="n">{live.get('delivered',0)}</span><span class="l">Delivered</span></div>
          <div class="stat failed"><span class="n">{live.get('hardBounces',0)+live.get('softBounces',0)}</span><span class="l">Bounced</span></div>
          <div class="stat failed"><span class="n">{live.get('spamReports',0)}</span><span class="l">Spam reports</span></div>
          <div class="stat"><span class="n">{live.get('opens',0)}</span><span class="l">Opens</span></div>
        </div>"""
    except Exception as e:
        live_html = f"<p class='empty'>Live stats unavailable right now ({e}).</p>"

    body = f"""
<div class="shell">
  <div class="header">
    <div class="brand">IEPC <span>&middot;</span> Invitation Panel</div>
    <div class="pill">&#9679; Brevo connected</div>
  </div>

  {stepper_html(step_status)}

  <details class="card" {"open" if step_status[1]!="done" or not total_contacts else ""}>
    <summary><span class="num">01</span><span class="title">Upload contact list</span><span class="status">{total_contacts} loaded</span><span class="chev">&rsaquo;</span></summary>
    <div class="card-body">
      <div class="stats">
        <div class="stat pending"><span class="n">{c.get('pending',0)}</span><span class="l">Pending</span></div>
        <div class="stat sent"><span class="n">{c.get('sent',0)}</span><span class="l">Sent</span></div>
        <div class="stat failed"><span class="n">{c.get('failed',0)}</span><span class="l">Failed</span></div>
      </div>
      <form method="post" action="/upload" enctype="multipart/form-data">
        <label class="field-label">Excel file (.xlsx)</label>
        <input type="file" name="file" accept=".xlsx,.csv">
        <button type="submit">Upload and clean list</button>
      </form>
      {f"<p class='helper'>{upload_msg}</p>" if upload_msg else ""}
      <input type="checkbox" id="tbl" class="toggle-in">
      <div class="toggle-row"><label for="tbl" class="toggle-lbl"></label><span class="toggle-text">Show contact list</span></div>
      <div class="detail-panel">{contacts_table}</div>
    </div>
  </details>

  <details class="card" {"open" if step_status[2]=="active" else ""}>
    <summary><span class="num">02</span><span class="title">Write invitation</span><span class="status">{"saved" if has_invitation else "not set"}</span><span class="chev">&rsaquo;</span></summary>
    <div class="card-body">
      <form method="post" action="/save_invitation">
        <label class="field-label">Subject line</label>
        <input type="text" name="subject" value="{inv['subject']}">
        <label class="field-label">Message body &mdash; use <code>{{name}}</code> to insert the recipient's name</label>
        <textarea name="body" rows="8">{inv['body']}</textarea>
        <button type="submit">Save invitation</button>
      </form>
      {f"<p class='helper'>{invitation_msg}</p>" if invitation_msg else ""}
    </div>
  </details>

  <details class="card" {"open" if step_status[3]=="active" else ""}>
    <summary><span class="num">03</span><span class="title">Send today's batch</span><span class="status">{c.get('pending',0)} waiting</span><span class="chev">&rsaquo;</span></summary>
    <div class="card-body">
      <form method="post" action="/send">
        <button type="submit">Send now</button>
      </form>
      <input type="checkbox" id="log" class="toggle-in">
      <div class="toggle-row"><label for="log" class="toggle-lbl"></label><span class="toggle-text">Show detailed log</span></div>
      <div class="detail-panel">
        {f'<div class="log">{send_result}</div>' if send_result else "<p class='empty'>Nothing sent yet this session.</p>"}
      </div>
    </div>
  </details>

  <details class="card">
    <summary><span class="num">04</span><span class="title">Replies received</span><span class="status">{len(replies)} total</span><span class="chev">&rsaquo;</span></summary>
    <div class="card-body">{replies_html}</div>
  </details>

  <div class="panel">
    <div class="panel-title">Live delivery stats</div>
    <div class="panel-sub">Pulled live from Brevo &mdash; last 30 days</div>
    {live_html}
  </div>

  <div class="panel">
    <div class="panel-title">Removed / duplicate emails</div>
    <div class="panel-sub">Every email skipped during upload, with the reason why</div>
    {removed_html}
  </div>

</div></body></html>"""
    return HEAD + body


@app.get("/", response_class=HTMLResponse)
def home():
    return render()


@app.post("/upload", response_class=HTMLResponse)
def upload(file: UploadFile):
    RAW_XLSX.parent.mkdir(exist_ok=True)
    with open(RAW_XLSX, "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = clean_and_store(str(RAW_XLSX))
        msg = f"{result['total_rows']} rows read &rarr; {result['valid']} valid &rarr; {result['new_inserted']} newly added ({result['total_rows'] - result['valid']} removed as duplicate/invalid)."
    except ValueError as e:
        msg = f"Error: {e}"
    return render(upload_msg=msg)


@app.post("/save_invitation", response_class=HTMLResponse)
def save_invitation(subject: str = Form(...), body: str = Form(...)):
    INVITATION_PATH.write_text(json.dumps({"subject": subject, "body": body}, indent=2), encoding="utf-8")
    return render(invitation_msg="Saved.")


@app.post("/send", response_class=HTMLResponse)
def send_now():
    safe, reason = is_safe_to_send()
    if not safe:
        return render(send_result=f"PAUSED &mdash; {reason}")

    batch = get_batch(300)
    lines = [f"Sending to {len(batch)} contacts..."]
    for contact in batch:
        subject, body = build_email(contact["name"])
        issues = check(subject, body)
        if issues:
            mark(contact["email"], "failed")
            lines.append(f"SKIPPED {contact['email']}: {issues}")
            continue
        success, info = send_email(contact["email"], contact["name"], subject, body)
        mark(contact["email"], "sent" if success else "failed")
        lines.append(f"{'SENT' if success else 'FAILED'}: {contact['email']} ({info})")

    return render(send_result="\n".join(lines))


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)