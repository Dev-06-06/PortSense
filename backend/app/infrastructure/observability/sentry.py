"""FastAPI Sentry SDK initialization with strict before_send event scrubbing."""

from __future__ import annotations

import logging

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.google_genai import GoogleGenAIIntegration
from sentry_sdk.integrations.langchain import LangchainIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from app.core.config import ObservabilitySettings, get_settings
from app.infrastructure.observability.scrubbing import (
    scrub_sentry_breadcrumb,
    scrub_sentry_event,
)


logger = logging.getLogger(__name__)


def init_sentry(settings: ObservabilitySettings | None = None) -> bool:
    """Initialize Sentry for FastAPI with PII disabled and scrubbing hooks enabled."""
    obs = settings or get_settings().observability
    obs.validate()

    if not obs.sentry_dsn:
        return False

    init_kwargs: dict[str, object] = {
        "dsn": obs.sentry_dsn,
        "environment": obs.sentry_environment,
        "release": obs.sentry_release,
        "traces_sample_rate": obs.sentry_traces_sample_rate,
        "before_send": scrub_sentry_event,
        "before_breadcrumb": scrub_sentry_breadcrumb,
        "integrations": [
            StarletteIntegration(),
            FastApiIntegration(),
            GoogleGenAIIntegration(),
            LangchainIntegration(),
        ],
    }
    default_options = getattr(getattr(sentry_sdk, "consts", None), "DEFAULT_OPTIONS", {})
    if isinstance(default_options, dict) and "send_default_pii" in default_options:
        init_kwargs["send_default_pii"] = False

    sentry_sdk.init(**init_kwargs)
    logger.info("Sentry observability initialized for environment=%s", obs.sentry_environment)
    return True
