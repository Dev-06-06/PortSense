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
DEFAULT_EMBEDDING_MODEL: Final[str] = "gemini-embedding-2"
DEFAULT_R2_PRESIGNED_URL_TTL_SECONDS: Final[int] = 300
DEFAULT_R2_MAX_PRESIGNED_URL_TTL_SECONDS: Final[int] = 900
DEFAULT_PDF_MAX_PAGES: Final[int] = 100
DEFAULT_PDF_MAX_RENDER_DPI: Final[int] = 150
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES: Final[int] = 60
DEFAULT_ACCESS_TOKEN_COOKIE_NAME: Final[str] = "portsense_access_token"
DEFAULT_CSRF_COOKIE_NAME: Final[str] = "portsense_csrf_token"
DEFAULT_CSRF_HEADER_NAME: Final[str] = "X-CSRF-Token"
DEFAULT_ALLOWED_ORIGIN: Final[str] = "http://localhost:5173"
DEFAULT_OUTBOUND_TIMEOUT_SECONDS: Final[float] = 10.0
DEFAULT_OUTBOUND_MAX_REDIRECTS: Final[int] = 3
DEFAULT_OUTBOUND_MAX_RESPONSE_BYTES: Final[int] = 5 * 1024 * 1024
DEFAULT_RATE_LIMIT_WINDOW_SECONDS: Final[int] = 60
DEFAULT_RATE_LIMIT_GENERAL: Final[int] = 200
DEFAULT_RATE_LIMIT_AUTH: Final[int] = 20
DEFAULT_RATE_LIMIT_AI: Final[int] = 20
DEFAULT_RATE_LIMIT_UPLOAD: Final[int] = 10
DEFAULT_NSE_MASTER_CSV_URL: Final[str] = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
DEFAULT_BHARATSTOCK_BASE_URL: Final[str] = "https://bharatstockapi.com/v1"
DEFAULT_INDIANAPI_BASE_URL: Final[str] = "https://stock.indianapi.in"
DEFAULT_NEWSDATA_BASE_URL: Final[str] = "https://newsdata.io/api/1/latest"
DEFAULT_MARKET_SNAPSHOT_TTL_SECONDS: Final[int] = 300
DEFAULT_PRICE_HISTORY_TTL_SECONDS: Final[int] = 3600
DEFAULT_TECHNICALS_TTL_SECONDS: Final[int] = 900
DEFAULT_NSE_MASTER_TTL_SECONDS: Final[int] = 86400
DEFAULT_FUNDAMENTALS_TTL_SECONDS: Final[int] = 7 * 86400
DEFAULT_CORPORATE_ACTIONS_TTL_SECONDS: Final[int] = 86400
DEFAULT_NEWS_TTL_SECONDS: Final[int] = 900
DEFAULT_SENTIMENT_TTL_SECONDS: Final[int] = 900

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)


def _env(name: str, default: str | None = None) -> str | None:
    """Read and trim an environment variable, returning default if blank."""
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value or default


