"""Ready-made templates, email-status report and the address filter."""
import pytest

from agent import invitation, templates
from agent.safety_check import analyze
from pipeline import db, email_status, suppression
from pipeline.email_checks import check_email
from pipeline.tracker import log_event

TPL = "jimex_2027_electrical"
INV = {"subject": "Invitation to JIMEX 2027", "body": "", "template": TPL}


@pytest.mark.parametrize("email", [
    "info@iepcindia.in", "admin@firm.co.in", "support@firm.de", "export@firm.ae", "a@firm.solutions",
    "o'neil@firm.ie", "a@firm.xn--p1ai",
])
def test_professional_addresses_pass(email):
    assert check_email(email) is None


@pytest.mark.parametrize("email", [
    "bad", "a@b", "a b@firm.in", "a@@firm.in", "a@firm..in", ".a@firm.in", "a@firm.1",
    "noreply@firm.in", "postmaster@firm.com", "x@mailinator.com", "x@gmial.com",
])
def test_bad_addresses_still_rejected(email):
    assert check_email(email)


def test_template_is_formal_and_compliant():
    m = invitation.build_message("a@firm.in", "Ravi Kumar", INV)
    assert "Dear Sir/Madam," in m.html and "Ravi" not in m.html + m.text + m.subject
    assert f'href="{m.unsubscribe_url}"' in m.html and "subject=Unsubscribe%20Request" not in m.html
    assert "subject=Manage%20Preferences" in m.html and "12 Example Street" in m.html
    assert m.unsubscribe_url in m.text and "PixelsPerInch" not in m.text and "96" not in m.text.split("\n")[0]
    assert "@media" not in m.text and "JIMEX 2027" in m.text
    assert analyze(m)["ok"], analyze(m)
    assert "Dear Sir/Madam," in invitation.build_message("a@firm.in", "", INV).html


def test_template_file_itself_is_not_changed():
    before = templates.load_template(TPL)
    invitation.build_message("a@firm.in", "Ravi", INV)
    assert templates.load_template(TPL) == before and "Dear Sir/Madam," in before


def test_hidden_text_still_blocked_in_typed_messages():
    m = invitation.build_message("a@firm.in", "A", {"subject": "Hello there", "body": "<p style='display:none'>x</p>"})
    assert not analyze(m)["ok"]


def test_unknown_template_blocks_instead_of_crashing():
    inv = {**INV, "template": "../../.env"}
    with pytest.raises(ValueError):
        invitation.build_message("a@firm.in", "A", inv)
    assert not invitation.preflight_report(inv)["ok"]
    assert invitation.invitation_hash(inv)


def test_old_saved_format_is_unchanged():
    import json

    invitation.save_invitation("s", "b")
    assert json.loads(invitation.INVITATION_PATH.read_text()) == {"subject": "s", "body": "b"}


def test_brevo_receives_template_as_html_body(monkeypatch):
    from sender import brevo_client

    seen = {}

    class R:
        status_code = 201
        def json(self): return {"messageId": "1"}

    monkeypatch.setattr(brevo_client.requests, "post", lambda url, **k: (seen.update(k["json"]), R())[1])
    m = invitation.build_message("a@firm.in", "Ravi", INV)
    assert brevo_client.send_email("a@firm.in", "Ravi", m.subject, m.html, m.text, m.unsubscribe_url).ok
    assert seen["htmlContent"] == m.html and seen["htmlContent"].startswith("<!DOCTYPE html>")
    assert "attachment" not in seen


