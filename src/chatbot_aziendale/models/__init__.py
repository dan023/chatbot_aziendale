"""Modelli ORM. Importare qui ogni nuovo modello, così Alembic lo vede in `Base.metadata`."""

from chatbot_aziendale.models.audit import AuditLog
from chatbot_aziendale.models.base import Base
from chatbot_aziendale.models.category import Category
from chatbot_aziendale.models.chat import Conversation, Message, MessageRole, MessageStatus
from chatbot_aziendale.models.chunk import Chunk
from chatbot_aziendale.models.document import (
    Document,
    DocumentStatus,
    FileType,
    document_categories,
)
from chatbot_aziendale.models.note import DocumentNote
from chatbot_aziendale.models.user import Role, User
from chatbot_aziendale.models.worker import WorkerHeartbeat

__all__ = [
    "AuditLog",
    "Base",
    "Category",
    "Chunk",
    "Conversation",
    "Document",
    "DocumentNote",
    "DocumentStatus",
    "FileType",
    "Message",
    "MessageRole",
    "MessageStatus",
    "Role",
    "User",
    "WorkerHeartbeat",
    "document_categories",
]
