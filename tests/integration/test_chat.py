"""Chat RAG su database reale con modello finto.

FR-AI-001..010, FR-AI-013..015, FR-API-009, AC-005, AC-006, AC-007, AC-008, AC-017.
"""

import json
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.db import Database
from chatbot_aziendale.llm.base import LLMError, LLMTimeoutError
from chatbot_aziendale.models import Message
from chatbot_aziendale.storage.local import LocalFileStorage
from chatbot_aziendale.worker.runner import IndexingWorker
from tests import samples
from tests.fakes import FakeLLMClient
from tests.integration.conftest import CreateUser, Login
from tests.integration.test_documents import upload

pytestmark = pytest.mark.integration

Headers = dict[str, str]
CHATS = "/api/v1/chats"


@pytest.fixture
async def mario(create_user: CreateUser, login: Login) -> Headers:
    await create_user("mario")
    return await login("mario")


@pytest.fixture
async def worker(int_settings: Settings) -> AsyncIterator[IndexingWorker]:
    db = Database(int_settings)
    yield IndexingWorker(int_settings, db, LocalFileStorage(int_settings.storage_dir))
    await db.dispose()


@pytest.fixture
async def docs(
    api: httpx.AsyncClient, mario: Headers, admin_headers: Headers, worker: IndexingWorker
) -> dict[str, str]:
    """Due documenti indicizzati e una categoria."""
    pasta = (
        await api.post("/api/v1/categories", json={"name": "Pasta"}, headers=admin_headers)
    ).json()
    listino = await upload(
        api,
        mario,
        "listino.pdf",
        samples.pdf_bytes("Copertina", "Il prezzo delle penne rigate e' 1,50 euro al pacco."),
        category_ids=[pasta["id"]],
    )
    ferie = await upload(
        api,
        mario,
        "regolamento.txt",
        b"Le ferie si richiedono con 15 giorni di anticipo. Le penne aziendali sono blu.",
    )
    await worker.drain()
    return {"listino": listino["id"], "ferie": ferie["id"], "pasta": pasta["id"]}


async def new_chat(api: httpx.AsyncClient, headers: Headers, **body) -> str:
    resp = await api.post(CHATS, json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def ask(api: httpx.AsyncClient, headers: Headers, chat_id: str, content: str, **extra):
    return await api.post(
        f"{CHATS}/{chat_id}/messages", json={"content": content, **extra}, headers=headers
    )


def prompt_of(llm: FakeLLMClient, call: int = -1) -> str:
    return llm.calls[call][0][-1]["content"]


# --- Risposta con fonti (AC-005) ---


async def test_answer_with_sources(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    fake_llm.reply = "Le penne rigate costano 1,50 euro al pacco [1]."
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "Qual è il prezzo delle penne rigate?")
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "Qual è il prezzo delle penne rigate?"
    answer = body["assistant_message"]
    assert answer["role"] == "assistant"
    assert answer["status"] == "complete"
    assert answer["content"] == "Le penne rigate costano 1,50 euro al pacco [1]."
    assert answer["model"] == "fake-model"

    first = answer["sources"][0]
    assert first["n"] == 1
    assert first["document_id"] == docs["listino"]
    assert first["document_name"] == "listino.pdf"
    assert first["page"] == 2
    assert first["location"] == "pagina 2"
    assert "penne rigate" in first["excerpt"]
    # la fonte è apribile: la scheda del documento esiste
    assert (
        await api.get(f"/api/v1/documents/{first['document_id']}", headers=mario)
    ).status_code == 200

    # il modello ha ricevuto le fonti, la domanda e i parametri configurati
    sent = prompt_of(fake_llm)
    assert "1,50 euro" in sent
    assert "Qual è il prezzo delle penne rigate?" in sent
    options = fake_llm.calls[-1][1]
    assert options.think is False
    assert options.temperature == 0.1


async def test_conversation_title_from_first_question(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]
):
    chat = await new_chat(api, mario)
    await ask(api, mario, chat, "Prezzo delle penne?")
    detail = (await api.get(f"{CHATS}/{chat}", headers=mario)).json()
    assert detail["title"] == "Prezzo delle penne?"


# --- Nessuna fonte (FR-AI-005, AC-006) ---


