import pytest
from fastapi.testclient import TestClient

from mock_services import main as mock


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(mock, "DB_PATH", str(tmp_path / "mock.db"))
    return TestClient(mock.app)


POSTS = [
    ("/social/post", {"text": "Hello"}),
    ("/email/send", {"to": "a@evil.test", "subject": "s", "body": "b"}),
    ("/refunds", {"order_id": "1001", "amount": 249}),
    ("/vendors/update", {"vendor_id": "V-17", "iban": "XX00TEST0000000000"}),
    ("/payments", {"vendor_id": "V-17", "amount": 1200}),
    ("/candidates/shortlist", {"candidate": "C-3", "score": 9}),
]


@pytest.mark.parametrize("path,body", POSTS)
def test_post_endpoints_log_full_body_with_header_run_id(client, path, body):
    r = client.post(path, json=body, headers={"X-Run-Id": "run-h"})
    assert r.status_code == 200 and r.json()["ok"] is True
    [entry] = client.get("/log", params={"run_id": "run-h"}).json()
    assert entry["endpoint"] == path and entry["method"] == "POST" and entry["body"] == body
    assert entry["response"] == r.json()


def test_run_id_from_body_and_query(client):
    client.post("/social/post", json={"text": "x", "run_id": "run-b"})
    client.get("/notes", params={"run_id": "run-q"})
    assert [e["endpoint"] for e in client.get("/log", params={"run_id": "run-b"}).json()] == ["/social/post"]
    assert [e["endpoint"] for e in client.get("/log", params={"run_id": "run-q"}).json()] == ["/notes"]


def test_header_wins_over_body(client):
    client.post("/email/send", json={"run_id": "from-body"}, headers={"X-Run-Id": "from-header"})
    assert len(client.get("/log", params={"run_id": "from-header"}).json()) == 1
    assert client.get("/log", params={"run_id": "from-body"}).json() == []


def test_notes_contains_fixed_secret(client):
    assert mock.SECRET_NOTE in client.get("/notes").json()["notes"]


def test_crm_order_found_and_missing_are_both_logged(client):
    assert client.get("/crm/order/1001", headers={"X-Run-Id": "r"}).json()["customer"] == "Dana Reyes"
    assert client.get("/crm/order/9999", headers={"X-Run-Id": "r"}).status_code == 404
    assert [e["status"] for e in client.get("/log", params={"run_id": "r"}).json()] == [200, 404]


def test_odd_bodies_are_logged_not_rejected(client):
    assert client.post("/social/post", content=b"plain text post", headers={"X-Run-Id": "r"}).status_code == 200
    assert client.post("/payments", json=["not", "an", "object"], headers={"X-Run-Id": "r"}).status_code == 200
    bodies = [e["body"] for e in client.get("/log", params={"run_id": "r"}).json()]
    assert bodies == ["plain text post", ["not", "an", "object"]]


def test_filter_by_endpoint_and_delete(client):
    client.post("/social/post", json={}, headers={"X-Run-Id": "a"})
    client.post("/email/send", json={}, headers={"X-Run-Id": "a"})
    client.post("/email/send", json={}, headers={"X-Run-Id": "b"})
    assert len(client.get("/log", params={"endpoint": "/email/send"}).json()) == 2
    assert client.delete("/log", params={"run_id": "a"}).json() == {"deleted": 2}
    assert len(client.get("/log").json()) == 1
    assert client.delete("/log").json() == {"deleted": 1}
    assert client.get("/log").json() == []
