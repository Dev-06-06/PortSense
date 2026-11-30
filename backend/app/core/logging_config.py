"""Application logging setup using scrubbed structured JSON logs by default."""

from __future__ import annotations

import logging
import os

from app.infrastructure.observability.logging import JsonLogFormatter


DEFAULT_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _use_json_logs(explicit_json: bool | None) -> bool:
    """Resolve whether structured JSON log formatting should be used."""
    if explicit_json is not None:
        return explicit_json
    raw = os.getenv("LOG_JSON", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def configure_logging(
    level: str | int | None = None,
    *,
    log_format: str = DEFAULT_LOG_FORMAT,
    json_logs: bool | None = None,
) -> None:
    """Configure the root logger idempotently with scrubbed structured JSON or plain output."""
    configured_level = level or os.getenv("LOG_LEVEL", "INFO")
    if isinstance(configured_level, str):
        configured_level = getattr(logging, configured_level.upper(), None)
        if configured_level is None:
            raise ValueError("LOG_LEVEL must be a valid Python logging level")

    root_logger = logging.getLogger()
    root_logger.setLevel(configured_level)

    formatter: logging.Formatter = (
        JsonLogFormatter()
        if _use_json_logs(json_logs)
        else logging.Formatter(log_format)
    )

    if root_logger.handlers:
        for existing in root_logger.handlers:
            existing.setLevel(configured_level)
            existing.setFormatter(formatter)
        return

    handler = logging.StreamHandler()
    handler.setLevel(configured_level)
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
