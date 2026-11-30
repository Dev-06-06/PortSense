"""Observability utilities: Sentry scrubbing, JSON logging, and security audit logs."""

from app.infrastructure.observability.audit import emit_audit_event, extract_client_ip
from app.infrastructure.observability.logging import (
    JsonLogFormatter,
    get_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from app.infrastructure.observability.scrubbing import (
    REDACTED,
    mask_email,
    scrub_mapping_value,
    scrub_sentry_breadcrumb,
    scrub_sentry_event,
    scrub_text,
    scrub_url,
)
from app.infrastructure.observability.sentry import init_sentry

__all__ = [
    "JsonLogFormatter",
    "REDACTED",
    "emit_audit_event",
    "extract_client_ip",
    "get_request_id",
    "init_sentry",
    "mask_email",
    "reset_request_id",
    "sanitize_request_id",
    "scrub_mapping_value",
    "scrub_sentry_breadcrumb",
    "scrub_sentry_event",
    "scrub_text",
    "scrub_url",
    "set_request_id",
]
