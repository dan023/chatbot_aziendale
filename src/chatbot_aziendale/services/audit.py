"""Scrittura del registro di audit (FR-AUTH-005)."""

import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from chatbot_aziendale.core.logging import request_id_var
from chatbot_aziendale.models.audit import AuditLog

logger = logging.getLogger("chatbot_aziendale.audit")


def record(
    session: AsyncSession,
    action: str,
    *,
    actor_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Aggiunge una voce alla sessione: viene salvata con il commit dell'operazione."""
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        request_id=request_id_var.get(),
        details=details,
    )
    session.add(entry)
    logger.info(
        action,
        extra={
            "actor_id": str(actor_id) if actor_id else None,
            "target_type": target_type,
            "target_id": entry.target_id,
        },
    )
