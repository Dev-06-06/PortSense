"""Construction and lifecycle management for configured LLM and LangChain providers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from threading import Lock
from typing import Any

from langchain_core.runnables import RunnableLambda

from app.core.config import AppSettings, ProviderSettings, get_settings
from app.llm.providers.base import (
    ChatModelAdapter,
    EmbeddingModelAdapter,
    EmbeddingProvider,
    LLMProviderError,
    GenerationRequest,
    GenerationResponse,
    ModelCapabilities,
    ModelTask,
    ProviderCredentialsError,
    ProviderQuotaError,
    ProviderTimeoutError,
    TextGenerationProvider,
    TokenUsage,
)
from app.llm.providers.gemini import (
    GeminiChatModelAdapter,
    GeminiEmbeddingProvider,
    GeminiLangChainEmbeddingsAdapter,
    GeminiTextProvider,
)
from app.llm.providers.groq import (
    GroqChatModelAdapter,
    GroqTextProvider,
)

ChatAdapterFactory = Callable[[ProviderSettings, AppSettings], ChatModelAdapter]
EmbeddingAdapterFactory = Callable[[ProviderSettings, AppSettings], EmbeddingModelAdapter]

_text_provider: TextGenerationProvider | None = None
_embedding_provider: EmbeddingProvider | None = None
_chat_adapters: dict[str, ChatModelAdapter] = {}
_langchain_embedding_adapter: EmbeddingModelAdapter | None = None
_provider_lock = Lock()

_CHAT_ADAPTER_REGISTRY: dict[str, ChatAdapterFactory] = {
    GeminiChatModelAdapter.provider_name: lambda ps, app_s: GeminiChatModelAdapter(
        settings=ps, app_settings=app_s
    ),
    GroqChatModelAdapter.provider_name: lambda ps, app_s: GroqChatModelAdapter(
        settings=ps, app_settings=app_s
    ),
}
_EMBEDDING_ADAPTER_REGISTRY: dict[str, EmbeddingAdapterFactory] = {
    GeminiLangChainEmbeddingsAdapter.provider_name: lambda ps, app_s: GeminiLangChainEmbeddingsAdapter(
        settings=ps, app_settings=app_s
    ),
}


def register_chat_provider(
    provider_name: str,
    factory: ChatAdapterFactory,
) -> None:
    """Register a ChatModelAdapter factory for future provider interchangeability (e.g. openai, anthropic, groq)."""
    normalized = str(provider_name or "").strip().lower()
    if not normalized:
        raise ValueError("provider_name is required")
    with _provider_lock:
        _CHAT_ADAPTER_REGISTRY[normalized] = factory
        _chat_adapters.clear()


def register_embedding_provider(
    provider_name: str,
    factory: EmbeddingAdapterFactory,
) -> None:
    """Register an EmbeddingModelAdapter factory for future provider interchangeability."""
    normalized = str(provider_name or "").strip().lower()
    if not normalized:
        raise ValueError("provider_name is required")
    with _provider_lock:
        _EMBEDDING_ADAPTER_REGISTRY[normalized] = factory


def list_registered_chat_providers() -> tuple[str, ...]:
    """Return the registered chat model provider identifiers."""
    return tuple(sorted(_CHAT_ADAPTER_REGISTRY.keys()))


class FallbackTextProvider(TextGenerationProvider):
    """Wraps a primary TextGenerationProvider and falls back across ordered providers."""

    def __init__(
        self,
        primary: TextGenerationProvider,
        fallback: TextGenerationProvider | Sequence[TextGenerationProvider],
    ) -> None:
        self._primary = primary
        self._fallbacks: tuple[TextGenerationProvider, ...] = (
            (fallback,)
            if isinstance(fallback, TextGenerationProvider)
            else tuple(fallback)
        )

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        last_exc: Exception | None = None
        for provider in (self._primary, *self._fallbacks):
            try:
                return provider.generate(request)
            except Exception as exc:
                last_exc = exc
                if FallbackChatModelAdapter._is_quota_error(exc):
                    continue
                raise
        assert last_exc is not None
        raise last_exc


def _build_text_provider_for(
    provider_name: str,
    ps: ProviderSettings,
    app_s: AppSettings,
) -> TextGenerationProvider | None:
    if provider_name == GeminiTextProvider.provider_name:
        return GeminiTextProvider(settings=ps, app_settings=app_s)
    if provider_name == GroqTextProvider.provider_name:
        return GroqTextProvider(settings=ps, app_settings=app_s)
    return None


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
            primary = _build_text_provider_for(provider_name, settings.generation, settings)
            if primary is None:
                raise ValueError(f"Unsupported text generation provider: {provider_name}")

            fallbacks: list[TextGenerationProvider] = []
            for fb_provider, fb_model in settings.task_fallbacks("generation"):
                fb_key = settings.api_key_for_provider(fb_provider)
                if not fb_key:
                    continue
                fb_settings = ProviderSettings(
                    provider=fb_provider,
                    api_key=fb_key,
                    model=fb_model,
                    timeout_seconds=settings.generation.timeout_seconds,
                    max_retries=settings.generation.max_retries,
                )
                fb_inst = _build_text_provider_for(fb_provider, fb_settings, settings)
                if fb_inst is not None:
                    fallbacks.append(fb_inst)

            _text_provider = FallbackTextProvider(primary, fallbacks) if fallbacks else primary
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


class FallbackChatModelAdapter(ChatModelAdapter):
    """Wraps a primary ChatModelAdapter and falls back across ordered secondary adapters."""

    def __init__(
        self,
        primary: ChatModelAdapter,
        fallback: ChatModelAdapter | Sequence[ChatModelAdapter],
    ) -> None:
        self._primary = primary
        self._fallbacks: tuple[ChatModelAdapter, ...] = (
            (fallback,)
            if isinstance(fallback, ChatModelAdapter)
            else tuple(fallback)
        )
        self.provider_name = primary.provider_name
        self.model_name = primary.model_name
        self.capabilities = primary.capabilities

    @staticmethod
    def _is_quota_error(exc: Exception) -> bool:
        current: BaseException | None = exc
        seen: set[int] = set()
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            if isinstance(
                current,
                (ProviderQuotaError, ProviderCredentialsError, ProviderTimeoutError),
            ):
                return True
            tname = type(current).__name__.lower()
            msg = str(current).lower()
            if (
                "ratelimit" in tname
                or "quota" in tname
                or "resource_exhausted" in msg
                or "quota exceeded" in msg
                or "too large" in msg
                or "(413)" in msg
                or "(429)" in msg
                or "(404)" in msg
                or "(503)" in msg
            ):
                return True
            current = current.__cause__ or current.__context__
        return False

    def get_chat_model(self) -> Any:
        return self._primary.get_chat_model()

    def invoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        last_exc: Exception | None = None
        for adapter in (self._primary, *self._fallbacks):
            try:
                return adapter.invoke(messages, **kwargs)
            except Exception as exc:
                last_exc = exc
                if self._is_quota_error(exc):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    async def ainvoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        last_exc: Exception | None = None
        for adapter in (self._primary, *self._fallbacks):
            try:
                return await adapter.ainvoke(messages, **kwargs)
            except Exception as exc:
                last_exc = exc
                if self._is_quota_error(exc):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    async def astream(self, messages: Sequence[Any], **kwargs: Any) -> AsyncIterator[str]:
        last_exc: Exception | None = None
        for adapter in (self._primary, *self._fallbacks):
            emitted = False
            try:
                async for chunk in adapter.astream(messages, **kwargs):
                    emitted = True
                    yield chunk
                return
            except Exception as exc:
                last_exc = exc
                if not emitted and self._is_quota_error(exc):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        runnables = [
            adapter.with_structured_output(schema, **kwargs)
            for adapter in (self._primary, *self._fallbacks)
        ]

        def _invoke(messages: Any) -> Any:
            last_exc: Exception | None = None
            for runnable in runnables:
                try:
                    return runnable.invoke(messages)
                except Exception as exc:
                    last_exc = exc
                    if self._is_quota_error(exc):
                        continue
                    raise
            assert last_exc is not None
            raise last_exc

        return RunnableLambda(_invoke)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self._primary.bind_tools(tools, **kwargs)

    def extract_usage(self, response: Any) -> TokenUsage:
        return self._primary.extract_usage(response)

    def normalize_error(self, error: Exception) -> LLMProviderError:
        return self._primary.normalize_error(error)


def _build_multi_tier_adapter(
    *,
    provider_name: str,
    task_key: str,
    task_settings: ProviderSettings,
    settings: AppSettings,
    configured_adapter: ChatModelAdapter,
) -> ChatModelAdapter:
    """Build ordered primary + fallback chain strictly from .env task_fallbacks."""
    if provider_name not in {
        GeminiChatModelAdapter.provider_name,
        GroqChatModelAdapter.provider_name,
    }:
        return configured_adapter

    fallback_specs = settings.task_fallbacks(task_key)
    if not fallback_specs:
        return configured_adapter

    fallback_adapters: list[ChatModelAdapter] = []
    for fb_provider, fb_model in fallback_specs:
        factory = _CHAT_ADAPTER_REGISTRY.get(fb_provider)
        if factory is None:
            continue
        fb_key = settings.api_key_for_provider(fb_provider)
        if not fb_key:
            continue
        fb_settings = ProviderSettings(
            provider=fb_provider,
            api_key=fb_key,
            model=fb_model,
            timeout_seconds=task_settings.timeout_seconds,
            max_retries=task_settings.max_retries,
        )
        fallback_adapters.append(factory(fb_settings, settings))

    if not fallback_adapters:
        return configured_adapter
    return FallbackChatModelAdapter(configured_adapter, fallback_adapters)


def get_chat_adapter(task: ModelTask | str = ModelTask.GENERATION) -> ChatModelAdapter:
    """Return a cached provider-independent LangChain ChatModelAdapter for a logical task."""
    task_key = str(task.value if isinstance(task, ModelTask) else task).strip().lower() or "generation"
    cached = _chat_adapters.get(task_key)
    if cached is not None:
        return cached

    with _provider_lock:
        cached = _chat_adapters.get(task_key)
        if cached is None:
            settings = get_settings()
            task_settings = settings.provider_settings_for_task(task_key)
            provider_name = str(task_settings.provider or "").strip().lower()
            factory = _CHAT_ADAPTER_REGISTRY.get(provider_name)
            if factory is None:
                raise ValueError(
                    f"Unsupported LangChain chat provider for task '{task_key}': {provider_name}"
                )
            cached = factory(task_settings, settings)
            cached = _build_multi_tier_adapter(
                provider_name=provider_name,
                task_key=task_key,
                task_settings=task_settings,
                settings=settings,
                configured_adapter=cached,
            )
            _chat_adapters[task_key] = cached
        return cached


def get_chat_model(task: ModelTask | str = ModelTask.GENERATION) -> Any:
    """Return the LangChain BaseChatModel configured for the requested logical task."""
    return get_chat_adapter(task).get_chat_model()


def get_model_capabilities(task: ModelTask | str = ModelTask.GENERATION) -> ModelCapabilities:
    """Return declared capabilities for the chat model configured for a task."""
    return get_chat_adapter(task).capabilities


def get_langchain_embedding_adapter() -> EmbeddingModelAdapter:
    """Return the cached LangChain EmbeddingModelAdapter."""
    global _langchain_embedding_adapter
    if _langchain_embedding_adapter is not None:
        return _langchain_embedding_adapter

    with _provider_lock:
        if _langchain_embedding_adapter is None:
            settings = get_settings()
            provider_name = str(settings.embedding.provider or "").strip().lower()
            factory = _EMBEDDING_ADAPTER_REGISTRY.get(provider_name)
            if factory is None:
                raise ValueError(
                    f"Unsupported LangChain embedding provider: {provider_name}"
                )
            _langchain_embedding_adapter = factory(settings.embedding, settings)
        return _langchain_embedding_adapter


def get_langchain_embeddings() -> Any:
    """Return the configured LangChain Embeddings instance."""
    return get_langchain_embedding_adapter().get_embeddings_model()


def reset_provider_cache() -> None:
    """Clear cached providers for tests or explicit configuration reloads."""
    global _text_provider, _embedding_provider, _langchain_embedding_adapter
    with _provider_lock:
        _text_provider = None
        _embedding_provider = None
        _langchain_embedding_adapter = None
        _chat_adapters.clear()
