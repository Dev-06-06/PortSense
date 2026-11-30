"""MongoDB Atlas Vector Search helpers for PortSense RAG.

This module only stores precomputed embeddings and retrieves context through
Atlas Vector Search. It does not generate embeddings or chunk text.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import BulkWriteError, DuplicateKeyError

from app.rag.index_enforcement import (
	EMBEDDING_DIMENSIONS,
	EMBEDDING_FIELD,
	VECTOR_SEARCH_INDEX,
	validate_vector_search_pipeline,
	verify_collection_vector_index_sync,
)
from app.rag.ticker_utils import expand_ticker_variants, tickers_match


ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_RAG_DB = "portsense_rag"
DEFAULT_RAG_COLLECTION = "rag_documents"
_DUPLICATE_ERROR_CODES = {11000, 11001, 12582}
ALLOWED_RAG_SOURCES = frozenset({"admin_doc", "user_doc", "gnews"})
GNEWS_RETENTION_DAYS = 365


def _get_env(name: str, default: str | None = None) -> str:
	"""Read a required or optional environment variable."""

	value = os.getenv(name, default)
	if value is None or not value.strip():
		raise ValueError(f"{name} is not set")
	return value.strip()


@lru_cache(maxsize=1)
def _get_client() -> MongoClient:
	"""Create a shared PyMongo client."""

	mongo_uri = _get_env("MONGO_URI")
	return MongoClient(mongo_uri)


def _get_collection():
	"""Return the configured RAG collection."""

	database_name = _get_env("RAG_DB", DEFAULT_RAG_DB)
	collection_name = _get_env("RAG_COLLECTION", DEFAULT_RAG_COLLECTION)
	return _get_client()[database_name][collection_name]


def get_rag_collection():
	"""Return the shared RAG collection for retrieval adapters."""

	return _get_collection()


def _normalize_embedding(embedding: list[float]) -> list[float]:
	"""Convert an embedding to a float list and validate its length."""

	vector = [float(value) for value in embedding]
	if len(vector) != EMBEDDING_DIMENSIONS:
		raise ValueError(f"embedding must have {EMBEDDING_DIMENSIONS} dimensions")
	return vector


def _normalize_tickers(tickers: list[str] | None) -> list[str] | None:
	"""Normalize and expand an optional ticker filter for retrieval."""

	expanded = expand_ticker_variants(tickers)
	return expanded or None


def _gnews_cutoff() -> datetime:
	return datetime.now(timezone.utc) - timedelta(days=GNEWS_RETENTION_DAYS)


def _normalize_user_id(user_id: str | None) -> str:
	return str(user_id).strip() if user_id is not None else ""


def _resolve_allowed_sources(
	user_id: str | None,
	sources: list[str] | None,
) -> tuple[str, set[str]]:
	normalized_user_id = _normalize_user_id(user_id)
	if sources is None:
		allowed = {"admin_doc", "gnews"}
		if normalized_user_id:
			allowed.add("user_doc")
		return normalized_user_id, allowed

	normalized_sources = [str(source).strip() for source in sources if str(source).strip()]
	if not normalized_sources:
		raise ValueError("At least one retrieval source is required")

	allowed: set[str] = set()
	for source in normalized_sources:
		if source not in ALLOWED_RAG_SOURCES:
			raise ValueError(f"Unsupported RAG source: {source}")
		if source == "user_doc" and not normalized_user_id:
			raise ValueError("user_id is required when retrieving user_doc")
		allowed.add(source)
	return normalized_user_id, allowed


def _is_recent_gnews(published_at: object, cutoff: datetime) -> bool:
	if published_at is None:
		return False
	if isinstance(published_at, datetime):
		dt = published_at if published_at.tzinfo else published_at.replace(tzinfo=timezone.utc)
	else:
		try:
			dt = datetime.fromisoformat(str(published_at).replace("Z", "+00:00"))
		except ValueError:
			return False
		if dt.tzinfo is None:
			dt = dt.replace(tzinfo=timezone.utc)
	return dt >= cutoff


def _is_allowed_document(
	document: dict[str, Any],
	*,
	user_id: str,
	allowed_sources: set[str],
	tickers: list[str] | None,
	cutoff: datetime,
) -> bool:
	source = str(document.get("source") or "").strip()
	if source not in allowed_sources:
		return False
	if source == "user_doc":
		if not user_id:
			return False
		if str(document.get("user_id") or "").strip() != user_id:
			return False
	if source == "gnews" and not _is_recent_gnews(document.get("published_at"), cutoff):
		return False
	if tickers and not tickers_match(document.get("ticker"), tickers):
		return False
	return True


def _build_vector_filter(
	user_id: str | None,
	tickers: list[str] | None,
	sources: list[str] | None = None,
) -> dict[str, Any]:
	"""Build the Atlas Vector Search filter for supported document sources."""

	normalized_user_id, allowed_sources = _resolve_allowed_sources(user_id, sources)
	cutoff = _gnews_cutoff()
	source_filters: list[dict[str, Any]] = []

	if "admin_doc" in allowed_sources:
		source_filters.append({"source": "admin_doc"})
	if "gnews" in allowed_sources:
		source_filters.append({"source": "gnews", "published_at": {"$gte": cutoff}})
	if "user_doc" in allowed_sources:
		source_filters.append({"source": "user_doc", "user_id": normalized_user_id})

	filter_query: dict[str, Any] = {"$or": source_filters}

	normalized_tickers = _normalize_tickers(tickers)
	if normalized_tickers:
		filter_query = {"$and": [filter_query, {"ticker": {"$in": normalized_tickers}}]}

	return filter_query


def store_doc_chunks(chunks: list[dict], embeddings: list[list[float]]) -> None:
	"""Store document chunks and their embeddings in MongoDB."""

	if len(chunks) != len(embeddings):
		raise ValueError("chunks and embeddings must have the same length")

	if not chunks:
		return

	collection = _get_collection()
	documents: list[dict[str, Any]] = []

	for chunk, embedding in zip(chunks, embeddings):
		document = dict(chunk)
		document[EMBEDDING_FIELD] = _normalize_embedding(embedding)
		documents.append(document)

	try:
		collection.insert_many(documents, ordered=False)
	except BulkWriteError as exc:
		details = exc.details or {}
		write_errors = details.get("writeErrors", [])
		write_concern_errors = details.get("writeConcernErrors", [])
		if (
			write_errors
			and not write_concern_errors
			and all(error.get("code") in _DUPLICATE_ERROR_CODES for error in write_errors)
		):
			return
		raise


def store_news_article(article: dict, embedding: list[float]) -> None:
	"""Store or update a single GNews article by URL hash."""

	if "url_hash" not in article:
		raise ValueError("article must include url_hash")

	collection = _get_collection()
	document = dict(article)
	document[EMBEDDING_FIELD] = _normalize_embedding(embedding)
	url_hash = document["url_hash"]

	try:
		collection.update_one({"url_hash": url_hash}, {"$set": document}, upsert=True)
	except DuplicateKeyError:
		collection.update_one({"url_hash": url_hash}, {"$set": document}, upsert=False)


def retrieve_context(
	query_embedding: list[float],
	user_id: str | None,
	tickers: list[str] | None,
	limit: int = 8,
	sources: list[str] | None = None,
) -> list[dict]:
	"""Retrieve semantically relevant context with Atlas Vector Search."""

	if limit < 1:
		raise ValueError("limit must be positive")

	normalized_user_id, allowed_sources = _resolve_allowed_sources(user_id, sources)
	cutoff = _gnews_cutoff()
	collection = _get_collection()
	pipeline = [
		{
			"$vectorSearch": {
				"index": VECTOR_SEARCH_INDEX,
				"path": EMBEDDING_FIELD,
				"queryVector": _normalize_embedding(query_embedding),
				"numCandidates": 100,
				"limit": limit,
				"filter": _build_vector_filter(user_id, tickers, sources=sources),
			}
		},
		{
			"$project": {
				"_id": 0,
				"text": 1,
				"source": 1,
				"user_id": 1,
				"ticker": 1,
				"company": 1,
				"document_type": 1,
				"doc_name": 1,
				"title": 1,
				"publisher": 1,
				"published_at": 1,
				"sentiment": 1,
				"chunk_index": 1,
				"page": 1,
				"section": 1,
				"r2_key": 1,
				"page_image_r2_key": 1,
				"score": {"$meta": "vectorSearchScore"},
			}
		},
		{"$sort": {"score": -1}},
	]

	allow_user_docs = "user_doc" in allowed_sources
	validate_vector_search_pipeline(
		pipeline,
		expected_user_id=normalized_user_id if allow_user_docs else None,
		allow_user_docs=allow_user_docs,
	)
	verify_collection_vector_index_sync(collection)

	raw_documents = list(collection.aggregate(pipeline))
	return [
		doc
		for doc in raw_documents
		if _is_allowed_document(
			doc,
			user_id=normalized_user_id,
			allowed_sources=allowed_sources,
			tickers=tickers,
			cutoff=cutoff,
		)
	]


def _inventory_sort_key(item: dict[str, Any]) -> tuple[float, str]:
	created_at = item.get("created_at")
	timestamp = 0.0
	if isinstance(created_at, datetime):
		dt = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
		timestamp = dt.timestamp()
	elif isinstance(created_at, str) and created_at.strip():
		try:
			dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
			if dt.tzinfo is None:
				dt = dt.replace(tzinfo=timezone.utc)
			timestamp = dt.timestamp()
		except ValueError:
			timestamp = 0.0
	return (timestamp, str(item.get("document_id") or ""))


def list_user_document_inventory(
	user_id: str | None,
	*,
	limit: int = 10,
	collection: Any | None = None,
) -> list[dict[str, Any]]:
	"""Return bounded, deduplicated metadata for the authenticated user's uploaded docs."""

	if limit < 1:
		raise ValueError("limit must be positive")
	normalized_user_id = _normalize_user_id(user_id)
	if not normalized_user_id:
		return []

	active_collection = collection if collection is not None else _get_collection()
	pipeline = [
		{"$match": {"source": "user_doc", "user_id": normalized_user_id}},
		{"$sort": {"created_at": -1, "doc_id": 1}},
		{
			"$group": {
				"_id": "$doc_id",
				"document_id": {"$first": "$doc_id"},
				"doc_name": {"$first": "$doc_name"},
				"document_type": {"$first": "$document_type"},
				"created_at": {"$max": "$created_at"},
			}
		},
		{"$sort": {"created_at": -1, "document_id": 1}},
		{"$limit": limit},
		{
			"$project": {
				"_id": 0,
				"document_id": 1,
				"doc_name": 1,
				"document_type": 1,
				"created_at": 1,
			}
		},
	]

	raw_items = list(active_collection.aggregate(pipeline))
	deduped: dict[str, dict[str, Any]] = {}
	for raw in raw_items:
		if not isinstance(raw, dict):
			continue
		if "source" in raw and str(raw.get("source") or "").strip() != "user_doc":
			continue
		if "user_id" in raw and _normalize_user_id(raw.get("user_id")) != normalized_user_id:
			continue
		document_id = str(raw.get("document_id") or raw.get("doc_id") or "").strip()
		doc_name = str(raw.get("doc_name") or "").strip()
		document_type = str(raw.get("document_type") or "").strip() or "document"
		if not document_id or not doc_name:
			continue
		created_at = raw.get("created_at")
		existing = deduped.get(document_id)
		candidate = {
			"document_id": document_id,
			"doc_name": doc_name,
			"document_type": document_type,
			"created_at": created_at,
		}
		if existing is None or _inventory_sort_key(candidate) > _inventory_sort_key(existing):
			deduped[document_id] = candidate

	ordered = sorted(deduped.values(), key=_inventory_sort_key, reverse=True)
	return ordered[:limit]


