"""Avvio del worker: `uv run python -m chatbot_aziendale.worker` (gestito da pm2)."""

import asyncio
import signal

from chatbot_aziendale.config import get_settings
from chatbot_aziendale.core.logging import configure_logging
from chatbot_aziendale.db import Database
from chatbot_aziendale.llm.ollama import OllamaClient
from chatbot_aziendale.storage.local import LocalFileStorage
from chatbot_aziendale.worker.runner import IndexingWorker


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    db = Database(settings)
    llm = OllamaClient(settings)
    storage = LocalFileStorage(settings.storage_dir)
    worker = IndexingWorker(settings, db, storage, llm)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):  # pm2 stop/restart: chiusura pulita
        loop.add_signal_handler(sig, worker.stop)
    try:
        await worker.run_forever()
    finally:
        await llm.aclose()
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(main())
