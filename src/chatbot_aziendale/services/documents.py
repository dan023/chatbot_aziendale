"""Gestione documenti: caricamento, scheda metadati, elenco, download, eliminazione.

L'indicizzazione non avviene qui: il documento resta `uploaded` e lo prende in
carico il worker (FR-API-007, NFR-PERF-005).
"""

import hashlib
import logging
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from anyio import to_thread
from fastapi import UploadFile
from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PayloadTooLargeError,
    UnprocessableError,
    UnsupportedMediaTypeError,
)
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.document import Document, DocumentStatus, document_categories
from chatbot_aziendale.models.user import Role, User
from chatbot_aziendale.schemas.document import (
    DocumentFacets,
    DocumentFilters,
    DocumentMetadataIn,
    DocumentMetadataUpdate,
    DocumentSummary,
    FacetValue,
)
from chatbot_aziendale.services import audit
from chatbot_aziendale.services.file_validation import (
    FileValidationError,
    file_type_from_name,
    safe_display_name,
    validate_file,
)
from chatbot_aziendale.storage.local import LocalFileStorage

logger = logging.getLogger(__name__)

_READ_CHUNK = 1024 * 1024
RECENT_DAYS = 7  # vista "ultimi caricati" (FR-DOC-011)


def _to_app_error(exc: FileValidationError) -> AppError:
    if exc.code == "unsupported_file_type":
        return UnsupportedMediaTypeError(exc.message, code=exc.code)
    if exc.code == "file_too_large":
        return PayloadTooLargeError(exc.message, code=exc.code)
    return UnprocessableError(exc.message, code=exc.code)


async def _load_categories(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Category]:
    if not ids:
        return []
    found = list(await session.scalars(select(Category).where(Category.id.in_(ids))))
    missing = set(ids) - {c.id for c in found}
    if missing:
        raise UnprocessableError(
            "Una o più categorie non esistono",
            code="unknown_category",
            details={"category_ids": sorted(str(m) for m in missing)},
        )
    return found


@dataclass
class _Digest:
    size: int = 0
    sha256: str = ""


async def _hashed_chunks(
    upload: UploadFile, digest: _Digest, max_size: int
) -> AsyncIterator[bytes]:
    hasher = hashlib.sha256()
    while chunk := await upload.read(_READ_CHUNK):
        digest.size += len(chunk)
        if digest.size > max_size:
            mb = max_size // 1_048_576
            raise PayloadTooLargeError(
                f"Il file supera la dimensione massima di {mb} MB", code="file_too_large"
            )
        hasher.update(chunk)
        yield chunk
    digest.sha256 = hasher.hexdigest()


async def find_duplicate(session: AsyncSession, content_hash: str) -> Document | None:
    return await session.scalar(
        select(Document).where(Document.content_hash == content_hash).limit(1)
    )


async def upload_document(
    session: AsyncSession,
    storage: LocalFileStorage,
    settings: Settings,
    *,
    upload: UploadFile,
    metadata: DocumentMetadataIn,
    allow_duplicate: bool,
    actor: User,
) -> Document:
    """FR-DOC-002..006, FR-DOC-014. Restituisce il documento in stato `uploaded`."""
    actor_id = actor.id
    try:
        original_name = safe_display_name(upload.filename)
        file_type_from_name(original_name)  # rifiuta subito le estensioni non ammesse
    except FileValidationError as exc:
        raise _to_app_error(exc) from exc
    categories = await _load_categories(session, metadata.category_ids)

    digest = _Digest()
    key = await storage.save(_hashed_chunks(upload, digest, settings.max_upload_bytes))
    try:
        try:
            validated = await to_thread.run_sync(
                lambda: validate_file(
                    storage.open_path(key),
                    filename=original_name,
                    size=digest.size,
                    max_size=settings.max_upload_bytes,
                )
            )
        except FileValidationError as exc:
            logger.info("upload_rejected", extra={"reason": exc.code})
            raise _to_app_error(exc) from exc

        if not allow_duplicate and (dup := await find_duplicate(session, digest.sha256)):
            raise ConflictError(
                "Esiste già un documento con lo stesso contenuto",
                code="duplicate_document",
                details={"existing_id": str(dup.id), "existing_name": dup.original_name},
            )

        doc = Document(
            original_name=original_name,
            file_type=validated.file_type,
            mime_type=validated.mime_type,
            size_bytes=digest.size,
            content_hash=digest.sha256,
            storage_key=key,
            status=DocumentStatus.UPLOADED,
            uploaded_by_id=actor_id,
            title=metadata.title,
            description=metadata.description,
            document_author=metadata.document_author,
            document_date=metadata.document_date,
            ai_notes=metadata.ai_notes,
            tags=metadata.tags,
            categories=categories,
        )
        session.add(doc)
        await session.flush()
        audit.record(
            session,
            "document.upload",
            actor_id=actor_id,
            target_type="document",
            target_id=doc.id,
            details={"file_type": doc.file_type.value, "size_bytes": doc.size_bytes},
        )
        await session.commit()
    except BaseException:
        await storage.delete(key)
        raise

    return await get_document(session, doc.id)


