"""Gestione utenti, riservata agli amministratori (FR-AUTH-010)."""

import uuid

from fastapi import APIRouter, status

from chatbot_aziendale.dependencies import AdminDep, PaginationDep, SessionDep, SettingsDep
from chatbot_aziendale.schemas.auth import TokenResponse, UserCreate, UserOut, UserUpdate
from chatbot_aziendale.schemas.common import Page
from chatbot_aziendale.services import auth as auth_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("")
async def list_users(session: SessionDep, page: PaginationDep, _: AdminDep) -> Page[UserOut]:
    users, total = await auth_service.list_users(session, limit=page.limit, offset=page.offset)
    return Page(
        items=[UserOut.model_validate(u) for u in users],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, session: SessionDep, admin: AdminDep) -> UserOut:
    user = await auth_service.create_user(session, body, actor=admin)
    return UserOut.model_validate(user)


@router.get("/{user_id}")
async def get_user(user_id: uuid.UUID, session: SessionDep, _: AdminDep) -> UserOut:
    return UserOut.model_validate(await auth_service.get_user(session, user_id))


@router.patch("/{user_id}")
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, session: SessionDep, admin: AdminDep
) -> UserOut:
    """Cambia ruolo, abilita/disabilita o reimposta la password. Invalida i token esistenti."""
    user = await auth_service.update_user(session, user_id, body, actor=admin)
    return UserOut.model_validate(user)


@router.post("/{user_id}/impersonate")
async def impersonate_user(
    user_id: uuid.UUID, session: SessionDep, settings: SettingsDep, admin: AdminDep
) -> TokenResponse:
    """Token per usare l'app con l'account indicato (utente o editor). Il token dell'admin
    resta valido: per tornare indietro il client lo riusa."""
    return await auth_service.impersonate(session, settings, user_id, actor=admin)
