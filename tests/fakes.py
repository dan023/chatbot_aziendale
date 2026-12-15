"""Implementazioni finte delle interfacce applicative, usate al posto dei servizi reali."""

from collections.abc import AsyncIterator
from typing import Any

from chatbot_aziendale.llm.base import ChatTurn, GenerationOptions, LLMError, LLMStatus


class FakeLLMClient:
    """Sostituisce Ollama nei test: nessuna chiamata di rete.

    `reply` viene restituita a pezzi; con `error` la generazione fallisce dopo
    `error_after` pezzi. Ogni chiamata a `chat_stream` è registrata in `calls`.
    """

    def __init__(
        self,
        *,
        reachable: bool = True,
        model_available: bool = True,
        reply: str = "Risposta di prova [1]",
        error: LLMError | None = None,
        error_after: int = 0,
    ) -> None:
        self._status = LLMStatus(reachable=reachable, model_available=model_available)
        self.reply = reply
        self.error = error
        self.error_after = error_after
        self.calls: list[tuple[list[ChatTurn], GenerationOptions]] = []
        self.closed = False
        self.warmed_up = False

    @property
    def model(self) -> str:
        return "fake-model"

    async def status(self) -> LLMStatus:
        return self._status

    async def warmup(self) -> bool:
        self.warmed_up = True
        return self._status.ready

    async def chat_stream(
        self, messages: list[ChatTurn], options: GenerationOptions
    ) -> AsyncIterator[str]:
        self.calls.append((messages, options))
        pieces = [w + " " for w in self.reply.split(" ")]
        pieces[-1] = pieces[-1].rstrip()
        for i, piece in enumerate(pieces):
            if self.error is not None and i == self.error_after:
                raise self.error
            yield piece
        if self.error is not None and self.error_after >= len(pieces):
            raise self.error

    async def aclose(self) -> None:
        self.closed = True


class _FakeSession:
    def __init__(self, fail: bool) -> None:
        self._fail = fail

    async def execute(self, *_: Any, **__: Any) -> None:
        if self._fail:
            raise ConnectionError("db down")


class FakeDatabase:
    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail

    async def session(self) -> AsyncIterator[_FakeSession]:
        yield _FakeSession(self._fail)

    async def dispose(self) -> None:
        pass
