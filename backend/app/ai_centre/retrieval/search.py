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
from app.rag.index_enforcement import (
    validate_vector_search_pipeline,
    verify_collection_vector_index_sync,
)
from app.rag.ticker_utils import expand_ticker_variants, tickers_match
from app.rag.vector_search import (
    EMBEDDING_FIELD,
    VECTOR_SEARCH_INDEX,
    _gnews_cutoff,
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


from app.ai_centre.schemas.common import require_user_id


def _require_user_id(request: RetrievalRequest) -> str:
    return require_user_id(
        request.context.authenticated_user.user_id,
        context="user_documents",
    )


def _mongo_filter(
    request: RetrievalRequest,
    *,
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    """Build a bounded defense-in-depth filter from typed request values."""

    effective_cutoff = cutoff if cutoff is not None else _gnews_cutoff()
    source_values = _source_values(request.sources)
    source_clauses: list[dict[str, Any]] = []
    if USER_DOCUMENT_SOURCE in source_values:
        user_id = _require_user_id(request)
        source_clauses.append({"source": USER_DOCUMENT_SOURCE, "user_id": user_id})
    if "admin_doc" in source_values:
        source_clauses.append({"source": "admin_doc"})
    if "gnews" in source_values:
        source_clauses.append(
            {"source": "gnews", "published_at": {"$gte": effective_cutoff}}
        )

    clauses: list[dict[str, Any]] = [{"$or": source_clauses}]
    ticker_variants = expand_ticker_variants(request.filters.tickers)
    if ticker_variants:
        clauses.append({"ticker": {"$in": ticker_variants}})

    start, end = _date_bounds(request)
    if start is not None or end is not None:
        date_clauses: list[dict[str, Any]] = []
        if "gnews" in source_values:
            gnews_start = (
                max(start, effective_cutoff)
                if start is not None
                else effective_cutoff
            )
            if end is None or gnews_start < end:
                date_clauses.append(
                    {"source": "gnews", "published_at": _range_query(gnews_start, end)}
                )
        document_sources = source_values & {"admin_doc", USER_DOCUMENT_SOURCE}
        if document_sources:
            date_clauses.append(
                {
                    "source": {"$in": sorted(document_sources)},
                    "created_at": _range_query(start, end),
                }
            )
        clauses.append({"$or": date_clauses} if date_clauses else {"source": {"$in": []}})
    return {"$and": clauses}


def _atlas_filter(
    request: RetrievalRequest,
    *,
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    """Build Atlas Search/Vector Search metadata filters."""

    effective_cutoff = cutoff if cutoff is not None else _gnews_cutoff()
    source_values = _source_values(request.sources)
    source_should: list[dict[str, Any]] = []
    if USER_DOCUMENT_SOURCE in source_values:
        user_id = _require_user_id(request)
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
    if "admin_doc" in source_values:
        source_should.append({"equals": {"path": "source", "value": "admin_doc"}})
    if "gnews" in source_values:
        source_should.append(
            {
                "compound": {
                    "filter": [
                        {"equals": {"path": "source", "value": "gnews"}},
                        {"range": {"path": "published_at", "gte": effective_cutoff}},
                    ]
                }
            }
        )

    filters: list[dict[str, Any]] = [
        {"compound": {"should": source_should, "minimumShouldMatch": 1}}
    ]
    ticker_variants = expand_ticker_variants(request.filters.tickers)
    if ticker_variants:
        filters.append(
            {"in": {"path": "ticker", "value": ticker_variants}}
        )

    start, end = _date_bounds(request)
    if start is not None or end is not None:
        ranges: list[dict[str, Any]] = []
        if "gnews" in source_values:
            gnews_start = (
                max(start, effective_cutoff)
                if start is not None
                else effective_cutoff
            )
            if end is None or gnews_start < end:
                ranges.append(
                    {
                        "compound": {
                            "filter": [
                                {"equals": {"path": "source", "value": "gnews"}},
                                {"range": _range_query(gnews_start, end, path="published_at")},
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
                            {"range": _range_query(start, end, path="created_at")},
                        ]
                    }
                }
            )
        if ranges:
            filters.append(
                {"compound": {"should": ranges, "minimumShouldMatch": 1}}
            )
    return {"compound": {"filter": filters}}


def _vector_filter(
    request: RetrievalRequest,
    *,
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    """Build the Mongo-style filter accepted by Atlas Vector Search."""

    return _mongo_filter(request, cutoff=cutoff)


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
    *,
    cutoff: datetime | None = None,
) -> bool:
    source = document.get("source")
    allowed_sources = _source_values(request.sources)
    if source not in allowed_sources:
        return False
    if source == USER_DOCUMENT_SOURCE:
        user_id = _require_user_id(request)
        if str(document.get("user_id", "")).strip() != user_id:
            return False
    if request.filters.tickers and not tickers_match(
        document.get("ticker"), request.filters.tickers
    ):
        return False
    start, end = _date_bounds(request)
    if source == "gnews":
        effective_cutoff = cutoff if cutoff is not None else _gnews_cutoff()
        gnews_start = (
            max(start, effective_cutoff) if start is not None else effective_cutoff
        )
        if end is not None and gnews_start >= end:
            return False
        return _raw_date_in_range(document.get("published_at"), gnews_start, end)
    if start is not None or end is not None:
        return _raw_date_in_range(document.get("created_at"), start, end)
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
    cutoff: datetime | None = None,
) -> RetrievedDocumentReference | None:
    if not _allowed_document(document, request, cutoff=cutoff):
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
        r2_key=document.get("r2_key"),
        page_image_r2_key=document.get("page_image_r2_key"),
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

    cutoff = _gnews_cutoff()
    vector_filter = _vector_filter(request, cutoff=cutoff)
    pipeline = [
        {
            "$vectorSearch": {
                "index": VECTOR_SEARCH_INDEX,
                "path": EMBEDDING_FIELD,
                "queryVector": query_vector,
                "numCandidates": max(request.filters.max_results * 10, 100),
                "limit": request.filters.max_results,
                "filter": vector_filter,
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
                "page": 1,
                "section": 1,
                "r2_key": 1,
                "page_image_r2_key": 1,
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
        allow_user_docs = RetrievalSource.USER_DOCUMENTS in request.sources
        expected_user_id = (
            _require_user_id(request) if allow_user_docs else None
        )
        validate_vector_search_pipeline(
            pipeline,
            expected_user_id=expected_user_id,
            allow_user_docs=allow_user_docs,
        )
        active_collection = (
            collection if collection is not None else get_rag_collection()
        )
        verify_collection_vector_index_sync(active_collection)
        documents = list(active_collection.aggregate(pipeline))
        results: list[RetrievedDocumentReference] = []
        for rank, document in enumerate(documents, start=1):
            reference = _to_reference(
                document, request, rank_field="vector_rank", rank=rank, cutoff=cutoff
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

    cutoff = _gnews_cutoff()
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
                    "filter": [_atlas_filter(request, cutoff=cutoff)],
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
                "page": 1,
                "section": 1,
                "r2_key": 1,
                "page_image_r2_key": 1,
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
                document, request, rank_field="keyword_rank", rank=rank, cutoff=cutoff
            )
            if reference is not None:
                results.append(reference)
        return results
    except Exception as exc:
        logger.exception("AI Centre Atlas Search keyword retrieval failed")
        raise KeywordSearchError("Atlas Search keyword retrieval failed") from exc
