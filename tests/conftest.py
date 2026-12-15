from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from chatbot_aziendale.config import Settings
from chatbot_aziendale.main import create_app
from chatbot_aziendale.storage.local import LocalFileStorage
from tests.fakes import FakeDatabase, FakeLLMClient


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # i test non leggono il .env locale
        app_env="test",
        storage_dir=tmp_path / "storage",
        ollama_model="fake-model",
        jwt_secret="test-secret-che-e-lungo-almeno-32-byte",
        # Molti test fanno login e richieste ravvicinate: i limiti si verificano a parte
        rate_limit_enabled=False,
    )


@pytest.fixture
def make_app(settings: Settings) -> Callable[..., FastAPI]:
    """Crea l'app con risorse finte; i singoli test possono sostituirle."""

    def _make(*, db: object | None = None, llm: object | None = None) -> FastAPI:
        app = create_app(settings)
        app.state.db = db or FakeDatabase()
        app.state.llm = llm or FakeLLMClient()
        app.state.storage = LocalFileStorage(settings.storage_dir)
        return app

    return _make


@pytest.fixture
def client(make_app: Callable[..., FastAPI]) -> Iterator[TestClient]:
    with TestClient(make_app(), raise_server_exceptions=False) as c:
        yield c
