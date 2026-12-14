"""Job di indicizzazione eseguito dal worker (FR-DOC-007..009, NFR-REL-001).

Ciclo di vita: `uploaded` → `processing` → `ready` | `error`.

Ogni job usa tre transazioni brevi:
1. presa in carico con `FOR UPDATE SKIP LOCKED` (più worker non prendono lo stesso documento);
2. estrazione e suddivisione fuori da qualsiasi transazione, in un thread;
3. scrittura dei frammenti: si ricontrolla che il documento esista ancora e sia ancora
   in `processing` con lo stesso tentativo, poi si sostituiscono i frammenti esistenti.
   Un retry o un job concorrente non possono quindi duplicare l'indice.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot_aziendale.config import Settings
from chatbot_aziendale.extraction.base import ExtractionError
from chatbot_aziendale.extraction.chunker import ChunkData, chunk_segments
from chatbot_aziendale.extraction.extractors import extract
from chatbot_aziendale.models.chunk import Chunk
from chatbot_aziendale.models.document import Document, DocumentStatus, FileType
from chatbot_aziendale.storage.local import LocalFileStorage

logger = logging.getLogger(__name__)

_MAX_ERROR_DETAIL = 1000


@dataclass(frozen=True)
class Job:
    document_id: uuid.UUID
    storage_key: str
    file_type: FileType
    attempt: int


async def claim_next(session: AsyncSession) -> Job | None:
    """Prende in carico il documento `uploaded` più vecchio, se c'è."""
    doc = await session.scalar(
        select(Document)
        .where(Document.status == DocumentStatus.UPLOADED)
        .order_by(Document.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if doc is None:
        await session.rollback()
        return None
    doc.status = DocumentStatus.PROCESSING
    doc.processing_started_at = datetime.now(UTC)
    doc.index_attempts += 1
    doc.error_detail = None
    job = Job(doc.id, doc.storage_key, doc.file_type, doc.index_attempts)
    await session.commit()
    return job


async def recover_stale(session: AsyncSession, settings: Settings) -> int:
    """Documenti rimasti in `processing` (worker terminato a metà): si riprovano fino a
    `worker_max_attempts`, poi passano in `error`."""
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.worker_stale_after_s)
    stale = or_(Document.processing_started_at.is_(None), Document.processing_started_at < cutoff)
    base = update(Document).where(Document.status == DocumentStatus.PROCESSING, stale)
    retried = await session.execute(
        base.where(Document.index_attempts < settings.worker_max_attempts).values(
            status=DocumentStatus.UPLOADED, processing_started_at=None
        )
    )
    failed = await session.execute(
        base.where(Document.index_attempts >= settings.worker_max_attempts).values(
            status=DocumentStatus.ERROR,
            processing_started_at=None,
            error_detail=(
                "Indicizzazione interrotta più volte: numero massimo di tentativi raggiunto"
            ),
        )
    )
    await session.commit()
    count = (retried.rowcount or 0) + (failed.rowcount or 0)  # type: ignore[attr-defined]
    if count:
        logger.warning("indexing_recovered_stale", extra={"count": count})
    return count


def _extract_chunks(storage: LocalFileStorage, job: Job, settings: Settings) -> list[ChunkData]:
    path = storage.open_path(job.storage_key)
    if not path.is_file():
        raise ExtractionError("File originale non trovato nello storage")
    chunks = chunk_segments(
        extract(path, job.file_type),
        size=settings.chunk_size_chars,
        overlap=settings.chunk_overlap_chars,
        max_chars=settings.max_extracted_chars,
    )
    if not chunks:
        raise ExtractionError(
            "Nessun testo estraibile (i documenti scansionati richiedono OCR, non supportato)"
        )
    return chunks


def _chunk_row(document_id: uuid.UUID, c: ChunkData, file_type: FileType) -> dict[str, object]:
    span = f"{c.span[0]}:{c.span[1]}" if c.span else None
    return {
        "id": uuid.uuid4(),
        "document_id": document_id,
        "ordinal": c.ordinal,
        "text": c.text,
        "page": c.page,
        "sheet": c.sheet,
        "section": c.section,
        "cell_range": span if file_type is FileType.XLSX else None,
        "line_range": span.replace(":", "-") if span and file_type is FileType.TXT else None,
    }


async def _lock_if_current(session: AsyncSession, job: Job) -> Document | None:
    """Il documento è ancora nostro? (non eliminato, non riaccodato da un altro job)"""
    return await session.scalar(
        select(Document)
        .where(
            Document.id == job.document_id,
            Document.status == DocumentStatus.PROCESSING,
            Document.index_attempts == job.attempt,
        )
        .with_for_update()
    )


async def _store_chunks(session: AsyncSession, job: Job, chunks: list[ChunkData]) -> bool:
    doc = await _lock_if_current(session, job)
    if doc is None:
        await session.rollback()
        return False
    await session.execute(delete(Chunk).where(Chunk.document_id == job.document_id))
    rows = [_chunk_row(job.document_id, c, job.file_type) for c in chunks]
    for start in range(0, len(rows), 1000):
        await session.execute(insert(Chunk), rows[start : start + 1000])
    doc.status = DocumentStatus.READY
    doc.indexed_at = datetime.now(UTC)
    doc.processing_started_at = None
    doc.chunk_count = len(rows)
    await session.commit()
    return True


async def _store_error(session: AsyncSession, job: Job, detail: str) -> bool:
    doc = await _lock_if_current(session, job)
    if doc is None:
        await session.rollback()
        return False
    # Nessun frammento di una versione precedente resta interrogabile
    await session.execute(delete(Chunk).where(Chunk.document_id == job.document_id))
    doc.status = DocumentStatus.ERROR
    doc.error_detail = detail[:_MAX_ERROR_DETAIL]
    doc.processing_started_at = None
    doc.chunk_count = 0
    await session.commit()
    return True


async def process(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: LocalFileStorage,
    settings: Settings,
    job: Job,
) -> DocumentStatus | None:
    """Esegue un job già preso in carico. Restituisce lo stato finale, o None se il
    documento è stato eliminato o riaccodato nel frattempo."""
    log = {"document_id": str(job.document_id), "file_type": job.file_type.value}
    start = time.perf_counter()
    try:
        chunks = await to_thread.run_sync(_extract_chunks, storage, job, settings)
    except ExtractionError as exc:
        detail = str(exc)
    except Exception as exc:
        # Dettaglio tecnico per gli admin: tipo di errore, mai il contenuto del documento
        logger.exception("indexing_unexpected_error", extra=log)
        detail = f"Errore imprevisto durante l'estrazione: {type(exc).__name__}"
    else:
        async with sessionmaker() as session:
            stored = await _store_chunks(session, job, chunks)
        elapsed = round((time.perf_counter() - start) * 1000)
        if not stored:
            logger.info("indexing_discarded", extra=log)
            return None
        logger.info("indexing_done", extra=log | {"chunks": len(chunks), "duration_ms": elapsed})
        return DocumentStatus.READY

    async with sessionmaker() as session:
        stored = await _store_error(session, job, detail)
    if not stored:  # es. documento eliminato mentre era in elaborazione
        logger.info("indexing_discarded", extra=log)
        return None
    logger.warning("indexing_failed", extra=log | {"reason": detail})
    return DocumentStatus.ERROR
