"""MarketDataService orchestrating yfinance OHLCV/snapshots, technicals, and heavy MongoDB caching."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date
import logging
import threading
from typing import Any

import pandas as pd
import pandas_ta as ta  # noqa: F401 - registers .ta DataFrame accessor

from app.core.config import MarketDataSettings, get_settings
from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_MARKET_SNAPSHOTS,
    COLLECTION_PRICE_HISTORY,
    MongoCacheRepository,
    get_cache_repository,
    utc_now,
)
from app.market_data.nse_master import (
    NSEMasterService,
    extract_nse_symbol,
    get_nse_master_service,
    is_index_or_benchmark_symbol,
    normalize_nse_ticker,
)
from app.market_data.schemas import (
    MarketSnapshot,
    PriceBar,
    PriceHistoryResponse,
    TechnicalIndicatorsResult,
)
from app.market_data.yfinance_adapter import YFinanceAdapter


logger = logging.getLogger(__name__)

_YFINANCE_DELAY_LABEL = "NSE delayed (~15m) / EOD via yfinance"


def _is_doji(candle: pd.Series) -> bool:
    """Return whether an OHLC candle represents a Doji indecision pattern."""
    open_price = float(candle["Open"])
    close_price = float(candle["Close"])
    high_price = float(candle["High"])
    low_price = float(candle["Low"])
    price_range = high_price - low_price
    if price_range <= 0:
        return False
    return abs(open_price - close_price) < 0.1 * price_range


def _is_hammer(candle: pd.Series) -> bool:
    """Return whether an OHLC candle matches a hammer reversal shape."""
    open_price = float(candle["Open"])
    close_price = float(candle["Close"])
    high_price = float(candle["High"])
    low_price = float(candle["Low"])
    body = abs(close_price - open_price)
    lower_shadow = min(open_price, close_price) - low_price
    upper_shadow = high_price - max(open_price, close_price)
    return lower_shadow > 2 * body and upper_shadow < body


def _is_shooting_star(candle: pd.Series) -> bool:
    """Return whether an OHLC candle matches a shooting star reversal shape."""
    open_price = float(candle["Open"])
    close_price = float(candle["Close"])
    high_price = float(candle["High"])
    low_price = float(candle["Low"])
    body = abs(close_price - open_price)
    lower_shadow = min(open_price, close_price) - low_price
    upper_shadow = high_price - max(open_price, close_price)
    return upper_shadow > 2 * body and lower_shadow < body


def _is_bullish_engulfing(today: pd.Series, yesterday: pd.Series) -> bool:
    """Return whether today's bullish candle fully engulfs yesterday's bearish body."""
    return (
        float(today["Close"]) > float(yesterday["Open"])
        and float(today["Open"]) < float(yesterday["Close"])
        and float(yesterday["Close"]) < float(yesterday["Open"])
    )


def _detect_candlestick_pattern(df: pd.DataFrame) -> tuple[str, str]:
    """Identify the most recent notable candlestick pattern across the last three bars."""
    explanations = {
        "Doji": "Market indecision; buyers and sellers are balanced and trend reversal is possible.",
        "Hammer": "Potential bullish reversal after selling pressure, showing buyers stepped in near lows.",
        "Hanging Man": "Possible bearish reversal in an uptrend as intraday selling pressure appears.",
        "Shooting Star": "Potential bearish reversal after a rise, with rejection from higher prices.",
        "Bullish Engulfing": "A bullish reversal signal where today's candle fully overpowers yesterday's bearish candle.",
        "No clear pattern": "No high-conviction candlestick setup was detected in the last three candles.",
    }
    recent = df.tail(3)
    if recent.empty:
        return "No clear pattern", explanations["No clear pattern"]

    for _, candle in recent.iloc[::-1].iterrows():
        if _is_doji(candle):
            return "Doji", explanations["Doji"]
        if _is_hammer(candle):
            sma20_value = candle.get("SMA_20")
            if pd.notna(sma20_value) and float(candle["Close"]) > float(sma20_value):
                return "Hanging Man", explanations["Hanging Man"]
            return "Hammer", explanations["Hammer"]
        if _is_shooting_star(candle):
            return "Shooting Star", explanations["Shooting Star"]

    for idx in range(len(recent) - 1, 0, -1):
        if _is_bullish_engulfing(recent.iloc[idx], recent.iloc[idx - 1]):
            return "Bullish Engulfing", explanations["Bullish Engulfing"]

    return "No clear pattern", explanations["No clear pattern"]


def _to_float_or_none(value: Any, round_to: int | None = None) -> float | None:
    """Safely convert a scalar indicator value to float or None."""
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return round(number, round_to) if round_to is not None else number


def compute_technicals_from_bars(
    ticker: str,
    bars: list[dict[str, Any]] | list[PriceBar],
    *,
    source: str = "yfinance",
    as_of: str | None = None,
    fetched_at: str | None = None,
    freshness: str = "fresh",
) -> TechnicalIndicatorsResult:
    """Compute RSI, MACD, moving averages, and candlestick patterns deterministically from OHLCV bars."""
    fallback = TechnicalIndicatorsResult(
        ticker=ticker,
        source=source,
        as_of=as_of,
        fetched_at=fetched_at,
        freshness="unavailable",
    )
    if not bars or len(bars) < 50:
        return fallback

    rows = [b.model_dump() if isinstance(b, PriceBar) else dict(b) for b in bars]
    df = pd.DataFrame(rows)
    for col in ("open", "high", "low", "close"):
        if col not in df.columns:
            return fallback
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["close"]).copy()
    if df.empty or len(df) < 50:
        return fallback

    df["Open"] = df["open"].fillna(df["close"])
    df["High"] = df["high"].fillna(df["close"])
    df["Low"] = df["low"].fillna(df["close"])
    df["Close"] = df["close"]

    df.ta.rsi(length=14, append=True)
    df.ta.macd(append=True)
    df.ta.sma(length=20, append=True)
    df.ta.sma(length=50, append=True)

    latest = df.iloc[-1]
    rsi = _to_float_or_none(latest.get("RSI_14"), round_to=1)
    macd_line = _to_float_or_none(latest.get("MACD_12_26_9"))
    signal_line = _to_float_or_none(latest.get("MACDs_12_26_9"))
    sma20 = _to_float_or_none(latest.get("SMA_20"))
    sma50 = _to_float_or_none(latest.get("SMA_50"))
    current_price = _to_float_or_none(latest.get("Close"))

    if None in (rsi, macd_line, signal_line, sma20, sma50, current_price):
        return fallback

    assert rsi is not None
    assert macd_line is not None
    assert signal_line is not None
    assert sma20 is not None
    assert sma50 is not None
    assert current_price is not None

    if rsi > 70:
        rsi_signal = "Overbought"
    elif rsi < 30:
        rsi_signal = "Oversold"
    else:
        rsi_signal = "Neutral"

    macd_signal = "Bullish Crossover" if macd_line > signal_line else "Bearish Crossover"

    if current_price > sma20 and current_price > sma50:
        ma_signal = "Above 20 & 50 DMA"
    elif current_price < sma20 and current_price < sma50:
        ma_signal = "Below 20 & 50 DMA"
    else:
        ma_signal = "Mixed"

    pattern, pattern_explanation = _detect_candlestick_pattern(df)

    return TechnicalIndicatorsResult(
        ticker=ticker,
        rsi=rsi,
        rsi_signal=rsi_signal,
        macd_signal=macd_signal,
        ma_signal=ma_signal,
        sma20=sma20,
        sma50=sma50,
        pattern=pattern,
        pattern_explanation=pattern_explanation,
        source=source,
        as_of=as_of or (rows[-1].get("date") if rows else None),
        fetched_at=fetched_at,
        freshness=freshness,
    )


class MarketDataService:
    """NSE market data service combining yfinance OHLCV/snapshots with L1/MongoDB caching."""

    def __init__(
        self,
        *,
        settings: MarketDataSettings | None = None,
        cache_repo: MongoCacheRepository | None = None,
        adapter: YFinanceAdapter | None = None,
        nse_master: NSEMasterService | None = None,
    ) -> None:
        """Initialize the market data service with configurable cache, adapter, and NSE master."""
        self._settings = settings or get_settings().market_data
        self._cache = cache_repo or get_cache_repository()
        self._adapter = adapter or YFinanceAdapter()
        self._nse_master = nse_master or get_nse_master_service()
        self._locks: dict[str, asyncio.Lock] = {}
        self._locks_guard = threading.Lock()

    def _get_lock(self, key: str) -> asyncio.Lock:
        """Return a per-key asyncio Lock to coalesce concurrent upstream refreshes."""
        with self._locks_guard:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
            return self._locks[key]

    def _normalize_market_symbol(self, ticker: str, *, strict_nse: bool = True) -> str:
        """Normalize an NSE equity ticker or allowed benchmark index symbol."""
        return normalize_nse_ticker(ticker, allow_index=True, strict_nse=strict_nse)

    async def get_snapshot(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        include_extended: bool = True,
        strict_nse: bool = True,
    ) -> MarketSnapshot:
        """Return the latest NSE market snapshot using short-TTL L1 + MongoDB caching."""
        normalized = self._normalize_market_symbol(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        l1_key = f"snapshot:{normalized}:{'ext' if include_extended else 'fast'}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_MARKET_SNAPSHOTS,
                {"ticker": normalized},
                ttl_seconds=self._settings.snapshot_ttl_seconds,
                l1_key=l1_key,
                delayed=True,
            )
            if cached is not None and cached.get("current_price") is not None:
                return MarketSnapshot.model_validate(cached)

        async with self._get_lock(f"snap:{normalized}"):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_MARKET_SNAPSHOTS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.snapshot_ttl_seconds,
                    l1_key=l1_key,
                    delayed=True,
                )
                if cached is not None and cached.get("current_price") is not None:
                    return MarketSnapshot.model_validate(cached)

            master = await self._nse_master.get_company(normalized)
            try:
                raw = await asyncio.to_thread(
                    self._adapter.fetch_snapshot,
                    normalized,
                    include_extended=include_extended,
                )
                now_iso = utc_now().isoformat()
                if raw.get("current_price") is None:
                    raise RuntimeError("Snapshot returned no price")

                payload = {
                    "ticker": normalized,
                    "symbol": symbol,
                    "company_name": raw.get("company_name") or (master.company_name if master else normalized),
                    "isin": master.isin if master else None,
                    "exchange": "NSE",
                    "currency": "INR",
                    "current_price": raw.get("current_price"),
                    "previous_close": raw.get("previous_close"),
                    "change_rs": raw.get("change_rs"),
                    "change_pct": raw.get("change_pct"),
                    "open": raw.get("open"),
                    "high": raw.get("high"),
                    "low": raw.get("low"),
                    "volume": raw.get("volume"),
                    "average_volume": raw.get("average_volume"),
                    "volume_ratio": raw.get("volume_ratio"),
                    "unusual_volume": bool(raw.get("unusual_volume")),
                    "week52_high": raw.get("week52_high"),
                    "week52_low": raw.get("week52_low"),
                    "market_cap": raw.get("market_cap"),
                    "source": "yfinance",
                    "as_of": raw.get("as_of") or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "delayed",
                    "delay_label": _YFINANCE_DELAY_LABEL,
                }
                stored = await self._cache.upsert(
                    COLLECTION_MARKET_SNAPSHOTS,
                    {"ticker": normalized},
                    payload,
                    ttl_seconds=self._settings.snapshot_ttl_seconds,
                    l1_key=l1_key,
                )
                stored["freshness"] = "delayed"
                return MarketSnapshot.model_validate(stored)
            except Exception as exc:
                logger.warning("Snapshot fetch failed for %s: %s", normalized, type(exc).__name__)
                stale = await self._cache.get(
                    COLLECTION_MARKET_SNAPSHOTS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.snapshot_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None:
                    return MarketSnapshot.model_validate(stale)

                return MarketSnapshot(
                    ticker=normalized,
                    symbol=symbol,
                    company_name=master.company_name if master else normalized,
                    isin=master.isin if master else None,
                    source="yfinance",
                    as_of=None,
                    fetched_at=utc_now().isoformat(),
                    freshness="unavailable",
                    delay_label=_YFINANCE_DELAY_LABEL,
                )

    async def get_snapshots_batch(
        self,
        tickers: Sequence[str],
        *,
        include_extended: bool = False,
        concurrency_limit: int = 5,
    ) -> dict[str, MarketSnapshot]:
        """Fetch market snapshots for multiple NSE tickers with bounded concurrency."""
        unique = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
        if not unique:
            return {}

        semaphore = asyncio.Semaphore(max(1, concurrency_limit))

        async def _fetch_one(raw_ticker: str) -> tuple[str, MarketSnapshot]:
            async with semaphore:
                snap = await self.get_snapshot(
                    raw_ticker,
                    include_extended=include_extended,
                    strict_nse=False,
                )
                return raw_ticker, snap

        pairs = await asyncio.gather(*[_fetch_one(t) for t in unique])
        return dict(pairs)

    async def get_price_history(
        self,
        ticker: str,
        *,
        period: str = "1Y",
        interval: str = "1d",
        start: date | None = None,
        end: date | None = None,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> PriceHistoryResponse:
        """Return OHLCV price bars from cache or yfinance for an NSE ticker or index."""
        normalized = self._normalize_market_symbol(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        canon_period = str(period or "1Y").strip().upper()
        canon_interval = str(interval or "1d").strip().lower()
        cacheable = start is None and end is None
        cache_filter = {
            "ticker": normalized,
            "period": canon_period,
            "interval": canon_interval,
        }
        l1_key = f"history:{normalized}:{canon_period}:{canon_interval}"

        if cacheable and not force_refresh:
            cached = await self._cache.get(
                COLLECTION_PRICE_HISTORY,
                cache_filter,
                ttl_seconds=self._settings.history_ttl_seconds,
                l1_key=l1_key,
                delayed=True,
            )
            if cached is not None and cached.get("bars"):
                return PriceHistoryResponse.model_validate(cached)

        async with self._get_lock(f"hist:{normalized}:{canon_period}:{canon_interval}"):
            if cacheable and not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_PRICE_HISTORY,
                    cache_filter,
                    ttl_seconds=self._settings.history_ttl_seconds,
                    l1_key=l1_key,
                    delayed=True,
                )
                if cached is not None and cached.get("bars"):
                    return PriceHistoryResponse.model_validate(cached)

            try:
                raw = await asyncio.to_thread(
                    self._adapter.fetch_price_history,
                    normalized,
                    period=canon_period,
                    interval=canon_interval,
                    start=start,
                    end=end,
                )
                bars = raw.get("bars") or []
                now_iso = utc_now().isoformat()
                if not bars:
                    raise RuntimeError("No price history bars returned")

                payload = {
                    "ticker": normalized,
                    "symbol": symbol,
                    "period": canon_period,
                    "interval": canon_interval,
                    "exchange": "NSE",
                    "currency": "INR",
                    "bars": bars,
                    "source": "yfinance",
                    "as_of": raw.get("as_of") or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "delayed",
                    "delay_label": _YFINANCE_DELAY_LABEL,
                }
                if cacheable:
                    stored = await self._cache.upsert(
                        COLLECTION_PRICE_HISTORY,
                        cache_filter,
                        payload,
                        ttl_seconds=self._settings.history_ttl_seconds,
                        l1_key=l1_key,
                    )
                    stored["freshness"] = "delayed"
                    return PriceHistoryResponse.model_validate(stored)
                return PriceHistoryResponse.model_validate(payload)
            except Exception as exc:
                logger.warning(
                    "Price history fetch failed for %s (%s): %s",
                    normalized,
                    canon_period,
                    type(exc).__name__,
                )
                if cacheable:
                    stale = await self._cache.get(
                        COLLECTION_PRICE_HISTORY,
                        cache_filter,
                        ttl_seconds=self._settings.history_ttl_seconds,
                        l1_key=l1_key,
                        allow_stale=True,
                    )
                    if stale is not None and stale.get("bars"):
                        return PriceHistoryResponse.model_validate(stale)

                return PriceHistoryResponse(
                    ticker=normalized,
                    symbol=symbol,
                    period=canon_period,
                    interval=canon_interval,
                    bars=[],
                    source="yfinance",
                    as_of=None,
                    fetched_at=utc_now().isoformat(),
                    freshness="unavailable",
                    delay_label=_YFINANCE_DELAY_LABEL,
                )

    async def get_benchmark_series(
        self,
        *,
        period: str = "1Y",
        interval: str = "1d",
        start: date | None = None,
        end: date | None = None,
    ) -> PriceHistoryResponse:
        """Fetch Nifty 50 (^NSEI) benchmark price history via cache or yfinance."""
        return await self.get_price_history(
            "^NSEI",
            period=period,
            interval=interval,
            start=start,
            end=end,
            strict_nse=False,
        )

    async def get_close_matrix(
        self,
        tickers: Sequence[str],
        *,
        period: str = "6M",
        start: date | None = None,
        end: date | None = None,
    ) -> pd.DataFrame:
        """Assemble a close-price DataFrame across multiple tickers using cached histories where possible."""
        unique = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
        if not unique:
            return pd.DataFrame()

        if start is None and end is None:
            histories = await asyncio.gather(
                *[
                    self.get_price_history(
                        t,
                        period=period,
                        interval="1d",
                        strict_nse=False,
                    )
                    for t in unique
                ]
            )
            series_map: dict[str, pd.Series] = {}
            for ticker, hist in zip(unique, histories):
                if hist.bars:
                    dates = pd.to_datetime([bar.date for bar in hist.bars])
                    closes = [bar.close for bar in hist.bars]
                    series_map[ticker] = pd.Series(closes, index=dates, name=ticker)
            if len(series_map) == len(unique):
                return pd.DataFrame(series_map).sort_index()

        return await asyncio.to_thread(
            self._adapter.fetch_close_matrix,
            unique,
            period=period,
            start=start,
            end=end,
        )

    async def get_technical_indicators(
        self,
        ticker: str,
        *,
        strict_nse: bool = True,
    ) -> TechnicalIndicatorsResult:
        """Compute RSI, MACD, moving averages, and candlestick patterns from cached OHLCV history."""
        normalized = self._normalize_market_symbol(ticker, strict_nse=strict_nse)
        history = await self.get_price_history(
            normalized,
            period="6M",
            interval="1d",
            strict_nse=strict_nse,
        )
        return compute_technicals_from_bars(
            normalized,
            history.bars,
            source=history.source,
            as_of=history.as_of,
            fetched_at=history.fetched_at,
            freshness=history.freshness,
        )

    async def ticker_exists(self, ticker: str) -> bool:
        """Verify whether an NSE symbol exists in the company master or recent yfinance price history."""
        try:
            normalized = self._normalize_market_symbol(ticker, strict_nse=True)
        except ValueError:
            return False

        if not is_index_or_benchmark_symbol(normalized):
            master = await self._nse_master.get_company(normalized)
            if master is not None:
                return True

        history = await self.get_price_history(normalized, period="5D", interval="1d", strict_nse=True)
        return bool(history.bars)

    async def warmup(self) -> None:
        """Warm up benchmark price snapshot and refresh NSE company master asynchronously."""
        try:
            await self.get_snapshot("^NSEI", include_extended=False, strict_nse=False)
        except Exception:
            logger.debug("Benchmark snapshot warmup skipped")
        try:
            await self._nse_master.refresh_from_csv(force=False)
        except Exception:
            logger.debug("NSE master CSV warmup skipped")


_default_market_data_service: MarketDataService | None = None
_market_service_lock = threading.Lock()


def get_market_data_service() -> MarketDataService:
    """Return the shared singleton MarketDataService instance."""
    global _default_market_data_service
    if _default_market_data_service is None:
        with _market_service_lock:
            if _default_market_data_service is None:
                _default_market_data_service = MarketDataService()
    return _default_market_data_service
