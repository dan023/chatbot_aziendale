"""Chat RAG su Ollama (FR-AI-001..015, SRS §9.2).

Flusso di una domanda:
1. `prepare`: verifica conversazione e filtri. Gli errori qui sono normali 4xx.
2. `run`: generatore di eventi, usato sia in streaming (SSE) sia per la risposta unica.
   a. salva subito la domanda (non va mai persa, FR-AI-007/014);
   b. verifica che Ollama e il modello siano disponibili (FR-AI-013);
   c. recupera i frammenti pertinenti (FR-AI-002, 003, 006);
   d. senza fonti risponde che l'informazione manca, senza chiamare Ollama (FR-AI-005);
   e. altrimenti genera la risposta e salva fonti, modello e parametri (FR-AI-004, SRS §6.3).
"""

import itertools
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

import anyio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.errors import NotFoundError, UnprocessableError
from chatbot_aziendale.llm.base import (
    ChatTurn,
    GenerationOptions,
    LLMClient,
    LLMError,
    LLMModelMissingError,
    LLMUnavailableError,
)
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.chat import Conversation, Message, MessageRole, MessageStatus
from chatbot_aziendale.models.document import Document
from chatbot_aziendale.models.user import User
from chatbot_aziendale.services import prompt
from chatbot_aziendale.services.note_conflicts import compare_notes
from chatbot_aziendale.services.search import (
    SearchFilters,
    SearchHit,
    count_terms,
    load_notes,
    search_chunks,
)

logger = logging.getLogger(__name__)

ERROR_MESSAGES = {
    "llm_unavailable": "Il servizio AI non è raggiungibile. Riprova tra qualche istante.",
    "llm_model_missing": "Il modello AI configurato non è disponibile. Contatta l'amministratore.",
    "llm_timeout": "Il servizio AI non ha risposto in tempo. Riprova.",
    "llm_error": "Si è verificato un errore durante la generazione della risposta.",
    "interrupted": "La generazione della risposta è stata interrotta.",
}

_EXCERPT_CHARS = 300
# Una domanda senza risultati con al massimo questi termini è trattata come un seguito
FOLLOW_UP_MAX_TERMS = 3


# --- Eventi emessi da `run` ---


@dataclass
class UserMessageSaved:
    message: Message


@dataclass
class SourcesSelected:
    assistant_message_id: uuid.UUID
    sources: list[dict[str, Any]]


@dataclass
class Token:
    text: str


@dataclass
class AnswerDone:
    message: Message


@dataclass
class AnswerFailed:
    message: Message
    code: str


Event = UserMessageSaved | SourcesSelected | Token | AnswerDone | AnswerFailed


# --- Conversazioni (FR-AI-001, FR-AI-008) ---


async def get_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, user: User
) -> Conversation:
    """Le conversazioni sono private: quelle degli altri risultano inesistenti."""
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.created_by_id == user.id
        )
    )
    if conv is None:
        raise NotFoundError("Conversazione non trovata")
    return conv


async def create_conversation(session: AsyncSession, user: User, title: str | None) -> Conversation:
    conv = Conversation(title=title, created_by_id=user.id)
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    return conv


async def list_conversations(
    session: AsyncSession, user: User, *, limit: int, offset: int
) -> tuple[list[Conversation], int]:
    where = Conversation.created_by_id == user.id
    total = await session.scalar(select(func.count()).select_from(Conversation).where(where)) or 0
    rows = await session.scalars(
        select(Conversation)
        .where(where)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


async def list_messages(session: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return list(rows)


async def rename_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, user: User, title: str | None
) -> Conversation:
    conv = await get_conversation(session, conversation_id, user)
    conv.title = title
    await session.commit()
    await session.refresh(conv)
    return conv


async def delete_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, user: User
) -> None:
    conv = await get_conversation(session, conversation_id, user)
    await session.delete(conv)
    await session.commit()


async def rate_message(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    user: User,
    rating: int | None,
) -> Message:
    """FR-AI-010."""
    await get_conversation(session, conversation_id, user)
    msg = await session.get(Message, message_id)
    if msg is None or msg.conversation_id != conversation_id:
        raise NotFoundError("Messaggio non trovato")
    if msg.role is not MessageRole.ASSISTANT:
        raise UnprocessableError("Si possono valutare solo le risposte", code="not_an_answer")
    msg.rating = rating
    await session.commit()
    return msg


# --- Domanda e risposta ---


