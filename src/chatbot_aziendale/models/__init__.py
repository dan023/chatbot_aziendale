"""Modelli ORM. Importare qui ogni nuovo modello, così Alembic lo vede in `Base.metadata`."""

from chatbot_aziendale.models.audit import AuditLog
from chatbot_aziendale.models.base import Base
from chatbot_aziendale.models.user import Role, User

__all__ = ["AuditLog", "Base", "Role", "User"]
