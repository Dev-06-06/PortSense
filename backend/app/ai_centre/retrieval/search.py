"""Atlas Vector Search and Atlas Search adapters for the RAG collection."""

from __future__ import annotations

import os
import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Iterable

from app.ai_centre.retrieval.exceptions import (
    EmbeddingRetrievalError,
    KeywordSearchError,
    VectorSearchError,
)
from app.ai_centre.retrieval.schemas import (
    RetrievalRequest,
    RetrievalSource,
    RetrievedDocumentReference,
)
from app.rag import embeddings
from app.rag.vector_search import (
    EMBEDDING_FIELD,
    VECTOR_SEARCH_INDEX,
    get_rag_collection,
)

DEFAULT_KEYWORD_SEARCH_INDEX = "rag_text_index"
MARKET_DOCUMENT_SOURCES = frozenset({"admin_doc", "gnews"})
USER_DOCUMENT_SOURCE = "user_doc"
SEARCH_TEXT_FIELDS = ("text", "title", "doc_name", "company", "description", "content")
logger = logging.getLogger(__name__)


def _keyword_index_name() -> str:
    index_name = os.getenv("RAG_KEYWORD_INDEX", DEFAULT_KEYWORD_SEARCH_INDEX).strip()
    if not index_name:
        raise ValueError(
            "RAG_KEYWORD_INDEX must not be empty or whitespace-only"
        )
    return index_name


def _source_values(sources: Iterable[RetrievalSource]) -> set[str]:
    values: set[str] = set()
    for source in sources:
        if source is RetrievalSource.USER_DOCUMENTS:
            values.add(USER_DOCUMENT_SOURCE)
        elif source is RetrievalSource.MARKET_KNOWLEDGE:
            values.update(MARKET_DOCUMENT_SOURCES)
        else:  # defensive guard if called outside Pydantic validation
            raise ValueError(f"Unsupported retrieval source: {source}")
    return values


def _date_bounds(request: RetrievalRequest) -> tuple[datetime | None, datetime | None]:
    date_from = request.filters.date_from
    date_to = request.filters.date_to
    start = (
        datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        if date_from is not None
        else None
    )
    end = (
        datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        if date_to is not None
        else None
    )
    return start, end


def _range_query(
    start: datetime | None,
    end: datetime | None,
    *,
    path: str | None = None,
) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if path is not None:
        query["path"] = path
    if start is not None:
        query["gte" if path is not None else "$gte"] = start
    if end is not None:
        query["lt" if path is not None else "$lt"] = end
    return query


def _mongo_filter(request: RetrievalRequest) -> dict[str, Any]:
    """Build a bounded defense-in-depth filter from typed request values."""

    user_id = request.context.authenticated_user.user_id
    source_values = _source_values(request.sources)
    source_clauses: list[dict[str, Any]] = []
    if USER_DOCUMENT_SOURCE in source_values:
        source_clauses.append({"source": USER_DOCUMENT_SOURCE, "user_id": user_id})
    market_values = source_values & MARKET_DOCUMENT_SOURCES
    if market_values:
        source_clauses.append({"source": {"$in": sorted(market_values)}})

    clauses: list[dict[str, Any]] = [{"$or": source_clauses}]
    if request.filters.tickers:
        clauses.append({"ticker": {"$in": request.filters.tickers}})

    start, end = _date_bounds(request)
    if start is not None or end is not None:
        date_clauses: list[dict[str, Any]] = []
        if "gnews" in source_values:
            date_clauses.append(
                {"source": "gnews", "published_at": _range_query(start, end)}
            )
        document_sources = source_values & {"admin_doc", USER_DOCUMENT_SOURCE}
        if document_sources:
            date_clauses.append(
                {
                    "source": {"$in": sorted(document_sources)},
                    "created_at": _range_query(start, end),
                }
            )
        clauses.append({"$or": date_clauses})
    return {"$and": clauses}


