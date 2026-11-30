"""In-process sliding-window rate limiter and FastAPI tier policy helpers."""

from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Callable

from fastapi import HTTPException, Request, status

from app.core.config import RateLimitSettings, get_settings
from app.core.security.tokens import TokenValidationError, decode_access_token
from app.infrastructure.observability.audit import emit_audit_event, extract_client_ip


AUTH_STRICT_PATHS = frozenset(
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

AI_RATE_LIMIT_PATHS = frozenset(
    {
        "/api/ai-centre/query",
        "/api/ai-centre/query/stream",
        "/api/ai-centre/resume",
        "/api/user/ask-ai",
        "/user/ask-ai",
        "/api/genai/rebalance",
        "/api/genai/explain-correlation",
    }
)

UPLOAD_RATE_LIMIT_PATHS = frozenset(
    {
        "/api/user/upload-doc",
        "/user/upload-doc",
        "/api/admin/upload-doc",
        "/admin/upload-doc",
    }
)

RATE_LIMIT_EXEMPT_PATHS = frozenset(
    {
        "/",
        "/ping",
        "/health",
        "/api/health",
        "/openapi.json",
        "/docs",
        "/redoc",
    }
)


@dataclass(frozen=True)
class RateLimitDecision:
    """Result of evaluating a single request against a sliding rate-limit window."""

    allowed: bool
    limit: int
    remaining: int
    reset_epoch: int
    retry_after: int
    tier: str


class SlidingWindowRateLimiter:
    """Thread-safe bounded in-memory sliding-window rate limiter."""

    def __init__(self, *, max_keys: int = 10000) -> None:
        """Initialize bounded bucket storage and a synchronization lock."""
        if max_keys <= 0:
            raise ValueError("max_keys must be positive")
        self._max_keys = max_keys
        self._buckets: OrderedDict[str, tuple[int, deque[float]]] = OrderedDict()
        self._lock = threading.Lock()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        tier: str = "general",
    ) -> RateLimitDecision:
        """Record a request timestamp if below limit, or return retry metadata when exceeded."""
        now_mono = time.monotonic()
        now_wall = time.time()
        cutoff = now_mono - window_seconds

        with self._lock:
            entry = self._buckets.get(key)
            if entry is not None:
                _, timestamps = entry
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()
                if not timestamps:
                    del self._buckets[key]
                    entry = None

            if entry is None:
                while len(self._buckets) >= self._max_keys:
                    self._buckets.popitem(last=False)
                timestamps = deque()
                self._buckets[key] = (window_seconds, timestamps)
            else:
                self._buckets.move_to_end(key)
                _, timestamps = entry
                self._buckets[key] = (window_seconds, timestamps)

            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = max(1, int(math.ceil((oldest + window_seconds) - now_mono)))
                reset_epoch = int(math.ceil(now_wall + retry_after))
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_epoch=reset_epoch,
                    retry_after=retry_after,
                    tier=tier,
                )

            timestamps.append(now_mono)
            remaining = max(0, limit - len(timestamps))
            oldest = timestamps[0]
            window_remaining = max(1, int(math.ceil((oldest + window_seconds) - now_mono)))
            reset_epoch = int(math.ceil(now_wall + window_remaining))
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_epoch=reset_epoch,
                retry_after=0,
                tier=tier,
            )

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (primarily for test isolation)."""
        with self._lock:
            self._buckets.clear()

    def bucket_count(self) -> int:
        """Return the current number of active rate-limit keys in memory."""
        with self._lock:
            return len(self._buckets)


_default_rate_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the shared process-wide SlidingWindowRateLimiter instance."""
    return _default_rate_limiter


def reset_rate_limiter() -> None:
    """Reset the shared process-wide rate-limit state."""
    _default_rate_limiter.reset()


def resolve_rate_limit_policy(
    path: str,
    settings: RateLimitSettings | None = None,
) -> tuple[str, int, int] | None:
    """Determine the (tier_name, max_requests, window_seconds) policy for a request path."""
    if path in RATE_LIMIT_EXEMPT_PATHS:
        return None

    active = settings or get_settings().rate_limit
    if path in AUTH_STRICT_PATHS:
        return ("auth", active.auth_limit, active.window_seconds)
    if path in AI_RATE_LIMIT_PATHS:
        return ("ai", active.ai_limit, active.window_seconds)
    if path in UPLOAD_RATE_LIMIT_PATHS:
        return ("upload", active.upload_limit, active.window_seconds)
    if (
        path.startswith("/api/")
        or path.startswith("/user/")
        or path.startswith("/admin/")
    ):
        return ("general", active.general_limit, active.window_seconds)
    return None