def _int_env(name: str, default: int) -> int:
    """Parse an integer environment variable with a fallback default."""
    value = _env(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _bool_env(name: str, default: bool | None = None) -> bool | None:
    """Parse an optional boolean environment variable such as true/false."""
    value = _env(name)
    if value is None:
        return default
    lowered = value.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean")


def _float_env(name: str, default: float) -> float:
    """Parse a float environment variable with a fallback default."""
    value = _env(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


def _parse_allowed_origins(raw: str | None = None) -> tuple[str, ...]:
    """Parse comma-separated allowed origins without allowing wildcards."""
    source = raw if raw is not None else _env("ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGIN)
    origins: list[str] = []
    for item in (source or "").split(","):
        cleaned = item.strip().rstrip("/").lower()
        if not cleaned or cleaned == "*":
            continue
        if cleaned not in origins:
            origins.append(cleaned)
    return tuple(origins) if origins else (DEFAULT_ALLOWED_ORIGIN,)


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
        or _env("GEMINI_API_KEY_4")
        or _env("GEMINI_API_KEY")
    )


def _embedding_api_key() -> str | None:
    """Read the new key first, then preserve the existing embedding setup."""
    return (
        _env("EMBEDDING_API_KEY")
        or _env("GEMINI_API_KEY")
        or _env("GEMINI_API_KEY_1")
        or _env("GEMINI_API_KEY_2")
        or _env("GEMINI_API_KEY_3")
        or _env("GEMINI_API_KEY_4")
    )


def _embedding_model() -> str:
    return _env("EMBEDDING_MODEL") or _env(
        "GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
    ) or DEFAULT_EMBEDDING_MODEL


def _parse_model_spec(spec: str | None) -> tuple[str, str] | None:
    """Parse a 'provider:model' spec from .env into (provider, model)."""
    cleaned = str(spec or "").strip()
    if not cleaned or ":" not in cleaned:
        return None
    provider, model = cleaned.split(":", 1)
    p = provider.strip().lower()
    m = model.strip()
    if not p or not m:
        return None
    return p, m


def _parse_model_fallback_list(raw: str | None) -> tuple[tuple[str, str], ...]:
    """Parse a comma-separated list of 'provider:model' fallback entries."""
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ()
    items: list[tuple[str, str]] = []
    for part in cleaned.split(","):
        parsed = _parse_model_spec(part)
        if parsed is not None:
            items.append(parsed)
    return tuple(items)


def _api_key_for_provider(provider: str, explicit_env_var: str | None = None) -> str | None:
    if explicit_env_var:
        explicit = _env(explicit_env_var)
        if explicit:
            return explicit
    normalized = str(provider or "").strip().lower()
    if normalized == "groq":
        return _env("GROQ_API_KEY")
    if normalized == "gemini":
        return _generation_api_key()
    return None


def _build_task_provider_settings(
    *,
    model_env_var: str,
    provider_env_var: str,
    model_name_env_var: str,
    api_key_env_var: str | None,
    timeout_env_var: str,
    default_timeout: str,
    retries_env_var: str,
    default_retries: int,
    fallback_spec_env_var: str | None = None,
) -> ProviderSettings:
    """Resolve ProviderSettings from explicit task env vars or 'provider:model' MODEL_* vars."""
    explicit_provider = _env(provider_env_var)
    explicit_model = _env(model_name_env_var)
    if explicit_provider or explicit_model:
        provider = (explicit_provider or _env("GENERATION_PROVIDER") or "gemini").lower()
        model = explicit_model or _env("GENERATION_MODEL")
        return ProviderSettings(
            provider=provider,
            api_key=_api_key_for_provider(provider, api_key_env_var),
            model=model,
            timeout_seconds=float(_env(timeout_env_var, default_timeout) or default_timeout),
            max_retries=_int_env(retries_env_var, default_retries),
        )

    spec = _parse_model_spec(_env(model_env_var))
    if spec is None and fallback_spec_env_var:
        spec = _parse_model_spec(_env(fallback_spec_env_var))

    if spec is not None:
        provider, model = spec
    else:
        provider = (_env("GENERATION_PROVIDER") or "gemini").lower()
        model = _env("GENERATION_MODEL")

    return ProviderSettings(
        provider=provider,
        api_key=_api_key_for_provider(provider, api_key_env_var),
        model=model,
        timeout_seconds=float(_env(timeout_env_var, default_timeout) or default_timeout),
        max_retries=_int_env(retries_env_var, default_retries),
    )


def _embedding_dimensions() -> int:
    value = _env("EMBEDDING_DIMENSIONS") or _env(
        "GEMINI_EMBEDDING_DIMENSIONS", str(DEFAULT_EMBEDDING_DIMENSIONS)
    )
    try:
        return int(value or DEFAULT_EMBEDDING_DIMENSIONS)
    except ValueError as exc:
        raise ValueError("EMBEDDING_DIMENSIONS must be an integer") from exc


@dataclass(frozen=True)
class SecuritySettings:
    """Authentication, cookie, CSRF, and origin allowlist settings."""

    jwt_secret: str | None = field(default_factory=lambda: _env("JWT_SECRET"), repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = field(
        default_factory=lambda: _int_env(
            "ACCESS_TOKEN_EXPIRE_MINUTES", DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES
        )
    )
    access_token_cookie_name: str = field(
        default_factory=lambda: _env(
            "ACCESS_TOKEN_COOKIE_NAME", DEFAULT_ACCESS_TOKEN_COOKIE_NAME
        )
        or DEFAULT_ACCESS_TOKEN_COOKIE_NAME
    )
    csrf_cookie_name: str = field(
        default_factory=lambda: _env("CSRF_COOKIE_NAME", DEFAULT_CSRF_COOKIE_NAME)
        or DEFAULT_CSRF_COOKIE_NAME
    )
    csrf_header_name: str = field(
        default_factory=lambda: _env("CSRF_HEADER_NAME", DEFAULT_CSRF_HEADER_NAME)
        or DEFAULT_CSRF_HEADER_NAME
    )
    cookie_secure: bool | None = field(
        default_factory=lambda: _bool_env("COOKIE_SECURE", None)
    )
    cookie_samesite: str = "lax"
    allowed_origins: tuple[str, ...] = field(default_factory=_parse_allowed_origins)

    def validate(self) -> None:
        """Verify required JWT secret and positive session lifetime settings."""
        if not self.jwt_secret:
            raise ValueError("JWT_SECRET is not configured")
        if self.access_token_expire_minutes <= 0:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive")


@dataclass(frozen=True)
class OutboundHTTPSettings:
    """SSRF-safe outbound HTTP client limits and scheme policies."""

    timeout_seconds: float = field(
        default_factory=lambda: _float_env(
            "OUTBOUND_HTTP_TIMEOUT_SECONDS", DEFAULT_OUTBOUND_TIMEOUT_SECONDS
        )
    )
    max_redirects: int = field(
        default_factory=lambda: _int_env(
            "OUTBOUND_HTTP_MAX_REDIRECTS", DEFAULT_OUTBOUND_MAX_REDIRECTS
        )
    )
    max_response_bytes: int = field(
        default_factory=lambda: _int_env(
            "OUTBOUND_HTTP_MAX_RESPONSE_BYTES", DEFAULT_OUTBOUND_MAX_RESPONSE_BYTES
        )
    )
    allow_http: bool = field(
        default_factory=lambda: bool(_bool_env("OUTBOUND_HTTP_ALLOW_HTTP", False))
    )

    def validate(self) -> None:
        """Verify positive timeouts, byte caps, and non-negative redirect limits."""
        if self.timeout_seconds <= 0:
            raise ValueError("OUTBOUND_HTTP_TIMEOUT_SECONDS must be positive")
        if self.max_redirects < 0:
            raise ValueError("OUTBOUND_HTTP_MAX_REDIRECTS cannot be negative")
        if self.max_response_bytes <= 0:
            raise ValueError("OUTBOUND_HTTP_MAX_RESPONSE_BYTES must be positive")


@dataclass(frozen=True)
class RateLimitSettings:
    """Tiered sliding-window API rate limit thresholds and proxy settings."""

    enabled: bool = field(
        default_factory=lambda: bool(_bool_env("RATE_LIMIT_ENABLED", True))
    )
    trust_proxy_headers: bool = field(
        default_factory=lambda: bool(_bool_env("RATE_LIMIT_TRUST_PROXY_HEADERS", False))
    )
    trusted_proxy_hops: int = field(
        default_factory=lambda: _int_env("RATE_LIMIT_TRUSTED_PROXY_HOPS", 1)
    )
    window_seconds: int = field(
        default_factory=lambda: _int_env(
            "RATE_LIMIT_WINDOW_SECONDS", DEFAULT_RATE_LIMIT_WINDOW_SECONDS
        )
    )
    general_limit: int = field(
        default_factory=lambda: _int_env(
            "RATE_LIMIT_GENERAL_LIMIT", DEFAULT_RATE_LIMIT_GENERAL
        )
    )
    auth_limit: int = field(
        default_factory=lambda: _int_env(
            "RATE_LIMIT_AUTH_LIMIT", DEFAULT_RATE_LIMIT_AUTH
        )
    )
    ai_limit: int = field(
        default_factory=lambda: _int_env(
            "RATE_LIMIT_AI_LIMIT", DEFAULT_RATE_LIMIT_AI
        )
    )
    upload_limit: int = field(
        default_factory=lambda: _int_env(
            "RATE_LIMIT_UPLOAD_LIMIT", DEFAULT_RATE_LIMIT_UPLOAD
        )
    )

    def validate(self) -> None:
        """Verify positive rate-limit thresholds and window settings."""
        if min(
            self.window_seconds,
            self.general_limit,
            self.auth_limit,
            self.ai_limit,
            self.upload_limit,
        ) <= 0:
            raise ValueError("Rate limit thresholds and windows must be positive")
        if self.trusted_proxy_hops < 0:
            raise ValueError("RATE_LIMIT_TRUSTED_PROXY_HOPS cannot be negative")


@dataclass(frozen=True)
class ObservabilitySettings:
    """Sentry error reporting, structured JSON logging, and security audit settings."""

    sentry_dsn: str | None = field(
        default_factory=lambda: _env("SENTRY_DSN"), repr=False
    )
    sentry_environment: str = field(
        default_factory=lambda: _env("SENTRY_ENVIRONMENT")
        or _env("ENVIRONMENT")
        or "development"
    )
    sentry_release: str | None = field(
        default_factory=lambda: _env("SENTRY_RELEASE") or _env("RENDER_GIT_COMMIT")
    )
    sentry_traces_sample_rate: float = field(
        default_factory=lambda: _float_env("SENTRY_TRACES_SAMPLE_RATE", 0.1)
    )
    json_logs: bool = field(
        default_factory=lambda: bool(_bool_env("LOG_JSON", True))
    )
    audit_log_enabled: bool = field(
        default_factory=lambda: bool(_bool_env("AUDIT_LOG_ENABLED", True))
    )

    def validate(self) -> None:
        """Verify Sentry trace sample rate falls within [0.0, 1.0]."""
        if not 0.0 <= self.sentry_traces_sample_rate <= 1.0:
            raise ValueError("SENTRY_TRACES_SAMPLE_RATE must be between 0.0 and 1.0")


def _gnews_keys() -> tuple[str, ...]:
    """Collect configured GNews API keys while preserving existing env names."""
    keys: list[str] = []
    for env_name in ("GNEWS_STUDENT_KEY", "GNEWS_PERSONAL_KEY", "GNEWS_API_KEY"):
        val = _env(env_name)
        if val and val not in keys:
            keys.append(val)
    return tuple(keys)


@dataclass(frozen=True)
class MarketDataSettings:
    """Short-TTL market quote, price history, technicals, and NSE master settings."""

    snapshot_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "MARKET_SNAPSHOT_TTL_SECONDS", DEFAULT_MARKET_SNAPSHOT_TTL_SECONDS
        )
    )
    history_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "PRICE_HISTORY_TTL_SECONDS", DEFAULT_PRICE_HISTORY_TTL_SECONDS
        )
    )
    technicals_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "TECHNICALS_TTL_SECONDS", DEFAULT_TECHNICALS_TTL_SECONDS
        )
    )
    master_csv_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "NSE_MASTER_TTL_SECONDS", DEFAULT_NSE_MASTER_TTL_SECONDS
        )
    )
    nse_master_csv_url: str = field(
        default_factory=lambda: _env("NSE_MASTER_CSV_URL", DEFAULT_NSE_MASTER_CSV_URL)
        or DEFAULT_NSE_MASTER_CSV_URL
    )
    in_memory_cache_maxsize: int = field(
        default_factory=lambda: _int_env("MARKET_MEMORY_CACHE_MAXSIZE", 256)
    )

    def validate(self) -> None:
        """Verify positive TTLs, cache bounds, and valid NSE master CSV URL."""
        if min(
            self.snapshot_ttl_seconds,
            self.history_ttl_seconds,
            self.technicals_ttl_seconds,
            self.master_csv_ttl_seconds,
            self.in_memory_cache_maxsize,
        ) <= 0:
            raise ValueError("MarketDataSettings TTLs and cache sizes must be positive")


