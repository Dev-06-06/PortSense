"""Construction and lifecycle management for configured LLM providers."""

from __future__ import annotations

from threading import Lock

from app.core.config import get_settings
from app.llm.providers.base import EmbeddingProvider, TextGenerationProvider
from app.llm.providers.gemini import GeminiEmbeddingProvider, GeminiTextProvider

_text_provider: TextGenerationProvider | None = None
_embedding_provider: EmbeddingProvider | None = None
_provider_lock = Lock()


def get_text_provider() -> TextGenerationProvider:
    """Return the cached provider configured for text generation."""
    global _text_provider
    cached_provider = _text_provider
    if cached_provider is not None:
        return cached_provider

    with _provider_lock:
        if _text_provider is None:
            settings = get_settings()
            provider_name = settings.generation.provider.lower()
            if provider_name != GeminiTextProvider.provider_name:
                raise ValueError(
                    f"Unsupported text generation provider: {provider_name}"
                )
            _text_provider = GeminiTextProvider(
                settings=settings.generation,
                app_settings=settings,
            )
        cached_provider = _text_provider

    if cached_provider is None:
        raise RuntimeError("Text provider initialization did not produce a provider")
    return cached_provider


def get_embedding_provider() -> EmbeddingProvider:
    """Return the cached provider configured for embeddings."""
    global _embedding_provider
    cached_provider = _embedding_provider
    if cached_provider is not None:
        return cached_provider

    with _provider_lock:
        if _embedding_provider is None:
            settings = get_settings()
            provider_name = settings.embedding.provider.lower()
            if provider_name != GeminiEmbeddingProvider.provider_name:
                raise ValueError(f"Unsupported embedding provider: {provider_name}")
            _embedding_provider = GeminiEmbeddingProvider(
                settings=settings.embedding,
                app_settings=settings,
            )
        cached_provider = _embedding_provider

    if cached_provider is None:
        raise RuntimeError(
            "Embedding provider initialization did not produce a provider"
        )
    return cached_provider


def reset_provider_cache() -> None:
    """Clear cached providers for tests or explicit configuration reloads."""
    global _text_provider, _embedding_provider
    with _provider_lock:
        _text_provider = None
        _embedding_provider = None
