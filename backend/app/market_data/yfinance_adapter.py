"""Adapter wrapping yfinance calls for NSE snapshots, OHLCV history, and benchmark series."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any

import pandas as pd
import yfinance as yf


logger = logging.getLogger(__name__)

_PERIOD_MAP = {
    "1D": "5d",
    "5D": "5d",
    "1M": "1mo",
    "1MO": "1mo",
    "3M": "3mo",
    "3MO": "3mo",
    "60D": "60d",
    "6M": "6mo",
    "6MO": "6mo",
    "1Y": "1y",
    "5Y": "5y",
}


def normalize_yfinance_period(period: str | None) -> str:
    """Convert user-facing periods like 1M/6M/1Y/5Y into yfinance-compatible period strings."""
    cleaned = str(period or "1Y").strip().upper()
    return _PERIOD_MAP.get(cleaned, cleaned.lower())


def _safe_float(value: Any, digits: int | None = None) -> float | None:
    """Convert a scalar numeric value to float safely, returning None on NaN or errors."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if digits is not None:
        return round(number, digits)
    return number


def _fast_info_get(fast_info: Any, attr_name: str, key_name: str) -> Any:
    """Safely extract an attribute or mapping key from yfinance fast_info."""
    if fast_info is None:
        return None
    try:
        value = getattr(fast_info, attr_name, None)
        if value is not None:
            return value
    except Exception:
        pass
    if hasattr(fast_info, "get"):
        try:
            return fast_info.get(key_name)
        except Exception:
            return None
    return None


