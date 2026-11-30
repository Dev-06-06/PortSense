"""Synchronous stock quote helper delegating to YFinanceAdapter with short-TTL caching."""

from __future__ import annotations

import logging
import threading
from typing import Any

from cachetools import TTLCache, cached

from app.infrastructure.mongodb.cache_repository import utc_now
from app.market_data.yfinance_adapter import YFinanceAdapter


logger = logging.getLogger(__name__)

price_cache = TTLCache(maxsize=200, ttl=300)
_cache_lock = threading.Lock()
_adapter = YFinanceAdapter()


def _safe_get_fast_info_value(fast_info: Any, attr_name: str, key_name: str) -> Any:
    """Safely extract an attribute or dict key from yfinance fast_info."""
    value = getattr(fast_info, attr_name, None)
    if value is not None:
        return value
    if hasattr(fast_info, "get"):
        return fast_info.get(key_name)
    return None


def get_current_price(ticker: str) -> float:
    """Return the latest price for an NSE ticker via YFinanceAdapter."""
    try:
        snapshot = _adapter.fetch_snapshot(ticker, include_extended=False)
        price = snapshot.get("current_price")
        return float(price) if price is not None else 0.0
    except Exception as exc:
        logger.exception("Failed to fetch current price for %s: %s", ticker, exc)
        return 0.0


@cached(cache=price_cache, lock=_cache_lock)
def get_stock_info(ticker: str) -> dict[str, Any]:
    """Return cached currentPrice and previousClose along with provenance metadata."""
    now_iso = utc_now().isoformat()
    try:
        snapshot = _adapter.fetch_snapshot(ticker, include_extended=False)
        current_price = snapshot.get("current_price") or 0.0
        previous_close = snapshot.get("previous_close")
        if previous_close is None:
            previous_close = current_price
        return {
            "currentPrice": float(current_price),
            "previousClose": float(previous_close),
            "source": "yfinance",
            "as_of": snapshot.get("as_of") or now_iso,
            "fetched_at": now_iso,
            "freshness": "delayed",
            "delay_label": "NSE delayed (~15m) / EOD via yfinance",
        }
    except Exception as exc:
        logger.exception("Failed to fetch stock info for %s: %s", ticker, exc)
        return {
            "currentPrice": 0.0,
            "previousClose": 0.0,
            "source": "yfinance",
            "as_of": None,
            "fetched_at": now_iso,
            "freshness": "unavailable",
            "delay_label": "NSE delayed (~15m) / EOD via yfinance",
        }


def cache_info() -> dict[str, int]:
    """Return current size and TTL capacity stats for the in-memory quote cache."""
    return {
        "size": len(price_cache),
        "maxsize": price_cache.maxsize,
        "ttl": price_cache.ttl,
    }
