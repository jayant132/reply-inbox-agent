from datetime import date, timedelta

import pandas as pd
import pytest

from agent import invitation
from agent.safety_check import analyze
from shared import tokens


# ---------------------------------------------------------------- tokens
def test_token_roundtrip_and_tamper():
    t = tokens.make_token("Alice@Example.com")
    assert tokens.verify_token(t) == "alice@example.com"
    assert tokens.verify_token(t[:-2] + "xx") is None
    assert tokens.verify_token("garbage") is None
    other = tokens.make_token("bob@example.com")
    forged = other.split(".")[0] + "." + t.split(".")[1]
    assert tokens.verify_token(forged) is None


# ---------------------------------------------------------------- rendering
def _inv(subject="Join us, {first_name}", body="Hi {first_name},\n\nWe would love to see you at our annual gathering next month. Reply to this email for the details and we will gladly help.\n\nWarm regards,\nThe Team"):
    return {"subject": subject, "body": body}


def test_message_has_unsubscribe_address_and_text_part():
    m = invitation.build_message("amy@example.com", "dr. AMY LEE", _inv())
    assert m.subject == "Join us, Sir/Madam"
    assert m.unsubscribe_url in m.html and m.unsubscribe_url in m.text
    assert "12 Example Street" in m.html and "12 Example Street" in m.text
    assert "Hi Sir/Madam," in m.body_text and "amy lee" not in m.html.lower()
    assert analyze(m)["ok"], analyze(m)


def test_contact_name_is_never_used():
    m = invitation.build_message("x@example.com", "<script>alert(1)</script>", _inv())
    assert "<script>" not in m.html and "alert(1)" not in m.html
    m2 = invitation.build_message("x@example.com", None, _inv())
    assert "Hi Sir/Madam," in m2.body_text


# ---------------------------------------------------------------- spam checklist
@pytest.mark.parametrize("subject,body,needle", [
    ("FREE MONEY INSIDE", "x " * 30, "ALL CAPS"),
    ("Hello!!", "x " * 30, "exclamation"),
    ("Re: our chat", "x " * 30, "Re:"),
    ("Hello", "Act now to claim this. " + "word " * 30, "Spam-trigger"),
    ("Hello", "Visit https://bit.ly/abc " + "word " * 30, "shortener"),
    ("Hello", "Hi {unknown_tag} " + "word " * 30, "placeholder"),
    ("Hello", '<p>' + 'word ' * 30 + '<a href="https://evil.test">https://good.test</a></p>', "phishing"),
    ("Hello", "<p style='display:none'>x</p>" + "word " * 30, "hidden text"),
])
def test_blocks(subject, body, needle):
    m = invitation.build_message("a@example.com", "Amy", _inv(subject, body))
    rep = analyze(m)
    assert not rep["ok"]
    assert any(needle.lower() in b.lower() for b in rep["blocks"]), rep["blocks"]


def test_clean_email_passes_with_no_warnings_about_footer():
    rep = analyze(invitation.build_message("a@example.com", "Amy", _inv()))
    assert rep["ok"] and rep["risk"] == "low"


def test_missing_org_address_blocks(monkeypatch):
    monkeypatch.setenv("ORG_ADDRESS", "")
    rep = analyze(invitation.build_message("a@example.com", "Amy", _inv()))
    assert any("ORG_ADDRESS" in b or "address" in b.lower() for b in rep["blocks"])


# ---------------------------------------------------------------- contacts
def _xlsx(tmp, rows):
    p = tmp / "c.xlsx"
    pd.DataFrame(rows, columns=["Email", "Full Name"]).to_excel(p, index=False)
    return str(p)


