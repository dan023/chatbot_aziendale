"""Implementazioni finte delle interfacce applicative, usate al posto dei servizi reali."""

from collections.abc import AsyncIterator
from typing import Any

from chatbot_aziendale.llm.base import LLMStatus


class FakeLLMClient:
    """Sostituisce Ollama nei test: nessuna chiamata di rete."""

    def __init__(self, *, reachable: bool = True, model_available: bool = True) -> None:
        self._status = LLMStatus(reachable=reachable, model_available=model_available)
        self.closed = False

    @property
    def model(self) -> str:
        return "fake-model"

    async def status(self) -> LLMStatus:
        return self._status

    async def warmup(self) -> bool:
        self.warmed_up = True
        return self._status.ready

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
