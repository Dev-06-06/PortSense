"""Provider-independent contracts for text generation and embeddings."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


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
