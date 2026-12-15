"""Configurazione applicativa per ambiente (NFR-MNT-001, FR-AI-011)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    docs_enabled: bool = True
    cors_origins: list[str] = ["http://localhost:5173"]

    # Database
    database_url: str = "postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot"
    database_echo: bool = False

    # Auth (FR-AUTH-003, FR-AUTH-008)
    jwt_secret: SecretStr = SecretStr("change-me")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, gt=0)

    # Storage (NFR-SEC-009): fuori dalle directory pubbliche
    storage_dir: Path = Path("./storage")
    max_upload_mb: int = Field(default=50, gt=0)

    # Paginazione (FR-API-005)
    page_default_limit: int = Field(default=20, gt=0)
    page_max_limit: int = Field(default=100, gt=0)

    # Ollama (FR-AI-011): il modello non va mai scritto nel codice
    ollama_base_url: HttpUrl = HttpUrl("http://localhost:11434")
    ollama_model: str = ""
    ollama_temperature: float = Field(default=0.1, ge=0, le=2)
    ollama_num_ctx: int = Field(default=8192, gt=0)
    ollama_timeout_s: float = Field(default=60, gt=0)

    # RAG
    rag_top_k: int = Field(default=6, gt=0)
    rag_min_score: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def _check_prod_secrets(self) -> Settings:
        secret = self.jwt_secret.get_secret_value()
        if self.app_env == "prod" and (secret == "change-me" or len(secret) < 32):  # noqa: S105
            raise ValueError("In produzione JWT_SECRET deve avere almeno 32 caratteri")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
