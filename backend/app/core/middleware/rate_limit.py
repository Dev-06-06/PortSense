"""Pure ASGI sliding-window rate-limiting middleware for API endpoints."""

from __future__ import annotations

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions.http_exceptions import build_error_payload
from app.core.security.rate_limit import (
    build_rate_limit_headers,
    evaluate_request_rate_limit,
)
from app.infrastructure.observability.logging import get_request_id


class RateLimitMiddleware:
    """Enforce tiered sliding-window rate limits across API endpoints."""

    def __init__(self, app: ASGIApp) -> None:
        """Store the wrapped ASGI application."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Check request quota before downstream execution and attach X-RateLimit headers."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET").upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        decision = evaluate_request_rate_limit(request)
        if decision is None:
            await self.app(scope, receive, send)
            return

        rl_headers = build_rate_limit_headers(decision)
        if not decision.allowed:
            request_id = getattr(request.state, "request_id", None) or get_request_id()
            payload = build_error_payload(
                code="rate_limit_exceeded",
                message="Too many requests. Please try again later.",
                request_id=request_id,
            )
            payload["error"]["retry_after"] = decision.retry_after
            response = JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content=payload,
                headers=rl_headers,
            )
            await response(scope, receive, send)
            return

        async def send_with_rate_limit_headers(message: Message) -> None:
            """Attach X-RateLimit-* headers to successful and error HTTP responses."""
            if message.get("type") == "http.response.start":
                headers = MutableHeaders(scope=message)
                for key, val in rl_headers.items():
                    headers.setdefault(key.lower(), val)
            await send(message)

        await self.app(scope, receive, send_with_rate_limit_headers)
