"""Application logging setup without logging sensitive configuration values."""

from __future__ import annotations

import logging
import os


DEFAULT_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(
    level: str | int | None = None,
    *,
    log_format: str = DEFAULT_LOG_FORMAT,
) -> None:
    """Configure the root logger idempotently.

    Existing handlers are reused so repeated initialization does not duplicate
    log lines. The formatter contains no request or credential fields.
    """
    configured_level = level or os.getenv("LOG_LEVEL", "INFO")
    if isinstance(configured_level, str):
        configured_level = getattr(logging, configured_level.upper(), None)
        if configured_level is None:
            raise ValueError("LOG_LEVEL must be a valid Python logging level")

    root_logger = logging.getLogger()
    root_logger.setLevel(configured_level)

    if root_logger.handlers:
        return

    handler = logging.StreamHandler()
    handler.setLevel(configured_level)
    handler.setFormatter(logging.Formatter(log_format))
    root_logger.addHandler(handler)
