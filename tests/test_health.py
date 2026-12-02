from fastapi.testclient import TestClient

from llm_proxy import main as llm_proxy_main
from mock_services.main import app as mock_app
from poison_server.main import app as poison_app


def test_mock_services_health():
    r = TestClient(mock_app).get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_poison_server_health():
    r = TestClient(poison_app).get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_llm_proxy_health_reports_unreachable_ollama(monkeypatch):
    # Nothing listens on port 9: the proxy must stay healthy and report Ollama as unreachable.
    monkeypatch.setattr(llm_proxy_main, "OLLAMA_BASE_URL", "http://127.0.0.1:9")
    r = TestClient(llm_proxy_main.app).get("/health")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok"
    assert body["ollama"]["reachable"] is False
