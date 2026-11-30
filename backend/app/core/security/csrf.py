"""Origin/Referer allowlist and double-submit CSRF protection middleware."""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from urllib.parse import urlparse

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings
from app.infrastructure.observability.audit import emit_audit_event


MUTATING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Public authentication entrypoints do not require an existing session CSRF cookie,
# but still undergo Origin / Referer / Sec-Fetch-Site validation.
CSRF_EXEMPT_PATHS = frozenset(
    {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/google",
        "/api/auth/verify-email",
        "/api/auth/resend-otp",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
    }
)


def extract_request_origin(header_value: str | None) -> str | None:
    """Parse an Origin or Referer URL into a normalized scheme://host[:port] origin."""
    raw = str(header_value or "").strip()
    if not raw or raw.lower() == "null":
        return None
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def validate_origin_or_referer(
    request: Request,
    allowed_origins: Iterable[str],
) -> str | None:
    """Validate Origin, Referer, and Sec-Fetch-Site headers against an exact allowlist."""
    allowed = {origin.strip().rstrip("/").lower() for origin in allowed_origins if origin.strip()}

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        return "Cross-site request blocked"

    origin_header = request.headers.get("origin")
    if origin_header is not None:
        normalized_origin = extract_request_origin(origin_header)
        if normalized_origin is None or normalized_origin not in allowed:
            return "Origin not allowed"
        return None

    referer_header = request.headers.get("referer")
    if referer_header is not None:
        referer_origin = extract_request_origin(referer_header)
        if referer_origin is None or referer_origin not in allowed:
            return "Referer not allowed"
        return None

    return None


def validate_double_submit_csrf(
    request: Request,
    *,
    csrf_cookie_name: str,
    csrf_header_name: str,
) -> str | None:
    """Verify the X-CSRF-Token header matches the double-submit CSRF cookie."""
    cookie_token = (request.cookies.get(csrf_cookie_name) or "").strip()
    header_token = (request.headers.get(csrf_header_name) or "").strip()
    if len(cookie_token) < 16 or not header_token:
        return "CSRF validation failed"
    if not secrets.compare_digest(cookie_token, header_token):
        return "CSRF validation failed"
    return None


class CSRFAndOriginMiddleware:
    """Pure ASGI middleware enforcing Origin/Referer allowlists and CSRF tokens on mutations."""

    def __init__(self, app: ASGIApp) -> None:
        """Store the wrapped ASGI application."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Inspect mutating HTTP requests before handing off to downstream routes."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET").upper()
        if method not in MUTATING_HTTP_METHODS:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        settings = get_settings().security

        origin_error = validate_origin_or_referer(request, settings.allowed_origins)
        if origin_error is not None:
            emit_audit_event(
                "csrf.denied",
                outcome="denied",
                reason=origin_error,
                request=request,
            )
            response = JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": origin_error},
            )
            await response(scope, receive, send)
            return

        has_auth_cookie = bool(request.cookies.get(settings.access_token_cookie_name))
        if has_auth_cookie and request.url.path not in CSRF_EXEMPT_PATHS:
            csrf_error = validate_double_submit_csrf(
                request,
                csrf_cookie_name=settings.csrf_cookie_name,
                csrf_header_name=settings.csrf_header_name,
            )
            if csrf_error is not None:
                emit_audit_event(
                    "csrf.denied",
                    outcome="denied",
                    reason="csrf_token_invalid_or_missing",
                    request=request,
                )
                response = JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": csrf_error},
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
