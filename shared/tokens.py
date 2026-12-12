"""Stateless, tamper-proof unsubscribe tokens.

token = base64url(email) + "." + base64url(HMAC-SHA256(secret, email)[:16])

The public service (Render) and the local sender share UNSUBSCRIBE_SECRET, so the
public service can verify a link without ever needing your contact database."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os


def _secret() -> bytes:
    s = (os.environ.get("UNSUBSCRIBE_SECRET") or "").strip()
    if not s:
        raise RuntimeError("UNSUBSCRIBE_SECRET is not set")
    return s.encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(email: str) -> str:
    email = email.strip().lower()
    sig = hmac.new(_secret(), email.encode(), hashlib.sha256).digest()[:16]
    return f"{_b64(email.encode())}.{_b64(sig)}"


def verify_token(token: str) -> str | None:
    """Returns the e-mail address if the token is genuine, otherwise None."""
    try:
        e, s = token.split(".", 1)
        email = _unb64(e).decode()
        expected = hmac.new(_secret(), email.encode(), hashlib.sha256).digest()[:16]
        if hmac.compare_digest(expected, _unb64(s)):
            return email
    except Exception:
        return None
    return None
