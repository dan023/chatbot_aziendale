"""Frammento indicizzato (SRS §6.5): l'indice full-text locale usato dalla chat."""

import uuid

from sqlalchemy import Computed, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from chatbot_aziendale.models.base import Base, UUIDPkMixin

# Configurazione full-text di Postgres: stemming e stopword italiane.
# Cambiarla richiede una migrazione (la colonna è calcolata dal database).
FTS_CONFIG = "italian"


class Chunk(UUIDPkMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        # NFR-REL-001: una reindicizzazione non può duplicare i frammenti
        UniqueConstraint("document_id", "ordinal"),
    )

    # Indicizzato dal vincolo univoco (document_id, ordinal)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)

    # Posizione nel documento, per citare la fonte (FR-AI-004)
    page: Mapped[int | None] = mapped_column(Integer)
    sheet: Mapped[str | None] = mapped_column(String(255))
    section: Mapped[str | None] = mapped_column(String(255))
    cell_range: Mapped[str | None] = mapped_column(String(64))
    line_range: Mapped[str | None] = mapped_column(String(64))

    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed(f"to_tsvector('{FTS_CONFIG}'::regconfig, text)", persisted=True)
    )


Index("ix_document_chunks_search_vector", Chunk.search_vector, postgresql_using="gin")
