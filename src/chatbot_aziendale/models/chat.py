"""Conversazioni e messaggi (SRS §6.3, FR-AI-001, FR-AI-008)."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from chatbot_aziendale.models.base import Base, TimestampMixin, UUIDPkMixin


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageStatus(enum.StrEnum):
    """Stato di elaborazione della risposta (SRS §6.3)."""

    COMPLETE = "complete"
    GENERATING = "generating"
    NO_SOURCES = "no_sources"  # FR-AI-005: nessuna fonte, Ollama non interpellato
    ERROR = "error"


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


class Conversation(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    title: Mapped[str | None] = mapped_column(String(200))
    # Indicizzato da ix_conversations_owner_updated
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation",
        order_by="Message.created_at",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="raise",
    )


class Message(UUIDPkMixin, Base):
    __tablename__ = "messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    role: Mapped[MessageRole] = mapped_column(_enum(MessageRole, "message_role"))
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[MessageStatus] = mapped_column(
        _enum(MessageStatus, "message_status"), default=MessageStatus.COMPLETE
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )

    # --- Solo per le risposte AI ---
    # Filtri richiesti dall'utente (FR-AI-003), solo quelli impostati: document_ids,
    # category_ids, authors, tags, file_types, date_from, date_to
    filters: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Frammenti forniti a Ollama, con posizione: istantanea al momento della risposta
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(String(128))
    model_options: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(64))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    # FR-AI-010: valutazione dell'utente (1 utile, -1 non utile)
    rating: Mapped[int | None] = mapped_column(SmallInteger)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


Index("ix_messages_conversation_created", Message.conversation_id, Message.created_at)
Index("ix_conversations_owner_updated", Conversation.created_by_id, Conversation.updated_at.desc())