def retrieve_user_doc_context(
	query_embedding: list[float],
	user_id: str,
	tickers: list[str] | None,
	limit: int = 8,
) -> list[dict]:
	"""Retrieve only the authenticated user's uploaded document chunks."""

	if not _normalize_user_id(user_id):
		raise ValueError("user_id is required when retrieving user_doc")

	return retrieve_context(
		query_embedding=query_embedding,
		user_id=user_id,
		tickers=tickers,
		limit=limit,
		sources=["user_doc"],
	)


def delete_user_document(
	doc_id: str,
	user_id: str,
	*,
	collection: Any | None = None,
) -> int:
	"""Delete all chunks for one user-owned document strictly scoped by user_id and source."""
	normalized_doc_id = str(doc_id or "").strip()
	normalized_user_id = _normalize_user_id(user_id)
	if not normalized_doc_id:
		raise ValueError("doc_id is required")
	if not normalized_user_id:
		raise ValueError("user_id is required when deleting user_doc")

	active_collection = collection if collection is not None else _get_collection()
	result = active_collection.delete_many(
		{
			"doc_id": normalized_doc_id,
			"source": "user_doc",
			"user_id": normalized_user_id,
		}
	)
	return int(getattr(result, "deleted_count", 0) or 0)


def delete_admin_document(
	doc_id: str,
	*,
	collection: Any | None = None,
) -> int:
	"""Delete all chunks for one shared admin knowledge document by doc_id."""
	normalized_doc_id = str(doc_id or "").strip()
	if not normalized_doc_id:
		raise ValueError("doc_id is required")

	active_collection = collection if collection is not None else _get_collection()
	result = active_collection.delete_many(
		{
			"doc_id": normalized_doc_id,
			"source": "admin_doc",
		}
	)
	return int(getattr(result, "deleted_count", 0) or 0)