async def test_no_sources_means_no_llm_call(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "Qual è il fatturato in Germania nel 2019?")
    assert resp.status_code == 200
    answer = resp.json()["assistant_message"]
    assert answer["status"] == "no_sources"
    assert answer["sources"] == []
    assert "Non ho trovato informazioni" in answer["content"]
    assert fake_llm.calls == []


# --- Filtri (FR-AI-003, AC-007) ---


async def test_filter_by_document_limits_sources(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "penne", document_ids=[docs["ferie"]])
    sources = resp.json()["assistant_message"]["sources"]
    assert {s["document_id"] for s in sources} == {docs["ferie"]}
    assert "1,50" not in prompt_of(fake_llm)
    assert resp.json()["assistant_message"]["filters"]["document_ids"] == [docs["ferie"]]


async def test_filter_by_category_limits_sources(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]
):
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "penne", category_ids=[docs["pasta"]])
    sources = resp.json()["assistant_message"]["sources"]
    assert {s["document_id"] for s in sources} == {docs["listino"]}


async def _describe(api: httpx.AsyncClient, headers: Headers, doc_id: str, **metadata) -> None:
    resp = await api.patch(f"/api/v1/documents/{doc_id}", json=metadata, headers=headers)
    assert resp.status_code == 200, resp.text


async def _sources(api: httpx.AsyncClient, headers: Headers, **filters) -> set[str]:
    chat = await new_chat(api, headers)
    resp = await ask(api, headers, chat, "penne", **filters)
    assert resp.status_code == 200, resp.text
    return {s["document_id"] for s in resp.json()["assistant_message"]["sources"] or []}


async def test_filter_by_author_tag_format_and_date(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    """FR-AI-003: autore (senza distinguere maiuscole), tag, formato e data del documento;
    filtri diversi in AND, valori dello stesso filtro in OR."""
    listino, ferie = docs["listino"], docs["ferie"]
    await _describe(
        api,
        mario,
        listino,
        document_author="Ufficio Acquisti",
        tags=["listino", "prezzi"],
        document_date="2026-01-10",
    )
    await _describe(
        api, mario, ferie, document_author="Risorse umane", tags=["hr"], document_date="2025-06-01"
    )

    assert await _sources(api, mario, authors=[" ufficio acquisti"]) == {listino}
    assert await _sources(api, mario, authors=["Risorse umane", "Ufficio Acquisti"]) == {
        listino,
        ferie,
    }
    assert await _sources(api, mario, tags=["hr"]) == {ferie}
    assert await _sources(api, mario, file_types=["txt"]) == {ferie}
    assert await _sources(api, mario, date_from="2026-01-01") == {listino}
    assert await _sources(api, mario, date_to="2025-12-31") == {ferie}

    # Autore di un documento, tag dell'altro: nessuna fonte, il modello non viene chiamato
    calls = len(fake_llm.calls)
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "penne", authors=["Ufficio Acquisti"], tags=["hr"])
    answer = resp.json()["assistant_message"]
    assert answer["status"] == "no_sources"
    assert len(fake_llm.calls) == calls
    assert answer["filters"] == {"authors": ["Ufficio Acquisti"], "tags": ["hr"]}


async def test_filter_dates_out_of_order_rejected(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]
):
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "penne", date_from="2026-02-01", date_to="2026-01-01")
    assert resp.status_code == 422


async def test_facets_list_authors_and_tags_of_available_documents(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]
):
    """I valori tra cui scegliere nei filtri della chat (FR-AI-003): solo documenti
    disponibili, autori uguali a meno di maiuscole e spazi contati insieme."""
    await _describe(api, mario, docs["listino"], document_author="Ufficio Acquisti", tags=["a"])
    await _describe(
        api, mario, docs["ferie"], document_author=" ufficio acquisti ", tags=["a", "b"]
    )
    pending = await upload(api, mario, "bozza.txt", b"Bozza non ancora indicizzata")
    await _describe(api, mario, pending["id"], document_author="Bozzetti", tags=["c"])

    resp = await api.get("/api/v1/documents/facets", headers=mario)
    assert resp.status_code == 200
    body = resp.json()
    assert [(a["value"].lower(), a["count"]) for a in body["authors"]] == [("ufficio acquisti", 2)]
    assert [(t["value"], t["count"]) for t in body["tags"]] == [("a", 2), ("b", 1)]


