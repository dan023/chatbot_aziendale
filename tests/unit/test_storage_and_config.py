"""NFR-SEC-009 (storage), configurazione per ambiente, log senza dati sensibili."""

import json
import logging
import stat
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.logging import JsonFormatter, request_id_var
from chatbot_aziendale.storage.local import LocalFileStorage


async def _chunks(*parts: bytes):
    for p in parts:
        yield p


async def test_storage_saves_with_internal_name_and_private_permissions(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "s")
    storage.ensure_root()
    key = await storage.save(_chunks(b"ciao ", b"mondo"))

    uuid.UUID(key)  # nome interno non derivato dal nome utente
    path = storage.open_path(key)
    assert path.read_bytes() == b"ciao mondo"
    assert path.is_relative_to(storage.root)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    await storage.delete(key)
    assert not path.exists()


@pytest.mark.parametrize("key", ["../../etc/passwd", "documento.pdf", ""])
def test_storage_rejects_non_internal_keys(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError):
        LocalFileStorage(tmp_path).open_path(key)


def test_storage_writable_check(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "missing")
    assert not storage.is_writable()
    storage.ensure_root()
    assert storage.is_writable()


def test_prod_requires_real_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="prod")
    Settings(_env_file=None, app_env="prod", jwt_secret="x" * 48)


@pytest.mark.parametrize("env", ["dev", "test", "prod"])
def test_empty_jwt_secret_rejected_everywhere(env: str) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, app_env=env, jwt_secret="  ")


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-018: cambiare il modello è solo configurazione."""
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:7b")
    monkeypatch.setenv("MAX_UPLOAD_MB", "10")
    s = Settings(_env_file=None)
    assert s.ollama_model == "qwen2.5:7b"
    assert s.max_upload_bytes == 10 * 1024 * 1024


def test_secret_is_not_printed() -> None:
    s = Settings(_env_file=None, jwt_secret="super-secret-value")
    assert "super-secret-value" not in repr(s)


def test_json_log_contains_required_fields() -> None:
    token = request_id_var.set("req-1")
    try:
        record = logging.LogRecord("chatbot.test", logging.INFO, __file__, 1, "evento", None, None)
        record.duration_ms = 12
        out = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert out["level"] == "INFO"
    assert out["component"] == "chatbot.test"
    assert out["request_id"] == "req-1"
    assert out["duration_ms"] == 12
    assert "ts" in out
