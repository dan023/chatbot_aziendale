"""Login, verifica dei token e gestione utenti (FR-AUTH-*)."""

import uuid
from datetime import UTC, datetime

from anyio import to_thread
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from chatbot_aziendale.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from chatbot_aziendale.models.user import Role, User
from chatbot_aziendale.schemas.auth import TokenResponse, UserCreate, UserUpdate
from chatbot_aziendale.services import audit

# Stesso messaggio per utente inesistente, password errata e account disabilitato:
# non si rivela quale dei tre casi si è verificato.
INVALID_CREDENTIALS = "Credenziali non valide"


async def _hash(password: str) -> str:
    # Argon2 è volutamente costoso: fuori dall'event loop
    return await to_thread.run_sync(hash_password, password)


async def _verify(password: str, password_hash: str | None) -> bool:
    return await to_thread.run_sync(verify_password, password, password_hash)


def _issue_token(settings: Settings, user: User) -> TokenResponse:
    token, expires_at = create_access_token(
        settings, user_id=user.id, role=user.role.value, token_version=user.token_version
    )
    return TokenResponse(access_token=token, expires_at=expires_at)


async def get_by_username(session: AsyncSession, username: str) -> User | None:
    return await session.scalar(select(User).where(User.username == username.strip().lower()))


async def login(
    session: AsyncSession, settings: Settings, username: str, password: str
) -> TokenResponse:
    """FR-AUTH-008, FR-AUTH-009, AC-013."""
    user = await get_by_username(session, username)
    valid = await _verify(password, user.password_hash if user else None)

    if user is None or not valid or not user.is_active:
        reason = "unknown_user" if user is None else "bad_password" if not valid else "disabled"
        audit.record(
            session,
            "auth.login_failed",
            actor_id=user.id if user else None,
            details={"reason": reason},
        )
        await session.commit()
        raise UnauthorizedError(INVALID_CREDENTIALS, code="invalid_credentials")

    user.last_login_at = datetime.now(UTC)
    audit.record(session, "auth.login", actor_id=user.id)
    await session.commit()
    return _issue_token(settings, user)


async def user_from_token(session: AsyncSession, settings: Settings, token: str) -> User:
    """Il token è valido solo se l'utente esiste, è attivo e la versione coincide."""
    try:
        claims = decode_access_token(settings, token)
    except InvalidTokenError as exc:
        raise UnauthorizedError("Token non valido o scaduto", code="invalid_token") from exc

    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active or user.token_version != claims.token_version:
        raise UnauthorizedError("Token non valido o scaduto", code="invalid_token")
    return user


async def impersonate(
    session: AsyncSession, settings: Settings, user_id: uuid.UUID, *, actor: User
) -> TokenResponse:
    """Un amministratore entra con l'account di un altro utente per vedere l'app con i suoi
    permessi (FR-AUTH-004). Mai verso un altro admin o un account disattivato; registrato
    nell'audit (FR-AUTH-005)."""
    user = await get_user(session, user_id)
    if user.id == actor.id:
        raise ConflictError("Stai già usando questo account", code="same_user")
    if user.role is Role.ADMIN:
        raise ForbiddenError("Non si può entrare con l'account di un altro amministratore")
    if not user.is_active:
        raise ConflictError("L'account è disattivato", code="user_inactive")
    audit.record(
        session,
        "user.impersonate",
        actor_id=actor.id,
        target_type="user",
        target_id=user.id,
        details={"role": user.role.value},
    )
    await session.commit()
    token, expires_at = create_access_token(
        settings,
        user_id=user.id,
        role=user.role.value,
        token_version=user.token_version,
        impersonator_id=actor.id,
    )
    return TokenResponse(access_token=token, expires_at=expires_at)


def refresh(settings: Settings, user: User) -> TokenResponse:
    """Rinnovo: `user` arriva già verificato da `user_from_token` (FR-AUTH-009)."""
    return _issue_token(settings, user)


# --- Gestione utenti (FR-AUTH-010: riservata all'amministratore) ---


async def create_user(session: AsyncSession, data: UserCreate, *, actor: User | None) -> User:
    user = User(
        username=data.username,
        password_hash=await _hash(data.password.get_secret_value()),
        role=data.role,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Username già in uso", code="username_taken") from exc
    audit.record(
        session,
        "user.create",
        actor_id=actor.id if actor else None,
        target_type="user",
        target_id=user.id,
        details={"role": user.role.value},
    )
    await session.commit()
    await session.refresh(user)
    return user


async def set_role(session: AsyncSession, user: User, role: Role, *, actor: User | None) -> User:
    """Cambio di ruolo dalla riga di comando (FR-AUTH-004); i token già emessi decadono."""
    if user.role is role:
        return user
    user.role = role
    user.token_version += 1
    audit.record(
        session,
        "user.update",
        actor_id=actor.id if actor else None,
        target_type="user",
        target_id=user.id,
        details={"role": role.value},
    )
    await session.commit()
    return user


async def list_users(session: AsyncSession, *, limit: int, offset: int) -> tuple[list[User], int]:
    total = await session.scalar(select(func.count()).select_from(User)) or 0
    rows = await session.scalars(select(User).order_by(User.username).limit(limit).offset(offset))
    return list(rows), total


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("Utente non trovato")
    return user


async def update_user(
    session: AsyncSession, user_id: uuid.UUID, data: UserUpdate, *, actor: User
) -> User:
    user = await get_user(session, user_id)
    changes: dict[str, object] = {}

    if data.role is not None and data.role != user.role:
        if user.id == actor.id and data.role != Role.ADMIN:
            raise ConflictError("Non puoi rimuovere a te stesso il ruolo di amministratore")
        user.role = data.role
        changes["role"] = data.role.value
    if data.is_active is not None and data.is_active != user.is_active:
        if user.id == actor.id and not data.is_active:
            raise ConflictError("Non puoi disabilitare il tuo stesso account")
        user.is_active = data.is_active
        changes["is_active"] = data.is_active
    if data.password is not None:
        user.password_hash = await _hash(data.password.get_secret_value())
        changes["password_reset"] = True

    if changes:
        # Ruolo, disabilitazione o reset: i token emessi prima non valgono più
        user.token_version += 1
        audit.record(
            session,
            "user.update",
            actor_id=actor.id,
            target_type="user",
            target_id=user.id,
            details=changes,
        )
        await session.commit()
        await session.refresh(user)
    return user
