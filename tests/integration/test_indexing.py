"""Worker di indicizzazione e ricerca su Postgres reale.

FR-DOC-007..009, FR-DOC-013, FR-DOC-015, FR-AI-002, FR-AI-003, FR-AI-006,
NFR-REL-001, NFR-REL-003, AC-001, AC-007, AC-008, AC-011.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.db import Database
from chatbot_aziendale.models import Chunk, Document, DocumentStatus
from chatbot_aziendale.services import indexing
from chatbot_aziendale.services.search import search_chunks
from chatbot_aziendale.storage.local import LocalFileStorage
from chatbot_aziendale.worker.runner import IndexingWorker
from tests import samples
from tests.fakes import FakeLLMClient
from tests.integration.conftest import CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

Headers = dict[str, str]


@pytest.fixture
async def mario(create_user: CreateUser, login: Login) -> Headers:
    await create_user("mario")
    return await login("mario")


@pytest.fixture
async def worker(int_settings: Settings) -> AsyncIterator[IndexingWorker]:
    db = Database(int_settings)
    yield IndexingWorker(int_settings, db, LocalFileStorage(int_settings.storage_dir))
    await db.dispose()


async def _status(db_session: AsyncSession, doc_id: str) -> Document:
    doc = await db_session.get(Document, uuid.UUID(doc_id), populate_existing=True)
    assert doc is not None
    return doc


async def _chunks(db_session: AsyncSession, doc_id: str) -> list[Chunk]:
    rows = await db_session.scalars(
        select(Chunk).where(Chunk.document_id == uuid.UUID(doc_id)).order_by(Chunk.ordinal)
    )
    return list(rows)


# --- Indicizzazione (AC-001) ---


@pytest.mark.parametrize(
    ("name", "data", "location"),
    [
        ("listino.pdf", samples.pdf_bytes("Intro", "Prezzo delle penne: 1,50 euro"), {"page": 2}),
        (
            "contratto.docx",
            samples.docx_bytes(sections={"Prezzi": "Le penne costano 1,50 euro"}),
            {"section": "Prezzi"},
        ),
        (
            "listino.xlsx",
            samples.xlsx_bytes(sheets={"Listino": [["Prodotto", "Prezzo"], ["penne", 1.5]]}),
            {"sheet": "Listino", "cell_range": "A1:B2"},
        ),
        (
            "note.txt",
            samples.txt_bytes("Appunti\nIl prezzo delle penne è 1,50"),
            {"line_range": "1-2"},
        ),
    ],
)
async def test_each_format_becomes_ready_and_searchable(
    api: httpx.AsyncClient,
    mario: Headers,
    worker: IndexingWorker,
    db_session: AsyncSession,
    name: str,
    data: bytes,
    location: dict,
):
    doc = await upload(api, mario, name, data)
    assert await worker.drain() == 1

    row = await _status(db_session, doc["id"])
    assert row.status is DocumentStatus.READY
    assert row.chunk_count >= 1
    assert row.indexed_at is not None
    resp = await api.get(f"/api/v1/documents/{doc['id']}", headers=mario)
    assert resp.json()["status"] == "ready"

    hits = await search_chunks(db_session, "Qual è il prezzo delle penne?", limit=5)
    assert hits, "il documento deve essere trovato con una domanda in linguaggio naturale"
    top = hits[0]
    assert str(top.document_id) == doc["id"]
    assert top.document_name == name
    for key, value in location.items():
        assert getattr(top, key) == value


async def test_text_without_extractable_content_goes_to_error(
    api: httpx.AsyncClient, mario: Headers, worker: IndexingWorker, db_session: AsyncSession
):
    """FR-DOC-009, AC-011: il documento resta identificabile con la motivazione."""
    doc = await upload(api, mario, "scansione.pdf", samples.blank_pdf_bytes())
    await worker.drain()
    row = await _status(db_session, doc["id"])
    assert row.status is DocumentStatus.ERROR
    assert "OCR" in (row.error_detail or "")
    assert await _chunks(db_session, doc["id"]) == []
    # l'elenco documenti continua a funzionare
    listing = (await api.get("/api/v1/documents", headers=mario)).json()
    assert listing["items"][0]["status"] == "error"


async def test_missing_file_goes_to_error(
    api: httpx.AsyncClient,
    mario: Headers,
    worker: IndexingWorker,
    db_session: AsyncSession,
    int_settings: Settings,
):
    doc = await upload(api, mario, "note.txt")
    row = await _status(db_session, doc["id"])
    LocalFileStorage(int_settings.storage_dir).open_path(row.storage_key).unlink()
    await worker.drain()
    row = await _status(db_session, doc["id"])
    assert row.status is DocumentStatus.ERROR
    assert "storage" in (row.error_detail or "")


# --- Idempotenza e concorrenza (NFR-REL-001) ---


async def test_reindex_replaces_chunks_without_duplicates(
    api: httpx.AsyncClient, mario: Headers, worker: IndexingWorker, db_session: AsyncSession
):
    """FR-DOC-015"""
    text = "\n".join(f"Paragrafo {i}: " + "testo di prova " * 30 for i in range(30))
    doc = await upload(api, mario, "lungo.txt", text.encode())
    await worker.drain()
    first = [c.text for c in await _chunks(db_session, doc["id"])]
    assert len(first) > 1

    resp = await api.post(f"/api/v1/documents/{doc['id']}/reindex", headers=mario)
    assert resp.json()["status"] == "uploaded"
    await worker.drain()

    second = await _chunks(db_session, doc["id"])
    assert [c.text for c in second] == first
    assert [c.ordinal for c in second] == list(range(len(first)))
    assert (await _status(db_session, doc["id"])).chunk_count == len(first)


async def test_two_workers_never_take_the_same_document(
    api: httpx.AsyncClient, mario: Headers, int_settings: Settings, db_session: AsyncSession
):
    await upload(api, mario, "uno.txt", b"documento uno")
    await upload(api, mario, "due.txt", b"documento due")
    db = Database(int_settings)
    try:
        async with db.sessionmaker() as s1, db.sessionmaker() as s2:
            job1 = await indexing.claim_next(s1)
            job2 = await indexing.claim_next(s2)
            job3 = await indexing.claim_next(s1)
    finally:
        await db.dispose()
    assert job1 and job2 and job3 is None
    assert job1.document_id != job2.document_id


async def test_result_discarded_if_document_deleted_during_processing(
    api: httpx.AsyncClient,
    mario: Headers,
    worker: IndexingWorker,
    db_session: AsyncSession,
    int_settings: Settings,
):
    """NFR-REL-003: un job in corso non resuscita un documento eliminato."""
    doc = await upload(api, mario, "note.txt")
    async with worker.db.sessionmaker() as session:
        job = await indexing.claim_next(session)
    assert job is not None
    assert (await api.delete(f"/api/v1/documents/{doc['id']}", headers=mario)).status_code == 204

    result = await indexing.process(worker.db.sessionmaker, worker.storage, int_settings, job)
    assert result is None
    assert await db_session.scalar(select(func.count()).select_from(Chunk)) == 0


async def test_stale_processing_is_retried_then_failed(
    api: httpx.AsyncClient,
    mario: Headers,
    worker: IndexingWorker,
    db_session: AsyncSession,
    int_settings: Settings,
):
    doc = await upload(api, mario, "note.txt")
    row = await _status(db_session, doc["id"])
    old = datetime.now(UTC) - timedelta(seconds=int_settings.worker_stale_after_s + 60)

    row.status, row.processing_started_at, row.index_attempts = DocumentStatus.PROCESSING, old, 1
    await db_session.commit()
    assert await indexing.recover_stale(db_session, int_settings) == 1
    assert (await _status(db_session, doc["id"])).status is DocumentStatus.UPLOADED

    row = await _status(db_session, doc["id"])
    row.status = DocumentStatus.PROCESSING
    row.processing_started_at = old
    row.index_attempts = int_settings.worker_max_attempts
    await db_session.commit()
    await indexing.recover_stale(db_session, int_settings)
    row = await _status(db_session, doc["id"])
    assert row.status is DocumentStatus.ERROR
    assert "tentativi" in (row.error_detail or "")


async def test_recent_processing_is_not_touched(
    api: httpx.AsyncClient, mario: Headers, db_session: AsyncSession, int_settings: Settings
):
    doc = await upload(api, mario, "note.txt")
    row = await _status(db_session, doc["id"])
    row.status, row.processing_started_at = DocumentStatus.PROCESSING, datetime.now(UTC)
    await db_session.commit()
    assert await indexing.recover_stale(db_session, int_settings) == 0


# --- Ricerca (FR-AI-002, FR-AI-003, FR-AI-006, AC-007, AC-008) ---


@pytest.fixture
async def corpus(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers, worker: IndexingWorker
) -> dict[str, str]:
    pasta = (
        await api.post("/api/v1/categories", json={"name": "Pasta"}, headers=admin_headers)
    ).json()
    ferie = (
        await api.post("/api/v1/categories", json={"name": "HR"}, headers=admin_headers)
    ).json()
    a = await upload(
        api,
        mario,
        "listino.txt",
        b"Il prezzo delle penne rigate e' 1,50 euro al pacco.",
        category_ids=[pasta["id"]],
    )
    b = await upload(
        api,
        mario,
        "regolamento.txt",
        b"Le ferie vanno richieste con 15 giorni di anticipo.",
        category_ids=[ferie["id"]],
    )
    c = await upload(
        api,
        mario,
        "fornitori.txt",
        b"Il fornitore delle penne consegna il lunedi'.",
    )
    await worker.drain()
    return {
        "listino": a["id"],
        "regolamento": b["id"],
        "fornitori": c["id"],
        "pasta": pasta["id"],
        "hr": ferie["id"],
    }


def _ids(hits) -> list[str]:
    return [str(h.document_id) for h in hits]


async def test_search_ranks_best_match_first(corpus: dict[str, str], db_session: AsyncSession):
    hits = await search_chunks(db_session, "quanto costano le penne? prezzo", limit=5)
    assert _ids(hits)[0] == corpus["listino"]
    assert corpus["fornitori"] in _ids(hits)  # contiene "penne"
    assert corpus["regolamento"] not in _ids(hits)
    assert hits[0].score >= hits[-1].score


async def test_search_with_no_matching_terms_returns_nothing(
    corpus: dict[str, str], db_session: AsyncSession
):
    assert await search_chunks(db_session, "fatturato trimestrale Germania", limit=5) == []
    # solo stopword: nessun termine utile
    assert await search_chunks(db_session, "il lo la di che", limit=5) == []


async def test_search_filters_by_document_and_category(
    corpus: dict[str, str], db_session: AsyncSession
):
    """FR-AI-003, AC-007: il filtro limita davvero le fonti."""
    q = "penne"
    by_doc = await search_chunks(
        db_session, q, limit=5, document_ids=[uuid.UUID(corpus["fornitori"])]
    )
    assert _ids(by_doc) == [corpus["fornitori"]]

    by_cat = await search_chunks(db_session, q, limit=5, category_ids=[uuid.UUID(corpus["pasta"])])
    assert _ids(by_cat) == [corpus["listino"]]

    wrong_cat = await search_chunks(db_session, q, limit=5, category_ids=[uuid.UUID(corpus["hr"])])
    assert wrong_cat == []


async def test_search_excludes_documents_not_ready(
    corpus: dict[str, str], db_session: AsyncSession, api: httpx.AsyncClient, mario: Headers
):
    """FR-AI-006: un documento riaccodato o in errore non viene usato."""
    await api.post(f"/api/v1/documents/{corpus['listino']}/reindex", headers=mario)
    hits = await search_chunks(db_session, "prezzo penne", limit=5)
    assert corpus["listino"] not in _ids(hits)


async def test_deleted_document_is_no_longer_searchable(
    corpus: dict[str, str], db_session: AsyncSession, api: httpx.AsyncClient, mario: Headers
):
    """FR-DOC-013, AC-008: l'eliminazione rimuove anche i frammenti."""
    await api.delete(f"/api/v1/documents/{corpus['listino']}", headers=mario)
    hits = await search_chunks(db_session, "prezzo penne rigate", limit=5)
    assert corpus["listino"] not in _ids(hits)
    remaining = await db_session.scalar(
        select(func.count())
        .select_from(Chunk)
        .where(Chunk.document_id == uuid.UUID(corpus["listino"]))
    )
    assert remaining == 0


