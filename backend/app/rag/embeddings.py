"""Embedding compatibility helpers for PortSense RAG flows."""

from __future__ import annotations

from app.llm.model_factory import get_embedding_provider
from app.llm.providers.base import EmbeddingRequest


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of documents for retrieval.

    Args:
        texts: Texts to embed.

    Returns:
        A list of embedding vectors in the same order as the input texts.

    Raises:
        Provider errors are propagated to the caller.
    """

    if not texts:
        return []

    results = get_embedding_provider().embed(
        EmbeddingRequest(
            texts=tuple(texts),
            task_type="RETRIEVAL_DOCUMENT",
        )
    )
    return [list(embedding.values) for embedding in results]


def embed_query(text: str) -> list[float]:
    """Embed a retrieval query.

    Args:
        text: Query text to embed.

    Returns:
        The embedding vector for the query.

    Raises:
        Provider errors are propagated to the caller.
    """

    embedding = get_embedding_provider().embed_one(
        text,
        task_type="RETRIEVAL_QUERY",
    )
    return list(embedding.values)