"""Safe normalized HTTP exception types and FastAPI error handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import sentry_sdk

from app.infrastructure.observability.logging import get_request_id
from app.infrastructure.observability.scrubbing import scrub_mapping_value, scrub_text


HTTP_422_STATUS = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)
logger = logging.getLogger(__name__)


class SafeAPIError(Exception):
    """Base application error carrying a safe HTTP status code and normalized error code."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_server_error"
    default_message: str = "Internal server error"

    def __init__(
        self,
        message: str | None = None,
        *,
        status_code: int | None = None,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Store safe normalized error metadata for API responses."""
        self.status_code = status_code if status_code is not None else self.status_code
        self.code = code or self.code
        self.message = scrub_text(message or self.default_message)
        self.headers = dict(headers) if headers else None
        super().__init__(self.message)


class BadRequestError(SafeAPIError):
    """Normalized HTTP 400 bad request error."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"
    default_message = "Bad request"


class UnauthorizedError(SafeAPIError):
    """Normalized HTTP 401 authentication error."""

    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"
    default_message = "Missing or invalid token"


class ForbiddenError(SafeAPIError):
    """Normalized HTTP 403 authorization error."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"
    default_message = "Insufficient permissions"


class NotFoundError(SafeAPIError):
    """Normalized HTTP 404 resource-not-found error."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    default_message = "Resource not found"


class ConflictError(SafeAPIError):
    """Normalized HTTP 409 resource-conflict error."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    default_message = "Resource conflict"


class RateLimitExceededError(SafeAPIError):
    """Normalized HTTP 429 rate-limit-exceeded error."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limit_exceeded"
    default_message = "Too many requests. Please try again later."


class UpstreamServiceError(SafeAPIError):
    """Normalized HTTP 502 error for failed upstream dependencies."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "upstream_service_error"
    default_message = "Upstream service unavailable"


class InternalServerError(SafeAPIError):
    """Normalized HTTP 500 error hiding internal stack traces and secrets."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    code = "internal_server_error"
    default_message = "Internal server error"


def _status_to_code(status_code: int) -> str:
    """Map an HTTP status code to a stable snake_case error code."""
    mapping = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        413: "payload_too_large",
        422: "validation_error",
        429: "rate_limit_exceeded",
        500: "internal_server_error",
        502: "bad_gateway",
        503: "service_unavailable",
        504: "gateway_timeout",
    }
    return mapping.get(status_code, f"http_{status_code}")


def _resolve_request_id(request: Request | None) -> str | None:
    """Resolve the active request correlation ID from request state or context."""
    if request is not None:
        rid = getattr(getattr(request, "state", None), "request_id", None)
        if rid:
            return str(rid)
    return get_request_id()


def sanitize_public_detail(detail: Any, *, status_code: int) -> Any:
    """Scrub secrets and suppress raw internal exception details on 5xx responses."""
    if isinstance(detail, str):
        cleaned = scrub_text(detail)
        if status_code >= 500 and (
            "traceback" in cleaned.lower()
            or "mongodb" in cleaned.lower()
            or "exception" in cleaned.lower()
            or len(cleaned) > 160
        ):
            return "Internal server error"
        return cleaned
    if isinstance(detail, (dict, list)):
        return scrub_mapping_value(detail)
    return "Internal server error" if status_code >= 500 else str(detail)


def build_error_payload(
    *,
    code: str,
    message: Any,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Construct a FastAPI-compatible normalized error payload preserving top-level detail."""
    error_obj: dict[str, Any] = {
        "code": code,
        "message": message if isinstance(message, str) else "Request failed",
    }
    if request_id:
        error_obj["request_id"] = request_id
    return {
        "detail": message,
        "error": error_obj,
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register global FastAPI exception handlers for safe, normalized error responses."""

    @app.exception_handler(SafeAPIError)
    async def handle_safe_api_error(request: Request, exc: SafeAPIError) -> JSONResponse:
        """Render a SafeAPIError into a normalized JSON error response."""
        request_id = _resolve_request_id(request)
        payload = build_error_payload(
            code=exc.code,
            message=exc.message,
            request_id=request_id,
        )
        headers = dict(exc.headers or {})
        if request_id and "X-Request-ID" not in headers:
            headers["X-Request-ID"] = request_id
        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
            headers=headers or None,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        """Normalize FastAPI HTTPExceptions while preserving status, headers, and detail."""
        request_id = _resolve_request_id(request)
        safe_detail = sanitize_public_detail(exc.detail, status_code=exc.status_code)
        payload = build_error_payload(
            code=_status_to_code(exc.status_code),
            message=safe_detail,
            request_id=request_id,
        )
        headers = dict(exc.headers or {})
        if request_id and "X-Request-ID" not in headers:
            headers["X-Request-ID"] = request_id
        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
            headers=headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return HTTP 422 validation errors with sensitive input values scrubbed."""
        request_id = _resolve_request_id(request)
        safe_errors: list[dict[str, Any]] = []
        for err in exc.errors():
            cleaned_err: dict[str, Any] = {}
            for k, v in err.items():
                if k == "input":
                    continue
                if k == "ctx" and isinstance(v, dict):
                    cleaned_err[k] = {
                        ck: scrub_text(str(cv)) for ck, cv in v.items()
                    }
                    continue
                cleaned_err[k] = jsonable_encoder(
                    v, custom_encoder={Exception: lambda e: scrub_text(str(e))}
                )
            if "msg" in cleaned_err:
                cleaned_err["msg"] = scrub_text(str(cleaned_err["msg"]))
            safe_errors.append(cleaned_err)

        payload = build_error_payload(
            code="validation_error",
            message=safe_errors,
            request_id=request_id,
        )
        headers = {"X-Request-ID": request_id} if request_id else None
        return JSONResponse(
            status_code=HTTP_422_STATUS,
            content=payload,
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        """Catch unhandled exceptions, report safely to Sentry/logs, and return generic 500."""
        request_id = _resolve_request_id(request)
        logger.exception(
            "Unhandled server exception request_id=%s path=%s",
            request_id or "-",
            request.url.path,
        )
        sentry_sdk.capture_exception(exc)
        payload = build_error_payload(
            code="internal_server_error",
            message="Internal server error",
            request_id=request_id,
        )
        headers = {"X-Request-ID": request_id} if request_id else None
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload,
            headers=headers,
        )