async def test_search_query_is_injection_safe(corpus: dict[str, str], db_session: AsyncSession):
    """NFR-SEC-004: caratteri speciali di tsquery e SQL trattati come testo."""
    for q in ["penne' OR 1=1 --", "penne & | ! ( ) :*", "'); DROP TABLE documents; --"]:
        await search_chunks(db_session, q, limit=5)
    assert await db_session.scalar(select(func.count()).select_from(Document)) == 3


# --- Worker ---


async def test_worker_loop_processes_queue_and_stops(
    api: httpx.AsyncClient,
    mario: Headers,
    int_settings: Settings,
    db_session: AsyncSession,
):
    import asyncio

    doc = await upload(api, mario, "note.txt")
    llm = FakeLLMClient()
    db = Database(int_settings)
    w = IndexingWorker(
        int_settings.model_copy(update={"worker_poll_interval_s": 0.05}),
        db,
        LocalFileStorage(int_settings.storage_dir),
        llm,
    )
    task = asyncio.create_task(w.run_forever())
    try:
        for _ in range(100):
            if (await _status(db_session, doc["id"])).status is DocumentStatus.READY:
                break
            await asyncio.sleep(0.05)
    finally:
        w.stop()
        await asyncio.wait_for(task, timeout=5)
        await db.dispose()
    assert (await _status(db_session, doc["id"])).status is DocumentStatus.READY
    assert getattr(llm, "warmed_up", False)
