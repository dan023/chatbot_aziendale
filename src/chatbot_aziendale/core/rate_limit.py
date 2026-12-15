"""Rate limiting configurabile (NFR-SEC-006), in particolare per login, upload e chat AI.

Usa direttamente `limits` (la libreria su cui si basa slowapi) tramite dipendenze FastAPI:
così i limiti per utente si calcolano dopo l'autenticazione e gli endpoint non devono
ricevere `request` come parametro. Finestra mobile: niente raffiche a cavallo dei minuti.
"""

import math
import time
from collections.abc import Callable
from typing import Literal

from limits import RateLimitItem, parse
from limits.aio.strategies import MovingWindowRateLimiter
from limits.storage import storage_from_string

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.errors import RateLimitedError

Scope = Literal["default", "login", "upload", "chat"]
SCOPES: tuple[Scope, ...] = ("default", "login", "upload", "chat")


class RateLimiter:
    def __init__(self, settings: Settings, on_limited: Callable[[Scope], None] | None = None):
        self.enabled = settings.rate_limit_enabled
        uri = settings.rate_limit_storage_uri
        storage = storage_from_string(uri if uri.startswith("async+") else f"async+{uri}")
        self._limiter = MovingWindowRateLimiter(storage)  # type: ignore[arg-type]
        self._items: dict[Scope, RateLimitItem] = {
            scope: parse(getattr(settings, f"rate_limit_{scope}")) for scope in SCOPES
        }
        self._on_limited = on_limited

    async def check(self, scope: Scope, key: str) -> None:
        """Conta la richiesta; oltre il limite solleva `RateLimitedError` (HTTP 429)."""
        if not self.enabled:
            return
        item = self._items[scope]
        if await self._limiter.hit(item, scope, key):
            return
        stats = await self._limiter.get_window_stats(item, scope, key)
        if self._on_limited is not None:
            self._on_limited(scope)
        raise RateLimitedError(max(1, math.ceil(stats.reset_time - time.time())))