class YFinanceAdapter:
    """Synchronous adapter around yfinance returning plain Python dicts and DataFrames."""

    def fetch_snapshot(
        self,
        ticker: str,
        *,
        include_extended: bool = True,
    ) -> dict[str, Any]:
        """Fetch latest quote, 52-week range, volume metrics, and market cap via yfinance."""
        stock = yf.Ticker(ticker)
        fast_info = getattr(stock, "fast_info", None)
        info: dict[str, Any] = {}
        if include_extended:
            try:
                raw_info = stock.info
                if isinstance(raw_info, dict):
                    info = raw_info
            except Exception as exc:
                logger.debug("yfinance .info unavailable for %s: %s", ticker, type(exc).__name__)

        current_price = _safe_float(info.get("currentPrice"))
        if current_price is None:
            current_price = _safe_float(info.get("regularMarketPrice"))
        if current_price is None:
            current_price = _safe_float(_fast_info_get(fast_info, "last_price", "lastPrice"))

        previous_close = _safe_float(info.get("regularMarketPreviousClose"))
        if previous_close is None:
            previous_close = _safe_float(
                _fast_info_get(fast_info, "previous_close", "previousClose")
            )

        history = pd.DataFrame()
        if current_price is None or previous_close is None:
            try:
                history = stock.history(period="5d", interval="1d", auto_adjust=False)
            except Exception:
                history = pd.DataFrame()

        as_of_iso: str | None = None
        if not history.empty and "Close" in history.columns:
            closes = history["Close"].dropna()
            if not closes.empty:
                if current_price is None:
                    current_price = _safe_float(closes.iloc[-1])
                if previous_close is None:
                    previous_close = (
                        _safe_float(closes.iloc[-2]) if len(closes) >= 2 else current_price
                    )
                last_idx = closes.index[-1]
                if hasattr(last_idx, "isoformat"):
                    as_of_iso = last_idx.isoformat()

        if previous_close is None and current_price is not None:
            previous_close = current_price

        change_rs: float | None = None
        change_pct: float | None = None
        if current_price is not None and previous_close not in (None, 0):
            change_rs = round(current_price - previous_close, 2)
            change_pct = round(((current_price - previous_close) / previous_close) * 100.0, 2)

        volume = _safe_float(info.get("volume")) or _safe_float(info.get("regularMarketVolume"))
        if volume is None:
            volume = _safe_float(_fast_info_get(fast_info, "last_volume", "lastVolume"))

        average_volume = _safe_float(info.get("averageVolume")) or _safe_float(
            info.get("averageVolume10days")
        )
        if average_volume is None:
            average_volume = _safe_float(
                _fast_info_get(fast_info, "ten_day_average_volume", "tenDayAverageVolume")
            )

        volume_ratio = None
        if volume is not None and average_volume not in (None, 0):
            volume_ratio = round(volume / average_volume, 2)

        week52_high = _safe_float(info.get("fiftyTwoWeekHigh")) or _safe_float(
            _fast_info_get(fast_info, "year_high", "yearHigh")
        )
        week52_low = _safe_float(info.get("fiftyTwoWeekLow")) or _safe_float(
            _fast_info_get(fast_info, "year_low", "yearLow")
        )
        market_cap = _safe_float(info.get("marketCap")) or _safe_float(
            _fast_info_get(fast_info, "market_cap", "marketCap")
        )

        if as_of_iso is None:
            market_time = info.get("regularMarketTime")
            if isinstance(market_time, (int, float)) and market_time > 0:
                as_of_iso = datetime.fromtimestamp(float(market_time), tz=timezone.utc).isoformat()
            else:
                as_of_iso = datetime.now(timezone.utc).isoformat()

        return {
            "ticker": ticker,
            "company_name": str(info.get("longName") or info.get("shortName") or "").strip() or None,
            "sector": str(info.get("sector") or "").strip() or None,
            "industry": str(info.get("industry") or "").strip() or None,
            "current_price": current_price,
            "previous_close": previous_close,
            "change_rs": change_rs,
            "change_pct": change_pct,
            "open": _safe_float(info.get("open")) or _safe_float(_fast_info_get(fast_info, "open", "open")),
            "high": _safe_float(info.get("dayHigh")) or _safe_float(_fast_info_get(fast_info, "day_high", "dayHigh")),
            "low": _safe_float(info.get("dayLow")) or _safe_float(_fast_info_get(fast_info, "day_low", "dayLow")),
            "volume": volume,
            "average_volume": average_volume,
            "volume_ratio": volume_ratio,
            "unusual_volume": bool(volume_ratio and volume_ratio > 2.0),
            "week52_high": week52_high,
            "week52_low": week52_low,
            "market_cap": market_cap,
            "source": "yfinance",
            "as_of": as_of_iso,
        }

    def fetch_price_history(
        self,
        ticker: str,
        *,
        period: str = "1Y",
        interval: str = "1d",
        start: date | None = None,
        end: date | None = None,
        auto_adjust: bool = True,
    ) -> dict[str, Any]:
        """Download OHLCV price history bars for an NSE ticker or index via yfinance."""
        yf_period = normalize_yfinance_period(period)
        if start is not None:
            end_effective = (end or date.today()) + timedelta(days=1)
            df = yf.download(
                ticker,
                start=start.isoformat(),
                end=end_effective.isoformat(),
                interval=interval,
                auto_adjust=auto_adjust,
                progress=False,
                threads=False,
            )
        else:
            df = yf.download(
                ticker,
                period=yf_period,
                interval=interval,
                auto_adjust=auto_adjust,
                progress=False,
                threads=False,
            )

        if df is None or df.empty:
            return {"bars": [], "as_of": None, "source": "yfinance"}

        if isinstance(df.columns, pd.MultiIndex):
            df = df.copy()
            df.columns = df.columns.get_level_values(0)

        bars: list[dict[str, Any]] = []
        for idx, row in df.iterrows():
            close_val = _safe_float(row.get("Close"))
            if close_val is None or close_val <= 0:
                continue
            bar_date = idx.date().isoformat() if hasattr(idx, "date") else str(idx)[:10]
            bars.append(
                {
                    "date": bar_date,
                    "open": _safe_float(row.get("Open")),
                    "high": _safe_float(row.get("High")),
                    "low": _safe_float(row.get("Low")),
                    "close": close_val,
                    "volume": _safe_float(row.get("Volume")),
                }
            )

        as_of = bars[-1]["date"] if bars else None
        return {
            "bars": bars,
            "as_of": as_of,
            "source": "yfinance",
        }

    def fetch_close_matrix(
        self,
        tickers: Sequence[str],
        *,
        period: str = "6mo",
        interval: str = "1d",
        start: date | None = None,
        end: date | None = None,
        auto_adjust: bool = True,
    ) -> pd.DataFrame:
        """Batch-download close price series for multiple tickers as a clean 2D DataFrame."""
        unique = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
        if not unique:
            return pd.DataFrame()

        if start is not None:
            end_effective = (end or date.today()) + timedelta(days=1)
            raw = yf.download(
                unique,
                start=start.isoformat(),
                end=end_effective.isoformat(),
                interval=interval,
                auto_adjust=auto_adjust,
                progress=False,
            )
        else:
            raw = yf.download(
                unique,
                period=normalize_yfinance_period(period),
                interval=interval,
                auto_adjust=auto_adjust,
                progress=False,
            )

        if raw is None or raw.empty:
            return pd.DataFrame()

        close_by_ticker: dict[str, pd.Series] = {}
        if isinstance(raw.columns, pd.MultiIndex):
            if "Close" in raw.columns.get_level_values(0):
                close_level = raw["Close"]
                for ticker in unique:
                    if ticker in close_level.columns:
                        close_by_ticker[ticker] = close_level[ticker]
            elif "Close" in raw.columns.get_level_values(1):
                for ticker in unique:
                    if (ticker, "Close") in raw.columns:
                        close_by_ticker[ticker] = raw[(ticker, "Close")]
        else:
            if "Close" in raw.columns and len(unique) == 1:
                close_by_ticker[unique[0]] = raw["Close"]
            else:
                for ticker in unique:
                    if ticker in raw.columns:
                        close_by_ticker[ticker] = raw[ticker]

        if not close_by_ticker:
            return pd.DataFrame()

        return pd.DataFrame(close_by_ticker)

    def fetch_supplemental_info(self, ticker: str) -> dict[str, Any]:
        """Fetch yfinance .info and .calendar as supplemental fallback metadata."""
        try:
            stock = yf.Ticker(ticker)
            raw_info = stock.info
            info = raw_info if isinstance(raw_info, dict) else {}
            calendar = getattr(stock, "calendar", None)
            return {"info": info, "calendar": calendar}
        except Exception as exc:
            logger.debug("Supplemental yfinance info failed for %s: %s", ticker, type(exc).__name__)
            return {"info": {}, "calendar": None}
