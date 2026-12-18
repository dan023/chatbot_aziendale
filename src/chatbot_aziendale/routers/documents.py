"""Documenti e scheda metadati (FR-DOC-*, FR-META-*, SRS §5.6.1)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Query, UploadFile, status
from fastapi.responses import FileResponse

from chatbot_aziendale.config import get_settings
from chatbot_aziendale.dependencies import (
    CurrentUserDep,
    PaginationDep,
    SessionDep,
    SettingsDep,
    StorageDep,
    UploadRateLimit,
)
from chatbot_aziendale.models.user import Role
from chatbot_aziendale.schemas.common import Page
from chatbot_aziendale.schemas.document import (
    DocumentFacets,
    DocumentFilters,
    DocumentMetadataIn,
    DocumentMetadataUpdate,
    DocumentOut,
    DocumentSummary,
)
from chatbot_aziendale.services import documents as service

router = APIRouter(prefix="/documents", tags=["documents"])

# Limite sull'intera richiesta multipart: file + metadati + overhead (NFR-PERF-002)
_MAX_REQUEST_BYTES = get_settings().max_upload_bytes + 1_048_576


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    max_body_size=_MAX_REQUEST_BYTES,
    dependencies=[UploadRateLimit],
    responses={
        409: {"description": "Documento duplicato (stesso contenuto)"},
        413: {"description": "File troppo grande"},
        415: {"description": "Formato non supportato"},
        422: {"description": "File danneggiato o metadati non validi"},
        429: {"description": "Troppi caricamenti ravvicinati"},
    },
)
async def upload_document(
    file: UploadFile,
    metadata: Annotated[DocumentMetadataIn, Form()],
    session: SessionDep,
    storage: StorageDep,
    settings: SettingsDep,
    user: CurrentUserDep,
    allow_duplicate: Annotated[
        bool, Query(description="Carica anche se esiste già un documento identico")
    ] = False,
) -> DocumentOut:
    """Carica un file PDF, DOCX, XLSX o TXT con i metadati iniziali.

    Risponde subito con lo stato `uploaded`: l'indicizzazione avviene in background.
    """
    doc = await service.upload_document(
        session,
        storage,
        settings,
        upload=file,
        metadata=metadata,
        allow_duplicate=allow_duplicate,
        actor=user,
    )
    return DocumentOut.from_model(doc, is_admin=user.role is Role.ADMIN)


@router.get("")
async def list_documents(
    session: SessionDep,
    page: PaginationDep,
    filters: Annotated[DocumentFilters, Query()],
    user: CurrentUserDep,
) -> Page[DocumentOut]:
    docs, total = await service.list_documents(
        session, filters, limit=page.limit, offset=page.offset
    )
    is_admin = user.role is Role.ADMIN
    return Page(
        items=[DocumentOut.from_model(d, is_admin=is_admin) for d in docs],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/summary")
async def summarize_documents(
    session: SessionDep, filters: Annotated[DocumentFilters, Query()], _: CurrentUserDep
) -> DocumentSummary:
    """Numero di documenti per stato e caricati di recente, per le viste dell'elenco.
    Accetta gli stessi filtri dell'elenco; `status` è ignorato e `recent_days` (default 7)
    indica il periodo da considerare recente."""
    return await service.summarize_documents(
        session, filters, recent_days=filters.recent_days or service.RECENT_DAYS
    )


@router.get("/facets")
async def list_facets(session: SessionDep, _: CurrentUserDep) -> DocumentFacets:
    """Autori e tag presenti nei documenti disponibili, con quanti documenti ciascuno:
    i valori tra cui scegliere nei filtri della chat."""
    return await service.list_facets(session)


@router.get("/{document_id}")
async def get_document(
    document_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> DocumentOut:
    doc = await service.get_document(session, document_id)
    return DocumentOut.from_model(doc, is_admin=user.role is Role.ADMIN)


@router.patch("/{document_id}")
async def update_document_metadata(
    document_id: uuid.UUID,
    body: DocumentMetadataUpdate,
    session: SessionDep,
    user: CurrentUserDep,
) -> DocumentOut:
    """Aggiorna i metadati modificabili. I campi assenti restano invariati."""
    doc = await service.update_metadata(session, document_id, body, actor=user)
    return DocumentOut.from_model(doc, is_admin=user.role is Role.ADMIN)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID, session: SessionDep, storage: StorageDep, user: CurrentUserDep
) -> None:
    """Elimina documento, file e contenuto indicizzato. Consentito a chi l'ha caricato
    e agli amministratori."""
    await service.delete_document(session, storage, document_id, actor=user)


@router.get(
    "/{document_id}/content",
    response_class=FileResponse,
    responses={
        200: {"description": "Il file originale", "content": {"application/octet-stream": {}}}
    },
)
async def download_document(
    document_id: uuid.UUID, session: SessionDep, storage: StorageDep, _: CurrentUserDep
) -> FileResponse:
    dl = await service.get_download(session, storage, document_id)
    return FileResponse(
        dl.path,
        media_type=dl.media_type,
        filename=dl.filename,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.post("/{document_id}/reindex", status_code=status.HTTP_202_ACCEPTED)
async def reindex_document(
    document_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> DocumentOut:
    """Rimette in coda l'indicizzazione (tipicamente dopo un errore)."""
    doc = await service.request_reindex(session, document_id, actor=user)
    return DocumentOut.from_model(doc, is_admin=user.role is Role.ADMIN)
