from fastapi.testclient import TestClient


def _client(sandbox, monkeypatch):
    from ui import dashboard

    monkeypatch.setattr(dashboard, "INVITATION_PATH", sandbox / "invitation.json")
    monkeypatch.setattr(dashboard, "fetch_replies", lambda: ([], True))
    monkeypatch.setattr(dashboard, "get_stats", lambda days=30: {})
    return TestClient(dashboard.app)


def test_page_and_overview(sandbox, monkeypatch):
    c = _client(sandbox, monkeypatch)
    r = c.get("/")
    assert r.status_code == 200 and "IEPC Mailer" in r.text
    for page in ("page-dashboard", "page-send", "page-activity", "page-contacts", "page-invitation", "page-safety", "page-replies"):
        assert page in r.text
    ov = c.get("/api/overview").json()
    assert ov["plan"]["limit"] == 250  # .env says 300 -> capped at 250
    assert [s["key"] for s in ov["steps"]] == ["upload", "invite", "test", "send"]
    assert c.get("/api/send_status").json()["plan"]["cap"] == 20  # warm-up day 1


def test_invitation_preview_and_save(sandbox, monkeypatch):
    c = _client(sandbox, monkeypatch)
    bad = c.post("/api/invitation/preview", json={"subject": "FREE MONEY", "body": "Act now"}).json()
    assert bad["blocks"] and bad["risk"] == "high"
    good = c.post("/api/invitation", json={"subject": "You're invited, {first_name}", "body": "Hi {first_name},\n\nJoin us on 20 January.\n\nThanks"}).json()
    assert good["ok"] and "Alex" in good["subject_preview"] and "Unsubscribe" in good["html_preview"]
    assert c.post("/api/invitation", json={"subject": "", "body": ""}).status_code == 400
    assert c.get("/api/invitation").json()["saved"] is True


def test_upload_requires_consent_and_lists_contacts(sandbox, monkeypatch):
    from ui import dashboard

    monkeypatch.setattr(dashboard, "RAW_XLSX", sandbox / "raw.xlsx")
    c = _client(sandbox, monkeypatch)
    r = c.post("/api/upload", files={"file": ("x.csv", b"email,name\na@example.com,Ann\n")}, data={})
    assert r.status_code == 400 and "tick the box" in r.json()["message"]
    r = c.post("/api/upload", files={"file": ("x.csv", b"email,name\nann@example.com,Ann\nbob@example.com,Bob\n")}, data={"consent": "yes"})
    assert r.status_code == 200 and r.json()["result"]["new_inserted"] == 2
    d = c.get("/api/contacts?status=pending&q=ann").json()
    assert d["total"] == 1 and d["rows"][0]["email"] == "ann@example.com"


def test_activity_sent_vs_not_sent(sandbox, monkeypatch):
    from pipeline.tracker import log_event

    c = _client(sandbox, monkeypatch)
    log_event("a@example.com", "A", "sent", "ok")
    log_event("b@example.com", "B", "failed", "rejected (400)")
    log_event("c@example.com", "C", "retry", "network error")
    log_event("d@example.com", "D", "skipped", "unsubscribed")
    d = c.get("/api/activity").json()
    assert d["counts"]["sent"] == 1 and d["counts"]["notsent"] == 3 and d["total"] == 4
    assert [r["email"] for r in c.get("/api/activity?kind=sent").json()["rows"]] == ["a@example.com"]
    assert c.get("/api/activity?kind=notsent").json()["total"] == 3
    assert c.get("/api/activity?kind=failed").json()["rows"][0]["detail"] == "rejected (400)"
    assert c.get("/api/activity?q=zzz").json()["total"] == 0
    assert "b@example.com" in c.get("/api/activity.csv?kind=notsent").text


def test_send_blocked_until_ready(sandbox, monkeypatch):
    c = _client(sandbox, monkeypatch)
    r = c.post("/api/send")
    assert r.status_code == 400 and "Not ready" in r.json()["message"]
