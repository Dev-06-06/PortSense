"""Gemini implementations of the provider-independent LLM interfaces."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
import itertools
import json
import os
import re
import time
from typing import Any

import httpx
from google import genai
from google.genai import types
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)

from app.core.config import AppSettings, ProviderSettings, get_settings
from app.llm.providers.base import (
    ChatModelAdapter,
    Embedding,
    EmbeddingModelAdapter,
    EmbeddingProvider,
    EmbeddingRequest,
    GenerationRequest,
    GenerationResponse,
    LLMProviderError,
    Message,
    ModelCapabilities,
    MultimodalEmbeddingInput,
    ProviderCapabilityError,
    ProviderCredentialsError,
    ProviderQuotaError,
    ProviderTimeoutError,
    TextGenerationProvider,
    TokenUsage,
)

SUPPORTED_MESSAGE_ROLES = frozenset({"system", "user", "assistant"})
_MAX_TRANSIENT_RETRY_DELAY_SECONDS = 5.0
_TRANSIENT_RETRY_WINDOW_SECONDS = 60.0
_DURATION_SECONDS_RE = re.compile(r"^(\d+(?:\.\d+)?)s$", re.IGNORECASE)


class QuotaErrorCategory(StrEnum):
    """Classification for HTTP 429 / RESOURCE_EXHAUSTED responses from Gemini."""

    TRANSIENT_RATE_LIMIT = "transient_rate_limit"
    DAILY_OR_PROJECT_QUOTA = "daily_or_project_quota"
    OTHER_RESOURCE_EXHAUSTION = "other_resource_exhaustion"


class GeminiProviderError(LLMProviderError):
    """Raised when Gemini cannot satisfy a provider request."""


class GeminiCredentialsError(GeminiProviderError, ProviderCredentialsError):
    """Raised when required Gemini credentials are not configured."""


class GeminiQuotaError(GeminiProviderError, ProviderQuotaError):
    """Raised when Gemini rejects a request due to non-retryable quota exhaustion."""

    def __init__(self, message: str, *, category: QuotaErrorCategory) -> None:
        ProviderQuotaError.__init__(self, message, category=category.value)
        self.category = category


def _message_content(message: Message) -> types.Content:
    if message.role not in SUPPORTED_MESSAGE_ROLES:
        raise ValueError(f"Unsupported message role: {message.role}")
    role = "model" if message.role == "assistant" else message.role
    return types.Content(role=role, parts=[types.Part(text=message.content)])


def _error_status_code(error: Exception) -> int | None:
    status_code = getattr(error, "status_code", None) or getattr(error, "code", None)
    return status_code if isinstance(status_code, int) else None


def _extract_retry_after_header_seconds(error: Exception) -> float | None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    raw = headers.get("Retry-After") if hasattr(headers, "get") else None
    if raw is None and hasattr(headers, "get"):
        raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        seconds = float(str(raw).strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def _extract_rpc_details(error: Exception) -> list[Mapping[str, Any]]:
    details = getattr(error, "details", None)
    if not isinstance(details, Mapping):
        return []
    error_body = details.get("error")
    container = error_body if isinstance(error_body, Mapping) else details
    rpc_details = container.get("details")
    if not isinstance(rpc_details, list):
        return []
    return [item for item in rpc_details if isinstance(item, Mapping)]


def _parse_duration_seconds(raw: Any) -> float | None:
    if raw is None:
        return None
    match = _DURATION_SECONDS_RE.match(str(raw).strip())
    if not match:
        return None
    return float(match.group(1))


def _extract_retry_delay_seconds(error: Exception) -> float | None:
    header_seconds = _extract_retry_after_header_seconds(error)
    if header_seconds is not None:
        return header_seconds
    for item in _extract_rpc_details(error):
        if str(item.get("@type", "")).endswith("RetryInfo"):
            delay = _parse_duration_seconds(item.get("retryDelay"))
            if delay is not None:
                return delay
    return None


def classify_429_error(error: Exception) -> QuotaErrorCategory:
    """Classify an HTTP 429 error using structured Gemini RPC details and headers."""
    for item in _extract_rpc_details(error):
        if str(item.get("@type", "")).endswith("QuotaFailure"):
            violations = item.get("violations")
            if isinstance(violations, list):
                for violation in violations:
                    if not isinstance(violation, Mapping):
                        continue
                    quota_id = str(violation.get("quotaId", "")).lower()
                    quota_metric = str(violation.get("quotaMetric", "")).lower()
                    description = str(violation.get("description", "")).lower()
                    quota_value = str(violation.get("quotaValue", "")).strip()
                    combined = f"{quota_id} {quota_metric} {description}"
                    if (
                        "perday" in combined
                        or "requestsperday" in combined
                        or "per day" in combined
                        or "daily" in combined
                        or quota_value == "0"
                    ):
                        return QuotaErrorCategory.DAILY_OR_PROJECT_QUOTA
                    if (
                        "perminute" in combined
                        or "persecond" in combined
                        or "requestsperminute" in combined
                        or "tokensperminute" in combined
                        or "rate limit" in combined
                    ):
                        return QuotaErrorCategory.TRANSIENT_RATE_LIMIT

    retry_delay = _extract_retry_delay_seconds(error)
    if retry_delay is not None:
        if retry_delay > _TRANSIENT_RETRY_WINDOW_SECONDS:
            return QuotaErrorCategory.DAILY_OR_PROJECT_QUOTA
        return QuotaErrorCategory.TRANSIENT_RATE_LIMIT

    message = f"{getattr(error, 'message', '') or ''} {error}".lower()
    if (
        "per day" in message
        or "requests per day" in message
        or "generaterequestsperday" in message
        or "daily" in message
    ):
        return QuotaErrorCategory.DAILY_OR_PROJECT_QUOTA
    if (
        "rate limit" in message
        or "per minute" in message
        or "too many requests" in message
    ):
        return QuotaErrorCategory.TRANSIENT_RATE_LIMIT

    return QuotaErrorCategory.OTHER_RESOURCE_EXHAUSTION


def _is_retryable_error(error: Exception) -> bool:
    """Return whether a failure is safe to retry."""
    if isinstance(
        error,
        (
            ValueError,
            TypeError,
            AssertionError,
            AttributeError,
            KeyError,
            IndexError,
            json.JSONDecodeError,
        ),
    ):
        return False

    status_code = _error_status_code(error)
    if status_code is not None:
        if status_code == 429:
            return classify_429_error(error) is QuotaErrorCategory.TRANSIENT_RATE_LIMIT
        return 500 <= status_code <= 599

    return isinstance(
        error,
        (
            ConnectionError,
            OSError,
            TimeoutError,
            httpx.TransportError,
        ),
    )


def _sleep_if_retry_after(error: Exception) -> None:
    if _error_status_code(error) != 429:
        return
    delay = _extract_retry_delay_seconds(error)
    if delay is not None and delay > 0:
        time.sleep(min(delay, _MAX_TRANSIENT_RETRY_DELAY_SECONDS))


def _raise_rejected_error(error: Exception, default_message: str) -> None:
    if _error_status_code(error) == 429:
        category = classify_429_error(error)
        raise GeminiQuotaError(
            f"Gemini quota exhausted ({category.value})",
            category=category,
        ) from error
    raise GeminiProviderError(default_message) from error


def _validate_provider_settings(
    settings: ProviderSettings,
    *,
    credentials_available: bool,
) -> None:
    settings.validate(requires_api_key=False, requires_model=True)
    if not credentials_available:
        raise ValueError("Gemini credentials are not configured")


def _response_usage(response: Any) -> dict[str, int]:
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return {}

    usage: dict[str, int] = {}
    for source_name, target_name in (
        ("prompt_token_count", "prompt_tokens"),
        ("candidates_token_count", "completion_tokens"),
        ("total_token_count", "total_tokens"),
    ):
        value = getattr(metadata, source_name, None)
        if value is not None:
            usage[target_name] = int(value)
    return usage


def _finish_reason(response: Any) -> str | None:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return None
    reason = getattr(candidates[0], "finish_reason", None)
    return getattr(reason, "name", None) or (str(reason) if reason else None)


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if text is None:
        raise GeminiProviderError("Gemini returned no text")
    return str(text)


@dataclass(frozen=True)
class _GenerationInput:
    contents: str | list[types.Content]
    system_instruction: str | None = None


def _convert_generation_input(request: GenerationRequest) -> _GenerationInput:
    if request.prompt is not None:
        return _GenerationInput(contents=request.prompt)

    system_messages = [message for message in request.messages if message.role == "system"]
    content_messages = [
        message for message in request.messages if message.role != "system"
    ]
    if not content_messages:
        raise GeminiProviderError("Gemini requires at least one non-system message")

    system_instruction: str | None = None
    if system_messages:
        system_instruction = "\n\n".join(
            message.content for message in system_messages
        )
    return _GenerationInput(
        contents=[_message_content(message) for message in content_messages],
        system_instruction=system_instruction,
    )


class GeminiTextProvider(TextGenerationProvider):
    """Synchronous Gemini text-generation provider."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        *,
        app_settings: AppSettings | None = None,
    ) -> None:
        application_settings = app_settings or get_settings()
        self.settings = settings or application_settings.generation
        self._keys = self._configured_keys(self.settings)
        _validate_provider_settings(
            self.settings,
            credentials_available=bool(self._keys),
        )
        self._clients = {
            key: genai.Client(
                api_key=key,
                http_options=types.HttpOptions(
                    timeout=int(self.settings.timeout_seconds * 1000)
                ),
            )
            for key in self._keys
        }
        self._key_cycle = itertools.cycle(self._keys)

    @staticmethod
    def _configured_keys(settings: ProviderSettings) -> tuple[str, ...]:
        if settings.provider.lower() != GeminiTextProvider.provider_name:
            raise ValueError(
                f"GeminiTextProvider does not support provider '{settings.provider}'"
            )

        configured_new_key = os.getenv("GENERATION_API_KEY")
        if configured_new_key:
            keys = (configured_new_key.strip(),)
        else:
            legacy_keys = tuple(
                key.strip()
                for name in (
                    "GEMINI_API_KEY_1",
                    "GEMINI_API_KEY_2",
                    "GEMINI_API_KEY_3",
                    "GEMINI_API_KEY_4",
                    "GEMINI_API_KEY",
                )
                if (key := os.getenv(name))
                and (key := key.strip())
            )
            keys = legacy_keys or ((settings.api_key or "").strip(),)

        if not any(keys):
            raise GeminiCredentialsError(
                "Gemini generation credentials are not configured"
            )
        return tuple(key for key in keys if key)

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        model = request.model or self.settings.model
        if not model:
            raise ValueError("Gemini generation model is not configured")

        converted = _convert_generation_input(request)
        parameters = request.parameters
        config_kwargs: dict[str, Any] = {}
        if converted.system_instruction is not None:
            config_kwargs["system_instruction"] = converted.system_instruction
        if parameters.temperature is not None:
            config_kwargs["temperature"] = parameters.temperature
        if parameters.max_output_tokens is not None:
            config_kwargs["max_output_tokens"] = parameters.max_output_tokens
        if parameters.top_p is not None:
            config_kwargs["top_p"] = parameters.top_p
        if parameters.top_k is not None:
            config_kwargs["top_k"] = parameters.top_k
        if parameters.stop_sequences:
            config_kwargs["stop_sequences"] = list(parameters.stop_sequences)
        if request.structured_output is not None:
            if request.structured_output.strict:
                raise ValueError(
                    "Gemini does not provide a portable strict structured-output "
                    "guarantee"
                )
            # StructuredOutputConfig.name has no direct Gemini equivalent and
            # is intentionally not mapped. Gemini's JSON schema support does
            # not provide a portable strictness guarantee.
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_json_schema"] = dict(
                request.structured_output.schema
            )

        config = types.GenerateContentConfig(**config_kwargs)
        last_error: Exception | None = None
        max_attempts = self.settings.max_retries + 1
        for attempt in range(max_attempts):
            key = next(self._key_cycle)
            try:
                response = self._clients[key].models.generate_content(
                    model=model,
                    contents=converted.contents,
                    config=config,
                )
                text = _response_text(response)
                structured_output = None
                if request.structured_output is not None:
                    try:
                        structured_output = json.loads(text)
                    except json.JSONDecodeError as exc:
                        raise GeminiProviderError(
                            "Gemini returned invalid structured output"
                        ) from exc
                return GenerationResponse(
                    text=text,
                    provider=self.provider_name,
                    model=model,
                    structured_output=structured_output,
                    usage=_response_usage(response),
                    finish_reason=_finish_reason(response),
                )
            except GeminiProviderError:
                raise
            except Exception as exc:
                last_error = exc
                if not _is_retryable_error(exc):
                    _raise_rejected_error(
                        exc, "Gemini generation request was rejected"
                    )
                if attempt < max_attempts - 1:
                    _sleep_if_retry_after(exc)

        raise GeminiProviderError("Gemini generation request failed") from last_error


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Synchronous Gemini embedding provider with bounded batching and deterministic ordering."""

    provider_name = "gemini"
    default_batch_size = 100

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        *,
        app_settings: AppSettings | None = None,
        batch_size: int = default_batch_size,
    ) -> None:
        if batch_size <= 0 or batch_size > self.default_batch_size:
            raise ValueError(
                f"Gemini embedding batch_size must be between 1 and {self.default_batch_size}"
            )
        application_settings = app_settings or get_settings()
        self.settings = settings or application_settings.embedding
        self._batch_size = batch_size
        if self.settings.provider.lower() != self.provider_name:
            raise ValueError(
                f"GeminiEmbeddingProvider does not support provider "
                f"'{self.settings.provider}'"
            )
        embedding_key = self.settings.api_key or os.getenv("EMBEDDING_API_KEY")
        embedding_key = embedding_key or os.getenv("GEMINI_API_KEY")
        _validate_provider_settings(
            self.settings,
            credentials_available=bool(embedding_key),
        )
        self._client = genai.Client(
            api_key=embedding_key,
            http_options=types.HttpOptions(
                timeout=int(self.settings.timeout_seconds * 1000)
            ),
        )

    def embed(self, request: EmbeddingRequest) -> list[Embedding]:
        model = request.model or self.settings.model
        dimensions = request.dimensions or self.settings.dimensions
        if not model:
            raise ValueError("Gemini embedding model is not configured")
        if dimensions is None or dimensions <= 0:
            raise ValueError("Gemini embedding dimensions must be positive")

        embeddings: list[Embedding] = []
        max_attempts = self.settings.max_retries + 1
        config = types.EmbedContentConfig(
            task_type=request.task_type,
            output_dimensionality=dimensions,
        )

        for start in range(0, len(request.texts), self._batch_size):
            batch = list(request.texts[start : start + self._batch_size])
            last_error: Exception | None = None
            batch_embeddings: list[Embedding] | None = None

            for attempt in range(max_attempts):
                try:
                    response = self._client.models.embed_content(
                        model=model,
                        contents=batch,
                        config=config,
                    )
                    response_embeddings = getattr(response, "embeddings", None)
                    if (
                        response_embeddings is None
                        or len(response_embeddings) != len(batch)
                    ):
                        raise GeminiProviderError(
                            "Gemini returned an unexpected number of embeddings"
                        )

                    parsed_batch: list[Embedding] = []
                    for item in response_embeddings:
                        values = tuple(
                            float(value)
                            for value in (getattr(item, "values", None) or [])
                        )
                        try:
                            parsed_batch.append(
                                Embedding(
                                    values=values,
                                    provider=self.provider_name,
                                    model=model,
                                    dimensions=dimensions,
                                    task_type=request.task_type,
                                )
                            )
                        except ValueError as exc:
                            raise GeminiProviderError(
                                "Gemini returned embedding with unexpected dimensions"
                            ) from exc

                    batch_embeddings = parsed_batch
                    break
                except GeminiProviderError:
                    raise
                except Exception as exc:
                    last_error = exc
                    if not _is_retryable_error(exc):
                        _raise_rejected_error(
                            exc, "Gemini embedding request was rejected"
                        )
                    if attempt < max_attempts - 1:
                        _sleep_if_retry_after(exc)

            if batch_embeddings is None:
                raise GeminiProviderError(
                    "Gemini embedding request failed"
                ) from last_error

            embeddings.extend(batch_embeddings)

        if len(embeddings) != len(request.texts):
            raise GeminiProviderError(
                "Gemini returned an unexpected number of embeddings"
            )
        return embeddings

    def embed_multimodal(
        self,
        items: Sequence[MultimodalEmbeddingInput],
        *,
        task_type: str | None = None,
        dimensions: int | None = None,
        model: str | None = None,
    ) -> list[Embedding]:
        """Generate multimodal embeddings (text + image) with Gemini Embedding 2."""
        if not items:
            return []
        if all(item.image_bytes is None and item.text for item in items):
            return self.embed(
                EmbeddingRequest(
                    texts=tuple(str(item.text) for item in items),
                    task_type=task_type,
                    dimensions=dimensions,
                    model=model,
                )
            )

        resolved_model = model or self.settings.model
        resolved_dimensions = dimensions or self.settings.dimensions
        if not resolved_model:
            raise ValueError("Gemini embedding model is not configured")
        if resolved_dimensions is None or resolved_dimensions <= 0:
            raise ValueError("Gemini embedding dimensions must be positive")

        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=resolved_dimensions,
        )
        max_attempts = self.settings.max_retries + 1
        results: list[Embedding] = []

        for item in items:
            parts: list[types.Part] = []
            if item.text and item.text.strip():
                parts.append(types.Part.from_text(text=item.text))
            if item.image_bytes:
                parts.append(
                    types.Part.from_bytes(
                        data=item.image_bytes,
                        mime_type=item.mime_type or "image/png",
                    )
                )
            content = types.Content(parts=parts)
            last_error: Exception | None = None
            parsed: Embedding | None = None

            for attempt in range(max_attempts):
                try:
                    response = self._client.models.embed_content(
                        model=resolved_model,
                        contents=content,
                        config=config,
                    )
                    response_embeddings = getattr(response, "embeddings", None) or []
                    if len(response_embeddings) != 1:
                        raise GeminiProviderError(
                            "Gemini returned an unexpected number of embeddings"
                        )
                    values = tuple(
                        float(v)
                        for v in (getattr(response_embeddings[0], "values", None) or [])
                    )
                    try:
                        parsed = Embedding(
                            values=values,
                            provider=self.provider_name,
                            model=resolved_model,
                            dimensions=resolved_dimensions,
                            task_type=task_type,
                        )
                    except ValueError as exc:
                        raise GeminiProviderError(
                            "Gemini returned embedding with unexpected dimensions"
                        ) from exc
                    break
                except GeminiProviderError:
                    raise
                except Exception as exc:
                    last_error = exc
                    if not _is_retryable_error(exc):
                        _raise_rejected_error(
                            exc, "Gemini multimodal embedding request was rejected"
                        )
                    if attempt < max_attempts - 1:
                        _sleep_if_retry_after(exc)

            if parsed is None:
                raise GeminiProviderError(
                    "Gemini multimodal embedding request failed"
                ) from last_error
            results.append(parsed)

        return results


def _resolve_gemini_capabilities(model: str) -> ModelCapabilities:
    """Return verified capabilities for Gemini chat models."""
    lowered = str(model or "").lower()
    is_multimodal = "gemini-" in lowered
    return ModelCapabilities(
        structured_output=True,
        structured_output_strict=False,
        tool_calling=True,
        streaming=True,
        multimodal=is_multimodal,
    )


def _normalize_gemini_exception(exc: Exception) -> LLMProviderError:
    """Map Gemini / LangChain exceptions onto normalized provider errors."""
    if isinstance(exc, LLMProviderError):
        return exc
    if isinstance(exc, TimeoutError):
        return ProviderTimeoutError("Gemini request timed out")
    status_code = _error_status_code(exc)
    if status_code == 429 or "429" in str(exc) or "resource_exhausted" in str(exc).lower():
        category = classify_429_error(exc)
        return GeminiQuotaError(
            f"Gemini quota exhausted ({category.value})",
            category=category,
        )
    msg_lower = str(exc).lower()
    if status_code in {401, 403} or "api key" in msg_lower or "credentials" in msg_lower:
        return GeminiCredentialsError("Gemini credentials rejected or missing")
    return GeminiProviderError(f"Gemini request failed: {type(exc).__name__}")


def _extract_langchain_usage(response: Any) -> TokenUsage:
    """Extract normalized token counts from a LangChain AIMessage or response."""
    usage_meta = getattr(response, "usage_metadata", None)
    if isinstance(usage_meta, Mapping):
        prompt = int(usage_meta.get("input_tokens") or usage_meta.get("prompt_tokens") or 0)
        completion = int(
            usage_meta.get("output_tokens") or usage_meta.get("completion_tokens") or 0
        )
        total = int(usage_meta.get("total_tokens") or (prompt + completion))
        return TokenUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
        )
    return TokenUsage()


def _extract_chunk_text(chunk: Any) -> str:
    """Extract incremental text from a LangChain streaming AIMessageChunk."""
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


class GeminiChatModelAdapter(ChatModelAdapter):
    """LangChain ChatGoogleGenerativeAI adapter behind the provider-independent contract."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        *,
        app_settings: AppSettings | None = None,
        chat_model: Any | None = None,
    ) -> None:
        application_settings = app_settings or get_settings()
        self.settings = settings or application_settings.generation
        self.model_name = str(self.settings.model or "")
        self.capabilities = _resolve_gemini_capabilities(self.model_name)

        if chat_model is not None:
            self._keys: tuple[str, ...] = ()
            self._models: dict[str, Any] = {"injected": chat_model}
            self._key_cycle = itertools.cycle(["injected"])
            return

        self._keys = self._configured_keys(self.settings)
        _validate_provider_settings(
            self.settings,
            credentials_available=bool(self._keys),
        )
        self._models = {
            key: ChatGoogleGenerativeAI(
                model=self.model_name,
                google_api_key=key,
                timeout=self.settings.timeout_seconds,
                max_retries=self.settings.max_retries,
                disable_streaming=False,
            )
            for key in self._keys
        }
        self._key_cycle = itertools.cycle(self._keys)

    @staticmethod
    def _configured_keys(settings: ProviderSettings) -> tuple[str, ...]:
        if settings.provider.lower() != GeminiChatModelAdapter.provider_name:
            raise ValueError(
                f"GeminiChatModelAdapter does not support provider '{settings.provider}'"
            )
        keys: list[str] = []
        if settings.api_key and settings.api_key.strip():
            keys.append(settings.api_key.strip())
        for env_name in (
            "GENERATION_API_KEY",
            "GEMINI_API_KEY_1",
            "GEMINI_API_KEY_2",
            "GEMINI_API_KEY_3",
            "GEMINI_API_KEY_4",
            "GEMINI_API_KEY",
        ):
            val = (os.getenv(env_name) or "").strip()
            if val and val not in keys:
                keys.append(val)
        if not keys:
            raise GeminiCredentialsError(
                "Gemini chat credentials are not configured"
            )
        return tuple(keys)

    def get_chat_model(self) -> Any:
        """Return the configured LangChain BaseChatModel instance."""
        key = next(self._key_cycle)
        return self._models[key]

    def _iter_models(self) -> list[Any]:
        """Return all configured chat models starting from the next round-robin key."""
        count = max(1, len(self._models))
        return [self._models[next(self._key_cycle)] for _ in range(count)]

    @staticmethod
    def _is_retryable_key_error(norm_exc: LLMProviderError) -> bool:
        return isinstance(norm_exc, (ProviderQuotaError, ProviderCredentialsError))

    def invoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        """Synchronously invoke the underlying LangChain chat model, rotating across keys on quota/auth errors."""
        last_exc: LLMProviderError | None = None
        for model in self._iter_models():
            try:
                return model.invoke(list(messages), **kwargs)
            except Exception as exc:
                norm = _normalize_gemini_exception(exc)
                last_exc = norm
                if self._is_retryable_key_error(norm):
                    continue
                raise norm from exc
        assert last_exc is not None
        raise last_exc

    async def ainvoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        """Asynchronously invoke the underlying LangChain chat model, rotating across keys on quota/auth errors."""
        last_exc: LLMProviderError | None = None
        for model in self._iter_models():
            try:
                return await model.ainvoke(list(messages), **kwargs)
            except Exception as exc:
                norm = _normalize_gemini_exception(exc)
                last_exc = norm
                if self._is_retryable_key_error(norm):
                    continue
                raise norm from exc
        assert last_exc is not None
        raise last_exc

    async def astream(self, messages: Sequence[Any], **kwargs: Any) -> AsyncIterator[str]:
        """Asynchronously stream incremental text tokens, rotating across keys on quota/auth errors."""
        self.require_capability("streaming")
        last_exc: LLMProviderError | None = None
        for model in self._iter_models():
            emitted = False
            try:
                async for chunk in model.astream(list(messages), **kwargs):
                    text = _extract_chunk_text(chunk)
                    if text:
                        emitted = True
                        yield text
                return
            except Exception as exc:
                norm = _normalize_gemini_exception(exc)
                last_exc = norm
                if not emitted and self._is_retryable_key_error(norm):
                    continue
                raise norm from exc
        assert last_exc is not None
        raise last_exc

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        """Verify structured output support and return a structured-output Runnable with key rotation."""
        self.require_capability("structured_output")
        strict = bool(kwargs.pop("strict", False))
        if strict and not self.capabilities.structured_output_strict:
            raise ProviderCapabilityError(
                "Gemini does not provide a portable strict structured-output guarantee"
            )
        from langchain_core.runnables import RunnableLambda

        models = self._iter_models()
        if len(models) == 1:
            return models[0].with_structured_output(schema, **kwargs)

        def _invoke_with_rotation(messages: Any) -> Any:
            last_exc: Exception | None = None
            for model in self._iter_models():
                try:
                    return model.with_structured_output(schema, **kwargs).invoke(messages)
                except Exception as exc:
                    norm = _normalize_gemini_exception(exc)
                    last_exc = norm
                    if self._is_retryable_key_error(norm):
                        continue
                    raise norm from exc
            assert last_exc is not None
            raise last_exc

        return RunnableLambda(_invoke_with_rotation)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        """Verify tool-calling support and bind LangChain @tool definitions."""
        self.require_capability("tool_calling")
        return self.get_chat_model().bind_tools(list(tools), **kwargs)

    def extract_usage(self, response: Any) -> TokenUsage:
        return _extract_langchain_usage(response)

    def normalize_error(self, error: Exception) -> LLMProviderError:
        return _normalize_gemini_exception(error)


