"""Role-based access control definitions and FastAPI role dependencies."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any


class UserRole(StrEnum):
    """Supported application authorization roles persisted on user accounts."""

    USER = "USER"
    ADMIN = "ADMIN"


def normalize_role(role: object) -> str:
    """Normalize a stored role string to ADMIN or the default USER role."""
    if str(role or "").strip().upper() == UserRole.ADMIN.value:
        return UserRole.ADMIN.value
    return UserRole.USER.value


def is_admin_user(user: Mapping[str, Any] | None) -> bool:
    """Return whether the loaded user document holds the ADMIN role."""
    if not user:
        return False
    return normalize_role(user.get("role")) == UserRole.ADMIN.value


def user_roles_set(user: Mapping[str, Any] | None) -> frozenset[str]:
    """Build a normalized role set from an authenticated user mapping."""
    if not user:
        return frozenset()

    roles: set[str] = set()
    if user.get("role") is not None:
        roles.add(normalize_role(user.get("role")))

    extra_roles = user.get("roles")
    if isinstance(extra_roles, str) and extra_roles.strip():
        roles.add(normalize_role(extra_roles))
    elif isinstance(extra_roles, (list, tuple, set, frozenset)):
        for item in extra_roles:
            if str(item or "").strip():
                roles.add(normalize_role(item))
    return frozenset(roles)