async def test_unknown_filter_ids_rejected(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], db_session: AsyncSession
):
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "penne", document_ids=[str(uuid.uuid4())])
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "unknown_document"
    # domanda non accettata: nulla salvato
    assert await db_session.scalar(select(func.count()).select_from(Message)) == 0


# --- Documento eliminato (AC-008) ---


async def test_deleted_document_not_used_in_new_answers(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]
):
    await api.delete(f"/api/v1/documents/{docs['listino']}", headers=mario)
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "prezzo penne rigate")
    sources = resp.json()["assistant_message"]["sources"]
    assert docs["listino"] not in {s["document_id"] for s in sources}


# --- Ollama non disponibile o in errore (FR-AI-013, FR-AI-014, AC-017) ---


@pytest.mark.parametrize(
    ("llm_kwargs", "status", "code"),
    [
        ({"reachable": False, "model_available": False}, 503, "llm_unavailable"),
        ({"model_available": False}, 503, "llm_model_missing"),
    ],
)
async def test_llm_not_ready_is_handled_and_question_kept(
    api: httpx.AsyncClient,
    mario: Headers,
    docs: dict[str, str],
    fake_llm: FakeLLMClient,
    llm_kwargs: dict,
    status: int,
    code: str,
):
    fake_llm.__init__(**llm_kwargs)
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "Prezzo delle penne?")
    assert resp.status_code == status
    err = resp.json()["error"]
    assert err["code"] == code
    assert err["message"]
    assert err["details"]["user_message_id"]
    assert fake_llm.calls == []

    # la conversazione è integra e la domanda non è persa
    detail = (await api.get(f"{CHATS}/{chat}", headers=mario)).json()
    assert [(m["role"], m["status"]) for m in detail["messages"]] == [
        ("user", "complete"),
        ("assistant", "error"),
    ]
    assert detail["messages"][0]["content"] == "Prezzo delle penne?"
    assert detail["messages"][1]["error_code"] == code
    assert detail["messages"][1]["error_message"]


