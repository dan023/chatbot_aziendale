"""Note per l'AI e viste dell'elenco documenti (FR-META-005, FR-DOC-011)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.models import Document, DocumentNote, Role
from chatbot_aziendale.services.search import LEADING_CHUNKS, MAX_NOTE_HITS, search_chunks
from tests.fakes import FakeLLMClient
from tests.integration.conftest import CreateUser, Login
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


async def test_chat_answers_when_only_the_note_matches(
    api: httpx.AsyncClient, mario: Headers, worker, fake_llm: FakeLLMClient
):
    await upload(api, mario, "tabella.txt", b"Roma 120. Milano 150.", ai_notes="Costi trasferte")
    await worker.drain()
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "Quali sono i costi di trasferta?")
    assert resp.status_code == 200, resp.text
    assert resp.json()["assistant_message"]["status"] == "complete"
    assert "Milano 150" in prompt_of(fake_llm)


async def test_note_search_respects_filters_and_status(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers, worker, db_session: AsyncSession
):
    """FR-AI-003, FR-AI-006 valgono anche per le note."""
    cat = (await api.post("/api/v1/categories", json={"name": "HR"}, headers=admin_headers)).json()[
        "id"
    ]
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


# --- Note aggiuntive ---


async def _add(api: httpx.AsyncClient, headers: Headers, doc_id: str, text: str) -> dict:
    resp = await api.post(f"{DOCS}/{doc_id}/notes", json={"text": text}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
async def anna(create_user: CreateUser, login: Login) -> Headers:
    """Amministratrice: aggiunge note anche ai documenti degli altri (FR-AUTH-004)."""
    await create_user("anna", role=Role.ADMIN)
    return await login("anna")


async def test_many_notes_each_with_author_and_date(
    api: httpx.AsyncClient, mario: Headers, anna: Headers
):
    doc = await upload(api, mario, "listino.txt", b"Contenuto", ai_notes="Principale")
    first = await _add(api, mario, doc["id"], "  Prima nota  ")
    assert first["text"] == "Prima nota"
    assert first["author"]["username"] == "mario"
    assert first["created_at"]
    await _add(api, anna, doc["id"], "Seconda nota")

    body = (await api.get(f"{DOCS}/{doc['id']}/notes", headers=mario)).json()
    assert body["total"] == 2
    assert [(n["text"], n["author"]["username"]) for n in body["items"]] == [
        ("Seconda nota", "anna"),
        ("Prima nota", "mario"),
    ]
    # La nota principale resta separata
    detail = (await api.get(f"{DOCS}/{doc['id']}", headers=mario)).json()
    assert detail["metadata"]["ai_notes"] == "Principale"


async def test_author_edits_admin_can_only_delete(
    api: httpx.AsyncClient, mario: Headers, anna: Headers, create_user: CreateUser, login: Login
):
    await create_user("capo", role=Role.ADMIN)
    admin = await login("capo")
    doc = await upload(api, mario, "listino.txt", b"Contenuto")
    created = await _add(api, anna, doc["id"], "Nota di Anna")
    url = f"{DOCS}/{doc['id']}/notes/{created['id']}"

    # Nemmeno chi ha caricato il documento o un admin può riscrivere la nota di un altro
    for other in (mario, admin):
        assert (await api.patch(url, json={"text": "x"}, headers=other)).status_code == 403
    assert (await api.delete(url, headers=mario)).status_code == 403

    edited = (await api.patch(url, json={"text": "Corretta"}, headers=anna)).json()
    assert edited["text"] == "Corretta"
    assert edited["created_at"] == created["created_at"]
    assert edited["updated_at"] > created["updated_at"]

    assert (await api.delete(url, headers=admin)).status_code == 204
    assert (await api.delete(url, headers=admin)).status_code == 404


async def test_notes_validation_and_not_found(api: httpx.AsyncClient, mario: Headers):
    doc = await upload(api, mario, "a.txt", b"Uno")
    other = await upload(api, mario, "b.txt", b"Due")
    url = f"{DOCS}/{doc['id']}/notes"
    for text in ("   ", "x" * 2001):
        assert (await api.post(url, json={"text": text}, headers=mario)).status_code == 422
    missing = f"{DOCS}/{uuid.uuid4()}/notes"
    assert (await api.get(missing, headers=mario)).status_code == 404
    assert (await api.post(missing, json={"text": "x"}, headers=mario)).status_code == 404
    # Una nota si raggiunge solo dal suo documento
    created = await _add(api, mario, doc["id"], "Nota")
    wrong = f"{DOCS}/{other['id']}/notes/{created['id']}"
    assert (await api.delete(wrong, headers=mario)).status_code == 404
    assert (await api.get(url)).status_code == 401


async def test_deleting_document_removes_its_notes(
    api: httpx.AsyncClient, mario: Headers, db_session: AsyncSession
):
    doc = await upload(api, mario, "a.txt", b"Uno")
    await _add(api, mario, doc["id"], "Nota")
    assert (await api.delete(f"{DOCS}/{doc['id']}", headers=mario)).status_code == 204
    assert await db_session.scalar(select(func.count()).select_from(DocumentNote)) == 0


async def test_additional_notes_reach_the_model_with_author_and_date(
    api: httpx.AsyncClient, mario: Headers, anna: Headers, worker, fake_llm: FakeLLMClient
):
    doc = await upload(
        api, mario, "listino.txt", b"Il prezzo delle penne e' 1,50 euro.", ai_notes="IVA esclusa."
    )
    await worker.drain()
    await _add(api, mario, doc["id"], "Sconto del 5% ai rivenditori.")
    await _add(api, anna, doc["id"], "Sconto salito al 10%.")

    chat = await new_chat(api, mario)
    answer = (await ask(api, mario, chat, "Prezzo delle penne?")).json()["assistant_message"]
    _, main, oldest, newest = answer["sources"]  # la più recente per ultima
    assert main["excerpt"] == "IVA esclusa."
    assert newest["excerpt"] == "Sconto salito al 10%."
    assert newest["location"].startswith("nota di anna del ")
    assert oldest["location"].startswith("nota di mario del ")
    assert 'posizione="nota di anna" scritta_il="' in prompt_of(fake_llm)


async def test_conflicting_notes_are_reported_to_the_model(
    api: httpx.AsyncClient, mario: Headers, worker, fake_llm: FakeLLMClient
):
    doc = await upload(api, mario, "listino.txt", b"Birra 2,00. Cocktail 6,00.")
    await worker.drain()
    await _add(api, mario, doc["id"], "Sconto del 10% su tutto il listino")
    await _add(api, mario, doc["id"], "Sconto del 10% solo sui cocktail")
    fake_llm.relation = "conflitto"

    chat = await new_chat(api, mario)
    answer = (await ask(api, mario, chat, "Prezzo della birra?")).json()["assistant_message"]
    assert len(fake_llm.comparisons) == 1
    assert "Le note [2] e [3] sono in CONFLITTO" in prompt_of(fake_llm)
    assert answer["status"] == "complete"
    # Il confronto non è la risposta: i suoi parametri non vanno salvati con essa
    assert "choices" not in answer.get("model_options", {})


async def test_additional_notes_are_searchable_without_hiding_the_text(
    api: httpx.AsyncClient, mario: Headers, worker, db_session: AsyncSession
):
    doc = await upload(api, mario, "tabella.txt", b"Roma 120. Milano 150.")
    await worker.drain()
    for n in range(8):
        await _add(api, mario, doc["id"], f"Rimborsi trasferte, revisione {n}")

    # Trovato solo dalle note: un solo inizio del documento, non uno per nota
    hits = await search_chunks(db_session, "rimborso trasferta", limit=3)
    assert [h.is_note for h in hits] == [True, False] + [True] * (MAX_NOTE_HITS - 1)
    assert hits[0].note_author == "mario" and hits[0].note_date is not None

    # Le note non consumano i posti riservati ai frammenti
    hits = await search_chunks(db_session, "rimborso trasferta Milano", limit=1)
    assert sum(not h.is_note for h in hits) == 1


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
