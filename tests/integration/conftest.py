"""Fixture d'integrazione: Postgres reale su TEST_DATABASE_URL.

Se il database non è raggiungibile i test vengono saltati (non falliti), così la suite
unit resta eseguibile senza Docker. In CI impostare REQUIRE_DB=1 per farli fallire.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from chatbot_aziendale.config import Settings
from chatbot_aziendale.db import Database
from chatbot_aziendale.main import create_app
from chatbot_aziendale.models import Base, Role, User
from chatbot_aziendale.schemas.auth import UserCreate
from chatbot_aziendale.services import auth as auth_service
from chatbot_aziendale.storage.local import LocalFileStorage
from tests.fakes import FakeLLMClient

DEFAULT_URL = "postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot_test"
PASSWORD = "Password-di-test-1"


def _test_db_url() -> str:
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    from dotenv import dotenv_values

    return dotenv_values(".env").get("TEST_DATABASE_URL") or DEFAULT_URL


async def _reachable(url: str) -> bool:
    engine = create_async_engine(url)
    try:
        async with asyncio.timeout(3), engine.connect():
            return True
    except Exception:
        return False
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def test_db_url() -> str:
    return _test_db_url()


@pytest.fixture(scope="session")
async def migrated_engine(test_db_url: str) -> AsyncIterator[AsyncEngine]:
    if not await _reachable(test_db_url):
        if os.environ.get("REQUIRE_DB") == "1":
            pytest.fail(f"Database di test non raggiungibile: {test_db_url}")
        pytest.skip("Postgres di test non raggiungibile (avvia `docker compose up -d db`)")

    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = test_db_url
    await asyncio.to_thread(command.downgrade, cfg, "base")
    await asyncio.to_thread(command.upgrade, cfg, "head")

    engine = create_async_engine(test_db_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(migrated_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Sessione per preparare/verificare i dati. Dopo ogni test le tabelle vengono svuotate."""
    maker = async_sessionmaker(migrated_engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with migrated_engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def int_settings(settings: Settings, test_db_url: str) -> Settings:
    return settings.model_copy(update={"database_url": test_db_url})


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    """Il "modello" usato dall'app nei test: configurabile da ogni test."""
    return FakeLLMClient()


@pytest.fixture
async def api(
    int_settings: Settings, db_session: AsyncSession, fake_llm: FakeLLMClient
) -> AsyncIterator[httpx.AsyncClient]:
    """Client HTTP sull'app reale (DB reale, Ollama finto), nello stesso event loop dei test."""
    app = create_app(int_settings)
    app.state.db = Database(int_settings)
    app.state.llm = fake_llm
    app.state.storage = LocalFileStorage(int_settings.storage_dir)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


CreateUser = Callable[..., Awaitable[User]]


@pytest.fixture
def create_user(db_session: AsyncSession) -> CreateUser:
    async def _create(
        # editor di default: la maggior parte dei test carica documenti; i limiti del
        # ruolo `user` (sola lettura) sono verificati in test_roles.py
        username: str = "mario",
        role: Role = Role.EDITOR,
        password: str = PASSWORD,
    ) -> User:
        data = UserCreate(username=username, password=password, role=role)
        return await auth_service.create_user(db_session, data, actor=None)

    return _create


Login = Callable[..., Awaitable[dict[str, str]]]


@pytest.fixture
def login(api: httpx.AsyncClient) -> Login:
    """Esegue il login e restituisce gli header Authorization."""

    async def _login(username: str, password: str = PASSWORD) -> dict[str, str]:
        resp = await api.post(
            "/api/v1/auth/login", json={"username": username, "password": password}
        )
        assert resp.status_code == 200, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    return _login


@pytest.fixture
async def admin_headers(create_user: CreateUser, login: Login) -> dict[str, str]:
    """Un amministratore: le categorie le gestisce solo lui (FR-AUTH-004)."""
    await create_user("amministratore", role=Role.ADMIN)
    return await login("amministratore")
