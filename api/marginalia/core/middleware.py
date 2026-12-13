"""Pure ASGI middleware: request ids, security headers, request body limits, and one log line
per request (method, path, status, duration; never the client's IP address or the question)."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from marginalia.core.config import size_label
from marginalia.core.errors import error_body
from marginalia.core.logging import request_id_var

log = logging.getLogger("marginalia.request")

MAX_JSON_BODY_BYTES = 32 * 1024
# Multipart framing around the file: boundaries and part headers.
MULTIPART_OVERHEAD_BYTES = 64 * 1024
UPLOAD_PATH = "/v1/sessions"
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
# Health checks run every few seconds on the host; logging them would drown the rest.
_QUIET_PATHS = frozenset({"/healthz", "/readyz"})


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, production: bool, upload_max_bytes: int) -> None:
        self.app = app
        self.production = production
        self.upload_limit = upload_max_bytes + MULTIPART_OVERHEAD_BYTES
        self.upload_message = f"The file is larger than {size_label(upload_max_bytes)}."

    def _limit_for(self, path: str) -> int:
        return self.upload_limit if path == UPLOAD_PATH else MAX_JSON_BODY_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.decode().lower(): value.decode() for key, value in scope["headers"]}
        given = headers.get("x-request-id", "")
        request_id = given if _REQUEST_ID.match(given) else f"req_{uuid.uuid4().hex[:16]}"
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        path: str = scope["path"]

        try:
            if scope["method"] in ("POST", "PUT", "PATCH"):
                length = headers.get("content-length")
                if length is None and "chunked" in headers.get("transfer-encoding", ""):
                    status = 411
                    await self._reject(
                        send, 411, "length_required", "Send a Content-Length header."
                    )
                    return
                limit = self._limit_for(path)
                if length is not None and (not length.isdigit() or int(length) > limit):
                    status = 413
                    message = (
                        self.upload_message
                        if path == UPLOAD_PATH
                        else "The request body is too large."
                    )
                    await self._reject(send, 413, "payload_too_large", message)
                    return

            async def send_with_headers(message: Message) -> None:
                nonlocal status
                if message["type"] == "http.response.start":
                    status = message["status"]
                    extra = [
                        (b"x-request-id", request_id.encode()),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"x-frame-options", b"DENY"),
                        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    ]
                    if not path.startswith(_DOCS_PATHS):
                        extra.append(
                            (
                                b"content-security-policy",
                                b"default-src 'none'; frame-ancestors 'none'",
                            )
                        )
                    if self.production:
                        extra.append(
                            (b"strict-transport-security", b"max-age=63072000; includeSubDomains")
                        )
                    message["headers"] = list(message.get("headers", [])) + extra
                await send(message)

            await self.app(scope, receive, send_with_headers)
        finally:
            if path not in _QUIET_PATHS:
                log.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": path,
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000),
                    },
                )
            request_id_var.reset(token)

    @staticmethod
    async def _reject(send: Send, status: int, code: str, message: str) -> None:
        body = json.dumps(error_body(code, message)).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