@dataclass
class PreparedQuestion:
    conversation: Conversation
    question: str
    search: SearchFilters = field(default_factory=SearchFilters)

    @property
    def filters(self) -> dict[str, Any] | None:
        """I filtri usati, salvati con la risposta (FR-AI-003): solo quelli impostati."""
        s = self.search
        saved: dict[str, Any] = {
            "document_ids": [str(i) for i in s.document_ids],
            "category_ids": [str(i) for i in s.category_ids],
            "authors": list(s.authors),
            "tags": list(s.tags),
            "file_types": [str(t) for t in s.file_types],
            "date_from": s.date_from.isoformat() if s.date_from else None,
            "date_to": s.date_to.isoformat() if s.date_to else None,
        }
        saved = {k: v for k, v in saved.items() if v}
        return saved or None


async def _check_exist(session: AsyncSession, model: type, ids: list[uuid.UUID], what: str) -> None:
    if not ids:
        return
    found = set(await session.scalars(select(model.id).where(model.id.in_(ids))))  # type: ignore[attr-defined]
    if missing := set(ids) - found:
        raise UnprocessableError(
            f"Uno o più {what} selezionati non esistono",
            code=f"unknown_{'document' if what == 'documenti' else 'category'}",
            details={"ids": sorted(str(m) for m in missing)},
        )


async def prepare(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    user: User,
    *,
    question: str,
    filters: SearchFilters | None = None,
) -> PreparedQuestion:
    filters = filters or SearchFilters()
    conv = await get_conversation(session, conversation_id, user)
    await _check_exist(session, Document, list(filters.document_ids), "documenti")
    await _check_exist(session, Category, list(filters.category_ids), "categorie")
    return PreparedQuestion(conv, question, filters)


def _source(number: int, hit: SearchHit) -> dict[str, Any]:
    return {
        "n": number,
        "chunk_id": str(hit.chunk_id),
        "document_id": str(hit.document_id),
        "document_name": hit.document_name,
        "document_title": hit.document_title,
        "page": hit.page,
        "sheet": hit.sheet,
        "section": hit.section,
        "cell_range": hit.cell_range,
        "line_range": hit.line_range,
        "location": prompt.location_label(hit) or None,
        "excerpt": hit.text[:_EXCERPT_CHARS],
        "score": round(hit.score, 4),
    }


async def _history(
    session: AsyncSession, conversation_id: uuid.UUID, before: Message, turns: int
) -> list[ChatTurn]:
    """Ultime coppie domanda/risposta completate (FR-AI-002: "cronologia necessaria")."""
    if turns == 0:
        return []
    rows = list(
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.id != before.id)
            .order_by(Message.created_at.desc())
            .limit(turns * 4)
        )
    )
    rows.reverse()
    history: list[ChatTurn] = []
    for question, answer in itertools.pairwise(rows):
        if (
            question.role is MessageRole.USER
            and answer.role is MessageRole.ASSISTANT
            and answer.status is MessageStatus.COMPLETE
        ):
            history += [
                {"role": "user", "content": question.content},
                {"role": "assistant", "content": answer.content},
            ]
    return history[-turns * 2 :]


async def _previous_question(
    session: AsyncSession, conversation_id: uuid.UUID, before: Message
) -> str | None:
    return await session.scalar(
        select(Message.content)
        .where(
            Message.conversation_id == conversation_id,
            Message.role == MessageRole.USER,
            Message.id != before.id,
        )
        .order_by(Message.created_at.desc())
        .limit(1)
    )


async def _touch(session: AsyncSession, conversation_id: uuid.UUID) -> None:
    await session.execute(
        update(Conversation).where(Conversation.id == conversation_id).values(updated_at=func.now())
    )


async def _fail(session: AsyncSession, msg: Message, code: str) -> AnswerFailed:
    msg.status = MessageStatus.ERROR
    msg.error_code = code
    await _touch(session, msg.conversation_id)
    await session.commit()
    return AnswerFailed(msg, code)


