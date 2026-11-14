"""Gemini implementations of the provider-independent LLM interfaces."""

from __future__ import annotations

import itertools
import json
import os
from dataclasses import dataclass
from typing import Any

import httpx
from google import genai
from google.genai import types

from app.core.config import AppSettings, ProviderSettings, get_settings
from app.llm.providers.base import (
    Embedding,
    EmbeddingProvider,
    EmbeddingRequest,
    GenerationRequest,
    GenerationResponse,
    Message,
    TextGenerationProvider,
)

SUPPORTED_MESSAGE_ROLES = frozenset({"system", "user", "assistant"})


class GeminiProviderError(RuntimeError):
    """Raised when Gemini cannot satisfy a provider request."""


class GeminiCredentialsError(GeminiProviderError):
    """Raised when required Gemini credentials are not configured."""


def _message_content(message: Message) -> types.Content:
    if message.role not in SUPPORTED_MESSAGE_ROLES:
        raise ValueError(f"Unsupported message role: {message.role}")
    role = "model" if message.role == "assistant" else message.role
    return types.Content(role=role, parts=[types.Part(text=message.content)])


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

    status_code = getattr(error, "status_code", None) or getattr(error, "code", None)
    if isinstance(status_code, int):
        return status_code == 429 or 500 <= status_code <= 599

    return isinstance(
        error,
        (
            ConnectionError,
            OSError,
            TimeoutError,
            httpx.TransportError,
        ),
    )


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
        for _ in range(max_attempts):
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
                    raise GeminiProviderError(
                        "Gemini generation request was rejected"
                    ) from exc

        raise GeminiProviderError("Gemini generation request failed") from last_error


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Synchronous Gemini embedding provider with deterministic ordering."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        *,
        app_settings: AppSettings | None = None,
    ) -> None:
        application_settings = app_settings or get_settings()
        self.settings = settings or application_settings.embedding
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
        for text in request.texts:
            last_error: Exception | None = None
            succeeded = False
            for _ in range(max_attempts):
                try:
                    response = self._client.models.embed_content(
                        model=model,
                        contents=text,
                        config=types.EmbedContentConfig(
                            task_type=request.task_type,
                            output_dimensionality=dimensions,
                        ),
                    )
                    response_embeddings = getattr(response, "embeddings", None)
                    if response_embeddings is None or len(response_embeddings) != 1:
                        raise GeminiProviderError(
                            "Gemini returned an unexpected number of embeddings"
                        )
                    values = tuple(
                        float(value)
                        for value in (
                            getattr(response_embeddings[0], "values", None) or []
                        )
                    )
                    embeddings.append(
                        Embedding(
                            values=values,
                            provider=self.provider_name,
                            model=model,
                            dimensions=dimensions,
                            task_type=request.task_type,
                        )
                    )
                    succeeded = True
                    break
                except GeminiProviderError as exc:
                    last_error = exc
                    break
                except Exception as exc:
                    last_error = exc
                    if not _is_retryable_error(exc):
                        raise GeminiProviderError(
                            "Gemini embedding request was rejected"
                        ) from exc
            else:
                raise GeminiProviderError(
                    "Gemini embedding request failed"
                ) from last_error

            if not succeeded:
                raise GeminiProviderError("Gemini embedding request failed") from last_error

        if len(embeddings) != len(request.texts):
            raise GeminiProviderError(
                "Gemini returned an unexpected number of embeddings"
            )
        return embeddings
