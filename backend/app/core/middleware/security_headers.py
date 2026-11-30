"""Pure ASGI middleware adding defensive HTTP security headers to all responses."""

from __future__ import annotations

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class SecurityHeadersMiddleware:
    """Attach standard browser and proxy defense headers to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        """Store the wrapped ASGI application."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Inject security headers into http.response.start without buffering response bodies."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path") or "")
        req_headers = Headers(scope=scope)
        forwarded_proto = (req_headers.get("x-forwarded-proto") or "").strip().lower()
        is_https = scope.get("scheme") == "https" or forwarded_proto == "https"

        async def send_with_security_headers(message: Message) -> None:
            """Add security headers to the ASGI response start event."""
            if message.get("type") == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("x-content-type-options", "nosniff")
                headers.setdefault("x-frame-options", "DENY")
                headers.setdefault(
                    "referrer-policy", "strict-origin-when-cross-origin"
                )
                headers.setdefault(
                    "permissions-policy",
                    "camera=(), microphone=(), geolocation=()",
                )
                headers.setdefault("x-xss-protection", "0")
                if is_https:
                    headers.setdefault(
                        "strict-transport-security",
                        "max-age=31536000; includeSubDomains",
                    )
                if path.startswith("/api/auth/") and "cache-control" not in headers:
                    headers["cache-control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