class GeminiLangChainEmbeddingsAdapter(EmbeddingModelAdapter):
    """LangChain GoogleGenerativeAIEmbeddings adapter behind the embedding contract."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        *,
        app_settings: AppSettings | None = None,
        embeddings_model: Any | None = None,
    ) -> None:
        application_settings = app_settings or get_settings()
        self.settings = settings or application_settings.embedding
        self.model_name = str(self.settings.model or "")
        self.dimensions = int(self.settings.dimensions or 768)

        if embeddings_model is not None:
            self._model = embeddings_model
            return

        if self.settings.provider.lower() != self.provider_name:
            raise ValueError(
                f"GeminiLangChainEmbeddingsAdapter does not support provider '{self.settings.provider}'"
            )
        embedding_key = (
            self.settings.api_key
            or os.getenv("EMBEDDING_API_KEY")
            or os.getenv("GEMINI_API_KEY")
        )
        _validate_provider_settings(
            self.settings,
            credentials_available=bool(embedding_key),
        )
        self._model = GoogleGenerativeAIEmbeddings(
            model=self.model_name,
            google_api_key=embedding_key,
            output_dimensionality=self.dimensions,
        )

    def get_embeddings_model(self) -> Any:
        return self._model

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            vectors = self._model.embed_documents(list(texts))
            return [[float(v) for v in vec] for vec in vectors]
        except Exception as exc:
            raise _normalize_gemini_exception(exc) from exc

    def embed_query(self, text: str) -> list[float]:
        try:
            vector = self._model.embed_query(text)
            return [float(v) for v in vector]
        except Exception as exc:
            raise _normalize_gemini_exception(exc) from exc
