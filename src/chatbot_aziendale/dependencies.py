"""Dipendenze FastAPI condivise. Le risorse sono create nel lifespan e lette da `app.state`."""

import hmac
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings, get_settings
from chatbot_aziendale.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from chatbot_aziendale.core.metrics import Metrics
from chatbot_aziendale.core.rate_limit import RateLimiter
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


def get_metrics(request: Request) -> Metrics:
    return request.app.state.metrics


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
LLMDep = Annotated[LLMClient, Depends(get_llm)]
StorageDep = Annotated[LocalFileStorage, Depends(get_storage)]
MetricsDep = Annotated[Metrics, Depends(get_metrics)]


# --- Autenticazione (FR-AUTH-001, FR-AUTH-002) ---

_bearer = HTTPBearer(auto_error=False, description="Token ottenuto da POST /api/v1/auth/login")


async def get_current_user(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise UnauthorizedError("Autenticazione richiesta", code="not_authenticated")
    user = await auth_service.user_from_token(session, settings, credentials.credentials)
    request.state.user_id = str(user.id)  # per il log di accesso
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUserDep) -> User:
    if user.role != Role.ADMIN:
        raise ForbiddenError("Operazione riservata agli amministratori")
    return user


AdminDep = Annotated[User, Depends(require_admin)]


def require_editor(user: CurrentUserDep) -> User:
    """Editor o admin (FR-AUTH-004): chi ha il ruolo `user` può solo consultare."""
    if user.role not in (Role.EDITOR, Role.ADMIN):
        raise ForbiddenError("Operazione riservata a editor e amministratori")
    return user


EditorDep = Annotated[User, Depends(require_editor)]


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


# --- Rate limiting (NFR-SEC-006) ---


def client_ip(request: Request) -> str:
    """IP del client. Dietro un proxy (Vite, nginx) uvicorn lo ricava da X-Forwarded-For,
    ma solo se il proxy è tra quelli fidati (`FORWARDED_ALLOW_IPS`, default 127.0.0.1)."""
    return request.client.host if request.client else "unknown"


def _limiter(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter


async def default_rate_limit(request: Request) -> None:
    await _limiter(request).check("default", client_ip(request))


async def login_rate_limit(request: Request) -> None:
    await _limiter(request).check("login", client_ip(request))


async def upload_rate_limit(request: Request, user: CurrentUserDep) -> None:
    await _limiter(request).check("upload", str(user.id))


async def chat_rate_limit(request: Request, user: CurrentUserDep) -> None:
    await _limiter(request).check("chat", str(user.id))


DefaultRateLimit = Depends(default_rate_limit)
LoginRateLimit = Depends(login_rate_limit)
UploadRateLimit = Depends(upload_rate_limit)
ChatRateLimit = Depends(chat_rate_limit)


# --- Metriche (NFR-MNT-004) ---


async def require_metrics_access(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Admin autenticato, oppure `METRICS_TOKEN` (per Prometheus, che non fa login)."""
    if not settings.metrics_enabled:
        raise NotFoundError("Risorsa non trovata")
    if credentials is None:
        raise UnauthorizedError("Autenticazione richiesta", code="not_authenticated")
    token = settings.metrics_token
    if token is not None and hmac.compare_digest(
        credentials.credentials.encode(), token.get_secret_value().encode()
    ):
        return
    user = await auth_service.user_from_token(session, settings, credentials.credentials)
    if user.role != Role.ADMIN:
        raise ForbiddenError("Operazione riservata agli amministratori")


MetricsAccess = Depends(require_metrics_access)