def test_clean_and_store_filters_and_suppression(sandbox):
    from pipeline import clean_contacts, suppression
    from pipeline.tracker import get_batch

    suppression.suppress("gone@example.com", "unsubscribed")
    path = _xlsx(sandbox, [
        ["good@example.com", "ANN PAYNE"], ["GOOD@example.com", "dup"], ["bad-format", "x"],
        ["noreply@example.com", "role"], ["u@mailinator.com", "tmp"], ["a@gmial.com", "typo"],
        ["gone@example.com", "Gone"], ["ok2@example.com", None],
    ])
    r = clean_contacts.clean_and_store(path, verify_mx=False)
    assert r["new_inserted"] == 2
    emails = {c["email"]: c["name"] for c in get_batch(10)}
    assert emails == {"good@example.com": "Ann Payne", "ok2@example.com": ""}
    reasons = " ".join(r["removed_breakdown"])
    for word in ("duplicate", "invalid", "role", "disposable", "typo", "suppressed"):
        assert word in reasons
    # re-upload never duplicates
    r2 = clean_contacts.clean_and_store(path, verify_mx=False)
    assert r2["new_inserted"] == 0


def test_suppressed_never_in_batch(sandbox):
    from pipeline import clean_contacts, suppression
    from pipeline.tracker import get_batch

    clean_contacts.clean_and_store(_xlsx(sandbox, [["a@example.com", "A"], ["b@example.com", "B"]]), verify_mx=False)
    suppression.suppress("a@example.com", "hard_bounce")
    assert [c["email"] for c in get_batch(10)] == ["b@example.com"]


def test_sync_fails_closed(monkeypatch):
    import requests
    from pipeline import suppression

    class R:
        def __init__(self, code): self.status_code = code
        def raise_for_status(self): pass
        def json(self): return {}

    monkeypatch.setattr(requests, "get", lambda *a, **k: R(404))
    ok, msg = suppression.sync_remote()
    assert not ok and "Render" in msg

    def boom(*a, **k): raise requests.ConnectionError("down")
    monkeypatch.setattr(requests, "get", boom)
    monkeypatch.setattr("time.sleep", lambda s: None)
    ok, msg = suppression.sync_remote()
    assert not ok and "Not sending" in msg


def test_sync_applies_events(monkeypatch):
    import requests
    from pipeline import suppression

    class R:
        status_code = 200
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data

    def get(url, **k):
        if url.endswith("/api/unsubscribes"):
            return R({"unsubscribes": [{"email": "u@example.com"}]})
        return R({"events": [{"email": "h@example.com", "event": "hard_bounce"},
                             {"email": "s@example.com", "event": "soft_bounce"},
                             {"email": "s@example.com", "event": "soft_bounce"},
                             {"email": "s@example.com", "event": "soft_bounce"},
                             {"email": "once@example.com", "event": "soft_bounce"}]})
    monkeypatch.setattr(requests, "get", get)
    ok, _ = suppression.sync_remote()
    assert ok
    for e in ("u@example.com", "h@example.com", "s@example.com"):
        assert suppression.is_suppressed(e)
    assert not suppression.is_suppressed("once@example.com")


# ---------------------------------------------------------------- warm-up
def test_warmup_ramps_and_resets_after_gap():
    from monitor import warmup

    d0 = date(2026, 1, 1)
    assert warmup.cap_for_today(300, d0) == 20
    warmup.record_send_day(d0)
    assert warmup.cap_for_today(300, d0) == 20          # same day stays fixed
    assert warmup.cap_for_today(300, d0 + timedelta(1)) == 30
    d = d0
    for i in range(1, 12):
        d = d0 + timedelta(i)
        warmup.record_send_day(d)
    assert warmup.cap_for_today(300, d) == 300 or warmup.cap_for_today(300, d) <= 300
    assert warmup.cap_for_today(400, d + timedelta(1)) <= 400
    # long pause -> steps back
    before = warmup.cap_for_today(400, d + timedelta(1))
    after = warmup.cap_for_today(400, d + timedelta(20))
    assert after < before


def test_warmup_never_exceeds_limit(monkeypatch):
    from monitor import warmup

    monkeypatch.setenv("WARMUP_ENABLED", "false")
    assert warmup.cap_for_today(250) == 250
    monkeypatch.setenv("WARMUP_ENABLED", "true")
    assert warmup.cap_for_today(10) == 10
