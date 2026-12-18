"""Schemi dei documenti.

La scheda separa i dati calcolati dal sistema (`file`, sola lettura) da quelli
modificabili dall'utente (`metadata`), come richiesto da FR-META-004.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from chatbot_aziendale.models.document import Document, DocumentStatus, FileType

MAX_TAGS = 30

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
# Più corte della descrizione: occupano il contesto del modello a ogni domanda
MAX_NOTE_CHARS = 2000
NotesText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_CHARS)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


def _dedupe_tags(tags: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for tag in tags:
        seen.setdefault(tag.lower(), tag)
    return list(seen.values())


Tags = Annotated[list[Tag], Field(max_length=MAX_TAGS), AfterValidator(_dedupe_tags)]
CategoryIds = Annotated[
    list[uuid.UUID], Field(max_length=50), AfterValidator(lambda v: list(dict.fromkeys(v)))
]


def _empty_to_none(v: str | None) -> str | None:
    return v or None


OptShort = Annotated[ShortText | None, AfterValidator(_empty_to_none)]
OptLong = Annotated[LongText | None, AfterValidator(_empty_to_none)]
OptNotes = Annotated[NotesText | None, AfterValidator(_empty_to_none)]


class DocumentMetadataIn(BaseModel):
    """Metadati inseribili al caricamento (campi del form multipart)."""

    title: OptShort = None
    description: OptLong = None
    document_author: OptShort = None
    document_date: date | None = None
    ai_notes: OptNotes = None
    tags: Tags = []
    category_ids: CategoryIds = []


class DocumentMetadataUpdate(BaseModel):
    """PATCH: i campi assenti non vengono modificati, `null` li svuota."""

    title: OptShort = None
    description: OptLong = None
    document_author: OptShort = None
    document_date: date | None = None
    ai_notes: OptNotes = None
    tags: Tags | None = None
    category_ids: CategoryIds | None = None


class CategoryRef(BaseModel):
    id: uuid.UUID
    name: str


class UserRef(BaseModel):
    id: uuid.UUID
    username: str


class FileInfo(BaseModel):
    """Metadati calcolati, non modificabili."""

    original_name: str
    file_type: FileType
    mime_type: str
    size_bytes: int
    content_hash: str


class DocumentMetadataOut(BaseModel):
    title: str | None
    description: str | None
    document_author: str | None
    document_date: date | None
    ai_notes: str | None = Field(description="Note per l'assistente AI (FR-META-005)")
    tags: list[str]
    categories: list[CategoryRef]


class DocumentOut(BaseModel):
    id: uuid.UUID
    status: DocumentStatus
    error_message: str | None = Field(
        description="Messaggio per l'utente quando lo stato è `error`"
    )
    error_detail: str | None = Field(description="Dettaglio diagnostico, solo per amministratori")
    file: FileInfo
    metadata: DocumentMetadataOut
    uploaded_by: UserRef | None
    created_at: datetime
    updated_at: datetime
    metadata_updated_at: datetime | None
    metadata_updated_by: UserRef | None

    @classmethod
    def from_model(cls, doc: Document, *, is_admin: bool) -> DocumentOut:
        is_error = doc.status is DocumentStatus.ERROR
        return cls(
            id=doc.id,
            status=doc.status,
            error_message="Elaborazione del documento non riuscita" if is_error else None,
            error_detail=doc.error_detail if is_admin else None,
            file=FileInfo(
                original_name=doc.original_name,
                file_type=doc.file_type,
                mime_type=doc.mime_type,
                size_bytes=doc.size_bytes,
                content_hash=doc.content_hash,
            ),
            metadata=DocumentMetadataOut(
                title=doc.title,
                description=doc.description,
                document_author=doc.document_author,
                document_date=doc.document_date,
                ai_notes=doc.ai_notes,
                tags=list(doc.tags or []),
                categories=[CategoryRef(id=c.id, name=c.name) for c in doc.categories],
            ),
            uploaded_by=_user_ref(doc.uploaded_by),
            created_at=doc.created_at,
            updated_at=doc.updated_at,
            metadata_updated_at=doc.metadata_updated_at,
            metadata_updated_by=_user_ref(doc.metadata_updated_by),
        )


def _user_ref(user: object | None) -> UserRef | None:
    if user is None:
        return None
    return UserRef(id=user.id, username=user.username)  # type: ignore[attr-defined]


class DocumentFilters(BaseModel):
    """FR-DOC-011: ricerca per nome e filtri per categoria, tipo e stato."""

    q: Annotated[str | None, Field(max_length=200, description="Cerca in nome file e titolo")] = (
        None
    )
    category_id: uuid.UUID | None = None
    file_type: FileType | None = None
    status: DocumentStatus | None = None
    tag: Annotated[str | None, Field(max_length=50)] = None
    recent_days: Annotated[
        int | None,
        Field(ge=1, le=365, description="Solo i caricati negli ultimi N giorni"),
    ] = None


class FacetValue(BaseModel):
    value: str
    count: int = Field(description="Documenti disponibili con questo valore")


class DocumentFacets(BaseModel):
    """Valori presenti nei documenti disponibili, per i filtri della chat (FR-AI-003)."""

    authors: list[FacetValue]
    tags: list[FacetValue]


class DocumentSummary(BaseModel):
    """Conteggi per le viste dell'elenco (FR-DOC-011)."""

    total: int
    recent: int = Field(description="Caricati negli ultimi `recent_days` giorni")
    recent_days: int
    by_status: dict[DocumentStatus, int]
