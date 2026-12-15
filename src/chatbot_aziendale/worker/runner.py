"""Ciclo del worker di indicizzazione: processo separato dall'API (NFR-PERF-005, NFR-MNT-001)."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.logging import request_id_var
from chatbot_aziendale.db import Database
from chatbot_aziendale.llm.base import LLMClient
from chatbot_aziendale.models.document import DocumentStatus
from chatbot_aziendale.services import indexing, monitoring
from chatbot_aziendale.storage.local import LocalFileStorage

logger = logging.getLogger("chatbot_aziendale.worker")

_STALE_CHECK_EVERY_S = 60


class IndexingWorker:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        storage: LocalFileStorage,
        llm: LLMClient | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.storage = storage
        self.llm = llm
        self._stop = asyncio.Event()
        self.worker_id, self._hostname, self._pid = monitoring.worker_identity()
        self.jobs_done = 0
        self.jobs_failed = 0

    def stop(self) -> None:
        self._stop.set()

    async def run_once(self) -> DocumentStatus | bool | None:
        """Elabora al massimo un documento. Restituisce False se la coda è vuota."""
        async with self.db.sessionmaker() as session:
            job = await indexing.claim_next(session)
        if job is None:
            return False
        # Correlation ID del job (NFR-MNT-003, AC-011): tutti i log di questa
        # elaborazione si ritrovano con lo stesso valore di `request_id`.
        token = request_id_var.set(f"index-{job.document_id.hex[:12]}-{job.attempt}")
        try:
            result = await indexing.process(self.db.sessionmaker, self.storage, self.settings, job)
        finally:
            request_id_var.reset(token)
        if result is DocumentStatus.READY:
            self.jobs_done += 1
        elif result is DocumentStatus.ERROR:
            self.jobs_failed += 1
        return result

    async def drain(self) -> int:
        """Elabora tutta la coda (usato dai test e all'avvio)."""
        processed = 0
        while await self.run_once() is not False:
            processed += 1
        return processed

    async def _recover(self) -> None:
        async with self.db.sessionmaker() as session:
            await indexing.recover_stale(session, self.settings)

    async def heartbeat(self) -> None:
        async with self.db.sessionmaker() as session:
            await monitoring.beat(
                session, self.worker_id, self._hostname, self._pid, self.jobs_done, self.jobs_failed
            )

    async def _try(self, name: str, action: Callable[[], Awaitable[None]]) -> None:
        try:
            await action()
        except Exception as exc:
            logger.warning(f"worker_{name}_failed", extra={"error": type(exc).__name__})

    async def _forget_dead_workers(self) -> None:
        async with self.db.sessionmaker() as session:
            await monitoring.forget_dead_workers(session)

    async def _forget_self(self) -> None:
        async with self.db.sessionmaker() as session:
            await monitoring.forget_worker(session, self.worker_id)

    async def run_forever(self) -> None:
        logger.info("worker_started", extra={"worker_id": self.worker_id})
        await self._try("cleanup", self._forget_dead_workers)
        warmup = None
        if self.llm is not None and self.settings.worker_warmup_llm:
            # In background: l'indicizzazione non dipende da Ollama
            warmup = asyncio.create_task(self.llm.warmup())

        loop = asyncio.get_running_loop()
        last_recover = 0.0
        last_beat = -self.settings.worker_heartbeat_interval_s
        while not self._stop.is_set():
            # Il battito non deve fermare l'indicizzazione (e viceversa)
            if loop.time() - last_beat >= self.settings.worker_heartbeat_interval_s:
                await self._try("heartbeat", self.heartbeat)
                last_beat = loop.time()
            try:
                if loop.time() - last_recover >= _STALE_CHECK_EVERY_S:
                    await self._recover()
                    last_recover = loop.time()
                if await self.run_once() is not False:
                    continue  # coda non vuota: si prosegue subito
            except Exception:
                # DB momentaneamente irraggiungibile, ecc.: si riprova al giro successivo
                logger.exception("worker_iteration_failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.settings.worker_poll_interval_s
                )

        if warmup is not None and not warmup.done():
            warmup.cancel()
        # Chiusura pulita: l'health check vede subito che il worker non c'è più
        await self._try("unregister", self._forget_self)
        logger.info(
            "worker_stopped",
            extra={"jobs_done": self.jobs_done, "jobs_failed": self.jobs_failed},
        )
