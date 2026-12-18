"""FR-AI-011, FR-AI-013, AC-016, AC-018: client Ollama configurabile, solo endpoint locale."""

from dataclasses import replace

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


# --- Generazione in streaming (FR-AI-011, FR-AI-014, FR-AI-015) ---

from chatbot_aziendale.llm.base import (  # noqa: E402
    GenerationOptions,
    LLMError,
    LLMModelMissingError,
    LLMTimeoutError,
    LLMUnavailableError,
)

OPTS = GenerationOptions(temperature=0.1, num_ctx=4096, think=False)
MSGS = [{"role": "user", "content": "ciao"}]


def _ndjson(*chunks: dict) -> bytes:
    import json

    return b"".join(json.dumps(c).encode() + b"\n" for c in chunks)


async def _collect(llm: OllamaClient) -> str:
    return "".join([p async for p in llm.chat_stream(MSGS, OPTS)])


async def test_chat_stream_yields_content_and_sends_options(settings) -> None:
    import json

    body = _ndjson(
        {"message": {"role": "assistant", "content": "Le penne "}, "done": False},
        {"message": {"role": "assistant", "content": "costano 1,50 [1]"}, "done": False},
        {"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 9},
    )
    llm, seen = _client(
        settings.model_copy(update={"ollama_model": "qwen3.5:latest", "ollama_keep_alive": "30m"}),
        lambda _req: httpx.Response(200, content=body),
    )
    assert await _collect(llm) == "Le penne costano 1,50 [1]"
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/api/chat"
    assert sent["model"] == "qwen3.5:latest"  # AC-018: dalla configurazione
    assert sent["stream"] is True
    assert sent["think"] is False
    assert sent["keep_alive"] == "30m"
    assert sent["options"] == {"temperature": 0.1, "num_ctx": 4096}
    assert sent["messages"] == MSGS
    assert "format" not in sent
    await llm.aclose()


async def test_choices_constrain_the_reply(settings) -> None:
    import json

    body = _ndjson({"message": {"role": "assistant", "content": '"si"'}, "done": True})
    llm, seen = _client(settings, lambda _req: httpx.Response(200, content=body))
    options = replace(OPTS, choices=("si", "no"))
    assert [p async for p in llm.chat_stream(MSGS, options)] == ['"si"']
    assert json.loads(seen[0].content)["format"] == {"type": "string", "enum": ["si", "no"]}
    assert "choices" not in OPTS.as_dict()
    await llm.aclose()


async def test_chat_stream_ignores_thinking_tokens(settings) -> None:
    body = _ndjson(
        {"message": {"role": "assistant", "content": "", "thinking": "ragiono..."}},
        {"message": {"role": "assistant", "content": "Risposta"}, "done": True},
    )
    llm, _ = _client(settings, lambda _req: httpx.Response(200, content=body))
    assert await _collect(llm) == "Risposta"
    await llm.aclose()


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(404, json={"error": "model not found"}), LLMModelMissingError),
        (httpx.Response(500, json={"error": "boom"}), LLMError),
        (httpx.Response(200, content=b'{"error": "out of memory"}\n'), LLMError),
    ],
)
async def test_chat_stream_errors_are_typed(settings, response, error) -> None:
    llm, _ = _client(settings, lambda _req: response)
    with pytest.raises(error):
        await _collect(llm)
    await llm.aclose()


async def test_chat_stream_unreachable(settings) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    llm, _ = _client(settings, down)
    with pytest.raises(LLMUnavailableError):
        await _collect(llm)
    await llm.aclose()


async def test_chat_stream_timeout_between_chunks(settings) -> None:
    """FR-AI-014: un modello che si blocca a metà risposta produce un errore gestito."""
    import asyncio

    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _ndjson({"message": {"content": "inizio"}, "done": False})
            await asyncio.sleep(5)
            yield _ndjson({"message": {"content": "mai"}, "done": True})

    fast = settings.model_copy(update={"ollama_timeout_s": 0.1, "ollama_load_timeout_s": 1})
    llm, _ = _client(fast, lambda _req: httpx.Response(200, stream=SlowStream()))
    received = []
    with pytest.raises(LLMTimeoutError):
        async for piece in llm.chat_stream(MSGS, OPTS):
            received.append(piece)
    assert received == ["inizio"]
    await llm.aclose()
