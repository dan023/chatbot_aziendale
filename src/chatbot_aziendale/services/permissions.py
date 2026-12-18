"""Chi può fare cosa (FR-AUTH-004). Unico posto con le regole: router e service le usano."""

from chatbot_aziendale.core.errors import ForbiddenError
from chatbot_aziendale.models.document import Document
from chatbot_aziendale.models.user import Role, User


def can_edit_content(user: User) -> bool:
    """Caricare documenti e scrivere note: editor e admin."""
    return user.role in (Role.EDITOR, Role.ADMIN)


def can_manage_document(user: User, doc: Document) -> bool:
    """Modificare, eliminare, reindicizzare, annotare: admin su tutti, editor sui propri."""
    return user.role is Role.ADMIN or (user.role is Role.EDITOR and doc.uploaded_by_id == user.id)


def ensure_can_manage_document(user: User, doc: Document) -> None:
    if not can_manage_document(user, doc):
        raise ForbiddenError(
            "Solo chi ha caricato il documento (come editor) o un amministratore può modificarlo"
        )
