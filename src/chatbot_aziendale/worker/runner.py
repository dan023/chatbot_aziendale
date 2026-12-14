"""Ciclo del worker di indicizzazione: processo separato dall'API (NFR-PERF-005, NFR-MNT-001)."""

import asyncio
import contextlib
import logging

from chatbot_aziendale.config import Settings
from chatbot_aziendale.db import Database
from chatbot_aziendale.llm.base import LLMClient
from chatbot_aziendale.models.document import DocumentStatus
from chatbot_aziendale.services import indexing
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

    def stop(self) -> None:
        self._stop.set()

    async def run_once(self) -> DocumentStatus | bool | None:
        """Elabora al massimo un documento. Restituisce False se la coda è vuota."""
        async with self.db.sessionmaker() as session:
            job = await indexing.claim_next(session)
        if job is None:
            return False
        return await indexing.process(self.db.sessionmaker, self.storage, self.settings, job)

    async def drain(self) -> int:
        """Elabora tutta la coda (usato dai test e all'avvio)."""
        processed = 0
        while await self.run_once() is not False:
            processed += 1
        return processed

    async def _recover(self) -> None:
        async with self.db.sessionmaker() as session:
            await indexing.recover_stale(session, self.settings)

    async def run_forever(self) -> None:
        logger.info("worker_started")
        warmup = None
        if self.llm is not None and self.settings.worker_warmup_llm:
            # In background: l'indicizzazione non dipende da Ollama
            warmup = asyncio.create_task(self.llm.warmup())

        loop = asyncio.get_running_loop()
        last_recover = 0.0
        while not self._stop.is_set():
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
        logger.info("worker_stopped")
