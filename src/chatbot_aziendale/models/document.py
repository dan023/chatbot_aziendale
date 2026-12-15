"""Documento caricato e relativa scheda metadati (SRS §6.1, FR-META-001/002)."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Column,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from chatbot_aziendale.models.base import Base, TimestampMixin, UUIDPkMixin
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.chunk import FTS_CONFIG
from chatbot_aziendale.models.user import User


class FileType(enum.StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"
    TXT = "txt"

    @property
    def mime_type(self) -> str:
        return _MIME[self]


_MIME = {
    FileType.PDF: "application/pdf",
    FileType.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileType.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileType.TXT: "text/plain",
}


class DocumentStatus(enum.StrEnum):
    """FR-DOC-008. In UI: caricato, in elaborazione, disponibile, errore."""

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


def _str_enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


# FR-CAT-003/005: più categorie per documento. Eliminare una categoria rimuove
# solo l'associazione, mai il documento (FR-CAT-004).
document_categories = Table(
    "document_categories",
    Base.metadata,
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
    Column(
        "category_id", ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True, index=True
    ),
)


class Document(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "documents"

    # --- Metadati calcolati dal sistema, non modificabili (FR-META-004) ---
    original_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[FileType] = mapped_column(_str_enum(FileType, "file_type"), index=True)
    mime_type: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)  # sha256 esadecimale
    storage_key: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[DocumentStatus] = mapped_column(
        _str_enum(DocumentStatus, "document_status"), default=DocumentStatus.UPLOADED, index=True
    )
    # Dettaglio diagnostico: completo solo per gli amministratori (SRS §6.1)
    error_detail: Mapped[str | None] = mapped_column(Text)
    # Stato del job di indicizzazione (gestito dal worker)
    index_attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    chunk_count: Mapped[int] = mapped_column(default=0, server_default="0")
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    # --- Metadati modificabili dall'utente (FR-META-003) ---
    title: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    document_author: Mapped[str | None] = mapped_column(String(255))
    document_date: Mapped[date | None] = mapped_column(Date)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(50)), default=list)
    # FR-META-005: informazioni sul documento scritte dagli utenti per l'assistente AI.
    # L'indice è calcolato dal database: una nota vale appena salvata, senza reindicizzare.
    ai_notes: Mapped[str | None] = mapped_column(Text)
    ai_notes_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(f"to_tsvector('{FTS_CONFIG}'::regconfig, coalesce(ai_notes, ''))", persisted=True),
        deferred=True,
    )

    # FR-META-006: chi ha modificato i metadati e quando
    metadata_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    categories: Mapped[list[Category]] = relationship(
        secondary=document_categories, lazy="selectin", order_by=Category.name
    )
    uploaded_by: Mapped[User | None] = relationship(foreign_keys=[uploaded_by_id], lazy="selectin")
    metadata_updated_by: Mapped[User | None] = relationship(
        foreign_keys=[metadata_updated_by_id], lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"Document(id={self.id}, file_type={self.file_type}, status={self.status})"


# Ordinamento dell'elenco (più recenti prima) e filtro per tag
Index("ix_documents_created_at", Document.created_at.desc())
Index("ix_documents_tags", Document.tags, postgresql_using="gin")
Index("ix_documents_ai_notes_vector", Document.ai_notes_vector, postgresql_using="gin")
