"""JWT issuance, validation, and MongoDB jti revocation helpers."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException, status
from jose import JWTError, jwt
from pymongo.errors import DuplicateKeyError

from app.core.config import SecuritySettings, get_settings
from app.core.security.rbac import normalize_role


class TokenValidationError(Exception):
    """Raised when a JWT fails signature, expiry, or required-claim checks."""


def get_jwt_secret(settings: SecuritySettings | None = None) -> str:
    """Return the configured JWT signing secret or raise HTTP 500."""
    active_settings = settings or get_settings().security
    if not active_settings.jwt_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWT secret not configured",
        )
    return active_settings.jwt_secret


def create_access_token(
    user_id: str,
    *,
    role: str = "USER",
    is_demo: bool = False,
    token_version: int = 0,
    expires_minutes: int | None = None,
    settings: SecuritySettings | None = None,
) -> tuple[str, str, datetime]:
    """Create a short-lived signed JWT containing a unique jti and token version."""
    active_settings = settings or get_settings().security
    ttl_minutes = (
        expires_minutes
        if expires_minutes is not None
        else active_settings.access_token_expire_minutes
    )
    if ttl_minutes <= 0:
        raise ValueError("Token lifetime must be positive")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)
    jti = str(uuid4())
    payload = {
        "sub": str(user_id),
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": expires_at,
        "is_demo": bool(is_demo),
        "role": normalize_role(role),
        "tv": int(token_version),
    }
    encoded = jwt.encode(
        payload,
        get_jwt_secret(active_settings),
        algorithm=active_settings.jwt_algorithm,
    )
    return encoded, jti, expires_at


def decode_access_token(
    token: str,
    *,
    settings: SecuritySettings | None = None,
) -> dict[str, Any]:
    """Decode and validate a signed JWT, requiring sub, exp, and non-empty jti."""
    active_settings = settings or get_settings().security
    secret = get_jwt_secret(active_settings)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[active_settings.jwt_algorithm],
            options={"require_exp": True, "require_sub": True},
        )
    except JWTError as exc:
        raise TokenValidationError("Missing or invalid token") from exc

    user_id = str(payload.get("sub") or "").strip()
    jti = str(payload.get("jti") or "").strip()
    if not user_id or not jti:
        raise TokenValidationError("Missing or invalid token")
    return payload


def extract_token_expiry(
    payload: Mapping[str, Any],
    *,
    settings: SecuritySettings | None = None,
) -> datetime:
    """Convert a JWT exp claim into a UTC-aware datetime for MongoDB TTL expiry."""
    raw_exp = payload.get("exp")
    if isinstance(raw_exp, datetime):
        return raw_exp if raw_exp.tzinfo else raw_exp.replace(tzinfo=timezone.utc)
    if isinstance(raw_exp, (int, float)):
        return datetime.fromtimestamp(float(raw_exp), tz=timezone.utc)

    active_settings = settings or get_settings().security
    return datetime.now(timezone.utc) + timedelta(
        minutes=active_settings.access_token_expire_minutes
    )


async def is_token_revoked(jti: str, revoked_collection: Any) -> bool:
    """Return whether a token jti has been recorded in the revoked_tokens collection."""
    normalized_jti = str(jti or "").strip()
    if not normalized_jti:
        return True
    existing = await revoked_collection.find_one({"jti": normalized_jti}, {"_id": 1})
    return existing is not None


async def revoke_token_claims(
    payload: Mapping[str, Any],
    revoked_collection: Any,
    *,
    reason: str = "logout",
) -> bool:
    """Persist a JWT jti and expiry timestamp into MongoDB revoked_tokens."""
    jti = str(payload.get("jti") or "").strip()
    if not jti or revoked_collection is None:
        return False

    now = datetime.now(timezone.utc)
    exp_dt = extract_token_expiry(payload)
    doc = {
        "jti": jti,
        "user_id": str(payload.get("sub") or "").strip(),
        "exp": exp_dt,
        "reason": reason,
        "revoked_at": now,
    }
    try:
        await revoked_collection.update_one(
            {"jti": jti},
            {"$setOnInsert": doc},
            upsert=True,
        )
    except DuplicateKeyError:
        return True
    return True


async def revoke_raw_token(
    token: str | None,
    revoked_collection: Any,
    *,
    reason: str = "logout",
    settings: SecuritySettings | None = None,
) -> bool:
    """Decode a raw JWT string if valid and store its jti in revoked_tokens."""
    if not token:
        return False
    try:
        payload = decode_access_token(token, settings=settings)
    except (TokenValidationError, HTTPException):
        return False
    return await revoke_token_claims(payload, revoked_collection, reason=reason)


async def increment_user_token_version(
    user_id: ObjectId | str,
    users_collection: Any,
) -> int | None:
    """Increment a user's tokenVersion counter to invalidate all prior JWTs."""
    target_id = user_id
    if isinstance(user_id, str):
        try:
            target_id = ObjectId(user_id)
        except Exception:
            return None

    result = await users_collection.update_one(
        {"_id": target_id},
        {"$inc": {"tokenVersion": 1}},
    )
    if getattr(result, "matched_count", 0) == 0:
        return None
    updated = await users_collection.find_one({"_id": target_id}, {"tokenVersion": 1})
    return int((updated or {}).get("tokenVersion", 1))