def _atlas_filter(request: RetrievalRequest) -> dict[str, Any]:
    """Build Atlas Search/Vector Search metadata filters."""

    user_id = request.context.authenticated_user.user_id
    source_values = _source_values(request.sources)
    source_should: list[dict[str, Any]] = []
    if USER_DOCUMENT_SOURCE in source_values:
        source_should.append(
            {
                "compound": {
                    "filter": [
                        {"equals": {"path": "source", "value": USER_DOCUMENT_SOURCE}},
                        {"equals": {"path": "user_id", "value": user_id}},
                    ]
                }
            }
        )
    market_values = source_values & MARKET_DOCUMENT_SOURCES
    if market_values:
        source_should.append(
            {"in": {"path": "source", "value": sorted(market_values)}}
        )

    filters: list[dict[str, Any]] = [
        {"compound": {"should": source_should, "minimumShouldMatch": 1}}
    ]
    if request.filters.tickers:
        filters.append(
            {"in": {"path": "ticker", "value": request.filters.tickers}}
        )

    start, end = _date_bounds(request)
    if start is not None or end is not None:
        ranges: list[dict[str, Any]] = []
        if "gnews" in source_values:
            ranges.append(
                {
                    "compound": {
                        "filter": [
                            {"equals": {"path": "source", "value": "gnews"}},
                            {"range": {"path": "published_at", **_range_query(start, end, path="published_at")}},
                        ]
                    }
                }
            )
        document_sources = source_values & {"admin_doc", USER_DOCUMENT_SOURCE}
        if document_sources:
            ranges.append(
                {
                    "compound": {
                        "filter": [
                            {"in": {"path": "source", "value": sorted(document_sources)}},
                            {"range": {"path": "created_at", **_range_query(start, end, path="created_at")}},
                        ]
                    }
                }
            )
        filters.append(
            {"compound": {"should": ranges, "minimumShouldMatch": 1}}
        )
    return {"compound": {"filter": filters}}


def _vector_filter(request: RetrievalRequest) -> dict[str, Any]:
    """Build the Mongo-style filter accepted by Atlas Vector Search."""

    return _mongo_filter(request)


def _raw_date_in_range(
    value: object,
    start: datetime | None,
    end: datetime | None,
) -> bool:
    if start is None and end is None:
        return True
    if value is None:
        return False
    if isinstance(value, date) and not isinstance(value, datetime):
        parsed = datetime.combine(value, time.min, tzinfo=timezone.utc)
    elif isinstance(value, datetime):
        parsed = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
    return (start is None or parsed >= start) and (end is None or parsed < end)


def _allowed_document(
    document: dict[str, Any],
    request: RetrievalRequest,
) -> bool:
    source = document.get("source")
    user_id = request.context.authenticated_user.user_id
    allowed_sources = _source_values(request.sources)
    if source not in allowed_sources:
        return False
    if source == USER_DOCUMENT_SOURCE and str(document.get("user_id", "")) != user_id:
        return False
    if request.filters.tickers and str(document.get("ticker", "")).upper() not in set(
        request.filters.tickers
    ):
        return False
    start, end = _date_bounds(request)
    if start is not None or end is not None:
        date_field = (
            "published_at" if document.get("source") == "gnews" else "created_at"
        )
        return _raw_date_in_range(document.get(date_field), start, end)
    return True


def _stable_ids(document: dict[str, Any]) -> tuple[str, str]:
    document_id = str(document.get("doc_id") or document.get("url_hash") or "").strip()
    if not document_id:
        document_id = str(document.get("_id") or "").strip()
    chunk_index = document.get("chunk_index")
    chunk_id = (
        f"{document_id}:{chunk_index}"
        if document.get("doc_id") is not None and chunk_index is not None
        else document_id
    )
    if not document_id or not chunk_id:
        raise ValueError("Retrieved document has no stable identifier")
    return document_id, chunk_id


