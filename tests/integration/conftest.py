"""Fixture d'integrazione: Postgres reale su TEST_DATABASE_URL.

Se il database non è raggiungibile i test vengono saltati (non falliti), così la suite
unit resta eseguibile senza Docker. In CI impostare REQUIRE_DB=1 per farli fallire.
"""

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

DEFAULT_URL = "postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot_test"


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
