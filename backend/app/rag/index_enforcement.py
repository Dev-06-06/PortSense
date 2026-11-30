"""Atlas Vector Search filter and index-definition enforcement helpers."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from pymongo.errors import OperationFailure

logger = logging.getLogger(__name__)

VECTOR_SEARCH_INDEX = "rag_vector_index"
EMBEDDING_FIELD = "embedding"
EMBEDDING_DIMENSIONS = 768
REQUIRED_VECTOR_FILTER_FIELDS: tuple[str, ...] = (
    "source",
    "user_id",
    "ticker",
    "published_at",
    "created_at",
)
TENANT_CRITICAL_FILTER_FIELDS: tuple[str, ...] = ("source", "user_id")

RAG_VECTOR_INDEX_DEFINITION: dict[str, Any] = {
    "name": VECTOR_SEARCH_INDEX,
    "type": "vectorSearch",
    "definition": {
        "fields": [
            {
                "type": "vector",
                "path": EMBEDDING_FIELD,
                "numDimensions": EMBEDDING_DIMENSIONS,
                "similarity": "cosine",
            },
            {"type": "filter", "path": "source"},
            {"type": "filter", "path": "user_id"},
            {"type": "filter", "path": "ticker"},
            {"type": "filter", "path": "published_at"},
            {"type": "filter", "path": "created_at"},
        ]
    },
}

_UNSUPPORTED_SEARCH_INDEX_ERROR_CODES = frozenset({26, 59, 40324, 31082})


class VectorIndexConfigurationError(RuntimeError):
    """Raised when rag_vector_index lacks required tenant-isolation filter fields."""


def _is_unsupported_search_index_error(exc: OperationFailure) -> bool:
    """Return whether an OperationFailure indicates a non-Atlas MongoDB server."""
    code = getattr(exc, "code", None)
    if code in _UNSUPPORTED_SEARCH_INDEX_ERROR_CODES:
        return True
    text = str(exc).lower()
    return (
        "atlas" in text
        or "listsearchindexes" in text
        or "createsearchindex" in text
        or "search index" in text and "not enabled" in text
    )


def validate_rag_vector_index_definition(
    index_doc: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    """Verify an Atlas Vector Search index definition indexes embedding and filter fields."""
    if not isinstance(index_doc, Mapping):
        return False, ["Index definition must be a mapping"]

    index_type = str(index_doc.get("type") or "vectorSearch").strip()
    if index_type != "vectorSearch":
        return False, [f"Expected vectorSearch index type, got '{index_type}'"]

    definition = index_doc.get("latestDefinition") or index_doc.get("definition") or index_doc
    fields = definition.get("fields") if isinstance(definition, Mapping) else None
    if not isinstance(fields, list):
        return False, ["Vector search index definition is missing 'fields'"]

    has_embedding = False
    filter_paths: set[str] = set()
    for field_spec in fields:
        if not isinstance(field_spec, Mapping):
            continue
        field_type = str(field_spec.get("type") or "").strip()
        field_path = str(field_spec.get("path") or "").strip()
        if field_type == "vector" and field_path == EMBEDDING_FIELD:
            if int(field_spec.get("numDimensions") or 0) == EMBEDDING_DIMENSIONS:
                has_embedding = True
        elif field_type == "filter" and field_path:
            filter_paths.add(field_path)

    problems: list[str] = []
    if not has_embedding:
        problems.append(f"vector field '{EMBEDDING_FIELD}' ({EMBEDDING_DIMENSIONS} dims)")
    for required_field in REQUIRED_VECTOR_FILTER_FIELDS:
        if required_field not in filter_paths:
            problems.append(f"filter field '{required_field}'")

    return (len(problems) == 0), problems


def _inspect_filter_node(
    node: Any,
    *,
    state: dict[str, Any],
) -> None:
    """Walk a vector filter AST to collect source clauses and validate user_doc isolation."""
    if isinstance(node, list):
        for item in node:
            _inspect_filter_node(item, state=state)
        return

    if not isinstance(node, Mapping):
        return

    if "source" in node:
        state["has_source_filter"] = True
        source_val = node["source"]
        is_user_doc = False
        if source_val == "user_doc":
            is_user_doc = True
        elif isinstance(source_val, Mapping):
            in_values = source_val.get("$in")
            if isinstance(in_values, (list, tuple, set)) and "user_doc" in in_values:
                is_user_doc = True
            eq_val = source_val.get("$eq")
            if eq_val == "user_doc":
                is_user_doc = True

        if is_user_doc:
            state["has_user_doc"] = True
            if "user_id" not in node:
                state["invalid_user_doc_reason"] = (
                    "$vectorSearch user_doc filter must bind user_id in the same clause"
                )
            else:
                uid = node["user_id"]
                if not isinstance(uid, str) or not uid.strip():
                    state["invalid_user_doc_reason"] = (
                        "$vectorSearch user_doc user_id filter must be a non-empty string"
                    )
                else:
                    state["bound_user_ids"].add(uid.strip())

    for key, value in node.items():
        if key in {"$and", "$or", "$nor"}:
            _inspect_filter_node(value, state=state)


def validate_vector_search_pipeline(
    pipeline: Sequence[Mapping[str, Any]],
    *,
    expected_user_id: str | None = None,
    allow_user_docs: bool = True,
) -> None:
    """Enforce that every $vectorSearch pipeline carries a tenant-safe pre-filter."""
    if not pipeline or not isinstance(pipeline[0], Mapping):
        raise ValueError("$vectorSearch pipeline must start with a $vectorSearch stage")

    vs_stage = pipeline[0].get("$vectorSearch")
    if not isinstance(vs_stage, Mapping):
        raise ValueError("$vectorSearch pipeline must start with a $vectorSearch stage")

    if vs_stage.get("index") != VECTOR_SEARCH_INDEX:
        raise ValueError(f"$vectorSearch must target index '{VECTOR_SEARCH_INDEX}'")
    if vs_stage.get("path") != EMBEDDING_FIELD:
        raise ValueError(f"$vectorSearch must query path '{EMBEDDING_FIELD}'")

    filter_doc = vs_stage.get("filter")
    if not isinstance(filter_doc, Mapping) or not filter_doc:
        raise ValueError("$vectorSearch requires a non-empty filter stage")

    state: dict[str, Any] = {
        "has_source_filter": False,
        "has_user_doc": False,
        "bound_user_ids": set(),
        "invalid_user_doc_reason": None,
    }
    _inspect_filter_node(filter_doc, state=state)

    if not state["has_source_filter"]:
        raise ValueError("$vectorSearch.filter must explicitly constrain 'source'")
    if state["invalid_user_doc_reason"]:
        raise ValueError(state["invalid_user_doc_reason"])
    if state["has_user_doc"] and not allow_user_docs:
        raise ValueError("$vectorSearch.filter must not expose user_doc for this query")
    if state["has_user_doc"] and expected_user_id is not None:
        normalized_expected = str(expected_user_id).strip()
        if not normalized_expected or state["bound_user_ids"] != {normalized_expected}:
            raise ValueError("$vectorSearch.filter user_id does not match authenticated user")


def verify_collection_vector_index_sync(collection: Any) -> dict[str, Any]:
    """Verify Atlas rag_vector_index filter fields on a PyMongo collection when supported."""
    list_fn = getattr(collection, "list_search_indexes", None)
    if not callable(list_fn):
        return {"status": "skipped", "reason": "no_search_index_api"}

    try:
        indexes = list(list_fn(name=VECTOR_SEARCH_INDEX))
    except OperationFailure as exc:
        if _is_unsupported_search_index_error(exc):
            logger.debug("Search index inspection unsupported on current MongoDB server: %s", exc)
            return {"status": "unsupported"}
        raise VectorIndexConfigurationError(
            f"Failed to inspect Atlas vector index '{VECTOR_SEARCH_INDEX}': {exc}"
        ) from exc

    if not indexes:
        raise VectorIndexConfigurationError(
            f"Atlas vector index '{VECTOR_SEARCH_INDEX}' is missing required filter fields"
        )

    is_valid, problems = validate_rag_vector_index_definition(indexes[0])
    if not is_valid:
        raise VectorIndexConfigurationError(
            f"Atlas vector index '{VECTOR_SEARCH_INDEX}' is non-compliant: missing {', '.join(problems)}"
        )

    return {"status": "verified", "index": VECTOR_SEARCH_INDEX}


async def ensure_rag_vector_index_async(collection: Any) -> dict[str, Any]:
    """Ensure rag_vector_index exists on Atlas with required source and user_id filters."""
    list_fn = getattr(collection, "list_search_indexes", None)
    if not callable(list_fn):
        return {"status": "skipped", "reason": "no_search_index_api"}

    try:
        cursor = list_fn(name=VECTOR_SEARCH_INDEX)
        indexes = await cursor.to_list(length=10) if hasattr(cursor, "to_list") else list(cursor)
    except OperationFailure as exc:
        if _is_unsupported_search_index_error(exc):
            logger.info("Skipping Atlas search index check on non-Atlas MongoDB deployment")
            return {"status": "unsupported"}
        raise

    if not indexes:
        create_fn = getattr(collection, "create_search_index", None)
        if not callable(create_fn):
            raise VectorIndexConfigurationError(
                f"Atlas vector index '{VECTOR_SEARCH_INDEX}' is missing and cannot be created"
            )
        try:
            await create_fn(RAG_VECTOR_INDEX_DEFINITION)
            logger.info("Created Atlas vector search index '%s' with filter fields", VECTOR_SEARCH_INDEX)
            return {"status": "created", "index": VECTOR_SEARCH_INDEX}
        except OperationFailure as exc:
            if _is_unsupported_search_index_error(exc):
                logger.info("Atlas create_search_index unsupported on current deployment")
                return {"status": "unsupported"}
            raise

    is_valid, problems = validate_rag_vector_index_definition(indexes[0])
    if is_valid:
        return {"status": "verified", "index": VECTOR_SEARCH_INDEX}

    update_fn = getattr(collection, "update_search_index", None)
    if callable(update_fn):
        try:
            await update_fn(VECTOR_SEARCH_INDEX, RAG_VECTOR_INDEX_DEFINITION["definition"])
            logger.warning(
                "Updated Atlas vector index '%s' to enforce filter fields (missing: %s)",
                VECTOR_SEARCH_INDEX,
                ", ".join(problems),
            )
            return {"status": "updated", "index": VECTOR_SEARCH_INDEX}
        except OperationFailure as exc:
            if _is_unsupported_search_index_error(exc):
                return {"status": "unsupported"}
            raise VectorIndexConfigurationError(
                f"Atlas vector index '{VECTOR_SEARCH_INDEX}' lacks required filter fields ({', '.join(problems)})"
            ) from exc

    raise VectorIndexConfigurationError(
        f"Atlas vector index '{VECTOR_SEARCH_INDEX}' lacks required filter fields ({', '.join(problems)})"
    )
