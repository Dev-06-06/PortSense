"""Hybrid retrieval service for the AI Centre."""

from __future__ import annotations

import logging
from time import perf_counter
from typing import Any, Callable

from app.ai_centre.retrieval.exceptions import (
    EmbeddingRetrievalError,
    KeywordSearchError,
    RetrievalError,
    VectorSearchError,
)
from app.ai_centre.retrieval.fusion import reciprocal_rank_fusion
from app.ai_centre.retrieval.schemas import (
    RetrievalRequest,
    RetrievalResponse,
    RetrievalService,
    RetrievedDocumentReference,
)
from app.ai_centre.retrieval.search import keyword_search, vector_search

logger = logging.getLogger(__name__)


class HybridRetrievalService(RetrievalService):
    """Execute selected retrieval strategies and fuse their ranked results."""

    def __init__(
        self,
        *,
        collection: Any | None = None,
        embed_query: Callable[[str], list[float]] | None = None,
        rrf_k: int = 60,
    ) -> None:
        self._collection = collection
        self._embed_query = embed_query
        self._rrf_k = rrf_k

    def retrieve(self, request: RetrievalRequest) -> RetrievalResponse:
        """Return bounded hybrid results or propagate a typed retrieval error."""

        started = perf_counter()
        if not request.sources:
            raise ValueError("At least one retrieval source is required")
        requested_sources = set(request.sources)
        vector_results: list[RetrievedDocumentReference] = []
        keyword_results: list[RetrievedDocumentReference] = []
        vector_error: RetrievalError | None = None
        keyword_error: RetrievalError | None = None

        try:
            vector_results = vector_search(
                request,
                collection=self._collection,
                **(
                    {"embed_query": self._embed_query}
                    if self._embed_query is not None
                    else {}
                ),
            )
        except (EmbeddingRetrievalError, VectorSearchError) as exc:
            vector_error = exc
            logger.warning(
                "AI Centre vector search failed; continuing with keyword search (%s)",
                type(exc).__name__,
            )

        try:
            keyword_results = keyword_search(
                request,
                collection=self._collection,
            )
        except KeywordSearchError as exc:
            keyword_error = exc
            logger.warning(
                "AI Centre keyword search failed; continuing with vector search (%s)",
                type(exc).__name__,
            )

        if vector_error is not None and keyword_error is not None:
            raise RetrievalError("Both vector and keyword retrieval failed") from vector_error

        fused = reciprocal_rank_fusion(
            vector_results,
            keyword_results,
            k=self._rrf_k,
            limit=request.filters.max_results,
        )
        elapsed_ms = (perf_counter() - started) * 1000
        logger.info(
            "AI Centre hybrid retrieval sources=%s vector_count=%d "
            "keyword_count=%d fused_count=%d latency_ms=%.2f",
            ",".join(sorted(source.value for source in requested_sources)),
            len(vector_results),
            len(keyword_results),
            len(fused),
            elapsed_ms,
        )
        return RetrievalResponse(documents=fused)
