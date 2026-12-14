"""Schemi di autenticazione e gestione utenti."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr

from chatbot_aziendale.models.user import Role


def _normalize_username(v: str) -> str:
    return v.strip().lower()


Username = Annotated[
    str,
    Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"),
    AfterValidator(_normalize_username),
]
# SecretStr: la password non compare mai in repr, log o messaggi di validazione
NewPassword = Annotated[SecretStr, Field(min_length=10, max_length=128)]


class LoginRequest(BaseModel):
    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    role: Role
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


class UserCreate(BaseModel):
    username: Username
    password: NewPassword
    role: Role = Role.USER


class UserUpdate(BaseModel):
    """Campi assenti = non modificati."""

    role: Role | None = None
    is_active: bool | None = None
    password: NewPassword | None = None