async def run(
    session: AsyncSession,
    llm: LLMClient,
    settings: Settings,
    prepared: PreparedQuestion,
) -> AsyncGenerator[Event]:
    conv = prepared.conversation
    conv_id = conv.id
    log: dict[str, Any] = {"conversation_id": str(conv_id), "model": llm.model}
    started = time.perf_counter()

    # a. La domanda si salva per prima
    user_msg = Message(conversation_id=conv_id, role=MessageRole.USER, content=prepared.question)
    session.add(user_msg)
    if not conv.title:
        conv.title = prepared.question[:80]
    await _touch(session, conv_id)
    await session.commit()
    yield UserMessageSaved(user_msg)

    options = GenerationOptions(
        temperature=settings.ollama_temperature,
        num_ctx=settings.ollama_num_ctx,
        think=settings.ollama_think,
    )
    answer = Message(
        conversation_id=conv_id,
        role=MessageRole.ASSISTANT,
        content="",
        status=MessageStatus.GENERATING,
        filters=prepared.filters,
        model=llm.model,
        model_options=options.as_dict(),
    )
    session.add(answer)

    # b. Ollama disponibile? (FR-AI-013)
    status = await llm.status()
    if not status.ready:
        error = LLMUnavailableError() if not status.reachable else LLMModelMissingError()
        logger.warning("chat_llm_not_ready", extra=log | {"code": error.code})
        yield await _fail(session, answer, error.code)
        return

    # c. Recupero dei frammenti: prima con la sola domanda. Se non trova nulla e la domanda
    # è breve, probabilmente è un seguito ("e quanto costa?"): si riprova aggiungendo la
    # domanda precedente. Una domanda nuova e articolata non eredita fonti non pertinenti.
    async def _search(query: str) -> list[SearchHit]:
        return await search_chunks(
            session,
            query,
            limit=settings.rag_top_k,
            filters=prepared.search,
            min_score=settings.rag_min_score,
        )

    hits = await _search(prepared.question)
    if (
        not hits
        and await count_terms(session, prepared.question) <= FOLLOW_UP_MAX_TERMS
        and (previous := await _previous_question(session, conv_id, user_msg))
    ):
        hits = await _search(f"{previous}\n{prepared.question}")
        log["follow_up_search"] = True
    notes = await load_notes(session, {h.document_id for h in hits})
    context = prompt.select_context(hits, settings.rag_max_context_chars, notes)

    # d. Nessuna fonte: nessuna chiamata a Ollama (FR-AI-005)
    if not context:
        answer.content = prompt.NO_INFO_ANSWER
        answer.status = MessageStatus.NO_SOURCES
        answer.sources = []
        answer.duration_ms = round((time.perf_counter() - started) * 1000)
        await _touch(session, conv_id)
        await session.commit()
        logger.info("chat_no_sources", extra=log)
        yield AnswerDone(answer)
        return

    # e. Generazione
    answer.sources = [_source(n, hit) for n, hit in enumerate(context, start=1)]
    await session.commit()
    yield SourcesSelected(answer.id, answer.sources)

    history = await _history(session, conv_id, user_msg, settings.chat_history_turns)
    parts: list[str] = []
    finished = False
    try:
        # Conflitti tra le note: si cercano prima, il modello non li trova mentre risponde
        relations = await compare_notes(llm, context, options)
        messages = prompt.build_messages(prepared.question, context, history, relations)
        try:
            async for piece in llm.chat_stream(messages, options):
                if not parts:
                    answer.first_token_ms = round((time.perf_counter() - started) * 1000)
                parts.append(piece)
                yield Token(piece)
        except LLMError as exc:
            answer.content = "".join(parts).strip()
            answer.duration_ms = round((time.perf_counter() - started) * 1000)
            logger.warning("chat_llm_error", extra=log | {"code": exc.code})
            finished = True
            yield await _fail(session, answer, exc.code)
            return

        answer.content = "".join(parts).strip()
        answer.status = MessageStatus.COMPLETE
        answer.duration_ms = round((time.perf_counter() - started) * 1000)
        await _touch(session, conv_id)
        await session.commit()
        finished = True
        # NFR-MNT-006: tempi e modello, mai il contenuto
        logger.info(
            "chat_answer",
            extra=log
            | {
                "sources": len(context),
                "first_token_ms": answer.first_token_ms,
                "duration_ms": answer.duration_ms,
                "answer_chars": len(answer.content),
            },
        )
        yield AnswerDone(answer)
    finally:
        if not finished:
            # Client disconnesso o richiesta annullata: la risposta parziale resta
            # registrata come interrotta, la conversazione resta consistente.
            with anyio.CancelScope(shield=True):
                await session.rollback()
                await session.execute(
                    update(Message)
                    .where(Message.id == answer.id, Message.status == MessageStatus.GENERATING)
                    .values(
                        status=MessageStatus.ERROR,
                        error_code="interrupted",
                        content="".join(parts).strip(),
                    )
                )
                await session.commit()
                logger.info("chat_interrupted", extra=log)
