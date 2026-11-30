"""Deterministic technical indicators facade powered by MarketDataService computation."""

from __future__ import annotations

import logging
from typing import Any

from app.infrastructure.mongodb.cache_repository import utc_now
from app.market_data.service import compute_technicals_from_bars
from app.market_data.yfinance_adapter import YFinanceAdapter


logger = logging.getLogger(__name__)
_adapter = YFinanceAdapter()


def _default_technical_indicators() -> dict[str, Any]:
    """Return a safe default payload when historical OHLCV data is insufficient."""
    return {
        "rsi": "N/A",
        "rsi_signal": "Unavailable",
        "macd_signal": "Unavailable",
        "ma_signal": "Unavailable",
        "sma20": None,
        "sma50": None,
        "pattern": "No clear pattern",
        "pattern_explanation": "Insufficient data to compute technical indicators.",
        "source": "yfinance",
        "as_of": None,
        "fetched_at": utc_now().isoformat(),
        "freshness": "unavailable",
        "delay_label": "Computed deterministically from yfinance EOD OHLCV",
    }


def get_technical_indicators(ticker: str) -> dict[str, Any]:
    """Compute RSI, MACD, moving averages, and candlestick patterns for an NSE ticker."""
    try:
        hist = _adapter.fetch_price_history(ticker, period="6M", interval="1d", auto_adjust=True)
        bars = hist.get("bars") or []
        if not bars:
            return _default_technical_indicators()
        result = compute_technicals_from_bars(
            ticker,
            bars,
            source="yfinance",
            as_of=hist.get("as_of"),
            fetched_at=utc_now().isoformat(),
            freshness="delayed",
        )
        return result.model_dump(mode="json")
    except Exception as exc:
        logger.exception("Failed to compute technical indicators for %s: %s", ticker, exc)
        return _default_technical_indicators()
