"""Note aggiuntive di un documento, ognuna con autore e data.

Si affiancano alla nota principale (`Document.ai_notes`) e come quella sono lette
dall'assistente AI: l'indice è calcolato dal database, quindi valgono appena salvate.
"""

import uuid

from sqlalchemy import Computed, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from chatbot_aziendale.models.base import Base, TimestampMixin, UUIDPkMixin
from chatbot_aziendale.models.chunk import FTS_CONFIG
from chatbot_aziendale.models.user import User


class DocumentNote(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "document_notes"

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(Text)
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(f"to_tsvector('{FTS_CONFIG}'::regconfig, text)", persisted=True),
        deferred=True,
    )

    author: Mapped[User | None] = relationship(lazy="selectin")


Index("ix_document_notes_document_id", DocumentNote.document_id, DocumentNote.created_at.desc())
Index("ix_document_notes_search_vector", DocumentNote.search_vector, postgresql_using="gin")
