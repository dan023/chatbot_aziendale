"""Chat AI (FR-AI-*, FR-API-009). Le conversazioni sono private per utente."""

import json
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Query, status
from fastapi.sse import EventSourceResponse, format_sse_event

from chatbot_aziendale.core.errors import AppError
from chatbot_aziendale.dependencies import (
    ChatRateLimit,
    CurrentUserDep,
    LLMDep,
    PaginationDep,
    SessionDep,
    SettingsDep,
)
from chatbot_aziendale.schemas.chat import (
    AskRequest,
    AskResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    FeedbackRequest,
    MessageOut,
)
from chatbot_aziendale.schemas.common import Page
from chatbot_aziendale.services import chat as service
from chatbot_aziendale.services.search import SearchFilters

router = APIRouter(prefix="/chats", tags=["chats"])

_HTTP_FOR_CODE = {
    "llm_unavailable": 503,
    "llm_model_missing": 503,
    "llm_timeout": 504,
    "llm_error": 502,
    "interrupted": 503,
}


class ChatGenerationError(AppError):
    """Errore gestito: domanda e conversazione restano salvate (FR-AI-014, AC-017)."""


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate, session: SessionDep, user: CurrentUserDep
) -> ConversationOut:
    conv = await service.create_conversation(session, user, body.title)
    return ConversationOut.from_model(conv)


@router.get("")
async def list_conversations(
    session: SessionDep, page: PaginationDep, user: CurrentUserDep
) -> Page[ConversationOut]:
    convs, total = await service.list_conversations(
        session, user, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[ConversationOut.from_model(c) for c in convs],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{chat_id}")
async def get_conversation(
    chat_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> ConversationDetail:
    conv = await service.get_conversation(session, chat_id, user)
    messages = await service.list_messages(session, conv.id)
    return ConversationDetail(
        **ConversationOut.from_model(conv).model_dump(),
        messages=[MessageOut.from_model(m) for m in messages],
    )


@router.patch("/{chat_id}")
async def rename_conversation(
    chat_id: uuid.UUID, body: ConversationUpdate, session: SessionDep, user: CurrentUserDep
) -> ConversationOut:
    conv = await service.rename_conversation(session, chat_id, user, body.title)
    return ConversationOut.from_model(conv)


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    chat_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> None:
    await service.delete_conversation(session, chat_id, user)


@router.post(
    "/{chat_id}/messages",
    response_model=AskResponse,
    dependencies=[ChatRateLimit],
    responses={
        200: {
            "description": "Risposta completa (JSON) oppure flusso SSE con `?stream=true`",
            "content": {"text/event-stream": {}},
        },
        429: {"description": "Troppe domande ravvicinate"},
        502: {"description": "Errore del servizio AI"},
        503: {"description": "Servizio AI o modello non disponibile"},
        504: {"description": "Il servizio AI non ha risposto in tempo"},
    },
)
async def ask(
    chat_id: uuid.UUID,
    body: AskRequest,
    session: SessionDep,
    llm: LLMDep,
    settings: SettingsDep,
    user: CurrentUserDep,
    stream: Annotated[bool, Query(description="Risposta progressiva via SSE")] = False,
):
    """Invia una domanda e ottiene la risposta con le fonti.

    Con `stream=true` la risposta è un flusso Server-Sent Events:
    `user_message` → `sources` → `token`… → `done` (oppure `error`).
    In caso di errore la domanda resta salvata nella conversazione.
    """
    prepared = await service.prepare(
        session,
        chat_id,
        user,
        question=body.content,
        filters=SearchFilters(
            document_ids=body.document_ids,
            category_ids=body.category_ids,
            authors=body.authors,
            tags=body.tags,
            file_types=body.file_types,
            date_from=body.date_from,
            date_to=body.date_to,
        ),
    )
    events = service.run(session, llm, settings, prepared)
    if stream:
        return EventSourceResponse(_sse(events))

    user_message: MessageOut | None = None
    try:
        async for event in events:
            match event:
                case service.UserMessageSaved(message=m):
                    user_message = MessageOut.from_model(m)
                case service.AnswerDone(message=m) if user_message is not None:
                    return AskResponse(
                        user_message=user_message, assistant_message=MessageOut.from_model(m)
                    )
                case service.AnswerFailed(message=m, code=code):
                    raise ChatGenerationError(
                        service.ERROR_MESSAGES[code],
                        code=code,
                        status_code=_HTTP_FOR_CODE.get(code, 502),
                        details={
                            "user_message_id": str(user_message.id) if user_message else None,
                            "assistant_message_id": str(m.id),
                        },
                    )
    finally:
        await events.aclose()
    raise AppError("Risposta non generata", code="llm_error", status_code=502)


def _event(name: str, data: object) -> bytes:
    return format_sse_event(event=name, data_str=json.dumps(data, ensure_ascii=False))


async def _sse(events: AsyncGenerator[service.Event]) -> AsyncIterator[bytes]:
    """Eventi SSE: user_message, sources, token…, done | error."""
    try:
        async for event in events:
            match event:
                case service.UserMessageSaved(message=m):
                    yield _event("user_message", MessageOut.from_model(m).model_dump(mode="json"))
                case service.SourcesSelected(assistant_message_id=mid, sources=sources):
                    yield _event("sources", {"assistant_message_id": str(mid), "sources": sources})
                case service.Token(text=text):
                    yield _event("token", {"text": text})
                case service.AnswerDone(message=m):
                    yield _event("done", MessageOut.from_model(m).model_dump(mode="json"))
                case service.AnswerFailed(message=m, code=code):
                    yield _event(
                        "error",
                        {
                            "code": code,
                            "message": service.ERROR_MESSAGES[code],
                            "assistant_message": MessageOut.from_model(m).model_dump(mode="json"),
                        },
                    )
    finally:
        # Client disconnesso: il servizio marca la risposta come interrotta
        await events.aclose()


@router.put("/{chat_id}/messages/{message_id}/feedback")
async def rate_message(
    chat_id: uuid.UUID,
    message_id: uuid.UUID,
    body: FeedbackRequest,
    session: SessionDep,
    user: CurrentUserDep,
) -> MessageOut:
    """FR-AI-010: valuta l'utilità di una risposta."""
    msg = await service.rate_message(session, chat_id, message_id, user, body.rating)
    return MessageOut.from_model(msg)
