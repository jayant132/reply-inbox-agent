import pytest
from fastapi.testclient import TestClient

from shared.tokens import make_token


@pytest.fixture
def client():
    from webhook.main import app

    return TestClient(app)


A = {"X-API-Key": "a" * 32}


def test_unsubscribe_get_does_not_unsubscribe_but_post_does(client):
    token = make_token("Person@Example.com")
    page = client.get(f"/unsubscribe/{token}")
    assert page.status_code == 200 and "person@example.com" in page.text
    assert "person@example.com" not in {u["email"] for u in client.get("/api/unsubscribes", headers=A).json()["unsubscribes"]}
    r = client.post(f"/unsubscribe/{token}", data={"List-Unsubscribe": "One-Click"})   # RFC 8058 one-click
    assert r.status_code == 200 and "unsubscribed" in r.text.lower()
    assert "person@example.com" in {u["email"] for u in client.get("/api/unsubscribes", headers=A).json()["unsubscribes"]}


def test_forged_token_rejected(client):
    assert client.get("/unsubscribe/abc.def").status_code == 400
    assert client.post("/unsubscribe/abc.def").status_code == 400


def test_private_endpoints_need_key(client):
    for path in ("/replies", "/api/unsubscribes", "/api/events"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"X-API-Key": "wrong"}).status_code == 401
        assert client.get(path, headers=A).status_code == 200


def test_webhooks_need_secret(client):
    assert client.post("/webhook/events", json={"event": "hard_bounce", "email": "x@example.com"}).status_code == 401
    assert client.post("/webhook/inbound", json={}).status_code == 401


def test_events_and_complaints(client):
    k = "?key=" + "w" * 32
    assert client.post("/webhook/events" + k, json={"event": "hard_bounce", "email": "Bounce@Example.com"}).status_code == 200
    client.post("/webhook/events" + k, json={"event": "spam", "email": "angry@example.com"})
    client.post("/webhook/events" + k, json={"event": "delivered", "email": "fine@example.com"})
    ev = {(e["email"], e["event"]) for e in client.get("/api/events", headers=A).json()["events"]}
    assert ("bounce@example.com", "hard_bounce") in ev
    assert ("fine@example.com", "delivered") not in ev
    assert "angry@example.com" in {u["email"] for u in client.get("/api/unsubscribes", headers=A).json()["unsubscribes"]}


def test_inbound_reply_stored(client):
    k = "?key=" + "w" * 32
    r = client.post("/webhook/inbound" + k, json={"items": [{"From": {"Address": "r@example.com", "Name": "R"}, "Subject": "Hi", "RawTextBody": "yes"}]})
    assert r.status_code == 200
    assert any(x["from_email"] == "r@example.com" for x in client.get("/replies", headers=A).json()["replies"])


def test_end_to_end_link_from_email_works(client):
    from agent import invitation

    link = invitation.unsubscribe_url("e2e@example.com")
    path = link.replace("https://svc.example.org", "")
    assert client.post(path).status_code == 200
    assert "e2e@example.com" in {u["email"] for u in client.get("/api/unsubscribes", headers=A).json()["unsubscribes"]}


def test_service_refuses_when_unconfigured(client, monkeypatch):
    monkeypatch.delenv("ADMIN_API_KEY")
    assert client.get("/replies", headers=A).status_code == 503
