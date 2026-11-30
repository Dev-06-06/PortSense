"""Safe normalized HTTP exceptions and FastAPI error handlers."""

from app.core.exceptions.http_exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    InternalServerError,
    NotFoundError,
    RateLimitExceededError,
    SafeAPIError,
    UnauthorizedError,
    UpstreamServiceError,
    build_error_payload,
    register_exception_handlers,
    sanitize_public_detail,
)

__all__ = [
    "BadRequestError",
    "ConflictError",
    "ForbiddenError",
    "InternalServerError",
    "NotFoundError",
    "RateLimitExceededError",
    "SafeAPIError",
    "UnauthorizedError",
    "UpstreamServiceError",
    "build_error_payload",
    "register_exception_handlers",
    "sanitize_public_detail",
]
