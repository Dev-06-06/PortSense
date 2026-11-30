"""Provider-independent contracts for text generation, LangChain chat models, and embeddings."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Mapping, Sequence


class ModelTask(StrEnum):
    """Logical model roles allowing independent provider/model selection per task."""

    ROUTER = "router"
    GENERATION = "generation"
    PORTFOLIO_RISK = "portfolio_risk"
    MARKET_RESEARCH = "market_research"
    ADVISORY = "advisory"


@dataclass(frozen=True)
class ModelCapabilities:
    """Declared runtime capabilities verified before invoking provider features."""

    structured_output: bool = True
    structured_output_strict: bool = False
    tool_calling: bool = True
    streaming: bool = True
    multimodal: bool = False


@dataclass(frozen=True)
class TokenUsage:
    """Normalized token accounting across LLM providers."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


class LLMProviderError(RuntimeError):
    """Normalized base error raised by any model provider adapter."""


class ProviderCredentialsError(LLMProviderError):
    """Raised when required provider API credentials are missing or invalid."""


class ProviderQuotaError(LLMProviderError):
    """Raised when a provider rejects a request due to rate limit or quota exhaustion."""

    def __init__(self, message: str, *, category: str = "other_resource_exhaustion") -> None:
        super().__init__(message)
        self.category = category


class ProviderCapabilityError(LLMProviderError):
    """Raised when a selected model does not support a required capability."""


class ProviderTimeoutError(LLMProviderError):
    """Raised when a provider call exceeds the configured timeout."""


@dataclass(frozen=True)
class Message:
    """A model message with a provider-neutral role and text payload."""

    role: str
    content: str


@dataclass(frozen=True)
class StructuredOutputConfig:
    """Optional contract for structured model output."""

    name: str
    schema: Mapping[str, Any]
    strict: bool = True


@dataclass(frozen=True)
class GenerationParameters:
    """Optional generation controls shared across providers."""

    temperature: float | None = None
    max_output_tokens: int | None = None
    top_p: float | None = None
    top_k: int | None = None
    stop_sequences: tuple[str, ...] = ()


@dataclass(frozen=True)
class GenerationRequest:
    """Input accepted by a text generation provider."""

    prompt: str | None = None
    messages: tuple[Message, ...] = ()
    model: str | None = None
    structured_output: StructuredOutputConfig | None = None
    parameters: GenerationParameters = field(default_factory=GenerationParameters)

    def __post_init__(self) -> None:
        if bool(self.prompt) == bool(self.messages):
            raise ValueError("Provide exactly one of prompt or messages")


@dataclass(frozen=True)
class GenerationResponse:
    """Predictable provider-neutral generation result."""

    text: str
    provider: str
    model: str
    structured_output: Any | None = None
    usage: Mapping[str, int] = field(default_factory=dict)
    finish_reason: str | None = None


