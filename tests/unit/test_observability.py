"""Rate limiting, metriche e log delle chiamate al modello.

NFR-SEC-006, NFR-MNT-003, NFR-MNT-004, NFR-MNT-006, NFR-SEC-005.
"""

import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.errors import RateLimitedError
from chatbot_aziendale.core.metrics import Metrics
from chatbot_aziendale.core.rate_limit import RateLimiter
from chatbot_aziendale.llm.base import GenerationOptions, LLMTimeoutError
from chatbot_aziendale.llm.instrumented import InstrumentedLLMClient
from tests.fakes import FakeLLMClient

METRICS = "/api/v1/metrics"
METRICS_TOKEN = "token-per-prometheus-lungo-almeno-32-caratteri"
OPTIONS = GenerationOptions(temperature=0.1, num_ctx=2048, think=False)
SECRET_PROMPT = "testo riservato del documento"


def _sample(metrics: Metrics, name: str, **labels: str) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


# --- Rate limiting (NFR-SEC-006) ---


async def test_rate_limiter_blocks_after_limit_with_retry_after(settings: Settings) -> None:
    limited: list[str] = []
    limiter = RateLimiter(
        settings.model_copy(update={"rate_limit_enabled": True, "rate_limit_chat": "2/minute"}),
        on_limited=limited.append,
    )
    await limiter.check("chat", "utente-1")
    await limiter.check("chat", "utente-1")
    with pytest.raises(RateLimitedError) as exc:
        await limiter.check("chat", "utente-1")
    assert exc.value.status_code == 429
    assert 1 <= int(exc.value.headers["Retry-After"]) <= 60
    assert limited == ["chat"]


async def test_rate_limits_are_per_key_and_per_scope(settings: Settings) -> None:
    limiter = RateLimiter(
        settings.model_copy(
            update={
                "rate_limit_enabled": True,
                "rate_limit_chat": "1/minute",
                "rate_limit_upload": "1/minute",
            }
        )
    )
    await limiter.check("chat", "utente-1")
    await limiter.check("chat", "utente-2")  # un altro utente ha il suo contatore
    await limiter.check("upload", "utente-1")  # un'altra operazione pure
    with pytest.raises(RateLimitedError):
        await limiter.check("chat", "utente-1")


async def test_rate_limiter_can_be_disabled(settings: Settings) -> None:
    limiter = RateLimiter(settings.model_copy(update={"rate_limit_chat": "1/minute"}))
    for _ in range(5):
        await limiter.check("chat", "utente-1")


def test_default_limit_applies_to_api_but_not_to_health(make_app, settings: Settings) -> None:
    settings.rate_limit_enabled = True
    settings.rate_limit_default = "3/minute"
    with TestClient(make_app()) as c:
        statuses = [c.get("/api/v1/auth/me").status_code for _ in range(4)]
        assert statuses == [401, 401, 401, 429]
        limited = c.get("/api/v1/auth/me")
        assert limited.headers["Retry-After"]
        error = limited.json()["error"]
        assert error["code"] == "rate_limited"
        assert error["request_id"] == limited.headers["X-Request-ID"]
        # I sistemi di monitoraggio non vengono limitati
        assert all(c.get("/api/v1/health").status_code == 200 for _ in range(5))


@pytest.mark.parametrize("value", ["", "tante", "10/fortnight"])
def test_invalid_rate_limit_is_rejected_at_startup(value: str) -> None:
    with pytest.raises(ValidationError, match="Limite non valido"):
        Settings(_env_file=None, rate_limit_chat=value)


def test_short_metrics_token_is_rejected() -> None:
    with pytest.raises(ValidationError, match="METRICS_TOKEN"):
        Settings(_env_file=None, metrics_token="corto")
    assert Settings(_env_file=None, metrics_token="").metrics_token is None


# --- Chiamate al modello (NFR-MNT-006) ---