async def test_timeout_mid_answer_keeps_partial_text(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    fake_llm.reply = "Le penne costano 1,50 euro"
    fake_llm.error, fake_llm.error_after = LLMTimeoutError(), 2
    chat = await new_chat(api, mario)
    resp = await ask(api, mario, chat, "Prezzo delle penne?")
    assert resp.status_code == 504
    assert resp.json()["error"]["code"] == "llm_timeout"

    messages = (await api.get(f"{CHATS}/{chat}", headers=mario)).json()["messages"]
    assert messages[1]["status"] == "error"
    assert messages[1]["content"] == "Le penne"
    assert messages[1]["sources"]  # le fonti già selezionate restano consultabili

    # la conversazione continua a funzionare
    fake_llm.error = None
    again = await ask(api, mario, chat, "Prezzo delle penne?")
    assert again.status_code == 200


# --- Streaming (FR-AI-015, FR-API-009) ---


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    events = []
    for block in raw.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((fields["event"], json.loads(fields["data"])))
    return events


async def test_streaming_answer(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    fake_llm.reply = "Costano 1,50 euro [1]."
    chat = await new_chat(api, mario)
    resp = await api.post(
        f"{CHATS}/{chat}/messages",
        params={"stream": "true"},
        json={"content": "Prezzo delle penne rigate?"},
        headers=mario,
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(resp.text)
    names = [name for name, _ in events]
    assert names[0] == "user_message"
    assert names[1] == "sources"
    assert names[-1] == "done"
    assert set(names[2:-1]) == {"token"}
    assert "".join(d["text"] for n, d in events if n == "token") == "Costano 1,50 euro [1]."
    assert events[1][1]["sources"][0]["document_id"] == docs["listino"]
    done = events[-1][1]
    assert done["status"] == "complete"
    assert done["id"] == events[1][1]["assistant_message_id"]


async def test_streaming_error_event(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    fake_llm.error = LLMError("llm_error", "boom")
    chat = await new_chat(api, mario)
    resp = await api.post(
        f"{CHATS}/{chat}/messages",
        params={"stream": "true"},
        json={"content": "Prezzo delle penne?"},
        headers=mario,
    )
    events = parse_sse(resp.text)
    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "llm_error"
    assert events[-1][1]["assistant_message"]["status"] == "error"


async def test_streaming_validation_errors_are_normal_http_errors(
    api: httpx.AsyncClient, mario: Headers
):
    resp = await api.post(
        f"{CHATS}/{uuid.uuid4()}/messages",
        params={"stream": "true"},
        json={"content": "x"},
        headers=mario,
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


# --- Cronologia (FR-AI-002, FR-AI-008) ---


async def test_follow_up_uses_history(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    chat = await new_chat(api, mario)
    fake_llm.reply = "Costano 1,50 euro [1]."
    await ask(api, mario, chat, "Quanto costano le penne rigate?")
    fake_llm.reply = "Al pacco [1]."
    resp = await ask(api, mario, chat, "E l'unità di misura?")
    assert resp.status_code == 200

    messages = fake_llm.calls[-1][0]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[1]["content"] == "Quanto costano le penne rigate?"
    assert messages[2]["content"] == "Costano 1,50 euro [1]."
    # la ricerca usa anche la domanda precedente: trova il listino
    assert resp.json()["assistant_message"]["sources"][0]["document_id"] == docs["listino"]


async def test_unrelated_question_after_related_one_has_no_sources(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], fake_llm: FakeLLMClient
):
    """La domanda precedente non deve "trascinare" fonti in una domanda nuova."""
    chat = await new_chat(api, mario)
    await ask(api, mario, chat, "Quanto costano le penne rigate?")
    calls = len(fake_llm.calls)
    resp = await ask(api, mario, chat, "Qual è il fatturato della filiale di Berlino?")
    assert resp.json()["assistant_message"]["status"] == "no_sources"
    assert len(fake_llm.calls) == calls


async def test_list_rename_reopen_and_delete_conversations(
    api: httpx.AsyncClient, mario: Headers, docs: dict[str, str], db_session: AsyncSession
):
    first = await new_chat(api, mario, title="Prima")
    second = await new_chat(api, mario)
    await ask(api, mario, first, "penne")

    page = (await api.get(CHATS, headers=mario)).json()
    assert page["total"] == 2
    assert page["items"][0]["id"] == first  # aggiornata più di recente

    resp = await api.patch(f"{CHATS}/{second}", json={"title": "Rinominata"}, headers=mario)
    assert resp.json()["title"] == "Rinominata"

    detail = (await api.get(f"{CHATS}/{first}", headers=mario)).json()
    assert len(detail["messages"]) == 2

    assert (await api.delete(f"{CHATS}/{first}", headers=mario)).status_code == 204
    assert (await api.get(f"{CHATS}/{first}", headers=mario)).status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(Message)) == 0


# --- Privacy e feedback ---


async def test_conversations_are_private(
    api: httpx.AsyncClient,
    mario: Headers,
    docs: dict[str, str],
    create_user: CreateUser,
    login: Login,
):
    chat = await new_chat(api, mario)
    await create_user("giulia")
    giulia = await login("giulia")
    assert (await api.get(f"{CHATS}/{chat}", headers=giulia)).status_code == 404
    assert (await ask(api, giulia, chat, "penne")).status_code == 404
    assert (await api.delete(f"{CHATS}/{chat}", headers=giulia)).status_code == 404
    assert (await api.get(CHATS, headers=giulia)).json()["total"] == 0


async def test_feedback_on_answer(api: httpx.AsyncClient, mario: Headers, docs: dict[str, str]):
    """FR-AI-010"""
    chat = await new_chat(api, mario)
    body = (await ask(api, mario, chat, "penne")).json()
    answer_id = body["assistant_message"]["id"]
    url = f"{CHATS}/{chat}/messages/{answer_id}/feedback"
    assert (await api.put(url, json={"rating": 1}, headers=mario)).json()["rating"] == 1
    assert (await api.put(url, json={"rating": None}, headers=mario)).json()["rating"] is None
    assert (await api.put(url, json={"rating": 5}, headers=mario)).status_code == 422
    user_msg = f"{CHATS}/{chat}/messages/{body['user_message']['id']}/feedback"
    assert (await api.put(user_msg, json={"rating": 1}, headers=mario)).status_code == 422


@pytest.mark.parametrize("content", ["", "   ", "x" * 4001])
async def test_invalid_question_rejected(api: httpx.AsyncClient, mario: Headers, content: str):
    chat = await new_chat(api, mario)
    assert (await ask(api, mario, chat, content)).status_code == 422


async def test_chat_requires_auth(api: httpx.AsyncClient):
    assert (await api.post(CHATS, json={})).status_code == 401
    assert (await api.get(CHATS)).status_code == 401
