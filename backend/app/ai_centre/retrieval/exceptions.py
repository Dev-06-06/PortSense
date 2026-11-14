"""Typed failures raised by AI Centre retrieval adapters."""


class RetrievalError(RuntimeError):
    """Base class for retrieval failures."""


class EmbeddingRetrievalError(RetrievalError):
    """Raised when the query embedding cannot be produced."""


class VectorSearchError(RetrievalError):
    """Raised when Atlas Vector Search fails."""


class KeywordSearchError(RetrievalError):
    """Raised when Atlas Search fails."""
