"""Autenticazione locale su database (FR-AUTH-008, FR-AUTH-009)."""

from fastapi import APIRouter

from chatbot_aziendale.dependencies import (
    CurrentUserDep,
    LoginRateLimit,
    SessionDep,
    SettingsDep,
)
from chatbot_aziendale.schemas.auth import LoginRequest, TokenResponse, UserOut
from chatbot_aziendale.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    dependencies=[LoginRateLimit],
    responses={
        401: {"description": "Credenziali non valide"},
        429: {"description": "Troppi tentativi"},
    },
)
async def login(body: LoginRequest, session: SessionDep, settings: SettingsDep) -> TokenResponse:
    """Verifica le credenziali sul database e rilascia un token con durata configurabile."""
    return await auth_service.login(
        session, settings, body.username, body.password.get_secret_value()
    )


@router.post("/refresh")
async def refresh(user: CurrentUserDep, settings: SettingsDep) -> TokenResponse:
    """Rinnova il token se l'account è ancora attivo e valido."""
    return auth_service.refresh(settings, user)


@router.get("/me")
async def me(user: CurrentUserDep) -> UserOut:
    return UserOut.model_validate(user)
