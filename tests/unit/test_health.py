"""FR-API-008, NFR-MNT-004: health check pubblico e senza dati sensibili."""

import pytest
from fastapi.testclient import TestClient

from tests.fakes import FakeDatabase, FakeLLMClient

URL = "/api/v1/health"
ALL_OK = {"database": "ok", "storage": "ok", "index": "ok", "worker": "ok", "ollama": "ok"}


def test_health_ok_when_all_services_up(client: TestClient) -> None:
    resp = client.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "checks": ALL_OK}


@pytest.mark.parametrize(
    ("db", "llm", "failing"),
    [
        (None, FakeLLMClient(reachable=False, model_available=False), "ollama"),
        # FR-AI-013: Ollama raggiungibile ma modello non installato
        (None, FakeLLMClient(model_available=False), "ollama"),
        (FakeDatabase(index_ok=False), None, "index"),
        # Nessun worker con un battito recente: l'indicizzazione è ferma
        (FakeDatabase(workers_alive=0), None, "worker"),
    ],
)
def test_health_degraded_when_ai_or_indexing_down(make_app, db, llm, failing) -> None:
    with TestClient(make_app(db=db, llm=llm)) as c:
        resp = c.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {"status": "degraded", "checks": ALL_OK | {failing: "error"}}


def test_health_503_when_database_down(make_app) -> None:
    with TestClient(make_app(db=FakeDatabase(fail=True))) as c:
        resp = c.get(URL)
    assert resp.status_code == 503
    # Senza database non si possono verificare nemmeno indice e worker
    failing = {"database": "error", "index": "error", "worker": "error"}
    assert resp.json() == {"status": "error", "checks": ALL_OK | failing}


def test_health_503_when_storage_not_writable(make_app, settings) -> None:
    app = make_app()
    with TestClient(app) as c:
        app.state.storage.root = settings.storage_dir / "non-esiste"
        resp = c.get(URL)
    assert resp.status_code == 503
    assert resp.json()["checks"]["storage"] == "error"


def test_health_does_not_expose_configuration(client: TestClient) -> None:
    body = client.get(URL).text
    for leaked in ("fake-model", "11434", "postgresql", "chatbot:", "/storage"):
        assert leaked not in body


def test_health_is_public(client: TestClient) -> None:
    """FR-AUTH-001: endpoint tecnico pubblico, nessun token richiesto."""
    assert client.get(URL).status_code == 200


def test_liveness_does_not_touch_dependencies(make_app) -> None:
    with TestClient(make_app(db=FakeDatabase(fail=True))) as c:
        resp = c.get(f"{URL}/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
