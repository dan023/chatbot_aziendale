"""Configurazione applicativa per ambiente (NFR-MNT-001, FR-AI-011)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from limits import parse as parse_rate_limit
from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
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
    # Primo caricamento del modello in memoria: con qwen3.5 su questa macchina ~90 s
    ollama_load_timeout_s: float = Field(default=180, gt=0)
    ollama_keep_alive: str = "30m"
    # Con il ragionamento attivo la prima parola arriva dopo ~78 s (NFR-PERF-004: 10 s)
    ollama_think: bool = False

    # Worker di indicizzazione (FR-DOC-008, NFR-REL-001)
    worker_poll_interval_s: float = Field(default=2, gt=0)
    worker_stale_after_s: int = Field(default=900, gt=0)
    worker_max_attempts: int = Field(default=3, gt=0)
    worker_warmup_llm: bool = True
    # Battito del worker sul DB: health check e metriche sanno se l'indicizzazione gira
    worker_heartbeat_interval_s: float = Field(default=15, gt=0)
    worker_heartbeat_timeout_s: float = Field(default=60, gt=0)
    chunk_size_chars: int = Field(default=1200, ge=200)
    chunk_overlap_chars: int = Field(default=150, ge=0)
    max_extracted_chars: int = Field(default=5_000_000, gt=0)

    # RAG
    rag_top_k: int = Field(default=6, gt=0)
    rag_min_score: float = Field(default=0.0, ge=0)
    rag_max_context_chars: int = Field(default=12_000, ge=1000)
    # Coppie domanda/risposta precedenti inviate al modello come cronologia
    chat_history_turns: int = Field(default=4, ge=0)
    chat_max_question_chars: int = Field(default=4000, gt=0)

    # Rate limiting (NFR-SEC-006). Sintassi "N/second|minute|hour|day", es. "10/minute".
    # `memory://` vale per un solo processo API; con più processi usare "redis://host:6379".
    rate_limit_enabled: bool = True
    rate_limit_storage_uri: str = "memory://"
    rate_limit_default: str = "300/minute"  # per indirizzo IP, su tutte le API tranne /health
    rate_limit_login: str = "10/minute"  # per indirizzo IP
    rate_limit_upload: str = "20/minute"  # per utente
    rate_limit_chat: str = "10/minute"  # per utente, domande alla chat AI

    # Metriche Prometheus (NFR-MNT-004): accesso con token admin oppure con METRICS_TOKEN
    metrics_enabled: bool = True
    metrics_token: SecretStr | None = None

    @field_validator(
        "rate_limit_default", "rate_limit_login", "rate_limit_upload", "rate_limit_chat"
    )
    @classmethod
    def _check_rate_limit(cls, value: str) -> str:
        try:
            parse_rate_limit(value)
        except ValueError as exc:
            raise ValueError(f"Limite non valido {value!r}: usare ad esempio '10/minute'") from exc
        return value

    @field_validator("metrics_token", mode="before")
    @classmethod
    def _empty_token_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def _check_prod_secrets(self) -> Settings:
        secret = self.jwt_secret.get_secret_value()
        if not secret.strip():
            raise ValueError(
                "JWT_SECRET è vuoto: generane uno con "
                '`python -c "import secrets; print(secrets.token_urlsafe(48))"`'
            )
        if self.app_env == "prod" and (secret == "change-me" or len(secret) < 32):  # noqa: S105
            raise ValueError("In produzione JWT_SECRET deve avere almeno 32 caratteri")
        if self.metrics_token is not None and len(self.metrics_token.get_secret_value()) < 32:
            raise ValueError("METRICS_TOKEN deve avere almeno 32 caratteri")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
