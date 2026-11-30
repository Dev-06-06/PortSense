"""HttpOnly session cookie and double-submit CSRF cookie helpers."""

from __future__ import annotations

import secrets

from fastapi import Request, Response

from app.core.config import SecuritySettings, get_settings


def resolve_cookie_secure(
    request: Request | None = None,
    *,
    settings: SecuritySettings | None = None,
) -> bool:
    """Determine whether cookies should carry the Secure attribute for this request."""
    active_settings = settings or get_settings().security
    if active_settings.cookie_secure is not None:
        return active_settings.cookie_secure

    if request is None:
        return True

    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").strip().lower()
    if forwarded_proto == "https" or request.url.scheme.lower() == "https":
        return True

    hostname = (request.url.hostname or "").strip().lower()
    if hostname in {"localhost", "127.0.0.1", "::1"}:
        return False

    return True


def generate_csrf_token() -> str:
    """Generate a cryptographically random double-submit CSRF token."""
    return secrets.token_urlsafe(32)


def set_csrf_cookie(
    response: Response,
    *,
    csrf_token: str | None = None,
    request: Request | None = None,
    settings: SecuritySettings | None = None,
) -> str:
    """Set the readable SameSite=Lax CSRF double-submit cookie on a response."""
    active_settings = settings or get_settings().security
    token_value = csrf_token or generate_csrf_token()
    secure = resolve_cookie_secure(request, settings=active_settings)
    max_age = active_settings.access_token_expire_minutes * 60

    response.set_cookie(
        key=active_settings.csrf_cookie_name,
        value=token_value,
        max_age=max_age,
        path="/",
        secure=secure,
        httponly=False,
        samesite=active_settings.cookie_samesite,
    )
    return token_value


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    csrf_token: str | None = None,
    request: Request | None = None,
    settings: SecuritySettings | None = None,
) -> str:
    """Set the HttpOnly JWT cookie and paired double-submit CSRF cookie."""
    active_settings = settings or get_settings().security
    secure = resolve_cookie_secure(request, settings=active_settings)
    max_age = active_settings.access_token_expire_minutes * 60

    response.set_cookie(
        key=active_settings.access_token_cookie_name,
        value=access_token,
        max_age=max_age,
        path="/",
        secure=secure,
        httponly=True,
        samesite=active_settings.cookie_samesite,
    )
    return set_csrf_cookie(
        response,
        csrf_token=csrf_token,
        request=request,
        settings=active_settings,
    )


def clear_auth_cookies(
    response: Response,
    *,
    request: Request | None = None,
    settings: SecuritySettings | None = None,
) -> None:
    """Clear both the HttpOnly JWT cookie and CSRF cookie on logout or revocation."""
    active_settings = settings or get_settings().security
    secure = resolve_cookie_secure(request, settings=active_settings)

    response.delete_cookie(
        key=active_settings.access_token_cookie_name,
        path="/",
        secure=secure,
        httponly=True,
        samesite=active_settings.cookie_samesite,
    )
    response.delete_cookie(
        key=active_settings.csrf_cookie_name,
        path="/",
        secure=secure,
        httponly=False,
        samesite=active_settings.cookie_samesite,
    )
