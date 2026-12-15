"""Stato dei componenti per health check e metriche (NFR-MNT-004, FR-API-008).

Ogni controllo restituisce solo un esito: nessun dettaglio di configurazione, percorso o
errore esce da qui verso i client. I dettagli vanno nei log.
"""

import asyncio
import contextlib
import logging
import os
import shutil
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.metrics import Metrics
from chatbot_aziendale.llm.base import LLMClient
from chatbot_aziendale.models.document import Document, DocumentStatus
from chatbot_aziendale.models.worker import WorkerHeartbeat
from chatbot_aziendale.storage.local import LocalFileStorage

logger = logging.getLogger(__name__)

_CHECK_TIMEOUT_S = 3
_QUEUED = (DocumentStatus.UPLOADED, DocumentStatus.PROCESSING)
# Righe lasciate da worker terminati senza chiusura pulita (kill -9, crash)
_FORGET_WORKERS_AFTER = timedelta(days=1)


async def _probe[T](
    session: AsyncSession, name: str, query: Callable[[], Awaitable[T]], default: T
) -> T:
    """Esegue un controllo sul DB con timeout. In caso di errore annulla la transazione
    (Postgres rifiuterebbe le query successive) e restituisce `default`."""
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_S):
            return await query()
    except Exception as exc:
        error = type(exc).__name__
        logger.warning("monitoring_check_failed", extra={"check": name, "error": error})
        with contextlib.suppress(Exception):  # la connessione può essere già persa
            await session.rollback()
        return default


async def check_database(session: AsyncSession) -> bool:
    async def query() -> bool:
        await session.execute(text("SELECT 1"))
        return True

    return await _probe(session, "database", query, False)


async def check_index(session: AsyncSession) -> bool:
    """L'indice full-text risponde: tabella, colonna calcolata e configurazione `italian`."""

    async def query() -> bool:
        await session.execute(
            text(
                "SELECT 1 FROM document_chunks "
                "WHERE search_vector @@ plainto_tsquery('italian', 'verifica') LIMIT 1"
            )
        )
        return True

    return await _probe(session, "index", query, False)


@dataclass(frozen=True)
class WorkerStats:
    alive: int = 0
    jobs_done: int = 0
    jobs_failed: int = 0


async def worker_stats(session: AsyncSession, settings: Settings) -> WorkerStats:
    """Worker con un battito più recente di `WORKER_HEARTBEAT_TIMEOUT_S`."""

    async def query() -> WorkerStats:
        recent = func.now() - timedelta(seconds=settings.worker_heartbeat_timeout_s)
        row = (
            await session.execute(
                select(
                    func.count(),
                    func.coalesce(func.sum(WorkerHeartbeat.jobs_done), 0),
                    func.coalesce(func.sum(WorkerHeartbeat.jobs_failed), 0),
                ).where(WorkerHeartbeat.last_seen_at > recent)
            )
        ).one()
        return WorkerStats(alive=row[0], jobs_done=row[1], jobs_failed=row[2])

    return await _probe(session, "worker", query, WorkerStats())


def check_storage(storage: LocalFileStorage) -> bool:
    return storage.is_writable()


async def check_ollama(llm: LLMClient) -> bool:
    return (await llm.status()).ready


# --- Health check ---


@dataclass(frozen=True)
class Health:
    checks: dict[str, bool]
    workers: WorkerStats

    @property
    def critical_failure(self) -> bool:
        """Senza database o storage l'applicazione non è utilizzabile."""
        return not (self.checks["database"] and self.checks["storage"])

    @property
    def status(self) -> str:
        if self.critical_failure:
            return "error"
        # Indice, worker o Ollama giù: documenti consultabili, chat o indicizzazione no
        return "ok" if all(self.checks.values()) else "degraded"