def get_user_document_storage_info(
	doc_id: str,
	user_id: str,
	*,
	page: int | None = None,
	collection: Any | None = None,
) -> dict[str, Any] | None:
	"""Verify ownership and return stored R2 key metadata for a user document."""
	normalized_doc_id = str(doc_id or "").strip()
	normalized_user_id = _normalize_user_id(user_id)
	if not normalized_doc_id or not normalized_user_id:
		return None

	active_collection = collection if collection is not None else _get_collection()
	query: dict[str, Any] = {
		"doc_id": normalized_doc_id,
		"source": "user_doc",
		"user_id": normalized_user_id,
	}
	if page is not None:
		query["page"] = int(page)
	doc = active_collection.find_one(
		query,
		{"_id": 0, "doc_id": 1, "doc_name": 1, "r2_key": 1, "page": 1, "page_image_r2_key": 1},
	)
	return dict(doc) if isinstance(doc, dict) else None


def list_document_storage_keys(
	doc_id: str,
	*,
	source: str,
	user_id: str | None = None,
	collection: Any | None = None,
) -> list[str]:
	"""Return all distinct R2 object keys stored on chunks for a document."""
	normalized_doc_id = str(doc_id or "").strip()
	if not normalized_doc_id:
		return []

	query: dict[str, Any] = {
		"doc_id": normalized_doc_id,
		"source": source,
	}
	if source == "user_doc":
		normalized_user_id = _normalize_user_id(user_id)
		if not normalized_user_id:
			return []
		query["user_id"] = normalized_user_id

	active_collection = collection if collection is not None else _get_collection()
	keys: list[str] = []
	seen: set[str] = set()
	if hasattr(active_collection, "find"):
		rows = active_collection.find(
			query,
			{"_id": 0, "r2_key": 1, "page_image_r2_key": 1},
		)
	elif hasattr(active_collection, "find_one"):
		single = active_collection.find_one(
			query,
			{"_id": 0, "r2_key": 1, "page_image_r2_key": 1},
		)
		rows = [single] if isinstance(single, dict) else []
	else:
		rows = []
	for row in rows:
		if not isinstance(row, dict):
			continue
		for field in ("r2_key", "page_image_r2_key"):
			val = row.get(field)
			if isinstance(val, str) and val.strip() and val.strip() not in seen:
				cleaned = val.strip()
				seen.add(cleaned)
				keys.append(cleaned)
	return keys


