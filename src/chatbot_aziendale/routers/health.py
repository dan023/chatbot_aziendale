"""Health check pubblico (FR-API-008, NFR-MNT-004): riporta solo stati, mai dettagli sensibili."""

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from chatbot_aziendale.dependencies import LLMDep, SessionDep, SettingsDep, StorageDep
from chatbot_aziendale.services import monitoring

router = APIRouter(prefix="/health", tags=["health"])

CheckState = Literal["ok", "error"]


class HealthChecks(BaseModel):
    database: CheckState
    storage: CheckState
    index: CheckState
    worker: CheckState
    ollama: CheckState


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "error"]
    checks: HealthChecks


@router.get("", responses={503: {"description": "Database o storage non funzionanti"}})
async def health(
    response: Response,
    session: SessionDep,
    storage: StorageDep,
    llm: LLMDep,
    settings: SettingsDep,
) -> HealthResponse:
    """- `ok`: tutto funziona.
    - `degraded`: documenti consultabili, ma chat AI (`ollama`, `index`) o indicizzazione
      (`worker`: nessun worker attivo) non disponibili.
    - `error` (HTTP 503): database o storage non funzionanti."""
    state = await monitoring.health(session, storage, llm, settings)
    if state.critical_failure:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    checks = {name: "ok" if ok else "error" for name, ok in state.checks.items()}
    return HealthResponse.model_validate({"status": state.status, "checks": checks})


@router.get("/live")
async def live() -> dict[str, str]:
    """Il processo API risponde (senza controllare le dipendenze): per pm2 o un orchestratore."""
    return {"status": "ok"}
