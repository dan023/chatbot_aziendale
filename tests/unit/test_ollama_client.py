"""FR-AI-011, FR-AI-013, AC-016, AC-018: client Ollama configurabile, solo endpoint locale."""

import httpx
import pytest

from chatbot_aziendale.config import Settings
from chatbot_aziendale.llm.ollama import OllamaClient


def _client(settings: Settings, handler) -> tuple[OllamaClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return OllamaClient(settings, transport=httpx.MockTransport(recording)), seen


def _tags(*names: str):
    return lambda _req: httpx.Response(200, json={"models": [{"name": n} for n in names]})


@pytest.mark.parametrize(
    ("configured", "installed", "expected"),
    [
        ("llama3.1:8b", ["llama3.1:8b", "qwen2.5:7b"], True),
        ("llama3.1", ["llama3.1:latest"], True),
        ("llama3.1:8b", ["qwen2.5:7b"], False),
        ("", ["llama3.1:latest"], False),
    ],
)
async def test_model_availability(settings, configured, installed, expected) -> None:
    llm, _ = _client(settings.model_copy(update={"ollama_model": configured}), _tags(*installed))
    status = await llm.status()
    assert status.reachable
    assert status.model_available is expected
    await llm.aclose()


async def test_unreachable_ollama_is_reported_not_raised(settings) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    llm, _ = _client(settings, down)
    status = await llm.status()
    assert not status.reachable and not status.ready
    await llm.aclose()


async def test_only_configured_endpoint_is_contacted(settings) -> None:
    custom = settings.model_copy(update={"ollama_base_url": "http://10.0.0.5:11434"})
    llm, seen = _client(custom, _tags("fake-model:latest"))
    await llm.status()
    assert {r.url.host for r in seen} == {"10.0.0.5"}
    await llm.aclose()


async def test_model_name_comes_from_configuration(settings) -> None:
    llm, _ = _client(settings.model_copy(update={"ollama_model": "mistral:7b"}), _tags())
    assert llm.model == "mistral:7b"
    await llm.aclose()


async def test_warmup_loads_model_without_prompt_or_pull(settings) -> None:
    """SRS §8: il precaricamento non scarica modelli e non genera testo."""
    import json

    llm, seen = _client(
        settings.model_copy(update={"ollama_keep_alive": "45m"}),
        lambda _req: httpx.Response(200, json={"done": True}),
    )
    assert await llm.warmup() is True
    assert [r.url.path for r in seen] == ["/api/generate"]
    body = json.loads(seen[0].content)
    assert body == {"model": "fake-model", "keep_alive": "45m"}
    await llm.aclose()


async def test_warmup_failure_is_not_fatal(settings) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    llm, _ = _client(settings, down)
    assert await llm.warmup() is False
    await llm.aclose()
