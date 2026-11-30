"""Structured JSON log formatting and per-request correlation ID helpers."""

from __future__ import annotations

from contextvars import ContextVar, Token
from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

from app.infrastructure.observability.scrubbing import (
    scrub_mapping_value,
    scrub_text,
)


REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{8,64}$")
_request_id_ctx: ContextVar[str | None] = ContextVar("portsense_request_id", default=None)


def get_request_id() -> str | None:
    """Return the active request correlation ID from context if one is set."""
    return _request_id_ctx.get()


def set_request_id(request_id: str | None) -> Token[str | None]:
    """Bind a request correlation ID to the current async execution context."""
    return _request_id_ctx.set(request_id)


def reset_request_id(token: Token[str | None]) -> None:
    """Restore the previous request correlation ID token after request completion."""
    _request_id_ctx.reset(token)


def sanitize_request_id(candidate: str | None) -> str | None:
    """Return a validated incoming X-Request-ID header or None if invalid."""
    raw = str(candidate or "").strip()
    if raw and REQUEST_ID_PATTERN.fullmatch(raw):
        return raw
    return None


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line scrubbed JSON payloads."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a Python LogRecord into a scrubbed JSON object string."""
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": scrub_text(record.getMessage()),
        }

        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id

        audit_event = getattr(record, "audit_event", None)
        if isinstance(audit_event, dict):
            payload["audit"] = scrub_mapping_value(audit_event)

        http_access = getattr(record, "http_access", None)
        if isinstance(http_access, dict):
            payload["http"] = scrub_mapping_value(http_access)

        if record.exc_info:
            payload["exception"] = scrub_text(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, separators=(",", ":"))
