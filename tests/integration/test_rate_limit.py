"""Rate limiting su login, upload e chat AI (NFR-SEC-006)."""

import httpx
import pytest

from chatbot_aziendale.config import Settings
from tests import samples
from tests.integration.conftest import PASSWORD, CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

Headers = dict[str, str]
LOGIN = "/api/v1/auth/login"


@pytest.fixture
def int_settings(settings: Settings, test_db_url: str) -> Settings:
    """Limiti bassi per poterli raggiungere nei test."""
    return settings.model_copy(
        update={
            "database_url": test_db_url,
            "rate_limit_enabled": True,
            "rate_limit_login": "3/minute",
            "rate_limit_upload": "2/minute",
            "rate_limit_chat": "2/minute",
        }
    )


async def test_login_attempts_are_limited(api: httpx.AsyncClient, create_user: CreateUser):
    await create_user("mario")
    wrong = {"username": "mario", "password": "sbagliata-123"}
    assert [(await api.post(LOGIN, json=wrong)).status_code for _ in range(3)] == [401] * 3

    # Oltre il limite anche la password giusta viene respinta: niente tentativi a raffica
    resp = await api.post(LOGIN, json={"username": "mario", "password": PASSWORD})
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) > 0
    assert resp.json()["error"]["code"] == "rate_limited"


async def test_uploads_are_limited_per_user(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("mario")
    await create_user("luigi")
    mario, luigi = await login("mario"), await login("luigi")
    for n in range(2):
        await upload(api, mario, f"doc-{n}.txt", samples.txt_bytes(f"Documento numero {n}"))

    files = {"file": ("extra.txt", samples.txt_bytes("Uno di troppo"), "text/plain")}
    resp = await api.post("/api/v1/documents", files=files, headers=mario)
    assert resp.status_code == 429
    # Il limite è per utente: un collega può ancora caricare
    await upload(api, luigi, "altro.txt", samples.txt_bytes("Documento di un collega"))


async def test_chat_questions_are_limited_per_user(
    api: httpx.AsyncClient, create_user: CreateUser, login: Login
):
    await create_user("mario")
    mario = await login("mario")
    chat = (await api.post("/api/v1/chats", json={}, headers=mario)).json()["id"]
    url = f"/api/v1/chats/{chat}/messages"

    statuses = [
        (await api.post(url, json={"content": f"Domanda {n}"}, headers=mario)).status_code
        for n in range(3)
    ]
    assert statuses == [200, 200, 429]
    # La domanda respinta non viene salvata
    messages = (await api.get(f"/api/v1/chats/{chat}", headers=mario)).json()["messages"]
    assert len([m for m in messages if m["role"] == "user"]) == 2
