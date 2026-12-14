"""Middleware ASGI che assegna un request ID a ogni richiesta e lo rimanda nell'header."""

import json
import logging
import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from chatbot_aziendale.core.logging import request_id_var

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("chatbot_aziendale.access")

# Risposte che Starlette invia direttamente in testo semplice, senza passare dagli
# exception handler (es. limite `max_body_size`): le riportiamo al formato FR-API-004.
_PLAIN_ERRORS = {413: ("payload_too_large", "La richiesta supera la dimensione massima consentita")}


def _is_json(headers: list[tuple[bytes, bytes]]) -> bool:
    return any(k.lower() == b"content-type" and b"json" in v for k, v in headers)


async def _send_json_error(
    send: Send, status: int, headers: list[tuple[bytes, bytes]], request_id: str
) -> None:
    code, message = _PLAIN_ERRORS[status]
    body = json.dumps(
        {"error": {"code": code, "message": message, "request_id": request_id}},
        ensure_ascii=False,
    ).encode()
    kept = [(k, v) for k, v in headers if k.lower() not in {b"content-type", b"content-length"}]
    kept += [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": kept})
    await send({"type": "http.response.body", "body": body, "more_body": False})


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.lower().encode(), b"").decode()
        # L'ID del client è accettato solo se ha un formato sicuro (evita log injection)
        request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex
        request_id_var.set(request_id)
        scope.setdefault("state", {})["request_id"] = request_id

        status_code = 500
        start = time.perf_counter()
        rewriting = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, rewriting
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                if status_code in _PLAIN_ERRORS and not _is_json(headers):
                    rewriting = True
                    await _send_json_error(send, status_code, headers, request_id)
                    return
                message["headers"] = headers
            elif rewriting:
                return  # il corpo testuale originale viene scartato
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
