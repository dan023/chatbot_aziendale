"""Interfaccia del modello linguistico: la UI e le API non dipendono da Ollama direttamente.

Sostituire il modello o il runtime significa scrivere un'altra implementazione di
`LLMClient`, senza toccare servizi, API o frontend (SRS §5.4).
"""

from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from typing import Literal, Protocol, TypedDict


@dataclass(frozen=True)
class LLMStatus:
    reachable: bool
    model_available: bool

    @property
    def ready(self) -> bool:
        return self.reachable and self.model_available


class ChatTurn(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float
    num_ctx: int
    think: bool
    # Se valorizzato, la risposta è una stringa JSON scelta tra queste
    choices: tuple[str, ...] | None = None

    def as_dict(self) -> dict[str, object]:
        """Parametri da salvare con la risposta."""
        return {k: v for k, v in asdict(self).items() if v is not None}


class LLMError(Exception):
    """Errore gestito della generazione (FR-AI-014). `code` arriva al client."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LLMUnavailableError(LLMError):
    def __init__(self, message: str = "Il servizio AI non è raggiungibile") -> None:
        super().__init__("llm_unavailable", message)


class LLMModelMissingError(LLMError):
    def __init__(self, message: str = "Il modello AI configurato non è disponibile") -> None:
        super().__init__("llm_model_missing", message)


class LLMTimeoutError(LLMError):
    def __init__(self, message: str = "Il servizio AI non ha risposto in tempo") -> None:
        super().__init__("llm_timeout", message)


class LLMClient(Protocol):
    @property
    def model(self) -> str: ...

    async def status(self) -> LLMStatus:
        """Verifica che il servizio risponda e che il modello configurato sia installato."""
        ...

    async def warmup(self) -> bool:
        """Carica il modello in memoria senza generare testo. Non scarica mai modelli."""
        ...

    def chat_stream(
        self, messages: list[ChatTurn], options: GenerationOptions
    ) -> AsyncIterator[str]:
        """Genera la risposta un pezzo alla volta. Solleva `LLMError` in caso di problemi."""
        ...

    async def aclose(self) -> None: ...
