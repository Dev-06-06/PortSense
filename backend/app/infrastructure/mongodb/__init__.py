"""MongoDB infrastructure helpers for Phase 3 caching and index management."""

from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_COMPANIES,
    COLLECTION_CORPORATE_ACTIONS,
    COLLECTION_FINANCIALS,
    COLLECTION_MARKET_SNAPSHOTS,
    COLLECTION_MUTUAL_FUNDS,
    COLLECTION_NEWS,
    COLLECTION_PRICE_HISTORY,
    COLLECTION_SHAREHOLDING,
    MongoCacheRepository,
    compute_freshness_status,
    get_cache_repository,
    to_iso_utc,
    utc_now,
)
from app.infrastructure.mongodb.indexes import ensure_phase3_market_indexes

__all__ = [
    "COLLECTION_COMPANIES",
    "COLLECTION_CORPORATE_ACTIONS",
    "COLLECTION_FINANCIALS",
    "COLLECTION_MARKET_SNAPSHOTS",
    "COLLECTION_MUTUAL_FUNDS",
    "COLLECTION_NEWS",
    "COLLECTION_PRICE_HISTORY",
    "COLLECTION_SHAREHOLDING",
    "MongoCacheRepository",
    "compute_freshness_status",
    "ensure_phase3_market_indexes",
    "get_cache_repository",
    "to_iso_utc",
    "utc_now",
]