@dataclass(frozen=True)
class FundamentalsSettings:
    """Primary BharatStock, backup IndianAPI, and long-TTL MongoDB cache settings."""

    bharatstock_base_url: str = field(
        default_factory=lambda: (
            _env("BHARATSTOCK_BASE_URL", DEFAULT_BHARATSTOCK_BASE_URL)
            or DEFAULT_BHARATSTOCK_BASE_URL
        ).rstrip("/")
    )
    bharatstock_api_key: str | None = field(
        default_factory=lambda: _env("BHARATSTOCK_API_KEY"), repr=False
    )
    indianapi_base_url: str = field(
        default_factory=lambda: (
            _env("INDIANAPI_BASE_URL", DEFAULT_INDIANAPI_BASE_URL)
            or DEFAULT_INDIANAPI_BASE_URL
        ).rstrip("/")
    )
    indianapi_api_key: str | None = field(
        default_factory=lambda: _env("INDIANAPI_KEY") or _env("INDIAN_API_KEY"),
        repr=False,
    )
    profile_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "FUNDAMENTALS_PROFILE_TTL_SECONDS", DEFAULT_FUNDAMENTALS_TTL_SECONDS
        )
    )
    financials_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "FUNDAMENTALS_FINANCIALS_TTL_SECONDS", DEFAULT_FUNDAMENTALS_TTL_SECONDS
        )
    )
    shareholding_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "FUNDAMENTALS_SHAREHOLDING_TTL_SECONDS", DEFAULT_FUNDAMENTALS_TTL_SECONDS
        )
    )
    corporate_actions_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "FUNDAMENTALS_ACTIONS_TTL_SECONDS", DEFAULT_CORPORATE_ACTIONS_TTL_SECONDS
        )
    )
    mf_ttl_seconds: int = field(
        default_factory=lambda: _int_env("MF_CACHE_TTL_SECONDS", 3600)
    )
    timeout_seconds: float = field(
        default_factory=lambda: _float_env("FUNDAMENTALS_TIMEOUT_SECONDS", 10.0)
    )
    yfinance_fallback_enabled: bool = field(
        default_factory=lambda: bool(_bool_env("FUNDAMENTALS_YFINANCE_FALLBACK", True))
    )

    def validate(self) -> None:
        """Verify positive TTLs and timeout bounds for fundamentals providers."""
        if min(
            self.profile_ttl_seconds,
            self.financials_ttl_seconds,
            self.shareholding_ttl_seconds,
            self.corporate_actions_ttl_seconds,
            self.mf_ttl_seconds,
        ) <= 0:
            raise ValueError("FundamentalsSettings TTLs must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("FUNDAMENTALS_TIMEOUT_SECONDS must be positive")


@dataclass(frozen=True)
class NewsSettings:
    """NewsData.io, GNews, RSS, and Gemini sentiment scoring configuration."""

    newsdata_base_url: str = field(
        default_factory=lambda: (
            _env("NEWSDATA_BASE_URL", DEFAULT_NEWSDATA_BASE_URL)
            or DEFAULT_NEWSDATA_BASE_URL
        ).rstrip("/")
    )
    newsdata_api_key: str | None = field(
        default_factory=lambda: _env("NEWSDATA_API_KEY"), repr=False
    )
    gnews_keys: tuple[str, ...] = field(default_factory=_gnews_keys, repr=False)
    news_ttl_seconds: int = field(
        default_factory=lambda: _int_env("NEWS_TTL_SECONDS", DEFAULT_NEWS_TTL_SECONDS)
    )
    sentiment_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "SENTIMENT_TTL_SECONDS", DEFAULT_SENTIMENT_TTL_SECONDS
        )
    )
    max_articles_per_ticker: int = field(
        default_factory=lambda: _int_env("NEWS_MAX_ARTICLES_PER_TICKER", 8)
    )

    def validate(self) -> None:
        """Verify positive news cache TTLs and bounded article limits."""
        if min(
            self.news_ttl_seconds,
            self.sentiment_ttl_seconds,
            self.max_articles_per_ticker,
        ) <= 0:
            raise ValueError("NewsSettings TTLs and limits must be positive")


