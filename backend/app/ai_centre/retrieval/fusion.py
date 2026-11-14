"""Reciprocal Rank Fusion for typed retrieval results."""

from __future__ import annotations

from collections.abc import Iterable

from app.ai_centre.retrieval.schemas import RetrievedDocumentReference

DEFAULT_RRF_K = 60


def _merge_ranked_results(
    results: Iterable[RetrievedDocumentReference],
    *,
    rank_field: str,
) -> dict[str, RetrievedDocumentReference]:
    merged: dict[str, RetrievedDocumentReference] = {}
    for rank, result in enumerate(results, start=1):
        original_rank = getattr(result, rank_field) or rank
        current = merged.get(result.chunk_id)
        if current is None:
            merged[result.chunk_id] = result.model_copy(
                update={rank_field: original_rank}
            )
            continue
        existing_rank = getattr(current, rank_field)
        if existing_rank is None or original_rank < existing_rank:
            merged[result.chunk_id] = current.model_copy(
                update={rank_field: original_rank}
            )
    return merged


def reciprocal_rank_fusion(
    vector_results: Iterable[RetrievedDocumentReference],
    keyword_results: Iterable[RetrievedDocumentReference],
    *,
    k: int = DEFAULT_RRF_K,
    limit: int | None = None,
) -> list[RetrievedDocumentReference]:
    """Fuse ranked lists without comparing their raw relevance scores."""

    if k <= 0:
        raise ValueError("RRF k must be positive")

    vector = _merge_ranked_results(vector_results, rank_field="vector_rank")
    keyword = _merge_ranked_results(keyword_results, rank_field="keyword_rank")
    by_chunk = dict(vector)
    for chunk_id, result in keyword.items():
        if chunk_id not in by_chunk:
            by_chunk[chunk_id] = result
        else:
            existing = by_chunk[chunk_id]
            by_chunk[chunk_id] = existing.model_copy(
                update={
                    "keyword_rank": result.keyword_rank,
                    "text": existing.text or result.text,
                    "title": existing.title or result.title,
                    "filename": existing.filename or result.filename,
                    "ticker": existing.ticker or result.ticker,
                    "publication_date": (
                        existing.publication_date or result.publication_date
                    ),
                    "page": existing.page or result.page,
                    "section": existing.section or result.section,
                    "citation": existing.citation or result.citation,
                }
            )

    fused: list[RetrievedDocumentReference] = []
    for result in by_chunk.values():
        score = 0.0
        if result.vector_rank is not None:
            score += 1 / (k + result.vector_rank)
        if result.keyword_rank is not None:
            score += 1 / (k + result.keyword_rank)
        fused.append(result.model_copy(update={"rrf_score": score}))

    fused.sort(
        key=lambda result: (
            -(result.rrf_score or 0),
            min(
                rank
                for rank in (result.vector_rank, result.keyword_rank)
                if rank is not None
            ),
            result.chunk_id,
        )
    )
    return fused[:limit] if limit is not None else fused
