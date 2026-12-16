"""Request id + access logging + metrics as pure ASGI middleware.

A pure ASGI middleware (instead of ``BaseHTTPMiddleware``) is used so the same
process can serve WebSockets and so streaming responses are not buffered.
"""

from __future__ import annotations

import logging
import re
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request

from core.config import REQUEST_ID_HEADER
from core.observability import (
    get_request_id,
    record_http_request,
    reset_request_id,
    set_request_id,
)
from middleware.bot_protection import resolve_client_ip

logger = logging.getLogger("uvicorn.error")

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER.lower())
        request_id = incoming if incoming and _VALID_REQUEST_ID.match(incoming) else None
        if not request_id:
            from uuid import uuid4

            request_id = uuid4().hex

        token = set_request_id(request_id)
        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            status_holder["status"] = 500
            raise
        finally:
            duration = time.perf_counter() - started
            method = scope.get("method", "GET")
            path = scope.get("path", "/")
            record_http_request(method, path, status_holder["status"], duration)
            try:
                client_ip = resolve_client_ip(Request(scope))
            except Exception:
                client_ip = "unknown"
            logger.info(
                "http_request",
                extra={
                    "method": method,
                    "path": path,
                    "status": status_holder["status"],
                    "duration_ms": round(duration * 1000, 2),
                    "client_ip": client_ip,
                    "request_id": get_request_id() or request_id,
                },
            )
            reset_request_id(token)