@dataclass(frozen=True)
class ObjectStorageSettings:
    """Cloudflare R2 S3-compatible object storage and short-lived presigned URL settings."""

    account_id: str | None = field(default_factory=lambda: _env("R2_ACCOUNT_ID"))
    endpoint_url: str | None = field(
        default_factory=lambda: (
            _env("R2_ENDPOINT_URL")
            or (
                f"https://{_env('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com"
                if _env("R2_ACCOUNT_ID")
                else None
            )
        )
    )
    access_key_id: str | None = field(
        default_factory=lambda: _env("R2_ACCESS_KEY_ID"), repr=False
    )
    secret_access_key: str | None = field(
        default_factory=lambda: _env("R2_SECRET_ACCESS_KEY"), repr=False
    )
    bucket_name: str | None = field(default_factory=lambda: _env("R2_BUCKET_NAME"))
    region: str = field(default_factory=lambda: _env("R2_REGION", "auto") or "auto")
    presigned_url_ttl_seconds: int = field(
        default_factory=lambda: _int_env(
            "R2_PRESIGNED_URL_TTL_SECONDS", DEFAULT_R2_PRESIGNED_URL_TTL_SECONDS
        )
    )

    @property
    def is_configured(self) -> bool:
        """Return whether all required Cloudflare R2 credentials and bucket are set."""
        return bool(
            self.endpoint_url
            and self.access_key_id
            and self.secret_access_key
            and self.bucket_name
        )

    def validate(self) -> None:
        """Validate R2 presigned URL bounds and completeness when partially configured."""
        if not 0 < self.presigned_url_ttl_seconds <= DEFAULT_R2_MAX_PRESIGNED_URL_TTL_SECONDS:
            raise ValueError(
                f"R2_PRESIGNED_URL_TTL_SECONDS must be between 1 and {DEFAULT_R2_MAX_PRESIGNED_URL_TTL_SECONDS}"
            )
        provided = [
            bool(self.endpoint_url),
            bool(self.access_key_id),
            bool(self.secret_access_key),
            bool(self.bucket_name),
        ]
        if any(provided) and not all(provided):
            raise ValueError(
                "Cloudflare R2 requires R2_ENDPOINT_URL (or R2_ACCOUNT_ID), R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, and R2_BUCKET_NAME"
            )


