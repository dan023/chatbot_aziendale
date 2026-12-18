"""Implementazioni finte delle interfacce applicative, usate al posto dei servizi reali."""

from __future__ import annotations

import json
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
        relation: str = "compatibili",
    ) -> None:
        self._status = LLMStatus(reachable=reachable, model_available=model_available)
        self.reply = reply
        self.error = error
        self.error_after = error_after
        self.calls: list[tuple[list[ChatTurn], GenerationOptions]] = []
        # Confronti tra note (`options.choices`): registrati a parte, non sono risposte
        self.relation = relation
        self.comparisons: list[tuple[list[ChatTurn], GenerationOptions]] = []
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
        if options.choices:
            self.comparisons.append((messages, options))
            yield json.dumps(self.relation)
            return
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


class _FakeResult:
    def __init__(self, row: tuple[Any, ...]) -> None:
        self._row = row

    def one(self) -> tuple[Any, ...]:
        return self._row

    def scalar(self) -> Any:
        return self._row[0]


class _FakeSession:
    """Risponde solo alle query di monitoraggio (health check)."""

    def __init__(self, db: FakeDatabase) -> None:
        self._db = db

    async def execute(self, statement: Any, *_: Any, **__: Any) -> _FakeResult:
        if self._db.fail:
            raise ConnectionError("db down")
        sql = str(statement)
        if "document_chunks" in sql and not self._db.index_ok:
            raise RuntimeError("indice non disponibile")
        if "worker_heartbeats" in sql:
            return _FakeResult((self._db.workers_alive, 0, 0))
        return _FakeResult((1,))

    async def rollback(self) -> None:
        pass


class FakeDatabase:
    def __init__(
        self, *, fail: bool = False, index_ok: bool = True, workers_alive: int = 1
    ) -> None:
        self.fail = fail
        self.index_ok = index_ok
        self.workers_alive = workers_alive

    async def session(self) -> AsyncIterator[_FakeSession]:
        yield _FakeSession(self)

    async def dispose(self) -> None:
        pass