class TextGenerationProvider(ABC):
    """Abstract interface for providers that generate text."""

    @abstractmethod
    def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Generate a response or propagate the provider error."""


EmbeddingTask = str


@dataclass(frozen=True)
class Embedding:
    """One embedding vector and its provider metadata."""

    values: tuple[float, ...]
    provider: str
    model: str
    dimensions: int
    task_type: EmbeddingTask | None = None

    def __post_init__(self) -> None:
        if self.dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive")
        if len(self.values) != self.dimensions:
            raise ValueError(
                "Embedding value count must match the configured dimensions"
            )


@dataclass(frozen=True)
class MultimodalEmbeddingInput:
    """One multimodal embedding item containing text, image bytes, or both."""

    text: str | None = None
    image_bytes: bytes | None = None
    mime_type: str = "image/png"

    def __post_init__(self) -> None:
        has_text = bool(self.text and self.text.strip())
        has_image = bool(self.image_bytes)
        if not has_text and not has_image:
            raise ValueError("MultimodalEmbeddingInput requires text or image_bytes")


@dataclass(frozen=True)
class EmbeddingRequest:
    """Input accepted by an embedding provider."""

    texts: tuple[str, ...]
    task_type: EmbeddingTask | None = None
    dimensions: int | None = None
    model: str | None = None

    def __post_init__(self) -> None:
        if not self.texts:
            raise ValueError("At least one text is required for embedding")
        if any(not text for text in self.texts):
            raise ValueError("Embedding text cannot be empty")
        if self.dimensions is not None and self.dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive")


class EmbeddingProvider(ABC):
    """Abstract interface for providers that generate embeddings."""

    @abstractmethod
    def embed(self, request: EmbeddingRequest) -> list[Embedding]:
        """Embed texts or propagate the provider error.

        Implementations must return exactly one embedding for each input text
        and preserve the input order in the returned list.
        """

    def embed_one(
        self,
        text: str,
        *,
        task_type: EmbeddingTask | None = None,
        dimensions: int | None = None,
        model: str | None = None,
    ) -> Embedding:
        """Convenience method for providers supporting batch embedding."""
        results = self.embed(
            EmbeddingRequest(
                texts=(text,),
                task_type=task_type,
                dimensions=dimensions,
                model=model,
            )
        )
        if len(results) != 1:
            raise ValueError("Embedding provider returned an unexpected result count")
        return results[0]

    def embed_many(
        self,
        texts: Sequence[str],
        *,
        task_type: EmbeddingTask | None = None,
        dimensions: int | None = None,
        model: str | None = None,
    ) -> list[Embedding]:
        """Convenience method for embedding a sequence of texts."""
        return self.embed(
            EmbeddingRequest(
                texts=tuple(texts),
                task_type=task_type,
                dimensions=dimensions,
                model=model,
            )
        )

    def embed_multimodal(
        self,
        items: Sequence[MultimodalEmbeddingInput],
        *,
        task_type: EmbeddingTask | None = None,
        dimensions: int | None = None,
        model: str | None = None,
    ) -> list[Embedding]:
        """Embed multimodal (text + optional image) inputs."""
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
        raise ProviderCapabilityError(
            "Configured embedding provider does not support multimodal image inputs"
        )


class ChatModelAdapter(ABC):
    """Provider-independent LangChain chat-model adapter with verified capabilities."""

    provider_name: str
    model_name: str
    capabilities: ModelCapabilities

    def require_capability(self, capability: str) -> None:
        """Verify that the configured model supports the requested feature."""
        if not bool(getattr(self.capabilities, capability, False)):
            raise ProviderCapabilityError(
                f"Provider '{self.provider_name}' model '{self.model_name}' "
                f"does not support capability '{capability}'"
            )

    @abstractmethod
    def get_chat_model(self) -> Any:
        """Return the underlying LangChain BaseChatModel instance."""

    @abstractmethod
    def invoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        """Synchronously invoke the chat model with normalized error handling."""

    @abstractmethod
    async def ainvoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        """Asynchronously invoke the chat model with normalized error handling."""

    @abstractmethod
    def astream(self, messages: Sequence[Any], **kwargs: Any) -> AsyncIterator[str]:
        """Asynchronously stream text chunks from the chat model."""

    @abstractmethod
    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        """Return a Runnable producing validated structured output after capability check."""

    @abstractmethod
    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        """Return a Runnable with LangChain tools bound after capability check."""

    @abstractmethod
    def extract_usage(self, response: Any) -> TokenUsage:
        """Extract normalized token usage metadata from a model response."""

    @abstractmethod
    def normalize_error(self, error: Exception) -> LLMProviderError:
        """Map provider-specific exceptions to normalized provider error types."""


class EmbeddingModelAdapter(ABC):
    """Provider-independent LangChain embeddings adapter with dimension tracking."""

    provider_name: str
    model_name: str
    dimensions: int

    @abstractmethod
    def get_embeddings_model(self) -> Any:
        """Return the underlying LangChain Embeddings instance."""

    @abstractmethod
    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of documents for indexing."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a single retrieval query."""
