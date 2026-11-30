"""Retrieval contracts."""

from .exceptions import (
    EmbeddingRetrievalError,
    KeywordSearchError,
    RetrievalError,
    VectorSearchError,
)
from .fusion import DEFAULT_RRF_K, reciprocal_rank_fusion
from .service import HybridRetrievalService
from .schemas import (
    RetrievalRequest,
    RetrievalResponse,
    RetrievalService,
    RetrievalSource,
    RetrievedDocumentReference,
)

__all__ = [
    "DEFAULT_RRF_K",
    "EmbeddingRetrievalError",
    "HybridRetrievalService",
    "KeywordSearchError",
    "RetrievalError",
    "RetrievalRequest",
    "RetrievalResponse",
    "RetrievalService",
    "RetrievalSource",
    "RetrievedDocumentReference",
    "VectorSearchError",
    "reciprocal_rank_fusion",
]
