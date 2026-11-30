"""FastAPI authentication, token revocation, and RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.security.rbac import UserRole, normalize_role
from app.core.security.tokens import (
    TokenValidationError,
    decode_access_token,
    is_token_revoked,
)
from app.database.dependencies import (
    get_revoked_tokens_collection,
    get_users_collection,
)
from app.infrastructure.observability.audit import emit_audit_event

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_collection(request: Request, provider: Callable[[], Any]) -> Any:
    """Resolve a MongoDB collection while honoring FastAPI dependency overrides."""
    app = getattr(request, "app", None)
    overrides = getattr(app, "dependency_overrides", None)
    if isinstance(overrides, dict) and provider in overrides:
        return overrides[provider]()
    return provider()


def _extract_request_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> tuple[str, str]:
    """Extract the JWT from the HttpOnly session cookie or fallback Bearer header."""
    settings = get_settings().security
    cookie_token = (request.cookies.get(settings.access_token_cookie_name) or "").strip()
    if cookie_token:
        return cookie_token, "cookie"

    if credentials is not None and credentials.scheme.lower() == "bearer":
        bearer_token = (credentials.credentials or "").strip()
        if bearer_token:
            return bearer_token, "bearer"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid token",
    )


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """Authenticate the caller via JWT cookie/Bearer, checking jti revocation and tokenVersion."""
    token, auth_source = _extract_request_token(request, credentials)
    settings = get_settings().security

    try:
        payload = decode_access_token(token, settings=settings)
    except TokenValidationError as exc:
        emit_audit_event(
            "auth.token_validation_failed",
            outcome="denied",
            reason="invalid_or_expired_jwt",
            request=request,
            metadata={"auth_source": auth_source},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid token",
        ) from exc

    user_id = str(payload.get("sub") or "").strip()
    jti = str(payload.get("jti") or "").strip()
    try:
        object_id = ObjectId(user_id)
    except InvalidId as exc:
        emit_audit_event(
            "auth.token_validation_failed",
            outcome="denied",
            reason="invalid_subject_id",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid token",
        ) from exc

    revoked_collection = _resolve_collection(request, get_revoked_tokens_collection)
    if await is_token_revoked(jti, revoked_collection):
        emit_audit_event(
            "auth.revoked_token_rejected",
            outcome="denied",
            actor_user_id=user_id,
            reason="token_revoked",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
        )

    users_collection = _resolve_collection(request, get_users_collection)
    user = await users_collection.find_one({"_id": object_id})
    if user is None:
        emit_audit_event(
            "auth.token_validation_failed",
            outcome="denied",
            actor_user_id=user_id,
            reason="user_not_found",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid token",
        )

    token_tv = int(payload.get("tv", 0))
    user_tv = int(user.get("tokenVersion", 0))
    if token_tv != user_tv:
        emit_audit_event(
            "auth.stale_session_rejected",
            outcome="denied",
            actor_user_id=user_id,
            reason="token_version_mismatch",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been invalidated",
        )

    user["role"] = normalize_role(user.get("role"))
    request.state.auth_token = token
    request.state.jwt_payload = payload
    request.state.auth_source = auth_source
    request.state.current_user = user
    return user


def require_role(*allowed_roles: str) -> Callable[..., Any]:
    """Create a FastAPI dependency that restricts access to the given roles."""
    normalized_allowed = {normalize_role(role) for role in allowed_roles}

    async def _require_roles(
        request: Request,
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Verify the authenticated user holds one of the permitted DB roles."""
        user_role = normalize_role(current_user.get("role"))
        if user_role not in normalized_allowed:
            actor_id = current_user.get("_id") or current_user.get("id")
            emit_audit_event(
                "rbac.denied",
                outcome="denied",
                actor_user_id=str(actor_id) if actor_id is not None else None,
                actor_role=user_role,
                reason="insufficient_role",
                request=request,
                metadata={"required_roles": sorted(normalized_allowed)},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return _require_roles


require_admin = require_role(UserRole.ADMIN.value)
