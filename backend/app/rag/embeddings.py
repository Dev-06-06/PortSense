"""Embedding compatibility helpers for PortSense RAG flows."""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.model_factory import get_embedding_provider
from app.llm.providers.base import EmbeddingRequest, MultimodalEmbeddingInput
from app.rag.index_enforcement import EMBEDDING_DIMENSIONS


def _validate_vector_dimensions(vectors: list[list[float]]) -> list[list[float]]:
    for vec in vectors:
        if len(vec) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"Embedding dimensions ({len(vec)}) do not match rag_vector_index ({EMBEDDING_DIMENSIONS})"
            )
    return vectors


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of documents for retrieval."""
    if not texts:
        return []

    results = get_embedding_provider().embed(
        EmbeddingRequest(
            texts=tuple(texts),
            task_type="RETRIEVAL_DOCUMENT",
        )
    )
    return _validate_vector_dimensions([list(embedding.values) for embedding in results])


def embed_multimodal_chunks(
    items: Sequence[MultimodalEmbeddingInput],
) -> list[list[float]]:
    """Embed text + optional page image chunks using Gemini Embedding 2."""
    if not items:
        return []

    if all(item.image_bytes is None and item.text for item in items):
        return embed_texts([str(item.text) for item in items])

    results = get_embedding_provider().embed_multimodal(
        list(items),
        task_type="RETRIEVAL_DOCUMENT",
        dimensions=EMBEDDING_DIMENSIONS,
    )
    return _validate_vector_dimensions([list(embedding.values) for embedding in results])


def embed_query(text: str) -> list[float]:
    """Embed a retrieval query."""
    embedding = get_embedding_provider().embed_one(
        text,
        task_type="RETRIEVAL_QUERY",
    )
    vector = list(embedding.values)
    if len(vector) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Query embedding dimensions ({len(vector)}) do not match rag_vector_index ({EMBEDDING_DIMENSIONS})"
        )
    return vector
