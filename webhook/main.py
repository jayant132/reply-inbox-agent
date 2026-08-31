"""Webhook receiver for Brevo inbound-parse events.

Deployed on Render (https://reply-inbox-agent.onrender.com), which handles
inbound replies to hello@reply.iepcin.com without needing a local server
or Cloudflare tunnel running.
"""

from fastapi import FastAPI, Request
from webhook.replies_db import init_db, save_reply, get_all_replies

app = FastAPI()
init_db()


@app.post("/webhook/inbound")
async def inbound(request: Request):
    payload = await request.json()
    items = payload.get("items", [payload])  # Brevo may batch multiple

    for item in items:
        sender = item.get("From", {})
        save_reply(
            from_email=sender.get("Address", ""),
            from_name=sender.get("Name", ""),
            subject=item.get("Subject", ""),
            body_text=item.get("RawTextBody", ""),
            body_html=item.get("RawHtmlBody", ""),
            raw_payload=str(item),
        )
    return {"status": "ok", "received": len(items)}


@app.get("/health")
def health():
    return {"status": "running"}


@app.get("/replies")
def replies():
    return {"replies": get_all_replies()}