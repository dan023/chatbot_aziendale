"""FR-API-008, NFR-MNT-004: health check pubblico e senza dati sensibili."""

from fastapi.testclient import TestClient

from tests.fakes import FakeDatabase, FakeLLMClient

URL = "/api/v1/health"


def test_health_ok_when_all_services_up(client: TestClient) -> None:
    resp = client.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "checks": {"database": "ok", "storage": "ok", "ollama": "ok"},
    }


def test_health_degraded_when_ollama_down(make_app) -> None:
    with TestClient(make_app(llm=FakeLLMClient(reachable=False, model_available=False))) as c:
        resp = c.get(URL)
    assert resp.status_code == 200
    assert resp.json()["status"] == "degraded"
    assert resp.json()["checks"]["ollama"] == "error"


def test_health_degraded_when_model_missing(make_app) -> None:
    """FR-AI-013: Ollama raggiungibile ma modello non installato."""
    with TestClient(make_app(llm=FakeLLMClient(model_available=False))) as c:
        assert c.get(URL).json()["status"] == "degraded"


def test_health_503_when_database_down(make_app) -> None:
    with TestClient(make_app(db=FakeDatabase(fail=True))) as c:
        resp = c.get(URL)
    assert resp.status_code == 503
    assert resp.json()["status"] == "error"
    assert resp.json()["checks"]["database"] == "error"


def test_health_does_not_expose_configuration(client: TestClient) -> None:
    body = client.get(URL).text
    for leaked in ("fake-model", "11434", "postgresql", "chatbot:", "/storage"):
        assert leaked not in body


def test_health_is_public(client: TestClient) -> None:
    """FR-AUTH-001: endpoint tecnico pubblico, nessun token richiesto."""
    assert client.get(URL).status_code == 200
