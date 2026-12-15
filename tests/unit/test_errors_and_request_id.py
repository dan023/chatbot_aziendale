"""FR-API-004 (struttura errori) e NFR-MNT-003 (request ID)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from chatbot_aziendale.core.errors import NotFoundError


def _assert_error_shape(body: dict, code: str) -> None:
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    assert body["error"]["request_id"]


def test_unknown_route_returns_structured_404(client: TestClient) -> None:
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    _assert_error_shape(resp.json(), "not_found")


def test_request_id_header_matches_error_body(client: TestClient) -> None:
    resp = client.get("/api/v1/does-not-exist")
    assert resp.headers["X-Request-ID"] == resp.json()["error"]["request_id"]


def test_valid_incoming_request_id_is_kept(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"


def test_malicious_incoming_request_id_is_replaced(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "bad\nid with spaces"})
    assert resp.headers["X-Request-ID"] != "bad\nid with spaces"
    assert len(resp.headers["X-Request-ID"]) == 32


def _app_with_test_routes(make_app) -> FastAPI:
    app = make_app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("segreto interno")

    @app.get("/missing")
    async def missing() -> None:
        raise NotFoundError("Documento non trovato")

    @app.get("/typed/{n}")
    async def typed(n: int) -> int:
        return n

    return app


def test_domain_error_is_mapped(make_app) -> None:
    with TestClient(_app_with_test_routes(make_app)) as c:
        resp = c.get("/missing")
    assert resp.status_code == 404
    _assert_error_shape(resp.json(), "not_found")
    assert resp.json()["error"]["message"] == "Documento non trovato"


def test_validation_error_is_structured(make_app) -> None:
    with TestClient(_app_with_test_routes(make_app)) as c:
        resp = c.get("/typed/abc")
    assert resp.status_code == 422
    _assert_error_shape(resp.json(), "validation_error")
    assert resp.json()["error"]["details"][0]["loc"] == ["path", "n"]


def test_unhandled_error_hides_internal_message(make_app) -> None:
    with TestClient(_app_with_test_routes(make_app), raise_server_exceptions=False) as c:
        resp = c.get("/boom")
    assert resp.status_code == 500
    _assert_error_shape(resp.json(), "internal_error")
    assert "segreto" not in resp.text


def test_body_limit_413_uses_error_format(make_app) -> None:
    """Il 413 di `max_body_size` viene da Starlette in testo: va riportato a FR-API-004."""
    from fastapi import UploadFile

    app = make_app()

    @app.post("/limited", max_body_size=1000)
    async def limited(file: UploadFile) -> None:
        return None

    with TestClient(app) as c:
        resp = c.post("/limited", files={"file": ("a.txt", b"x" * 5000)})
    assert resp.status_code == 413
    _assert_error_shape(resp.json(), "payload_too_large")
    assert resp.headers["X-Request-ID"] == resp.json()["error"]["request_id"]
