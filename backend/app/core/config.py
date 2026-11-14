"""Typed, provider-independent application configuration.

Configuration is read when a settings object is created. Secrets are retained
in memory for clients that need them, but are never included in repr output.
Provider-specific validation is intentionally deferred until a provider is
initialized.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from dotenv import load_dotenv


DEFAULT_EMBEDDING_DIMENSIONS: Final[int] = 768
DEFAULT_GENERATION_MODEL: Final[str] = "gemini-2.5-flash"
DEFAULT_EMBEDDING_MODEL: Final[str] = "gemini-embedding-001"

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value or default


def _int_env(name: str, default: int) -> int:
    value = _env(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


@dataclass(frozen=True)
class MongoSettings:
    """MongoDB connection settings used by infrastructure clients."""

    uri: str | None = field(default_factory=lambda: _env("MONGO_URI"), repr=False)
    database_name: str | None = field(
        default_factory=lambda: _env("MONGO_DB_NAME")
    )
    server_selection_timeout_ms: int = field(
        default_factory=lambda: _int_env("MONGO_SERVER_SELECTION_TIMEOUT_MS", 5000)
    )
    connect_timeout_ms: int = field(
        default_factory=lambda: _int_env("MONGO_CONNECT_TIMEOUT_MS", 5000)
    )
    socket_timeout_ms: int = field(
        default_factory=lambda: _int_env("MONGO_SOCKET_TIMEOUT_MS", 5000)
    )

    def validate(self) -> None:
        """Validate settings required to initialize a MongoDB client."""
        if not self.uri:
            raise ValueError("MONGO_URI is not configured")
        if min(
            self.server_selection_timeout_ms,
            self.connect_timeout_ms,
            self.socket_timeout_ms,
        ) <= 0:
            raise ValueError("MongoDB timeouts must be positive")


@dataclass(frozen=True)
class ProviderSettings:
    """Independent configuration for one LLM capability."""

    provider: str
    api_key: str | None = field(default=None, repr=False)
    model: str | None = None
    dimensions: int | None = None
    timeout_seconds: float = 30.0
    max_retries: int = 2

    def validate(
        self,
        *,
        requires_api_key: bool = True,
        requires_model: bool = True,
    ) -> None:
        """Validate settings at provider initialization time."""
        if not self.provider:
            raise ValueError("LLM provider is not configured")
        if requires_api_key and not self.api_key:
            raise ValueError(
                f"API key is not configured for provider '{self.provider}'"
            )
        if requires_model and not self.model:
            raise ValueError(
                f"Model is not configured for provider '{self.provider}'"
            )
        if self.dimensions is not None and self.dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("LLM timeout must be positive")
        if self.max_retries < 0:
            raise ValueError("LLM max retries cannot be negative")


def _generation_api_key() -> str | None:
    """Read the new key first, then preserve the existing Gemini key setup."""
    return (
        _env("GENERATION_API_KEY")
        or _env("GEMINI_API_KEY_1")
        or _env("GEMINI_API_KEY_2")
        or _env("GEMINI_API_KEY_3")
    )


def _embedding_api_key() -> str | None:
    """Read the new key first, then preserve the existing embedding setup."""
    return _env("EMBEDDING_API_KEY") or _env("GEMINI_API_KEY")


def _embedding_model() -> str:
    return _env("EMBEDDING_MODEL") or _env(
        "GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
    ) or DEFAULT_EMBEDDING_MODEL


def _embedding_dimensions() -> int:
    value = _env("EMBEDDING_DIMENSIONS") or _env(
        "GEMINI_EMBEDDING_DIMENSIONS", str(DEFAULT_EMBEDDING_DIMENSIONS)
    )
    try:
        return int(value or DEFAULT_EMBEDDING_DIMENSIONS)
    except ValueError as exc:
        raise ValueError("EMBEDDING_DIMENSIONS must be an integer") from exc


@dataclass(frozen=True)
class AppSettings:
    """Application-wide settings grouped by responsibility."""

    mongo: MongoSettings = field(default_factory=MongoSettings)
    router: ProviderSettings = field(
        default_factory=lambda: ProviderSettings(
            provider=_env("ROUTER_PROVIDER", "gemini") or "gemini",
            api_key=_env("ROUTER_API_KEY"),
            model=_env("ROUTER_MODEL"),
            timeout_seconds=float(_env("ROUTER_TIMEOUT_SECONDS", "15") or "15"),
            max_retries=_int_env("ROUTER_MAX_RETRIES", 2),
        )
    )
    generation: ProviderSettings = field(
        default_factory=lambda: ProviderSettings(
            provider=_env("GENERATION_PROVIDER", "gemini") or "gemini",
            api_key=_generation_api_key(),
            model=_env("GENERATION_MODEL", DEFAULT_GENERATION_MODEL),
            timeout_seconds=float(
                _env("GENERATION_TIMEOUT_SECONDS", "30") or "30"
            ),
            max_retries=_int_env("GENERATION_MAX_RETRIES", 2),
        )
    )
    embedding: ProviderSettings = field(
        default_factory=lambda: ProviderSettings(
            provider=_env("EMBEDDING_PROVIDER", "gemini") or "gemini",
            api_key=_embedding_api_key(),
            model=_embedding_model(),
            dimensions=_embedding_dimensions(),
            timeout_seconds=float(
                _env("EMBEDDING_TIMEOUT_SECONDS", "30") or "30"
            ),
            max_retries=_int_env("EMBEDDING_MAX_RETRIES", 2),
        )
    )
    log_level: str = field(
        default_factory=lambda: (_env("LOG_LEVEL", "INFO") or "INFO").upper()
    )


def get_settings() -> AppSettings:
    """Return a fresh settings snapshot from the current environment."""
    return AppSettings()
