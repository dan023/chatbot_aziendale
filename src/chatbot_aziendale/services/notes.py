"""Note aggiuntive dei documenti: chiunque può aggiungerne, ognuno corregge le proprie."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.core.errors import ForbiddenError, NotFoundError
from chatbot_aziendale.models.note import DocumentNote
from chatbot_aziendale.models.user import Role, User
from chatbot_aziendale.services import audit
from chatbot_aziendale.services.documents import get_document
from chatbot_aziendale.services.permissions import ensure_can_manage_document


async def list_notes(
    session: AsyncSession, document_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[DocumentNote], int]:
    """Dalla più recente."""
    await get_document(session, document_id)
    stmt = select(DocumentNote).where(DocumentNote.document_id == document_id)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.scalars(
        stmt.order_by(DocumentNote.created_at.desc(), DocumentNote.id).limit(limit).offset(offset)
    )
    return list(rows), total


async def _get(session: AsyncSession, document_id: uuid.UUID, note_id: uuid.UUID) -> DocumentNote:
    note = await session.get(DocumentNote, note_id, populate_existing=True)
    if note is None or note.document_id != document_id:
        raise NotFoundError("Nota non trovata")
    return note


def _audit(session: AsyncSession, action: str, note: DocumentNote, actor_id: uuid.UUID) -> None:
    # Mai il testo della nota: solo a quale documento appartiene (NFR-SEC-005)
    audit.record(
        session,
        action,
        actor_id=actor_id,
        target_type="document_note",
        target_id=note.id,
        details={"document_id": str(note.document_id)},
    )


async def add_note(
    session: AsyncSession, document_id: uuid.UUID, text: str, *, actor: User
) -> DocumentNote:
    actor_id = actor.id
    # Le note fanno parte del documento: le aggiunge chi può modificarlo (FR-AUTH-004)
    ensure_can_manage_document(actor, await get_document(session, document_id))
    note = DocumentNote(document_id=document_id, author_id=actor_id, text=text)
    session.add(note)
    await session.flush()
    _audit(session, "document_note.create", note, actor_id)
    await session.commit()
    return await _get(session, document_id, note.id)


async def update_note(
    session: AsyncSession, document_id: uuid.UUID, note_id: uuid.UUID, text: str, *, actor: User
) -> DocumentNote:
    """Solo l'autore: la nota porta la sua firma, nemmeno un admin può cambiarne il testo."""
    actor_id = actor.id
    note = await _get(session, document_id, note_id)
    if note.author_id != actor_id:
        raise ForbiddenError("Solo l'autore può modificare la nota")
    note.text = text
    _audit(session, "document_note.update", note, actor_id)
    await session.commit()
    return await _get(session, document_id, note_id)


async def delete_note(
    session: AsyncSession, document_id: uuid.UUID, note_id: uuid.UUID, *, actor: User
) -> None:
    note = await _get(session, document_id, note_id)
    if note.author_id != actor.id and actor.role is not Role.ADMIN:
        raise ForbiddenError("Solo l'autore o un amministratore può eliminare la nota")
    _audit(session, "document_note.delete", note, actor.id)
    await session.delete(note)
    await session.commit()
