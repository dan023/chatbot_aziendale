"""Health check pubblico (FR-API-008, NFR-MNT-004): riporta solo stati, mai dettagli sensibili."""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from chatbot_aziendale.dependencies import LLMDep, SessionDep, StorageDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

CheckState = Literal["ok", "error"]


class HealthChecks(BaseModel):
    database: CheckState
    storage: CheckState
    ollama: CheckState


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "error"]
    checks: HealthChecks


async def _check_database(session: SessionDep) -> CheckState:
    try:
        async with asyncio.timeout(3):
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("health_database_failed", extra={"error": type(exc).__name__})
        return "error"
    return "ok"


@router.get("")
async def health(
    response: Response, session: SessionDep, storage: StorageDep, llm: LLMDep
) -> HealthResponse:
    """`ok`: tutto funziona. `degraded`: API usabili ma chat AI non disponibile.
    `error` (HTTP 503): database o storage non funzionanti."""
    checks = HealthChecks(
        database=await _check_database(session),
        storage="ok" if storage.is_writable() else "error",
        ollama="ok" if (await llm.status()).ready else "error",
    )
    if checks.database == "error" or checks.storage == "error":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        overall = "error"
    elif checks.ollama == "error":
        overall = "degraded"
    else:
        overall = "ok"
    return HealthResponse(status=overall, checks=checks)