def get_admin_document_storage_info(
	doc_id: str,
	*,
	page: int | None = None,
	collection: Any | None = None,
) -> dict[str, Any] | None:
	"""Return stored R2 key metadata for a shared admin knowledge document."""
	normalized_doc_id = str(doc_id or "").strip()
	if not normalized_doc_id:
		return None

	active_collection = collection if collection is not None else _get_collection()
	query: dict[str, Any] = {
		"doc_id": normalized_doc_id,
		"source": "admin_doc",
	}
	if page is not None:
		query["page"] = int(page)
	doc = active_collection.find_one(
		query,
		{"_id": 0, "doc_id": 1, "doc_name": 1, "r2_key": 1, "page": 1, "page_image_r2_key": 1},
	)
	return dict(doc) if isinstance(doc, dict) else None


def list_document_storage_keys(
	doc_id: str,
	*,
	source: str,
	user_id: str | None = None,
	collection: Any | None = None,
) -> list[str]:
	"""Return all distinct R2 object keys stored on chunks for a document."""
	normalized_doc_id = str(doc_id or "").strip()
	if not normalized_doc_id:
		return []

	query: dict[str, Any] = {
		"doc_id": normalized_doc_id,
		"source": source,
	}
	if source == "user_doc":
		normalized_user_id = _normalize_user_id(user_id)
		if not normalized_user_id:
			return []
		query["user_id"] = normalized_user_id

	active_collection = collection if collection is not None else _get_collection()
	keys: list[str] = []
	seen: set[str] = set()
	if hasattr(active_collection, "find"):
		rows = active_collection.find(
			query,
			{"_id": 0, "r2_key": 1, "page_image_r2_key": 1},
		)
	elif hasattr(active_collection, "find_one"):
		single = active_collection.find_one(
			query,
			{"_id": 0, "r2_key": 1, "page_image_r2_key": 1},
		)
		rows = [single] if isinstance(single, dict) else []
	else:
		rows = []
	for row in rows:
		if not isinstance(row, dict):
			continue
		for field in ("r2_key", "page_image_r2_key"):
			val = row.get(field)
			if isinstance(val, str) and val.strip() and val.strip() not in seen:
				cleaned = val.strip()
				seen.add(cleaned)
				keys.append(cleaned)
	return keys
