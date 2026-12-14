"""Interfaccia del modello linguistico: la UI e le API non dipendono da Ollama direttamente."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMStatus:
    reachable: bool
    model_available: bool

    @property
    def ready(self) -> bool:
        return self.reachable and self.model_available


class LLMClient(Protocol):
    @property
    def model(self) -> str: ...

    async def status(self) -> LLMStatus:
        """Verifica che il servizio risponda e che il modello configurato sia installato."""
        ...

    async def warmup(self) -> bool:
        """Carica il modello in memoria senza generare testo. Non scarica mai modelli."""
        ...

    async def aclose(self) -> None: ...