async def health(
    session: AsyncSession, storage: LocalFileStorage, llm: LLMClient, settings: Settings
) -> Health:
    database = await check_database(session)
    index = database and await check_index(session)
    workers = await worker_stats(session, settings) if database else WorkerStats()
    return Health(
        checks={
            "database": database,
            "storage": check_storage(storage),
            "index": index,
            "worker": workers.alive > 0,
            "ollama": await check_ollama(llm),
        },
        workers=workers,
    )


# --- Metriche ---


@dataclass
class DocumentStats:
    by_status: dict[str, int] = field(default_factory=dict)
    total_bytes: int = 0
    ready_chunks: int = 0
    queue_oldest_s: float = 0.0


async def document_stats(session: AsyncSession) -> DocumentStats | None:
    async def query() -> DocumentStats:
        stats = DocumentStats()
        rows = await session.execute(
            select(
                Document.status,
                func.count(),
                func.coalesce(func.sum(Document.size_bytes), 0),
                func.coalesce(func.sum(Document.chunk_count), 0),
            ).group_by(Document.status)
        )
        for status, count, size, chunks in rows:
            stats.by_status[DocumentStatus(status).value] = count
            stats.total_bytes += size
            if status == DocumentStatus.READY:
                stats.ready_chunks = chunks
        # `updated_at` cambia a ogni passaggio di stato: anche una reindicizzazione
        # conta da quando è stata richiesta, non da quando il file è stato caricato.
        oldest = await session.scalar(
            select(func.extract("epoch", func.now() - func.min(Document.updated_at))).where(
                Document.status.in_(_QUEUED)
            )
        )
        stats.queue_oldest_s = float(oldest or 0)
        return stats

    return await _probe(session, "documents", query, None)


def _disk_free(storage: LocalFileStorage) -> int | None:
    try:
        return shutil.disk_usage(storage.root).free
    except OSError:
        return None


async def collect_metrics(
    metrics: Metrics,
    session: AsyncSession,
    storage: LocalFileStorage,
    llm: LLMClient,
    settings: Settings,
) -> None:
    """Aggiorna le grandezze lette al momento della richiesta di `/metrics`."""
    state = await health(session, storage, llm, settings)
    for component, ok in state.checks.items():
        metrics.component_up.labels(component).set(1 if ok else 0)

    metrics.workers_alive.set(state.workers.alive)
    metrics.worker_jobs.labels("done").set(state.workers.jobs_done)
    metrics.worker_jobs.labels("failed").set(state.workers.jobs_failed)
    if state.checks["database"] and (docs := await document_stats(session)) is not None:
        for status in DocumentStatus:
            metrics.documents.labels(status.value).set(docs.by_status.get(status.value, 0))
        metrics.storage_documents_bytes.set(docs.total_bytes)
        metrics.index_chunks.set(docs.ready_chunks)
        metrics.queue_oldest.set(docs.queue_oldest_s)

    if (free := await asyncio.to_thread(_disk_free, storage)) is not None:
        metrics.storage_free_bytes.set(free)


# --- Battito del worker ---


def worker_identity() -> tuple[str, str, int]:
    hostname = socket.gethostname()[:200]
    pid = os.getpid()
    return f"{hostname}:{pid}", hostname, pid


async def beat(
    session: AsyncSession, worker_id: str, hostname: str, pid: int, done: int, failed: int
) -> None:
    values: dict[str, Any] = {"last_seen_at": func.now(), "jobs_done": done, "jobs_failed": failed}
    stmt = insert(WorkerHeartbeat).values(worker_id=worker_id, hostname=hostname, pid=pid, **values)
    await session.execute(
        stmt.on_conflict_do_update(index_elements=[WorkerHeartbeat.worker_id], set_=values)
    )
    await session.commit()


async def forget_worker(session: AsyncSession, worker_id: str) -> None:
    await session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id))
    await session.commit()


async def forget_dead_workers(session: AsyncSession) -> None:
    await session.execute(
        delete(WorkerHeartbeat).where(
            WorkerHeartbeat.last_seen_at < func.now() - _FORGET_WORKERS_AFTER
        )
    )
    await session.commit()
