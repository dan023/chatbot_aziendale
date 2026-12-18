"""Autenticazione e gestione utenti su database reale.

FR-AUTH-001..010, AC-010, AC-013, AC-014.
"""

import logging

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.models import AuditLog, Role
from tests.integration.conftest import PASSWORD, CreateUser, Login

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"


# --- Login (AC-013) ---


async def test_login_with_valid_credentials(api: httpx.AsyncClient, create_user: CreateUser):
    await create_user("mario")
    resp = await api.post(LOGIN, json={"username": "mario", "password": PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["expires_at"]


async def test_username_is_case_insensitive(api: httpx.AsyncClient, create_user: CreateUser):
    await create_user("Mario.Rossi")
    resp = await api.post(LOGIN, json={"username": "MARIO.rossi", "password": PASSWORD})
    assert resp.status_code == 200


@pytest.mark.parametrize(
    ("username", "password"),
    [("mario", "Password-sbagliata"), ("nessuno", PASSWORD)],
)
async def test_login_rejects_invalid_credentials(
    api: httpx.AsyncClient, create_user: CreateUser, username: str, password: str
):
    await create_user("mario")
    resp = await api.post(LOGIN, json={"username": username, "password": password})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_credentials"


async def test_disabled_account_cannot_login(
    api: httpx.AsyncClient, create_user: CreateUser, db_session: AsyncSession
):
    """FR-AUTH-009"""
    user = await create_user("mario")
    user.is_active = False
    await db_session.commit()
    resp = await api.post(LOGIN, json={"username": "mario", "password": PASSWORD})
    assert resp.status_code == 401
    # stesso messaggio delle credenziali errate: non rivela lo stato dell'account
    assert resp.json()["error"]["code"] == "invalid_credentials"


async def test_login_updates_last_login_and_audits(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login, db_session: AsyncSession
):
    user = await create_user("mario")
    await login("mario")
    await api.post(LOGIN, json={"username": "mario", "password": "sbagliata"})

    await db_session.refresh(user)
    assert user.last_login_at is not None
    actions = (await db_session.scalars(select(AuditLog.action))).all()
    assert "auth.login" in actions
    assert "auth.login_failed" in actions


# --- Token ---


async def test_me_returns_current_user(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("mario", role=Role.USER)
    resp = await api.get("/api/v1/auth/me", headers=await login("mario"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "mario"
    assert body["role"] == "user"
    assert "password_hash" not in body


async def test_refresh_issues_new_token(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("mario")
    resp = await api.post("/api/v1/auth/refresh", headers=await login("mario"))
    assert resp.status_code == 200
    new = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    assert (await api.get("/api/v1/auth/me", headers=new)).status_code == 200


async def test_disabling_user_revokes_existing_tokens(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    """FR-AUTH-009: un account disabilitato non può usare né rinnovare il token."""
    await create_user("admin", role=Role.ADMIN)
    mario = await create_user("mario")
    admin_h, mario_h = await login("admin"), await login("mario")

    resp = await api.patch(f"/api/v1/users/{mario.id}", json={"is_active": False}, headers=admin_h)
    assert resp.status_code == 200
    assert (await api.get("/api/v1/auth/me", headers=mario_h)).status_code == 401
    assert (await api.post("/api/v1/auth/refresh", headers=mario_h)).status_code == 401


async def test_password_reset_revokes_tokens_and_changes_password(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("admin", role=Role.ADMIN)
    mario = await create_user("mario")
    admin_h, mario_h = await login("admin"), await login("mario")

    new_pw = "Nuova-password-42"
    resp = await api.patch(f"/api/v1/users/{mario.id}", json={"password": new_pw}, headers=admin_h)
    assert resp.status_code == 200
    assert (await api.get("/api/v1/auth/me", headers=mario_h)).status_code == 401
    assert (
        await api.post(LOGIN, json={"username": "mario", "password": PASSWORD})
    ).status_code == 401
    assert (
        await api.post(LOGIN, json={"username": "mario", "password": new_pw})
    ).status_code == 200


# --- Autorizzazione (FR-AUTH-004, FR-AUTH-010, AC-010) ---


async def test_user_management_is_admin_only(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("mario")
    headers = await login("mario")
    assert (await api.get("/api/v1/users", headers=headers)).status_code == 403
    resp = await api.post(
        "/api/v1/users",
        json={"username": "nuovo", "password": "Password-lunga-1"},
        headers=headers,
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


async def test_admin_creates_and_lists_users(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("admin", role=Role.ADMIN)
    headers = await login("admin")

    resp = await api.post(
        "/api/v1/users",
        json={"username": "Giulia", "password": "Password-lunga-1", "role": "user"},
        headers=headers,
    )
    assert resp.status_code == 201
    assert resp.json()["username"] == "giulia"

    page = (await api.get("/api/v1/users", params={"limit": 1}, headers=headers)).json()
    assert page["total"] == 2
    assert page["limit"] == 1
    assert len(page["items"]) == 1


async def test_duplicate_username_conflicts(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("admin", role=Role.ADMIN)
    await create_user("mario")
    resp = await api.post(
        "/api/v1/users",
        json={"username": "MARIO", "password": "Password-lunga-1"},
        headers=await login("admin"),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "username_taken"


async def test_short_password_rejected(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("admin", role=Role.ADMIN)
    resp = await api.post(
        "/api/v1/users",
        json={"username": "mario", "password": "corta"},
        headers=await login("admin"),
    )
    assert resp.status_code == 422


async def test_admin_cannot_disable_or_demote_self(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    admin = await create_user("admin", role=Role.ADMIN)
    headers = await login("admin")
    url = f"/api/v1/users/{admin.id}"
    assert (await api.patch(url, json={"is_active": False}, headers=headers)).status_code == 409
    assert (await api.patch(url, json={"role": "user"}, headers=headers)).status_code == 409


async def test_pagination_limit_is_capped(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login, int_settings
):
    """FR-API-005: il limite richiesto non supera PAGE_MAX_LIMIT."""
    await create_user("admin", role=Role.ADMIN)
    resp = await api.get("/api/v1/users", params={"limit": 10_000}, headers=await login("admin"))
    assert resp.json()["limit"] == int_settings.page_max_limit


# --- Nessun segreto in DB o log (AC-014) ---


async def test_no_plaintext_password_in_database(create_user: CreateUser, db_session: AsyncSession):
    await create_user("mario")
    dump = (await db_session.execute(text("SELECT * FROM users"))).all()
    assert PASSWORD not in str(dump)
    assert str(dump).count("$argon2id$") == 1


async def test_logs_do_not_contain_password_hash_or_token(
    api: httpx.AsyncClient,
    create_user: CreateUser,
    login: Login,
    db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
):
    user = await create_user("mario")
    caplog.set_level(logging.DEBUG)
    headers = await login("mario")
    await api.get("/api/v1/auth/me", headers=headers)
    await api.post(LOGIN, json={"username": "mario", "password": "Tentativo-errato-9"})

    token = headers["Authorization"].removeprefix("Bearer ")
    logs = caplog.text + " ".join(str(r.__dict__) for r in caplog.records)
    for secret in (PASSWORD, "Tentativo-errato-9", user.password_hash, token):
        assert secret not in logs
