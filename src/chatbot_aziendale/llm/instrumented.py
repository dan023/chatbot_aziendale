"""`LLMClient` che misura e registra ogni generazione (NFR-MNT-004, NFR-MNT-006).

Avvolge qualunque implementazione (Ollama o i fake dei test): servizi e router non
cambiano. Nei log finiscono modello, tempi, esito e dimensioni; mai il testo del prompt,
dei documenti o della risposta (NFR-SEC-005). Il request ID è aggiunto dal formatter,
così la chiamata al modello si collega alla richiesta HTTP che l'ha generata.
"""

import logging
import time
from collections.abc import AsyncIterator

from chatbot_aziendale.core.metrics import Metrics
from chatbot_aziendale.llm.base import ChatTurn, GenerationOptions, LLMClient, LLMError, LLMStatus

logger = logging.getLogger("chatbot_aziendale.llm")


class InstrumentedLLMClient:
    def __init__(self, inner: LLMClient, metrics: Metrics) -> None:
        self.inner = inner
        self._metrics = metrics

    @property
    def model(self) -> str:
        return self.inner.model

    async def status(self) -> LLMStatus:
        return await self.inner.status()

    async def warmup(self) -> bool:
        return await self.inner.warmup()

    async def chat_stream(
        self, messages: list[ChatTurn], options: GenerationOptions
    ) -> AsyncIterator[str]:
        start = time.perf_counter()
        first_token_s: float | None = None
        answer_chars = 0
        outcome = "interrupted"  # client disconnesso o generazione annullata
        try:
            async for piece in self.inner.chat_stream(messages, options):
                if first_token_s is None:
                    first_token_s = time.perf_counter() - start
                    self._metrics.llm_first_token.observe(first_token_s)
                answer_chars += len(piece)
                yield piece
            outcome = "complete"
        except LLMError as exc:
            outcome = exc.code
            raise
        finally:
            duration_s = time.perf_counter() - start
            self._metrics.llm_requests.labels(outcome).inc()
            self._metrics.llm_duration.observe(duration_s)
            log = logger.info if outcome == "complete" else logger.warning
            log(
                "llm_call",
                extra={
                    "model": self.inner.model,
                    "outcome": outcome,
                    "first_token_ms": (
                        round(first_token_s * 1000) if first_token_s is not None else None
                    ),
                    "duration_ms": round(duration_s * 1000),
                    "prompt_messages": len(messages),
                    "prompt_chars": sum(len(m["content"]) for m in messages),
                    "answer_chars": answer_chars,
                    "temperature": options.temperature,
                    "num_ctx": options.num_ctx,
                    "think": options.think,
                },
            )

    async def aclose(self) -> None:
        await self.inner.aclose()