async def get_document(session: AsyncSession, document_id: uuid.UUID) -> Document:
    doc = await session.get(Document, document_id, populate_existing=True)
    if doc is None:
        raise NotFoundError("Documento non trovato")
    return doc


def _filtered(filters: DocumentFilters) -> Select[tuple[Document]]:
    stmt = select(Document)
    if filters.q and (q := filters.q.strip()):
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                Document.original_name.ilike(pattern, escape="\\"),
                Document.title.ilike(pattern, escape="\\"),
            )
        )
    if filters.category_id:
        stmt = stmt.where(
            Document.id.in_(
                select(document_categories.c.document_id).where(
                    document_categories.c.category_id == filters.category_id
                )
            )
        )
    if filters.file_type:
        stmt = stmt.where(Document.file_type == filters.file_type)
    if filters.status:
        stmt = stmt.where(Document.status == filters.status)
    if filters.tag:
        stmt = stmt.where(Document.tags.contains([filters.tag.strip()]))
    if filters.recent_days:
        stmt = stmt.where(Document.created_at >= func.now() - timedelta(days=filters.recent_days))
    return stmt


async def list_documents(
    session: AsyncSession, filters: DocumentFilters, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    """FR-DOC-010, FR-DOC-011."""
    stmt = _filtered(filters)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.scalars(
        stmt.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    )
    return list(rows), total


async def summarize_documents(
    session: AsyncSession, filters: DocumentFilters, *, recent_days: int = RECENT_DAYS
) -> DocumentSummary:
    """FR-DOC-011: quanti documenti ci sono in ogni vista. Valgono gli altri filtri
    (nome, categoria, ...), non `status` e `recent_days`, che sono le viste stesse."""
    docs = _filtered(filters.model_copy(update={"status": None, "recent_days": None})).subquery()
    recent = docs.c.created_at >= func.now() - timedelta(days=recent_days)
    rows = await session.execute(
        select(docs.c.status, func.count(), func.count().filter(recent)).group_by(docs.c.status)
    )
    by_status = dict.fromkeys(DocumentStatus, 0)
    recent_total = 0
    for status, count, recent_count in rows:
        by_status[status] = count
        recent_total += recent_count
    return DocumentSummary(
        total=sum(by_status.values()),
        recent=recent_total,
        recent_days=recent_days,
        by_status=by_status,
    )


async def list_facets(session: AsyncSession) -> DocumentFacets:
    """Autori e tag dei documenti disponibili con il loro numero, per i filtri della chat
    (FR-AI-003). Gli autori che differiscono solo per maiuscole o spazi sono uno solo, come
    nella ricerca."""
    ready = Document.status == DocumentStatus.READY
    author_key = func.lower(func.btrim(Document.document_author))
    authors = await session.execute(
        select(func.min(func.btrim(Document.document_author)), func.count())
        .where(ready, author_key != "")
        .group_by(author_key)
        .order_by(func.count().desc(), author_key)
    )
    tag = func.unnest(Document.tags).label("tag")
    tagged = select(tag).where(ready).subquery()
    tags = await session.execute(
        select(tagged.c.tag, func.count())
        .group_by(tagged.c.tag)
        .order_by(func.count().desc(), tagged.c.tag)
    )
    return DocumentFacets(
        authors=[FacetValue(value=v, count=n) for v, n in authors],
        tags=[FacetValue(value=v, count=n) for v, n in tags],
    )


async def update_metadata(
    session: AsyncSession,
    document_id: uuid.UUID,
    data: DocumentMetadataUpdate,
    *,
    actor: User,
) -> Document:
    """FR-META-003, FR-META-005, FR-META-006: senza nuovo caricamento."""
    actor_id = actor.id
    doc = await get_document(session, document_id)
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return doc

    if "category_ids" in fields:
        doc.categories = await _load_categories(session, fields.pop("category_ids") or [])
        changed = ["category_ids"]
    else:
        changed = []
    if "tags" in fields:
        fields["tags"] = fields["tags"] or []
    for key, value in fields.items():
        setattr(doc, key, value)
    changed += sorted(fields)

    doc.metadata_updated_at = datetime.now(UTC)
    doc.metadata_updated_by_id = actor_id
    audit.record(
        session,
        "document.update_metadata",
        actor_id=actor_id,
        target_type="document",
        target_id=doc.id,
        details={"fields": changed},
    )
    await session.commit()
    return await get_document(session, document_id)


@dataclass(frozen=True)
class Download:
    path: Path
    filename: str
    media_type: str


async def get_download(
    session: AsyncSession, storage: LocalFileStorage, document_id: uuid.UUID
) -> Download:
    """FR-DOC-012, NFR-SEC-009: il file passa solo da questo endpoint autenticato."""
    doc = await get_document(session, document_id)
    path = storage.open_path(doc.storage_key)
    if not await to_thread.run_sync(path.is_file):
        logger.error("document_file_missing", extra={"document_id": str(doc.id)})
        raise NotFoundError("File del documento non disponibile", code="file_missing")
    return Download(path=path, filename=doc.original_name, media_type=doc.mime_type)


def _can_delete(doc: Document, user: User) -> bool:
    return user.role is Role.ADMIN or doc.uploaded_by_id == user.id


async def delete_document(
    session: AsyncSession, storage: LocalFileStorage, document_id: uuid.UUID, *, actor: User
) -> None:
    """FR-DOC-013, NFR-REL-003.

    La riga (e, a cascata, associazioni e frammenti indicizzati) viene eliminata in
    un'unica transazione: dopo il commit il documento non è più interrogabile.
    Il file su disco si rimuove dopo; un eventuale errore lascia solo un file orfano.
    """
    doc = await get_document(session, document_id)
    if not _can_delete(doc, actor):
        raise ForbiddenError("Solo chi ha caricato il documento o un amministratore può eliminarlo")
    key = doc.storage_key
    audit.record(
        session,
        "document.delete",
        actor_id=actor.id,
        target_type="document",
        target_id=doc.id,
        details={"original_name": doc.original_name},
    )
    await session.delete(doc)
    await session.commit()
    try:
        await storage.delete(key)
    except OSError:
        logger.exception("document_file_delete_failed", extra={"document_id": str(document_id)})


async def request_reindex(
    session: AsyncSession, document_id: uuid.UUID, *, actor: User
) -> Document:
    """FR-DOC-015: rimette il documento in coda per il worker."""
    actor_id = actor.id
    doc = await get_document(session, document_id)
    if doc.status is DocumentStatus.PROCESSING:
        raise ConflictError("Il documento è già in elaborazione", code="already_processing")
    if doc.status is DocumentStatus.UPLOADED:
        return doc
    doc.status = DocumentStatus.UPLOADED
    doc.error_detail = None
    doc.index_attempts = 0  # una richiesta esplicita riparte da zero tentativi
    audit.record(
        session, "document.reindex", actor_id=actor_id, target_type="document", target_id=doc.id
    )
    await session.commit()
    return await get_document(session, document_id)