def test_status_counts_match_addresses():
    conn = db.connect()
    for e, status in [("ok@f.in", "sent"), ("un@f.in", "sent"), ("fail@f.in", "failed"),
                      ("retry@f.in", "pending"), ("wait@f.in", "pending"), ("b@f.in", "sent")]:
        conn.execute("INSERT INTO contacts (email, name, status) VALUES (?, '', ?)", (e, status))
    conn.execute("INSERT INTO removed_contacts (email, reason) VALUES ('junk', 'invalid format')")
    conn.execute("INSERT INTO removed_contacts (email, reason) VALUES ('ok@f.in', 'duplicate in file')")
    conn.execute("INSERT INTO removed_contacts (email, reason) VALUES ('wait@f.in', 'role-based address')")
    conn.commit(); conn.close()
    log_event("un@f.in", "", "sent")
    log_event("retry@f.in", "", "retry", "network error")
    suppression.suppress("un@f.in", "unsubscribed")
    suppression.suppress("b@f.in", "hard_bounce")
    suppression.suppress("c@f.in", "spam")
    rep = email_status.report()
    got = {g["key"]: [r["email"] for r in g["rows"]] for g in rep["groups"]}
    assert got == {"unsubscribed": ["un@f.in"], "failed": ["fail@f.in", "retry@f.in"], "bounced": ["b@f.in"],
                   "complained": ["c@f.in"], "removed": ["junk"], "waiting": ["wait@f.in"]}
    assert all(g["count"] == len(g["rows"]) for g in rep["groups"]) and rep["not_sent_total"] == 4


def test_dashboard_template_and_status_api(sandbox, monkeypatch):
    from fastapi.testclient import TestClient
    from ui import dashboard

    monkeypatch.setattr(dashboard, "INVITATION_PATH", sandbox / "invitation.json")
    c = TestClient(dashboard.app)
    assert TPL in [t["id"] for t in c.get("/api/templates").json()["templates"]]
    r = c.post("/api/invitation", json={**INV}).json()
    assert r["ok"] and not r["blocks"] and "Exhibition Sectors" in r["html_preview"]
    assert c.get("/api/invitation").json()["template"] == TPL
    assert c.post("/api/invitation", json={**INV, "template": "nope"}).status_code == 400
    log_event("=x@f.in", "", "failed", "rejected")
    assert c.get("/api/email_status").json()["groups"][1]["count"] == 1
    assert "'=x@f.in" in c.get("/api/email_status.csv?group=failed").text


def test_excel_report_has_every_address():
    import io

    from openpyxl import load_workbook

    suppression.suppress("un@f.in", "unsubscribed")
    log_event("=1+1@f.in", "", "failed", "rejected")
    wb = load_workbook(io.BytesIO(email_status.excel_report()))
    assert wb.sheetnames == ["All", "Summary", *(label for _, label in email_status.GROUPS)]
    assert wb["Unsubscribed"]["A2"].value == "un@f.in"
    cell = wb["Failed to send"]["A2"]
    assert cell.value == "=1+1@f.in" and cell.data_type == "s"
    assert wb["All"].max_row == 3


def test_test_send_has_no_placeholder_name(sandbox, monkeypatch):
    from sender import engine

    sent = {}

    def fake(to_email, to_name, subject, html, text, unsub):
        sent.update(name=to_name, html=html, text=text)
        from sender.brevo_client import SendResult
        return SendResult(True, "id")

    monkeypatch.setattr(engine.config, "config_problems", lambda: [])
    monkeypatch.setattr(engine, "INVITATION_PATH", sandbox / "inv.json")
    (sandbox / "inv.json").write_text("{}")
    monkeypatch.setattr(engine, "load_invitation", lambda: INV)
    monkeypatch.setattr(engine, "send_email", fake)
    monkeypatch.setattr(engine, "save_quota", lambda *a: None)
    monkeypatch.setattr(engine, "set_state", lambda **k: None)
    ok, msg = engine.send_test("someone@firm.in")
    assert ok, msg
    assert sent["name"] == "" and "Dear Sir/Madam," in sent["html"]
    assert "Test Reader" not in sent["html"] + sent["text"]


def test_activity_csv_lists_unsubscribed_and_waiting_addresses(sandbox):
    from fastapi.testclient import TestClient

    from pipeline import db, suppression
    from ui import dashboard

    conn = db.connect()
    conn.execute("INSERT INTO contacts (email, name) VALUES ('wait@firm.in', 'W')")
    conn.commit()
    conn.close()
    suppression.suppress("gone@firm.in", "unsubscribed")
    for scope in ("today", "all"):
        text = TestClient(dashboard.app).get(f"/api/activity.csv?kind=notsent&scope={scope}").text
        assert "gone@firm.in" in text and "wait@firm.in" in text
