"""Public, always-on service (deploy on Render).

  /unsubscribe/<token>   GET = confirmation page, POST = unsubscribes (also RFC 8058 one-click)
  /webhook/inbound       Brevo inbound parsing (replies)          -> needs ?key=WEBHOOK_SECRET
  /webhook/events        Brevo transactional events (bounces...)  -> needs ?key=WEBHOOK_SECRET
  /api/unsubscribes, /api/events, /replies                        -> need header X-API-Key: ADMIN_API_KEY
  /health                public

Environment variables to set on Render:
  UNSUBSCRIBE_SECRET, ADMIN_API_KEY, WEBHOOK_SECRET   (same values as your local .env)
  ORG_NAME, BREVO_API_KEY (optional: also blocklists unsubscribed people inside Brevo)"""

from __future__ import annotations

import hmac
import html
import os
import threading

import requests
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from shared.tokens import verify_token
from webhook import unsub_db
from webhook.replies_db import get_all_replies, init_db, save_reply

app = FastAPI()
init_db()
unsub_db.init_db()


def _secret(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def require_admin(x_api_key: str = Header(default="")) -> None:
    key = _secret("ADMIN_API_KEY")
    if not key:
        raise HTTPException(503, "ADMIN_API_KEY is not configured on the server")
    if not hmac.compare_digest(x_api_key.encode(), key.encode()):
        raise HTTPException(401, "bad API key")


def require_webhook_key(request: Request) -> None:
    key = _secret("WEBHOOK_SECRET")
    if not key:
        raise HTTPException(503, "WEBHOOK_SECRET is not configured on the server")
    supplied = request.query_params.get("key", "")
    if not hmac.compare_digest(supplied.encode(), key.encode()):
        raise HTTPException(401, "bad webhook key")


# ------------------------------------------------------------------ unsubscribe
def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    org = html.escape(_secret("ORG_NAME") or "Our organization")
    return HTMLResponse(
        f"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title></head>
<body style="font-family:Arial,Helvetica,sans-serif;background:#f4f5f7;margin:0;padding:40px 16px">
<div style="max-width:460px;margin:0 auto;background:#fff;border-radius:10px;padding:32px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08)">
<h2 style="margin-top:0;color:#1c232e">{html.escape(title)}</h2>{body}
<p style="color:#8a929d;font-size:12px;margin-top:28px">{org}</p></div></body></html>""",
        status_code=status,
    )


def _brevo_blocklist(email: str) -> None:
    """Best effort: also blocklist the address inside Brevo. Failures are harmless —
    the local sender pulls the unsubscribe list itself before every send."""
    key = _secret("BREVO_API_KEY")
    if not key:
        return
    try:
        requests.post(
            "https://api.brevo.com/v3/contacts",
            headers={"api-key": key, "Content-Type": "application/json"},
            json={"email": email, "emailBlacklisted": True, "updateEnabled": True},
            timeout=10,
        )
    except Exception:
        pass


@app.get("/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe_page(token: str):
    email = verify_token(token)
    if not email:
        return _page("This link isn't valid", "<p>The unsubscribe link is incomplete or has been altered. Please reply to the email and ask us to remove you.</p>", 400)
    if "@" not in email:
        return _page("This link isn't valid", "<p>Please reply to the email and ask us to remove you.</p>", 400)
    # A confirmation button (instead of unsubscribing on GET) stops mail-scanner link
    # pre-fetching from unsubscribing people by accident.
    return _page(
        "Unsubscribe",
        f"<p>Stop all emails to <b>{html.escape(email)}</b>?</p>"
        f'<form method="post" action="/unsubscribe/{html.escape(token)}">'
        '<button style="background:#3d5a80;color:#fff;border:0;border-radius:6px;padding:12px 28px;font-size:15px;cursor:pointer">Yes, unsubscribe me</button></form>',
    )


@app.post("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe_do(token: str):
    email = verify_token(token)
    if not email or "@" not in email:
        return _page("This link isn't valid", "<p>Please reply to the email and ask us to remove you.</p>", 400)
    unsub_db.add_unsub(email, "link")
    threading.Thread(target=_brevo_blocklist, args=(email,), daemon=True).start()
    return _page("You're unsubscribed", f"<p><b>{html.escape(email)}</b> has been removed. You won't receive any more emails from us.</p>")


# ------------------------------------------------------------------ Brevo webhooks
@app.post("/webhook/inbound", dependencies=[Depends(require_webhook_key)])
async def inbound(request: Request):
    payload = await request.json()
    items = payload.get("items", [payload])  # Brevo may batch multiple
    for item in items:
        sender = item.get("From", {}) or {}
        save_reply(
            from_email=sender.get("Address", ""),
            from_name=sender.get("Name", ""),
            subject=item.get("Subject", ""),
            body_text=item.get("RawTextBody", ""),
            body_html=item.get("RawHtmlBody", ""),
            raw_payload=str(item),
        )
    return {"status": "ok", "received": len(items)}


@app.post("/webhook/events", dependencies=[Depends(require_webhook_key)])
async def events(request: Request):
    payload = await request.json()
    items = payload if isinstance(payload, list) else payload.get("items", [payload])
    for item in items:
        email = (item.get("email") or "").strip().lower()
        event = item.get("event") or ""
        unsub_db.add_event(email, event)
        if event.lower().replace("-", "_") in ("spam", "unsubscribed", "complaint") and email:
            unsub_db.add_unsub(email, event)  # a complaint is treated exactly like an unsubscribe
    return {"status": "ok", "received": len(items)}


# ------------------------------------------------------------------ private API for the local app
@app.get("/api/unsubscribes", dependencies=[Depends(require_admin)])
def api_unsubscribes():
    return {"unsubscribes": unsub_db.get_unsubs()}


@app.get("/api/events", dependencies=[Depends(require_admin)])
def api_events():
    return {"events": unsub_db.get_events()}


@app.get("/replies", dependencies=[Depends(require_admin)])
def replies():
    return {"replies": get_all_replies()}


@app.get("/health")
def health():
    return {"status": "running"}
