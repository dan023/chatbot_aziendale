"""Modelli ORM. Importare qui ogni nuovo modello, così Alembic lo vede in `Base.metadata`."""

from chatbot_aziendale.models.audit import AuditLog
from chatbot_aziendale.models.base import Base
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.chunk import Chunk
from chatbot_aziendale.models.document import (
    Document,
    DocumentStatus,
    FileType,
    document_categories,
)
from chatbot_aziendale.models.user import Role, User

__all__ = [
    "AuditLog",
    "Base",
    "Category",
    "Chunk",
    "Document",
    "DocumentStatus",
    "FileType",
    "Role",
    "User",
    "document_categories",
]
