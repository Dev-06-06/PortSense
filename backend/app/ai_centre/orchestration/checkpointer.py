"""LangGraph checkpointer factory using MongoDBSaver with in-memory fallback."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from app.core.config import get_settings


logger = logging.getLogger(__name__)

CHECKPOINTS_COLLECTION = "langgraph_checkpoints"
CHECKPOINT_WRITES_COLLECTION = "langgraph_checkpoint_writes"

_sync_mongo_client: MongoClient | None = None
_mongodb_saver: MongoDBSaver | None = None
_memory_saver: InMemorySaver | None = None
_checkpointer_lock = threading.Lock()


def build_tenant_thread_id(user_id: str, session_id: str) -> str:
    """Build a strictly user-scoped LangGraph thread_id preventing cross-tenant checkpoint access."""
    uid = str(user_id or "").strip()
    sid = str(session_id or "").strip()
    if not uid:
        raise ValueError("user_id is required for checkpointer thread_id")
    if not sid:
        raise ValueError("session_id is required for checkpointer thread_id")
    safe_uid = uid.replace(":", "_")
    safe_sid = sid.replace(":", "_")
    return f"{safe_uid}:{safe_sid}"


def verify_thread_ownership(thread_id: str, user_id: str) -> bool:
    """Verify that a checkpoint thread_id belongs strictly to the authenticated user."""
    uid = str(user_id or "").strip().replace(":", "_")
    tid = str(thread_id or "").strip()
    if not uid or not tid:
        return False
    return tid.startswith(f"{uid}:")


def _resolve_db_name(client: MongoClient) -> str:
    configured = (os.getenv("MONGO_DB_NAME") or "").strip()
    if configured:
        return configured
    try:
        return client.get_default_database().name
    except Exception:
        return "portsense"


def get_langgraph_checkpointer(
    *,
    mongo_client: MongoClient | None = None,
    db_name: str | None = None,
    ttl_seconds: int | None = None,
    prefer_mongodb: bool = True,
) -> Any:
    """Return a MongoDBSaver when MongoDB is configured, or InMemorySaver for offline/test runs."""
    global _sync_mongo_client, _mongodb_saver, _memory_saver

    if mongo_client is not None:
        resolved_db = db_name or _resolve_db_name(mongo_client)
        return MongoDBSaver(
            client=mongo_client,
            db_name=resolved_db,
            checkpoint_collection_name=CHECKPOINTS_COLLECTION,
            writes_collection_name=CHECKPOINT_WRITES_COLLECTION,
            ttl=ttl_seconds,
        )

    with _checkpointer_lock:
        if prefer_mongodb:
            if _mongodb_saver is not None:
                return _mongodb_saver
            settings = get_settings().mongo
            if settings.uri:
                try:
                    _sync_mongo_client = MongoClient(
                        settings.uri,
                        serverSelectionTimeoutMS=settings.server_selection_timeout_ms,
                        connectTimeoutMS=settings.connect_timeout_ms,
                        socketTimeoutMS=settings.socket_timeout_ms,
                    )
                    resolved_db = db_name or settings.database_name or _resolve_db_name(_sync_mongo_client)
                    _mongodb_saver = MongoDBSaver(
                        client=_sync_mongo_client,
                        db_name=resolved_db,
                        checkpoint_collection_name=CHECKPOINTS_COLLECTION,
                        writes_collection_name=CHECKPOINT_WRITES_COLLECTION,
                        ttl=ttl_seconds,
                    )
                    return _mongodb_saver
                except Exception:
                    logger.warning(
                        "MongoDBSaver unavailable; falling back to InMemorySaver",
                        exc_info=True,
                    )
                    if _sync_mongo_client is not None:
                        try:
                            _sync_mongo_client.close()
                        except Exception:
                            pass
                        _sync_mongo_client = None

        if _memory_saver is None:
            _memory_saver = InMemorySaver()
        return _memory_saver


def reset_langgraph_checkpointer_cache() -> None:
    """Close and reset cached checkpointers (primarily for tests)."""
    global _sync_mongo_client, _mongodb_saver, _memory_saver
    with _checkpointer_lock:
        if _sync_mongo_client is not None:
            try:
                _sync_mongo_client.close()
            except Exception:
                pass
        _sync_mongo_client = None
        _mongodb_saver = None
        _memory_saver = None
