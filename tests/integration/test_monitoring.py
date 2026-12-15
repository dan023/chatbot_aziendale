"""Health check, metriche e log correlati su database reale.

NFR-MNT-003, NFR-MNT-004, NFR-MNT-006, FR-API-008, AC-011.
"""

import asyncio
import logging
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.logging import request_id_var
from chatbot_aziendale.db import Database
from chatbot_aziendale.models import Role, WorkerHeartbeat
from chatbot_aziendale.storage.local import LocalFileStorage
from chatbot_aziendale.worker.runner import IndexingWorker
from tests import samples
from tests.integration.conftest import CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

Headers = dict[str, str]
HEALTH = "/api/v1/health"
METRICS = "/api/v1/metrics"


@pytest.fixture
async def worker(int_settings: Settings) -> AsyncIterator[IndexingWorker]:
    db = Database(int_settings)
    yield IndexingWorker(int_settings, db, LocalFileStorage(int_settings.storage_dir))
    await db.dispose()


@pytest.fixture
async def admin(create_user: CreateUser, login: Login) -> Headers:
    await create_user("admin", role=Role.ADMIN)
    return await login("admin")


@pytest.fixture
async def mario(create_user: CreateUser, login: Login) -> Headers:
    await create_user("mario")
    return await login("mario")


def _metric(body: str, line_start: str) -> float:
    (line,) = [line for line in body.splitlines() if line.startswith(line_start + " ")]
    return float(line.rsplit(" ", 1)[1])


# --- Health check ---


async def test_health_reports_missing_worker_as_degraded(api: httpx.AsyncClient):
    resp = await api.get(HEALTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"] == {
        "database": "ok",
        "storage": "ok",
        "index": "ok",
        "worker": "error",
        "ollama": "ok",
    }


async def test_health_ok_once_worker_beats(api: httpx.AsyncClient, worker: IndexingWorker):
    await worker.heartbeat()
    assert (await api.get(HEALTH)).json()["status"] == "ok"


async def test_stale_heartbeat_does_not_count(
    api: httpx.AsyncClient, worker: IndexingWorker, db_session: AsyncSession
):
    """Un worker terminato senza chiusura pulita smette di contare dopo il timeout."""
    await worker.heartbeat()
    row = await db_session.get(WorkerHeartbeat, worker.worker_id)
    assert row is not None
    row.last_seen_at = row.last_seen_at.replace(year=2000)
    await db_session.commit()
    assert (await api.get(HEALTH)).json()["checks"]["worker"] == "error"


async def test_worker_registers_and_unregisters(
    int_settings: Settings, db_session: AsyncSession, api: httpx.AsyncClient
):
    db = Database(int_settings)
    w = IndexingWorker(
        int_settings.model_copy(update={"worker_poll_interval_s": 0.05}),
        db,
        LocalFileStorage(int_settings.storage_dir),
    )
    task = asyncio.create_task(w.run_forever())
    try:
        for _ in range(100):
            if (await api.get(HEALTH)).json()["checks"]["worker"] == "ok":
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("il worker non ha registrato il battito")
    finally:
        w.stop()
        await asyncio.wait_for(task, timeout=5)
        await db.dispose()
    # Chiusura pulita: la riga sparisce e l'health check lo vede subito
    count = await db_session.scalar(select(func.count()).select_from(WorkerHeartbeat))
    assert count == 0
    assert (await api.get(HEALTH)).json()["checks"]["worker"] == "error"


# --- Log correlati (AC-011) ---


class _RequestIds(logging.Handler):
    """Registra il request ID attivo al momento di ogni log, come fa il formatter JSON."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[tuple[str, str | None]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.seen.append((record.getMessage(), request_id_var.get()))


async def test_indexing_logs_share_a_job_correlation_id(
    api: httpx.AsyncClient, mario: Headers, worker: IndexingWorker
):
    """Un errore di indicizzazione si diagnostica seguendo un unico ID nei log."""
    doc = await upload(api, mario, "vuoto.txt", samples.txt_bytes("   "))
    handler = _RequestIds()
    logger = logging.getLogger("chatbot_aziendale")
    logger.addHandler(handler)
    before = request_id_var.get()
    try:
        await worker.drain()
    finally:
        logger.removeHandler(handler)

    ids = {rid for msg, rid in handler.seen if msg.startswith("indexing_")}
    assert ids == {f"index-{doc['id'].replace('-', '')[:12]}-1"}
    assert ("indexing_failed", next(iter(ids))) in handler.seen
    assert request_id_var.get() == before  # l'ID del job non resta attivo dopo
    assert worker.jobs_failed == 1


# --- Metriche ---


async def test_metrics_forbidden_for_regular_users(api: httpx.AsyncClient, mario: Headers):
    resp = await api.get(METRICS, headers=mario)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


async def test_metrics_cover_documents_queue_storage_and_workers(
    api: httpx.AsyncClient, admin: Headers, worker: IndexingWorker
):
    await upload(api, admin, "pronto.txt", samples.txt_bytes("Il prezzo delle penne è 1,50"))
    await worker.drain()
    await upload(api, admin, "in-coda.txt", samples.txt_bytes("Ferie: 15 giorni di anticipo"))
    await worker.heartbeat()

    resp = await api.get(METRICS, headers=admin)
    assert resp.status_code == 200
    body = resp.text
    assert _metric(body, 'chatbot_documents{status="ready"}') == 1
    assert _metric(body, 'chatbot_documents{status="uploaded"}') == 1
    assert _metric(body, "chatbot_index_chunks") >= 1
    assert _metric(body, "chatbot_indexing_queue_oldest_seconds") >= 0
    assert _metric(body, "chatbot_storage_documents_bytes") > 0
    assert _metric(body, "chatbot_storage_free_bytes") > 0
    assert _metric(body, "chatbot_workers_alive") == 1
    assert _metric(body, 'chatbot_worker_jobs{outcome="done"}') == 1
    for component in ("database", "storage", "index", "worker", "ollama"):
        assert _metric(body, f'chatbot_component_up{{component="{component}"}}') == 1
    # Richieste HTTP per modello di rotta e stato
    assert 'route="/api/v1/documents",status="201"' in body


async def test_chat_answer_is_measured(
    api: httpx.AsyncClient, admin: Headers, worker: IndexingWorker
):
    """NFR-MNT-006: la generazione registra tempi ed esito."""
    await upload(api, admin, "listino.txt", samples.txt_bytes("Il prezzo delle penne è 1,50"))
    await worker.drain()
    chat = (await api.post("/api/v1/chats", json={}, headers=admin)).json()["id"]
    resp = await api.post(
        f"/api/v1/chats/{chat}/messages",
        json={"content": "Qual è il prezzo delle penne?"},
        headers=admin,
    )
    assert resp.status_code == 200, resp.text

    body = (await api.get(METRICS, headers=admin)).text
    assert _metric(body, 'chatbot_llm_requests_total{outcome="complete"}') == 1
    assert _metric(body, "chatbot_llm_first_token_seconds_count") == 1
