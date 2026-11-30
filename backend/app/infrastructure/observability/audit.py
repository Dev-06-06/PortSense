"""Structured security audit logging for authentication, RBAC, document, and AI events."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import logging
from typing import Any

from fastapi import Request

from app.core.config import get_settings
from app.infrastructure.observability.logging import get_request_id
from app.infrastructure.observability.scrubbing import scrub_mapping_value


AUDIT_LOGGER_NAME = "portsense.audit"
audit_logger = logging.getLogger(AUDIT_LOGGER_NAME)


def extract_client_ip(request: Request | None) -> str | None:
    """Extract a best-effort client IP from a FastAPI request without trusting spoofed lists."""
    if request is None:
        return None
    rate_settings = get_settings().rate_limit
    if rate_settings.trust_proxy_headers:
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            parts = [part.strip() for part in xff.split(",") if part.strip()]
            if parts:
                idx = max(0, len(parts) - max(1, rate_settings.trusted_proxy_hops))
                return parts[idx]
    client = getattr(request, "client", None)
    host = getattr(client, "host", None)
    return str(host) if host else None


def emit_audit_event(
    event_type: str,
    *,
    outcome: str = "success",
    actor_user_id: str | None = None,
    actor_role: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    reason: str | None = None,
    request: Request | None = None,
    metadata: Mapping[str, Any] | None = None,
    level: int | None = None,
) -> dict[str, Any]:
    """Emit a scrubbed, structured security audit log record and return the payload."""
    settings = get_settings().observability

    request_id = None
    if request is not None:
        request_id = getattr(getattr(request, "state", None), "request_id", None)
    if not request_id:
        request_id = get_request_id()

    safe_metadata = scrub_mapping_value(dict(metadata)) if metadata else {}

    event_payload: dict[str, Any] = {
        "event_type": event_type,
        "outcome": outcome,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "request_id": request_id,
        "actor_user_id": str(actor_user_id) if actor_user_id is not None else None,
        "actor_role": str(actor_role) if actor_role is not None else None,
        "target_type": target_type,
        "target_id": str(target_id) if target_id is not None else None,
        "reason": reason,
        "client_ip": extract_client_ip(request),
        "method": request.method if request is not None else None,
        "path": request.url.path if request is not None else None,
        "metadata": safe_metadata,
    }
    # Drop None keys to keep audit logs compact and deterministic.
    compact_payload = {k: v for k, v in event_payload.items() if v is not None and v != {}}

    if not settings.audit_log_enabled:
        return compact_payload

    resolved_level = level
    if resolved_level is None:
        resolved_level = (
            logging.WARNING
            if outcome in {"denied", "failure", "blocked", "rejected"}
            else logging.INFO
        )

    audit_logger.log(
        resolved_level,
        "security_audit event=%s outcome=%s actor=%s target=%s reason=%s",
        event_type,
        outcome,
        compact_payload.get("actor_user_id", "-"),
        compact_payload.get("target_id", "-"),
        compact_payload.get("reason", "-"),
        extra={"audit_event": compact_payload, "request_id": request_id},
    )
    return compact_payload
