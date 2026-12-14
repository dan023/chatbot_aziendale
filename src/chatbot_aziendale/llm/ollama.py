"""Client per le API HTTP locali di Ollama.

Contatta esclusivamente `OLLAMA_BASE_URL` (AC-016). Non scarica mai modelli: il `pull`
è un'attività amministrativa (SRS §8).
"""

import logging

import httpx

from chatbot_aziendale.config import Settings
from chatbot_aziendale.llm.base import LLMStatus

logger = logging.getLogger(__name__)

_STATUS_TIMEOUT_S = 3.0


class OllamaClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._model = settings.ollama_model
        self._http = httpx.AsyncClient(
            base_url=str(settings.ollama_base_url),
            timeout=settings.ollama_timeout_s,
            transport=transport,
        )

    @property
    def model(self) -> str:
        return self._model

    async def status(self) -> LLMStatus:
        try:
            resp = await self._http.get("/api/tags", timeout=_STATUS_TIMEOUT_S)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("ollama_unreachable", extra={"error": type(exc).__name__})
            return LLMStatus(reachable=False, model_available=False)

        names = {m.get("name") for m in resp.json().get("models", [])}
        # "llama3.1" equivale a "llama3.1:latest"
        wanted = {self._model, f"{self._model}:latest"} if ":" not in self._model else {self._model}
        available = bool(self._model) and not names.isdisjoint(wanted)
        if not available:
            logger.warning("ollama_model_missing", extra={"model": self._model})
        return LLMStatus(reachable=True, model_available=available)

    async def aclose(self) -> None:
        await self._http.aclose()
