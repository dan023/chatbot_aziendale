"""Dipendenze FastAPI condivise. Le risorse sono create nel lifespan e lette da `app.state`."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings, get_settings
from chatbot_aziendale.core.errors import ForbiddenError, UnauthorizedError
from chatbot_aziendale.llm.base import LLMClient
from chatbot_aziendale.models.user import Role, User
from chatbot_aziendale.services import auth as auth_service
from chatbot_aziendale.storage.local import LocalFileStorage


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in request.app.state.db.session():
        yield session


def get_llm(request: Request) -> LLMClient:
    return request.app.state.llm


def get_storage(request: Request) -> LocalFileStorage:
    return request.app.state.storage


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
LLMDep = Annotated[LLMClient, Depends(get_llm)]
StorageDep = Annotated[LocalFileStorage, Depends(get_storage)]


# --- Autenticazione (FR-AUTH-001, FR-AUTH-002) ---

_bearer = HTTPBearer(auto_error=False, description="Token ottenuto da POST /api/v1/auth/login")


async def get_current_user(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise UnauthorizedError("Autenticazione richiesta", code="not_authenticated")
    return await auth_service.user_from_token(session, settings, credentials.credentials)


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUserDep) -> User:
    if user.role != Role.ADMIN:
        raise ForbiddenError("Operazione riservata agli amministratori")
    return user


AdminDep = Annotated[User, Depends(require_admin)]


# --- Paginazione (FR-API-005) ---


@dataclass(frozen=True)
class Pagination:
    limit: int
    offset: int


def get_pagination(
    settings: SettingsDep,
    limit: Annotated[int | None, Query(ge=1, description="Elementi per pagina")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Pagination:
    effective = min(limit or settings.page_default_limit, settings.page_max_limit)
    return Pagination(limit=effective, offset=offset)


PaginationDep = Annotated[Pagination, Depends(get_pagination)]
