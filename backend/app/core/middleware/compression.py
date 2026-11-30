"""Selective response compression middleware preserving incremental SSE streaming."""

from __future__ import annotations

from starlette.middleware.gzip import GZipMiddleware
from starlette.types import Receive, Scope, Send


class SelectiveGZipMiddleware(GZipMiddleware):
    """Compress eligible HTTP responses while bypassing SSE stream routes."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Skip gzip compression on SSE endpoints to preserve incremental delivery."""
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path.endswith("/stream") or path.endswith("/sentiment/feed"):
                await self.app(scope, receive, send)
                return
        await super().__call__(scope, receive, send)
