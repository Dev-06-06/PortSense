"""MongoDB index creation for Phase 3 NSE company, market, fundamentals, and news caches."""

from __future__ import annotations

import logging
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import OperationFailure


logger = logging.getLogger(__name__)


async def _safe_create_index(
    collection: Any,
    keys: list[tuple[str, int]] | str,
    **kwargs: Any,
) -> None:
    """Create a MongoDB index while ignoring benign concurrent index-already-exists errors."""
    try:
        await collection.create_index(keys, **kwargs)
    except OperationFailure as exc:
        if getattr(exc, "code", None) not in {85, 86}:
            raise


async def ensure_phase3_market_indexes(db: Any) -> None:
    """Ensure unique and freshness lookup indexes for all Phase 3 MongoDB cache collections."""
    companies = db["companies"]
    await _safe_create_index(companies, [("ticker", ASCENDING)], unique=True, background=True)
    await _safe_create_index(companies, [("symbol", ASCENDING)], background=True)
    await _safe_create_index(companies, [("isin", ASCENDING)], sparse=True, background=True)
    await _safe_create_index(companies, [("fetched_at", DESCENDING)], background=True)

    snapshots = db["company_market_snapshots"]
    await _safe_create_index(snapshots, [("ticker", ASCENDING)], unique=True, background=True)
    await _safe_create_index(snapshots, [("fetched_at", DESCENDING)], background=True)

    history = db["company_price_history"]
    await _safe_create_index(
        history,
        [("ticker", ASCENDING), ("period", ASCENDING), ("interval", ASCENDING)],
        unique=True,
        background=True,
    )
    await _safe_create_index(history, [("fetched_at", DESCENDING)], background=True)

    financials = db["company_financials"]
    await _safe_create_index(financials, [("ticker", ASCENDING)], unique=True, background=True)
    await _safe_create_index(financials, [("fetched_at", DESCENDING)], background=True)

    shareholding = db["company_shareholding"]
    await _safe_create_index(shareholding, [("ticker", ASCENDING)], unique=True, background=True)
    await _safe_create_index(shareholding, [("fetched_at", DESCENDING)], background=True)

    actions = db["company_corporate_actions"]
    await _safe_create_index(actions, [("ticker", ASCENDING)], unique=True, background=True)
    await _safe_create_index(actions, [("fetched_at", DESCENDING)], background=True)

    news = db["company_news"]
    await _safe_create_index(news, [("cache_key", ASCENDING)], unique=True, background=True)
    await _safe_create_index(news, [("ticker", ASCENDING), ("fetched_at", DESCENDING)], background=True)

    mf_cache = db["mutual_funds_cache"]
    await _safe_create_index(mf_cache, [("scheme_code", ASCENDING)], unique=True, background=True)
    await _safe_create_index(mf_cache, [("fetched_at", DESCENDING)], background=True)

    logger.debug("Phase 3 market/fundamentals/news MongoDB indexes ensured")
