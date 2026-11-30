from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorCollection

from app.database.db import get_database, get_mongo_client


def get_database_dependency():
    if get_mongo_client() is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection not available",
        )

    try:
        return get_database()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


def get_holdings_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["holdings"]


def get_watchlist_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["watchlist"]


def get_users_collection() -> AsyncIOMotorCollection:
    """Return the MongoDB users collection."""
    return get_database_dependency()["users"]


def get_revoked_tokens_collection() -> AsyncIOMotorCollection:
    """Return the MongoDB revoked_tokens collection used for JWT jti revocation."""
    return get_database_dependency()["revoked_tokens"]


def get_ai_centre_sessions_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["ai_centre_sessions"]


def get_ai_centre_messages_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["ai_centre_messages"]


def get_user_memory_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["user_memory"]


def get_rebalance_plans_collection() -> AsyncIOMotorCollection:
    return get_database_dependency()["rebalance_plans"]