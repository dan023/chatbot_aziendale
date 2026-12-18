"""Utente applicativo (SRS §6.4, FR-AUTH-006)."""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from chatbot_aziendale.models.base import Base, TimestampMixin, UUIDPkMixin


class Role(enum.StrEnum):
    """FR-AUTH-004. `user` consulta (documenti, download, chat); `editor` in più carica
    documenti e gestisce i propri; `admin` può tutto, comprese categorie e utenti."""

    USER = "user"
    EDITOR = "editor"
    ADMIN = "admin"


class User(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # Normalizzato in minuscolo dal service: l'unicità è case-insensitive
    username: Mapped[str] = mapped_column(String(64), unique=True)
    # Solo hash Argon2id, mai la password in chiaro (FR-AUTH-007)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            name="role",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=Role.USER,
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    # Incrementato a reset password / disabilitazione: invalida i token già emessi
    token_version: Mapped[int] = mapped_column(default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:  # niente hash nei repr/log
        return f"User(id={self.id}, username={self.username!r}, role={self.role})"