def _to_reference(
    document: dict[str, Any],
    request: RetrievalRequest,
    *,
    rank_field: str,
    rank: int,
) -> RetrievedDocumentReference | None:
    if not _allowed_document(document, request):
        return None
    document_id, chunk_id = _stable_ids(document)
    publication_date = document.get("published_at") or document.get("created_at")
    source = (
        RetrievalSource.USER_DOCUMENTS
        if document.get("source") == USER_DOCUMENT_SOURCE
        else RetrievalSource.MARKET_KNOWLEDGE
    )
    return RetrievedDocumentReference(
        source=source,
        document_id=document_id,
        chunk_id=chunk_id,
        text=document.get("text"),
        title=document.get("title"),
        filename=document.get("doc_name"),
        ticker=document.get("ticker"),
        publication_date=publication_date,
        page=document.get("page"),
        section=document.get("section"),
        citation=document.get("url") or document.get("doc_name"),
        **{rank_field: rank},
    )


def vector_search(
    request: RetrievalRequest,
    *,
    collection: Any | None = None,
    embed_query: Callable[[str], list[float]] = embeddings.embed_query,
) -> list[RetrievedDocumentReference]:
    """Run Atlas Vector Search against the existing RAG collection."""

    try:
        query_vector = embed_query(request.context.rewritten_query)
    except Exception as exc:
        logger.exception("AI Centre query embedding failed")
        raise EmbeddingRetrievalError("Failed to embed retrieval query") from exc

    pipeline = [
        {
            "$vectorSearch": {
                "index": VECTOR_SEARCH_INDEX,
                "path": EMBEDDING_FIELD,
                "queryVector": query_vector,
                "numCandidates": max(request.filters.max_results * 10, 100),
                "limit": request.filters.max_results,
                "filter": _vector_filter(request),
            }
        },
        {
            "$project": {
                "_id": 1,
                "text": 1,
                "source": 1,
                "user_id": 1,
                "ticker": 1,
                "company": 1,
                "document_type": 1,
                "doc_name": 1,
                "doc_id": 1,
                "chunk_index": 1,
                "title": 1,
                "description": 1,
                "content": 1,
                "url": 1,
                "url_hash": 1,
                "published_at": 1,
                "created_at": 1,
                "page": 1,
                "section": 1,
            }
        },
    ]
    try:
        active_collection = (
            collection if collection is not None else get_rag_collection()
        )
        documents = list(active_collection.aggregate(pipeline))
        results: list[RetrievedDocumentReference] = []
        for rank, document in enumerate(documents, start=1):
            reference = _to_reference(
                document, request, rank_field="vector_rank", rank=rank
            )
            if reference is not None:
                results.append(reference)
        return results
    except Exception as exc:
        logger.exception("AI Centre Atlas Vector Search failed")
        raise VectorSearchError("Atlas Vector Search failed") from exc


def keyword_search(
    request: RetrievalRequest,
    *,
    collection: Any | None = None,
) -> list[RetrievedDocumentReference]:
    """Run Atlas Search over stored text and available title fields."""

    pipeline = [
        {
            "$search": {
                "index": _keyword_index_name(),
                "compound": {
                    "must": [
                        {
                            "text": {
                                "query": request.context.rewritten_query,
                                "path": list(SEARCH_TEXT_FIELDS),
                            }
                        }
                    ],
                    "filter": [_atlas_filter(request)],
                },
            }
        },
        {"$limit": request.filters.max_results},
        {
            "$project": {
                "_id": 1,
                "text": 1,
                "source": 1,
                "user_id": 1,
                "ticker": 1,
                "doc_name": 1,
                "doc_id": 1,
                "chunk_index": 1,
                "title": 1,
                "description": 1,
                "content": 1,
                "url": 1,
                "url_hash": 1,
                "published_at": 1,
                "created_at": 1,
                "page": 1,
                "section": 1,
            }
        },
    ]
    try:
        active_collection = (
            collection if collection is not None else get_rag_collection()
        )
        documents = list(active_collection.aggregate(pipeline))
        results: list[RetrievedDocumentReference] = []
        for rank, document in enumerate(documents, start=1):
            reference = _to_reference(
                document, request, rank_field="keyword_rank", rank=rank
            )
            if reference is not None:
                results.append(reference)
        return results
    except Exception as exc:
        logger.exception("AI Centre Atlas Search keyword retrieval failed")
        raise KeywordSearchError("Atlas Search keyword retrieval failed") from exc
