"""Punto di ingresso dell'API: `uv run fastapi dev` (entrypoint in pyproject.toml)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chatbot_aziendale.config import Settings, get_settings
from chatbot_aziendale.core.errors import register_error_handlers
from chatbot_aziendale.core.logging import configure_logging
from chatbot_aziendale.core.metrics import Metrics
from chatbot_aziendale.core.middleware import REQUEST_ID_HEADER, RequestIdMiddleware
from chatbot_aziendale.core.rate_limit import RateLimiter
from chatbot_aziendale.db import Database
from chatbot_aziendale.llm.instrumented import InstrumentedLLMClient
from chatbot_aziendale.llm.ollama import OllamaClient
from chatbot_aziendale.routers import api_router
from chatbot_aziendale.storage.local import LocalFileStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    metrics = Metrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # I test possono pre-impostare risorse finte su app.state prima dell'avvio
        if not hasattr(app.state, "db"):
            app.state.db = Database(settings)
        if not hasattr(app.state, "llm"):
            app.state.llm = OllamaClient(settings)
        # Tempi ed esiti di ogni generazione, anche con i client finti dei test
        app.state.llm = InstrumentedLLMClient(app.state.llm, metrics)
        if not hasattr(app.state, "storage"):
            app.state.storage = LocalFileStorage(settings.storage_dir)
        app.state.storage.ensure_root()
        try:
            yield
        finally:
            await app.state.llm.aclose()
            await app.state.db.dispose()

    docs = settings.docs_enabled
    app = FastAPI(
        title="Chatbot Aziendale",
        description="Gestione documentale e chat AI su modello locale (Ollama)",
        version="0.1.0",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json" if docs else None,
        docs_url="/api/v1/docs" if docs else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.metrics = metrics
    app.state.rate_limiter = RateLimiter(
        settings, on_limited=lambda scope: metrics.rate_limited.labels(scope).inc()
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Aggiunto per ultimo = più esterno: il request ID copre anche CORS
    app.add_middleware(RequestIdMiddleware, metrics=metrics)

    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
