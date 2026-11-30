import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import OperationFailure

from app.infrastructure.mongodb.indexes import ensure_phase3_market_indexes
from app.rag.index_enforcement import ensure_rag_vector_index_async

# Always load backend/.env even when the app is started from the repository root.
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)

logger = logging.getLogger(__name__)

_mongo_client: AsyncIOMotorClient | None = None
client: AsyncIOMotorClient | None = None


async def connect_to_mongo() -> AsyncIOMotorClient:
    global _mongo_client, client

    mongo_uri = os.getenv("MONGO_URI")
    if not mongo_uri:
        logger.error("MongoDB connection failed")
        raise ValueError("MONGO_URI is not set")

    try:
        _mongo_client = AsyncIOMotorClient(
            mongo_uri,
            serverSelectionTimeoutMS=int(os.getenv("MONGO_SERVER_SELECTION_TIMEOUT_MS", "5000")),
            connectTimeoutMS=int(os.getenv("MONGO_CONNECT_TIMEOUT_MS", "5000")),
            socketTimeoutMS=int(os.getenv("MONGO_SOCKET_TIMEOUT_MS", "5000")),
        )
        client = _mongo_client
        await _mongo_client.admin.command("ping")
        logger.info("MongoDB connected ✓")
        return _mongo_client
    except Exception:
        if _mongo_client is not None:
            _mongo_client.close()
        _mongo_client = None
        client = None
        logger.exception("MongoDB connection failed")
        raise


def close_mongo_connection() -> None:
    global _mongo_client, client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None
        client = None


def get_mongo_client() -> AsyncIOMotorClient | None:
    return _mongo_client


def get_database_from_client(client: AsyncIOMotorClient):
    db_name = os.getenv("MONGO_DB_NAME")

    if db_name:
        return client[db_name]

    try:
        return client.get_default_database()
    except Exception as exc:
        raise ValueError(
            "Database name is not configured. Include a database in MONGO_URI "
            "or set MONGO_DB_NAME."
        ) from exc


def get_database():
    active_client = get_mongo_client()
    if active_client is None:
        raise ValueError("Database connection not available")
    return get_database_from_client(active_client)


async def _ensure_holdings_user_ticker_partial_unique_index(holdings_collection) -> None:
    """Ensure the holdings unique index uses the required partial filter.

    Older deployments may already have a non-partial index with the same
    auto-generated name (userId_1_ticker_1). In that case, replace it.
    """

    desired_name = "userId_1_ticker_1"
    desired_partial = {"assetType": {"$in": ["stock", "mutual_fund"]}}

    existing_indexes = await holdings_collection.index_information()
    existing = existing_indexes.get(desired_name)

    if existing is not None and existing.get("partialFilterExpression") != desired_partial:
        await holdings_collection.drop_index(desired_name)
        logger.info("Dropped legacy holdings index '%s' to apply partial unique constraint", desired_name)

    try:
        await holdings_collection.create_index(
            [("userId", ASCENDING), ("ticker", ASCENDING)],
            name=desired_name,
            unique=True,
            partialFilterExpression=desired_partial,
            background=True,
        )
    except OperationFailure as exc:
        # Handle race conditions during concurrent startups where another instance
        # creates the same index first.
        if getattr(exc, "code", None) != 86:
            raise


async def _ensure_rag_url_hash_unique_index(rag_collection) -> None:
    """Ensure the RAG url_hash unique index allows documents without url_hash."""
    desired_name = "url_hash_1"
    existing_indexes = await rag_collection.index_information()
    existing = existing_indexes.get(desired_name)
    if existing is not None and not existing.get("sparse") and not existing.get("partialFilterExpression"):
        await rag_collection.drop_index(desired_name)
        logger.info("Dropped legacy non-sparse RAG index '%s'", desired_name)

    try:
        await rag_collection.create_index(
            [("url_hash", ASCENDING)],
            name=desired_name,
            unique=True,
            sparse=True,
            background=True,
        )
    except OperationFailure as exc:
        if getattr(exc, "code", None) not in {85, 86}:
            raise


async def ensure_indexes(client: AsyncIOMotorClient) -> None:
    db = get_database_from_client(client)

    users_collection = db["users"]
    holdings_collection = db["holdings"]
    watchlist_collection = db["watchlist"]
    sector_cache_collection = db["sector_cache"]

    await users_collection.create_index(
        [("email", ASCENDING)],
        unique=True,
        background=True,
    )
    # Ensure googleId is unique when present. Use sparse=True so documents
    # without a googleId (or with null) do not conflict on the unique constraint.
    await users_collection.create_index(
        "googleId",
        unique=True,
        sparse=True,
        background=True,
    )

    await holdings_collection.create_index(
        [("userId", ASCENDING)],
        background=True,
    )

    await _ensure_holdings_user_ticker_partial_unique_index(holdings_collection)

    await holdings_collection.create_index(
        [("userId", ASCENDING), ("assetType", ASCENDING)],
        background=True,
    )

    await watchlist_collection.create_index(
        [("userId", ASCENDING), ("ticker", ASCENDING)],
        unique=True,
        background=True,
    )

    await sector_cache_collection.create_index(
        [("ticker", ASCENDING)],
        unique=True,
        background=True,
    )

    await sector_cache_collection.create_index(
        "updatedAt",
        expireAfterSeconds=2592000,
    )

    ai_sessions_collection = db["ai_centre_sessions"]
    ai_messages_collection = db["ai_centre_messages"]

    await ai_sessions_collection.create_index(
        [("session_id", ASCENDING)],
        unique=True,
        background=True,
    )
    await ai_sessions_collection.create_index(
        [("user_id", ASCENDING), ("updated_at", DESCENDING)],
        background=True,
    )
    await ai_messages_collection.create_index(
        [("user_id", ASCENDING), ("session_id", ASCENDING), ("created_at", ASCENDING)],
        background=True,
    )

    user_memory_collection = db["user_memory"]
    await user_memory_collection.create_index(
        [("user_id", ASCENDING)],
        unique=True,
        background=True,
    )

    rebalance_plans_collection = db["rebalance_plans"]
    await rebalance_plans_collection.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        background=True,
    )

    langgraph_checkpoints = db["langgraph_checkpoints"]
    await langgraph_checkpoints.create_index(
        [("thread_id", ASCENDING), ("checkpoint_ns", ASCENDING), ("checkpoint_id", DESCENDING)],
        unique=True,
        background=True,
    )

    revoked_tokens_collection = db["revoked_tokens"]
    await revoked_tokens_collection.create_index(
        [("jti", ASCENDING)],
        unique=True,
        background=True,
    )
    await revoked_tokens_collection.create_index(
        "exp",
        expireAfterSeconds=0,
        background=True,
    )

    await ensure_phase3_market_indexes(db)

    rag_db_name = (os.getenv("RAG_DB") or "portsense_rag").strip() or "portsense_rag"
    rag_collection_name = (os.getenv("RAG_COLLECTION") or "rag_documents").strip() or "rag_documents"
    rag_collection = client[rag_db_name][rag_collection_name]

    await _ensure_rag_url_hash_unique_index(rag_collection)
    await rag_collection.create_index(
        [("source", ASCENDING), ("user_id", ASCENDING), ("created_at", DESCENDING)],
        background=True,
    )
    await rag_collection.create_index(
        [("doc_id", ASCENDING), ("user_id", ASCENDING)],
        background=True,
    )
    try:
        await ensure_rag_vector_index_async(rag_collection)
    except Exception:
        logger.exception("Atlas vector index enforcement failed for '%s.%s'", rag_db_name, rag_collection_name)
        raise

    logger.info("Indexes ensured ✓")
