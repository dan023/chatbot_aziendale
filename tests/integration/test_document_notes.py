"""Note per l'AI e viste dell'elenco documenti (FR-META-007, FR-DOC-016)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.models import Document
from chatbot_aziendale.services.search import LEADING_CHUNKS, search_chunks
from tests.fakes import FakeLLMClient
from tests.integration.test_chat import ask, mario, new_chat, prompt_of, worker
from tests.integration.test_documents import upload

__all__ = ["mario", "worker"]  # fixture condivise

pytestmark = pytest.mark.integration

Headers = dict[str, str]
DOCS = "/api/v1/documents"


async def _set_note(api: httpx.AsyncClient, headers: Headers, doc_id: str, note: str | None):
    resp = await api.patch(f"{DOCS}/{doc_id}", json={"ai_notes": note}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- Note ---


async def test_notes_saved_at_upload_and_editable(api: httpx.AsyncClient, mario: Headers):
    doc = await upload(api, mario, "note.txt", b"Contenuto", ai_notes="  Prezzi IVA esclusa  ")
    assert doc["metadata"]["ai_notes"] == "Prezzi IVA esclusa"

    updated = await _set_note(api, mario, doc["id"], "Prezzi IVA inclusa")
    assert updated["metadata"]["ai_notes"] == "Prezzi IVA inclusa"
    assert updated["metadata_updated_by"]["username"] == "mario"

    # Un'altra modifica non tocca la nota, una nota vuota la rimuove
    resp = await api.patch(f"{DOCS}/{doc['id']}", json={"title": "Listino"}, headers=mario)
    assert resp.json()["metadata"]["ai_notes"] == "Prezzi IVA inclusa"
    assert (await _set_note(api, mario, doc["id"], " "))["metadata"]["ai_notes"] is None


async def test_too_long_note_rejected(api: httpx.AsyncClient, mario: Headers):
    doc = await upload(api, mario, "note.txt", b"Contenuto")
    resp = await api.patch(f"{DOCS}/{doc['id']}", json={"ai_notes": "x" * 2001}, headers=mario)
    assert resp.status_code == 422


async def test_note_is_given_to_the_model_with_its_document(
    api: httpx.AsyncClient, mario: Headers, worker, fake_llm: FakeLLMClient
):
    doc = await upload(api, mario, "listino.txt", b"Il prezzo delle penne e' 1,50 euro.")
    await worker.drain()
    await _set_note(api, mario, doc["id"], "Gli importi sono IVA esclusa.")

    chat = await new_chat(api, mario)
    answer = (await ask(api, mario, chat, "Prezzo delle penne?")).json()["assistant_message"]
    assert "Gli importi sono IVA esclusa." in prompt_of(fake_llm)
    chunk, note = answer["sources"]
    assert "1,50" in chunk["excerpt"]
    assert (note["location"], note["document_id"]) == ("nota sul documento", doc["id"])
    assert note["excerpt"] == "Gli importi sono IVA esclusa."


async def test_note_makes_document_findable_without_reindexing(
    api: httpx.AsyncClient, mario: Headers, worker, db_session: AsyncSession
):
    """La nota usa parole assenti dal documento: si trovano nota e inizio del documento."""
    doc = await upload(api, mario, "tabella.txt", b"Roma 120. Milano 150.")
    await worker.drain()
    assert await search_chunks(db_session, "rimborsi trasferte", limit=5) == []

    await _set_note(api, mario, doc["id"], "Importi dei rimborsi per le trasferte, per citta'.")
    hits = await search_chunks(db_session, "rimborso trasferta", limit=5)
    assert [h.is_note for h in hits] == [True, False]
    assert "Milano 150" in hits[1].text
    assert len(hits) <= 1 + LEADING_CHUNKS

    await _set_note(api, mario, doc["id"], None)
    assert await search_chunks(db_session, "rimborso trasferta", limit=5) == []


async def test_note_search_respects_filters_and_status(
    api: httpx.AsyncClient, mario: Headers, worker, db_session: AsyncSession
):
    """FR-AI-003, FR-AI-006 valgono anche per le note."""
    cat = (await api.post("/api/v1/categories", json={"name": "HR"}, headers=mario)).json()["id"]
    a = await upload(api, mario, "a.txt", b"Uno", ai_notes="trasferte", category_ids=[cat])
    b = await upload(api, mario, "b.txt", b"Due", ai_notes="trasferte")
    assert await search_chunks(db_session, "trasferte", limit=5) == []  # non ancora disponibili
    await worker.drain()

    async def found(**filters) -> set[str]:
        hits = await search_chunks(db_session, "trasferte", limit=5, **filters)
        return {str(h.document_id) for h in hits}

    assert await found() == {a["id"], b["id"]}
    assert await found(document_ids=[uuid.UUID(b["id"])]) == {b["id"]}
    assert await found(category_ids=[uuid.UUID(cat)]) == {a["id"]}


# --- Viste dell'elenco ---


async def test_summary_and_recent_filter(
    api: httpx.AsyncClient, mario: Headers, worker, db_session: AsyncSession
):
    old = await upload(api, mario, "vecchio.txt", b"Documento vecchio")
    await upload(api, mario, "vuoto.txt", b"   ")
    await worker.drain()
    await upload(api, mario, "nuovo.txt", b"Documento nuovo")
    await db_session.execute(
        update(Document)
        .where(Document.id == uuid.UUID(old["id"]))
        .values(created_at=datetime.now(UTC) - timedelta(days=30))
    )
    await db_session.commit()

    async def summary(**params) -> dict:
        resp = await api.get(f"{DOCS}/summary", params=params, headers=mario)
        assert resp.status_code == 200, resp.text
        return resp.json()

    by_status = {"uploaded": 1, "processing": 0, "ready": 1, "error": 1}
    expected = {"total": 3, "recent": 2, "recent_days": 7, "by_status": by_status}
    assert await summary() == expected
    assert await summary(status="error") == expected  # le viste non si filtrano a vicenda
    assert (await summary(recent_days=60))["recent"] == 3
    assert (await summary(q="nuovo"))["total"] == 1

    recent = (await api.get(DOCS, params={"recent_days": 7}, headers=mario)).json()
    assert [d["file"]["original_name"] for d in recent["items"]] == ["nuovo.txt", "vuoto.txt"]


async def test_summary_requires_auth(api: httpx.AsyncClient):
    assert (await api.get(f"{DOCS}/summary")).status_code == 401
