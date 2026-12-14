"""Schemi di conversazioni e messaggi."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from chatbot_aziendale.models.chat import Conversation, Message, MessageRole, MessageStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Ids = Annotated[
    list[uuid.UUID], Field(max_length=50), AfterValidator(lambda v: list(dict.fromkeys(v)))
]


class ConversationCreate(BaseModel):
    title: Title | None = None


class ConversationUpdate(BaseModel):
    title: Title | None


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, conv: Conversation) -> ConversationOut:
        return cls(
            id=conv.id, title=conv.title, created_at=conv.created_at, updated_at=conv.updated_at
        )


class SourceOut(BaseModel):
    """Frammento fornito al modello (FR-AI-004). `n` è il numero citato nel testo: [n]."""

    n: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    document_title: str | None
    page: int | None
    sheet: str | None
    section: str | None
    cell_range: str | None
    line_range: str | None
    location: str | None
    excerpt: str
    score: float


class MessageOut(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    status: MessageStatus
    created_at: datetime
    sources: list[SourceOut] | None = None
    filters: dict[str, Any] | None = None
    model: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    rating: int | None = None
    duration_ms: int | None = None

    @classmethod
    def from_model(cls, msg: Message) -> MessageOut:
        from chatbot_aziendale.services.chat import ERROR_MESSAGES

        return cls(
            id=msg.id,
            role=msg.role,
            content=msg.content,
            status=msg.status,
            created_at=msg.created_at,
            sources=[SourceOut.model_validate(s) for s in msg.sources]
            if msg.sources is not None
            else None,
            filters=msg.filters,
            model=msg.model,
            error_code=msg.error_code,
            error_message=ERROR_MESSAGES.get(msg.error_code or "") if msg.error_code else None,
            rating=msg.rating,
            duration_ms=msg.duration_ms,
        )


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class AskRequest(BaseModel):
    """FR-AI-003: senza filtri la ricerca comprende tutti i documenti disponibili."""

    content: Question
    document_ids: Ids = []
    category_ids: Ids = []


class AskResponse(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1] | None = Field(description="1 utile, -1 non utile, null rimuove")
