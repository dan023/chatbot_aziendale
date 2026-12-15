"""Integrazione con Postgres reale: migrazioni e health check."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from chatbot_aziendale.db import Database

pytestmark = pytest.mark.integration


async def test_migrations_apply_cleanly(migrated_engine: AsyncEngine) -> None:
    """NFR-MNT-005: le migrazioni si applicano da zero."""
    async with migrated_engine.connect() as conn:
        version = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    assert version


async def test_health_with_real_database(migrated_engine, make_app, settings, test_db_url) -> None:
    db = Database(settings.model_copy(update={"database_url": test_db_url}))
    with TestClient(make_app(db=db)) as c:
        resp = c.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["checks"]["database"] == "ok"