def _extract_unverified_or_signed_subject(request: Request) -> str | None:
    """Extract a verified JWT sub claim if a valid session cookie or Bearer token is present."""
    state_user = getattr(getattr(request, "state", None), "current_user", None)
    if isinstance(state_user, dict):
        uid = state_user.get("_id") or state_user.get("id")
        if uid is not None:
            return str(uid)

    sec = get_settings().security
    token = (request.cookies.get(sec.access_token_cookie_name) or "").strip()
    if not token:
        auth_header = (request.headers.get("authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token or not sec.jwt_secret:
        return None
    try:
        payload = decode_access_token(token, settings=sec)
        sub = str(payload.get("sub") or "").strip()
        return sub or None
    except (TokenValidationError, HTTPException):
        return None


def build_rate_limit_key(request: Request, tier: str) -> tuple[str, str | None]:
    """Build a stable bucket key scoped by authenticated user ID (when available) or client IP."""
    client_ip = extract_client_ip(request) or "unknown"
    if tier == "auth":
        return f"{tier}:{request.url.path}:ip:{client_ip}", None
    user_id = _extract_unverified_or_signed_subject(request)
    actor_key = f"user:{user_id}" if user_id else f"ip:{client_ip}"
    return f"{tier}:{actor_key}", user_id


def build_rate_limit_headers(decision: RateLimitDecision) -> dict[str, str]:
    """Build standard X-RateLimit-* and Retry-After headers from a RateLimitDecision."""
    headers = {
        "X-RateLimit-Limit": str(decision.limit),
        "X-RateLimit-Remaining": str(decision.remaining),
        "X-RateLimit-Reset": str(decision.reset_epoch),
    }
    if not decision.allowed:
        headers["Retry-After"] = str(decision.retry_after)
    return headers


def evaluate_request_rate_limit(
    request: Request,
    *,
    limiter: SlidingWindowRateLimiter | None = None,
    settings: RateLimitSettings | None = None,
    explicit_tier: str | None = None,
    explicit_limit: int | None = None,
    explicit_window_seconds: int | None = None,
) -> RateLimitDecision | None:
    """Evaluate a request against the configured rate-limit tier and audit rejections."""
    active_settings = settings or get_settings().rate_limit
    if not active_settings.enabled:
        return None

    if explicit_tier is not None and explicit_limit is not None:
        policy = (
            explicit_tier,
            explicit_limit,
            explicit_window_seconds or active_settings.window_seconds,
        )
    else:
        policy = resolve_rate_limit_policy(request.url.path, active_settings)

    if policy is None:
        return None

    tier, limit, window_seconds = policy
    bucket_key, user_id = build_rate_limit_key(request, tier)
    active_limiter = limiter or get_rate_limiter()
    decision = active_limiter.check(
        bucket_key,
        limit=limit,
        window_seconds=window_seconds,
        tier=tier,
    )
    if not decision.allowed:
        emit_audit_event(
            "rate_limit.exceeded",
            outcome="blocked",
            actor_user_id=user_id,
            reason=f"tier:{tier}",
            request=request,
            metadata={
                "limit": limit,
                "window_seconds": window_seconds,
                "retry_after": decision.retry_after,
            },
        )
    return decision


def rate_limit_dependency(
    tier: str,
    *,
    limit: int | None = None,
    window_seconds: int | None = None,
) -> Callable[[Request], RateLimitDecision | None]:
    """Create a FastAPI dependency that enforces a specific rate-limit tier on a route."""

    async def _enforce_rate_limit(request: Request) -> RateLimitDecision | None:
        """Reject requests exceeding the route rate limit with HTTP 429 and Retry-After."""
        settings = get_settings().rate_limit
        resolved_limit = limit
        if resolved_limit is None:
            resolved_limit = {
                "auth": settings.auth_limit,
                "ai": settings.ai_limit,
                "upload": settings.upload_limit,
            }.get(tier, settings.general_limit)

        decision = evaluate_request_rate_limit(
            request,
            settings=settings,
            explicit_tier=tier,
            explicit_limit=resolved_limit,
            explicit_window_seconds=window_seconds or settings.window_seconds,
        )
        if decision is not None and not decision.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
                headers=build_rate_limit_headers(decision),
            )
        return decision

    return _enforce_rate_limit
