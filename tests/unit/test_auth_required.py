"""FR-AUTH-001, AC-010: senza token valido le API protette rispondono 401."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/v1/auth/me"),
        ("POST", "/api/v1/auth/refresh"),
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
    ],
)
def test_protected_endpoints_require_token(client: TestClient, method: str, url: str) -> None:
    resp = client.request(method, url, json={})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "not_authenticated"
    assert resp.headers["WWW-Authenticate"] == "Bearer"


def test_invalid_token_is_rejected_before_db_lookup(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


def test_login_validates_body(client: TestClient) -> None:
    resp = client.post("/api/v1/auth/login", json={"username": "x"})
    assert resp.status_code == 422


def test_validation_error_does_not_echo_password(client: TestClient) -> None:
    resp = client.post("/api/v1/auth/login", json={"username": "", "password": "Segreta-123"})
    assert resp.status_code == 422
    assert "Segreta-123" not in resp.text
