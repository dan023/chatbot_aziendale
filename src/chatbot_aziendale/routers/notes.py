"""Note aggiuntive di un documento, con autore e data."""

import uuid

from fastapi import APIRouter, status

from chatbot_aziendale.dependencies import CurrentUserDep, PaginationDep, SessionDep
from chatbot_aziendale.schemas.common import Page
from chatbot_aziendale.schemas.note import NoteIn, NoteOut
from chatbot_aziendale.services import notes as service

router = APIRouter(prefix="/documents/{document_id}/notes", tags=["documents"])


@router.get("")
async def list_notes(
    document_id: uuid.UUID, session: SessionDep, page: PaginationDep, _: CurrentUserDep
) -> Page[NoteOut]:
    """Note del documento, dalla più recente."""
    notes, total = await service.list_notes(
        session, document_id, limit=page.limit, offset=page.offset
    )
    return Page(
        items=[NoteOut.from_model(n) for n in notes],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_note(
    document_id: uuid.UUID, body: NoteIn, session: SessionDep, user: CurrentUserDep
) -> NoteOut:
    """Aggiunge una nota firmata dall'utente corrente."""
    return NoteOut.from_model(await service.add_note(session, document_id, body.text, actor=user))


@router.patch("/{note_id}")
async def update_note(
    document_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteIn,
    session: SessionDep,
    user: CurrentUserDep,
) -> NoteOut:
    """Corregge una nota. Consentito solo all'autore."""
    note = await service.update_note(session, document_id, note_id, body.text, actor=user)
    return NoteOut.from_model(note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    document_id: uuid.UUID, note_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> None:
    """Elimina una nota. Consentito all'autore e agli amministratori."""
    await service.delete_note(session, document_id, note_id, actor=user)