async def test_llm_call_is_measured_and_logged_without_content(caplog) -> None:
    metrics = Metrics()
    llm = InstrumentedLLMClient(FakeLLMClient(reply="Risposta finale"), metrics)
    messages = [{"role": "user", "content": SECRET_PROMPT}]
    with caplog.at_level(logging.INFO, logger="chatbot_aziendale.llm"):
        pieces = [p async for p in llm.chat_stream(messages, OPTIONS)]  # type: ignore[arg-type]

    assert "".join(pieces) == "Risposta finale"
    assert _sample(metrics, "chatbot_llm_requests_total", outcome="complete") == 1
    assert _sample(metrics, "chatbot_llm_first_token_seconds_count") == 1
    assert _sample(metrics, "chatbot_llm_generation_seconds_count") == 1

    (record,) = [r for r in caplog.records if r.getMessage() == "llm_call"]
    assert record.model == "fake-model"
    assert record.outcome == "complete"
    assert record.prompt_chars == len(SECRET_PROMPT)
    assert record.answer_chars == len("Risposta finale")
    assert isinstance(record.first_token_ms, int)
    # Mai il testo del prompt o della risposta nei log (NFR-SEC-005)
    for value in record.__dict__.values():
        assert SECRET_PROMPT not in str(value)
        assert "Risposta finale" not in str(value)


async def test_llm_error_is_counted_with_its_code() -> None:
    metrics = Metrics()
    llm = InstrumentedLLMClient(FakeLLMClient(error=LLMTimeoutError()), metrics)
    with pytest.raises(LLMTimeoutError):
        async for _ in llm.chat_stream([{"role": "user", "content": "x"}], OPTIONS):
            pass
    assert _sample(metrics, "chatbot_llm_requests_total", outcome="llm_timeout") == 1
    # Nessuna parola generata: nessuna misura della prima parola
    assert _sample(metrics, "chatbot_llm_first_token_seconds_count") == 0


async def test_llm_generation_closed_early_counts_as_interrupted() -> None:
    metrics = Metrics()
    llm = InstrumentedLLMClient(FakeLLMClient(reply="una due tre"), metrics)
    stream = llm.chat_stream([{"role": "user", "content": "x"}], OPTIONS)
    await anext(stream)
    await stream.aclose()  # client disconnesso
    assert _sample(metrics, "chatbot_llm_requests_total", outcome="interrupted") == 1


def test_app_wraps_the_llm_client(make_app) -> None:
    fake = FakeLLMClient()
    app = make_app(llm=fake)
    with TestClient(app):
        assert isinstance(app.state.llm, InstrumentedLLMClient)
        assert app.state.llm.inner is fake
    assert fake.closed


# --- Endpoint /metrics (NFR-MNT-004) ---


def test_metrics_require_authentication(client: TestClient) -> None:
    resp = client.get(METRICS)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "not_authenticated"


def test_metrics_reject_wrong_token(make_app, settings: Settings) -> None:
    settings.metrics_token = SecretStr(METRICS_TOKEN)
    with TestClient(make_app()) as c:
        resp = c.get(METRICS, headers={"Authorization": "Bearer token-sbagliato"})
    assert resp.status_code == 401


def test_metrics_with_token_expose_prometheus_text(make_app, settings: Settings) -> None:
    settings.metrics_token = SecretStr(METRICS_TOKEN)
    with TestClient(make_app()) as c:
        c.get("/api/v1/health")
        resp = c.get(METRICS, headers={"Authorization": f"Bearer {METRICS_TOKEN}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    body = resp.text
    for component in ("database", "storage", "index", "worker", "ollama"):
        assert f'chatbot_component_up{{component="{component}"}} 1.0' in body
    # Percorso registrato come modello della rotta, non come URL effettivo
    assert 'route="/api/v1/health"' in body
    assert "chatbot_storage_free_bytes" in body
    # Nessun segreto o dettaglio di configurazione
    for leaked in (METRICS_TOKEN, "fake-model", "postgresql", str(settings.storage_dir)):
        assert leaked not in body


def test_unmatched_paths_share_one_label(make_app, settings: Settings) -> None:
    settings.metrics_token = SecretStr(METRICS_TOKEN)
    app = make_app()
    with TestClient(app) as c:
        for n in range(3):
            c.get(f"/api/v1/non-esiste-{n}")
    metrics: Metrics = app.state.metrics
    labels = {"method": "GET", "route": "unmatched", "status": "404"}
    assert _sample(metrics, "chatbot_http_requests_total", **labels) == 3


def test_metrics_can_be_disabled(make_app, settings: Settings) -> None:
    settings.metrics_enabled = False
    settings.metrics_token = SecretStr(METRICS_TOKEN)
    with TestClient(make_app()) as c:
        resp = c.get(METRICS, headers={"Authorization": f"Bearer {METRICS_TOKEN}"})
    assert resp.status_code == 404
