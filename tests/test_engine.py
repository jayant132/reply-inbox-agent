import pandas as pd
import pytest

from agent import invitation
from sender import engine
from sender.brevo_client import SendResult


@pytest.fixture
def ready(sandbox, monkeypatch):
    from monitor import dns_check
    from pipeline import clean_contacts, suppression

    emails = [[f"user{i}@example.com", f"User {i}"] for i in range(40)]
    p = sandbox / "c.xlsx"
    pd.DataFrame(emails, columns=["Email", "Name"]).to_excel(p, index=False)
    clean_contacts.clean_and_store(str(p), verify_mx=False)
    invitation.save_invitation(
        "Join us, {first_name}",
        "Hi {first_name},\n\nWe would love to see you at our annual gathering next month. Reply to this email for the details and we will gladly help.\n\nWarm regards,\nThe Team",
    )
    monkeypatch.setattr(suppression, "sync_remote", lambda timeout=60: (True, "synced"))
    monkeypatch.setattr(engine, "is_safe_to_send", lambda: (True, "ok"))
    good = {"domain": "example.org", "time": 9e12, "spf": {"status": "ok"}, "dkim": {"status": "ok"}, "dmarc": {"status": "ok"}}
    monkeypatch.setattr(dns_check, "cached_or_run", lambda *a, **k: good)
    sent = []

    def fake(to, name, subject, html, text, unsub):
        sent.append({"to": to, "subject": subject, "html": html, "text": text, "unsub": unsub})
        return SendResult(True, "id")

    monkeypatch.setattr(engine, "send_email", fake)
    return sent


def test_test_email_is_optional(ready):
    s = engine.run_batch()
    assert s["stopped"] is None and s["sent"] == 20  # day-1 warm-up cap, no test needed


def test_warmup_cap_and_headers(ready):
    ok, _ = engine.send_test("me@example.com")
    assert ok
    s = engine.run_batch()
    assert s["sent"] == 19, s  # cap 20 on day 1, minus the test email already counted
    assert all("/unsubscribe/" in m["unsub"] and m["unsub"] in m["html"] and m["text"] for m in ready)
    assert engine.run_batch()["sent"] == 0      # cap reached -> nothing more today


def test_editing_invitation_does_not_require_new_test(ready):
    engine.send_test("me@example.com")
    invitation.save_invitation("Another subject", "Hi {first_name},\n\n" + "A friendly and plain invitation to our meeting. " * 4)
    assert engine.run_batch()["stopped"] is None


def test_unsubscribed_never_sent(ready):
    from pipeline import suppression

    engine.send_test("me@example.com")
    suppression.suppress("user0@example.com", "unsubscribed")
    engine.run_batch()
    assert "user0@example.com" not in {m["to"] for m in ready}


def test_fail_closed_when_sync_fails(ready, monkeypatch):
    from pipeline import suppression

    engine.send_test("me@example.com")
    monkeypatch.setattr(suppression, "sync_remote", lambda timeout=60: (False, "service down"))
    s = engine.run_batch()
    assert s["sent"] == 0 and "service down" in s["stopped"]


def test_unhealthy_deliverability_stops(ready, monkeypatch):
    engine.send_test("me@example.com")
    monkeypatch.setattr(engine, "is_safe_to_send", lambda: (False, "Bounce rate too high"))
    s = engine.run_batch()
    assert s["sent"] == 0 and "Bounce" in s["stopped"]


def test_missing_dns_only_warns(ready, monkeypatch):
    from monitor import dns_check

    engine.send_test("me@example.com")
    bad = {"domain": "example.org", "time": 9e12, "spf": {"status": "missing"}, "dkim": {"status": "ok"}, "dmarc": {"status": "ok"}}
    monkeypatch.setattr(dns_check, "cached_or_run", lambda *a, **k: bad)
    s = engine.run_batch()
    assert s["stopped"] is None and s["sent"] > 0


