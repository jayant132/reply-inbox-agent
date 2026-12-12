import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp()
os.environ.setdefault("DATA_DIR", _TMP)  # keeps the webhook DBs out of the repo during tests

ENV = {
    "BREVO_API_KEY": "test-key", "FROM_NAME": "Test Org", "FROM_EMAIL": "events@example.org",
    "REPLY_TO_EMAIL": "replies@example.org", "ORG_NAME": "Test Org",
    "ORG_ADDRESS": "12 Example Street, Springfield, 12345, USA",
    "UNSUBSCRIBE_SECRET": "s" * 32, "ADMIN_API_KEY": "a" * 32, "WEBHOOK_SECRET": "w" * 32,
    "PUBLIC_BASE_URL": "https://svc.example.org", "DAILY_LIMIT": "300",
    "SEND_DELAY_MIN": "0", "SEND_DELAY_MAX": "0", "VERIFY_MX": "false", "WARMUP_ENABLED": "true",
}


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    from agent import invitation
    from monitor import dns_check, warmup
    from pipeline import db
    from sender import engine

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "contacts.db")
    monkeypatch.setattr(invitation, "INVITATION_PATH", tmp_path / "invitation.json")
    monkeypatch.setattr(engine, "INVITATION_PATH", tmp_path / "invitation.json")
    monkeypatch.setattr(engine, "QUOTA_PATH", tmp_path / "quota.json")
    monkeypatch.setattr(engine, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(engine, "LOCK_PATH", tmp_path / "send.lock")
    monkeypatch.setattr(warmup, "STATE_PATH", tmp_path / "warmup.json")
    monkeypatch.setattr(dns_check, "CACHE_PATH", tmp_path / "dns.json")
    engine.STATE.update(running=False, lines=[])
    yield tmp_path
