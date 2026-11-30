"""Core Phase 1 authentication, cookie, CSRF, token revocation, and RBAC helpers."""

from app.core.security.cookies import (
    clear_auth_cookies,
    generate_csrf_token,
    resolve_cookie_secure,
    set_auth_cookies,
    set_csrf_cookie,
)
from app.core.security.csrf import (
    CSRF_EXEMPT_PATHS,
    CSRFAndOriginMiddleware,
    MUTATING_HTTP_METHODS,
    extract_request_origin,
    validate_double_submit_csrf,
    validate_origin_or_referer,
)
from app.core.security.rate_limit import (
    RateLimitDecision,
    SlidingWindowRateLimiter,
    build_rate_limit_headers,
    evaluate_request_rate_limit,
    get_rate_limiter,
    rate_limit_dependency,
    reset_rate_limiter,
    resolve_rate_limit_policy,
)
from app.core.security.rbac import (
    UserRole,
    is_admin_user,
    normalize_role,
    user_roles_set,
)
from app.core.security.tokens import (
    TokenValidationError,
    create_access_token,
    decode_access_token,
    extract_token_expiry,
    get_jwt_secret,
    increment_user_token_version,
    is_token_revoked,
    revoke_raw_token,
    revoke_token_claims,
)

__all__ = [
    "CSRFAndOriginMiddleware",
    "CSRF_EXEMPT_PATHS",
    "MUTATING_HTTP_METHODS",
    "RateLimitDecision",
    "SlidingWindowRateLimiter",
    "TokenValidationError",
    "UserRole",
    "build_rate_limit_headers",
    "clear_auth_cookies",
    "create_access_token",
    "decode_access_token",
    "evaluate_request_rate_limit",
    "extract_request_origin",
    "extract_token_expiry",
    "generate_csrf_token",
    "get_jwt_secret",
    "get_rate_limiter",
    "increment_user_token_version",
    "is_admin_user",
    "is_token_revoked",
    "normalize_role",
    "rate_limit_dependency",
    "reset_rate_limiter",
    "resolve_cookie_secure",
    "resolve_rate_limit_policy",
    "revoke_raw_token",
    "revoke_token_claims",
    "set_auth_cookies",
    "set_csrf_cookie",
    "user_roles_set",
    "validate_double_submit_csrf",
    "validate_origin_or_referer",
]
