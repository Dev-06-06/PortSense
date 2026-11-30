"""Pure ASGI request correlation and structured HTTP access logging middleware."""

from __future__ import annotations

import logging
import time
from uuid import uuid4

from fastapi import Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.infrastructure.observability.audit import extract_client_ip
from app.infrastructure.observability.logging import (
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)


access_logger = logging.getLogger("portsense.access")


class RequestLoggingMiddleware:
    """Assign X-Request-ID and emit scrubbed structured access logs for HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        """Store the wrapped ASGI application."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Bind a correlation ID, measure latency, and emit one structured access log."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        req_headers = Headers(scope=scope)
        request_id = sanitize_request_id(req_headers.get("x-request-id")) or uuid4().hex
        token = set_request_id(request_id)
        scope.setdefault("state", {})["request_id"] = request_id

        request = Request(scope)
        start = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            """Record response status and inject X-Request-ID on response start."""
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                headers = MutableHeaders(scope=message)
                headers["x-request-id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            state_dict = scope.get("state") if isinstance(scope.get("state"), dict) else {}
            current_user = state_dict.get("current_user")
            user_id = None
            if isinstance(current_user, dict):
                uid = current_user.get("_id") or current_user.get("id")
                if uid is not None:
                    user_id = str(uid)

            access_payload = {
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "client_ip": extract_client_ip(request),
                "user_id": user_id,
            }
            access_logger.info(
                "%s %s -> %s (%.2fms)",
                request.method,
                request.url.path,
                status_code,
                duration_ms,
                extra={"http_access": access_payload, "request_id": request_id},
            )
            reset_request_id(token)