def test_fatal_error_aborts_and_keeps_contacts_pending(ready, monkeypatch):
    from pipeline.tracker import counts

    engine.send_test("me@example.com")
    monkeypatch.setattr(engine, "send_email", lambda *a: SendResult(False, "auth", fatal=True))
    s = engine.run_batch()
    assert s["sent"] == 0 and s["stopped"] == "auth"
    assert counts().get("pending") == 40


def test_retryable_failures_stay_pending_then_give_up(ready, monkeypatch):
    from pipeline.tracker import counts

    engine.send_test("me@example.com")
    monkeypatch.setattr(engine, "send_email", lambda *a: SendResult(False, "timeout", retryable=True))
    s = engine.run_batch()
    assert "8 failures" in s["stopped"]
    assert counts().get("pending") == 40 and counts().get("failed") is None


def test_second_runner_blocked_by_lock(ready):
    assert engine._acquire_lock()
    assert "already running" in engine.run_batch()["stopped"]
    engine._release_lock()


def test_readiness_lists_problems(sandbox, monkeypatch):
    monkeypatch.setenv("ORG_ADDRESS", "")
    r = engine.readiness()
    assert not r["ok"]
    assert any(i["label"].startswith("Settings") and i["status"] == "fail" for i in r["items"])


# ---------------------------------------------------------------- 250/day limit + live progress
def test_daily_limit_is_capped_at_250(monkeypatch):
    from shared import config

    monkeypatch.setenv("DAILY_LIMIT", "300")
    assert config.daily_limit() == 250
    monkeypatch.setenv("DAILY_LIMIT", "100")
    assert config.daily_limit() == 100
    monkeypatch.delenv("DAILY_LIMIT")
    assert config.daily_limit() == 250
    monkeypatch.setenv("DAILY_LIMIT", "400")
    monkeypatch.setenv("DAILY_LIMIT_CEILING", "300")  # deliberate opt-in later
    assert config.daily_limit() == 300


def test_run_records_every_email_and_progress(sandbox, monkeypatch):
    from agent.invitation import save_invitation
    from monitor import dns_check
    from pipeline import db, suppression
    from pipeline.tracker import activity_counts, get_activity
    from sender import brevo_client, engine

    monkeypatch.setenv("WARMUP_ENABLED", "false")
    save_invitation("Join us, {first_name}", "Hi {first_name},\n\nJoin us on 20 January.\n\nThanks")
    engine.set_state(tested_hash=engine.invitation_hash(engine.load_invitation()))
    conn = db.connect()
    for e in ("ok@example.com", "bad@example.com", "later@example.com", "gone@example.com"):
        conn.execute("INSERT INTO contacts (email, name) VALUES (?, ?)", (e, e.split("@")[0].title()))
    conn.commit(); conn.close()
    suppression.suppress("gone@example.com", "unsubscribed")
    monkeypatch.setattr(dns_check, "cached_or_run", lambda d, **k: {"spf": {"status": "ok"}, "dmarc": {"status": "ok"}})
    monkeypatch.setattr(suppression, "sync_remote", lambda: (True, "ok"))
    monkeypatch.setattr(engine, "is_safe_to_send", lambda: (True, "ok"))

    def fake(to, name, *a):
        if to.startswith("bad"):
            return brevo_client.SendResult(False, "rejected (400): invalid")
        if to.startswith("later"):
            return brevo_client.SendResult(False, "network error", retryable=True)
        return brevo_client.SendResult(True, "<id>")

    monkeypatch.setattr(engine, "send_email", fake)
    summary = engine.run_batch()
    assert summary["sent"] == 1
    snap = engine.snapshot()
    states = {q["email"]: q["state"] for q in snap["queue"]}
    assert states == {"ok@example.com": "sent", "bad@example.com": "failed", "later@example.com": "retry"}
    assert snap["done"] == 3 and snap["total"] == 3 and snap["sent"] == 1
    counts = activity_counts()
    assert counts["sent"] == 1 and counts["failed"] == 1 and counts["retry"] == 1 and counts["notsent"] == 2
    rows, _ = get_activity("failed")
    assert rows[0]["email"] == "bad@example.com" and "invalid" in rows[0]["detail"]