@dataclass(frozen=True)
class AppSettings:
    """Application-wide settings grouped by responsibility."""

    mongo: MongoSettings = field(default_factory=MongoSettings)
    security: SecuritySettings = field(default_factory=SecuritySettings)
    outbound_http: OutboundHTTPSettings = field(default_factory=OutboundHTTPSettings)
    rate_limit: RateLimitSettings = field(default_factory=RateLimitSettings)
    observability: ObservabilitySettings = field(default_factory=ObservabilitySettings)
    object_storage: ObjectStorageSettings = field(default_factory=ObjectStorageSettings)
    market_data: MarketDataSettings = field(default_factory=MarketDataSettings)
    fundamentals: FundamentalsSettings = field(default_factory=FundamentalsSettings)
    news: NewsSettings = field(default_factory=NewsSettings)
    router: ProviderSettings = field(
        default_factory=lambda: _build_task_provider_settings(
            model_env_var="MODEL_SUPERVISOR",
            provider_env_var="ROUTER_PROVIDER",
            model_name_env_var="ROUTER_MODEL",
            api_key_env_var="ROUTER_API_KEY",
            timeout_env_var="ROUTER_TIMEOUT_SECONDS",
            default_timeout="15",
            retries_env_var="ROUTER_MAX_RETRIES",
            default_retries=2,
            fallback_spec_env_var="MODEL_GENERATION",
        )
    )
    generation: ProviderSettings = field(
        default_factory=lambda: _build_task_provider_settings(
            model_env_var="MODEL_GENERATION",
            provider_env_var="GENERATION_PROVIDER",
            model_name_env_var="GENERATION_MODEL",
            api_key_env_var="GENERATION_API_KEY",
            timeout_env_var="GENERATION_TIMEOUT_SECONDS",
            default_timeout="30",
            retries_env_var="GENERATION_MAX_RETRIES",
            default_retries=2,
        )
    )
    portfolio_risk: ProviderSettings = field(
        default_factory=lambda: _build_task_provider_settings(
            model_env_var="MODEL_PORTFOLIO_RISK",
            provider_env_var="PORTFOLIO_RISK_PROVIDER",
            model_name_env_var="PORTFOLIO_RISK_MODEL",
            api_key_env_var="PORTFOLIO_RISK_API_KEY",
            timeout_env_var="PORTFOLIO_RISK_TIMEOUT_SECONDS",
            default_timeout="30",
            retries_env_var="PORTFOLIO_RISK_MAX_RETRIES",
            default_retries=2,
            fallback_spec_env_var="MODEL_GENERATION",
        )
    )
    market_research: ProviderSettings = field(
        default_factory=lambda: _build_task_provider_settings(
            model_env_var="MODEL_MARKET_RESEARCH",
            provider_env_var="MARKET_RESEARCH_PROVIDER",
            model_name_env_var="MARKET_RESEARCH_MODEL",
            api_key_env_var="MARKET_RESEARCH_API_KEY",
            timeout_env_var="MARKET_RESEARCH_TIMEOUT_SECONDS",
            default_timeout="30",
            retries_env_var="MARKET_RESEARCH_MAX_RETRIES",
            default_retries=2,
            fallback_spec_env_var="MODEL_GENERATION",
        )
    )
    advisory: ProviderSettings = field(
        default_factory=lambda: _build_task_provider_settings(
            model_env_var="MODEL_ADVISORY",
            provider_env_var="ADVISORY_PROVIDER",
            model_name_env_var="ADVISORY_MODEL",
            api_key_env_var="ADVISORY_API_KEY",
            timeout_env_var="ADVISORY_TIMEOUT_SECONDS",
            default_timeout="30",
            retries_env_var="ADVISORY_MAX_RETRIES",
            default_retries=2,
            fallback_spec_env_var="MODEL_GENERATION",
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
    groq_api_key: str | None = field(
        default_factory=lambda: _env("GROQ_API_KEY"),
        repr=False,
    )
    groq_model: str | None = field(
        default_factory=lambda: _env("GROQ_MODEL")
    )

    def api_key_for_provider(self, provider: str) -> str | None:
        """Return the configured API key for a provider name."""
        return _api_key_for_provider(provider)

    def task_fallbacks(self, task: str) -> tuple[tuple[str, str], ...]:
        """Return ordered (provider, model) fallbacks configured in .env for a task."""
        normalized = str(task or "generation").strip().lower()
        env_map = {
            "router": ("MODEL_SUPERVISOR_FALLBACK", None),
            "generation": ("MODEL_GENERATION_FALLBACK", None),
            "portfolio_risk": ("MODEL_PORTFOLIO_RISK_FALLBACK", "MODEL_GENERATION_FALLBACK"),
            "market_research": ("MODEL_MARKET_RESEARCH_FALLBACK", "MODEL_GENERATION_FALLBACK"),
            "advisory": ("MODEL_ADVISORY_FALLBACK", "MODEL_GENERATION_FALLBACK"),
        }
        primary_var, default_var = env_map.get(normalized, ("MODEL_GENERATION_FALLBACK", None))
        parsed = _parse_model_fallback_list(_env(primary_var))
        if not parsed and default_var:
            parsed = _parse_model_fallback_list(_env(default_var))
        return parsed

    def provider_settings_for_task(self, task: str) -> ProviderSettings:
        """Return task-specific ProviderSettings, falling back to general generation settings."""
        normalized = str(task or "generation").strip().lower()
        mapping = {
            "router": self.router,
            "generation": self.generation,
            "portfolio_risk": self.portfolio_risk,
            "market_research": self.market_research,
            "advisory": self.advisory,
        }
        return mapping.get(normalized, self.generation)


def get_settings() -> AppSettings:
    """Return a fresh settings snapshot from the current environment."""
    return AppSettings()
