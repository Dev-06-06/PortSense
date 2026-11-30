"""Pydantic contracts for NSE market snapshots, OHLCV history, technicals, and company master records."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MarketProvenanceMixin(BaseModel):
    """Standard provenance and freshness metadata attached to every financial output."""

    model_config = ConfigDict(extra="ignore")

    source: str = Field(default="yfinance")
    as_of: str | None = None
    fetched_at: str | None = None
    freshness: str = Field(default="fresh")
    delay_label: str = Field(default="NSE delayed (~15m) / EOD")


class NSECompanyRecord(MarketProvenanceMixin):
    """Normalized NSE-listed company identity and ISIN record."""

    symbol: str
    ticker: str
    company_name: str
    isin: str | None = None
    series: str = "EQ"
    listing_date: str | None = None
    face_value: float | None = None
    sector: str | None = None
    industry: str | None = None
    exchange: str = "NSE"
    source: str = "nse_master_csv"
    delay_label: str = "Official NSE company master CSV"


class MarketSnapshot(MarketProvenanceMixin):
    """Latest normalized NSE market price and volume snapshot."""

    ticker: str
    symbol: str
    company_name: str | None = None
    isin: str | None = None
    exchange: str = "NSE"
    currency: str = "INR"
    current_price: float | None = None
    previous_close: float | None = None
    change_rs: float | None = None
    change_pct: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None
    average_volume: float | None = None
    volume_ratio: float | None = None
    unusual_volume: bool = False
    week52_high: float | None = None
    week52_low: float | None = None
    market_cap: float | None = None


class PriceBar(BaseModel):
    """Single OHLCV daily/weekly price bar."""

    date: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    volume: float | None = None


class PriceHistoryResponse(MarketProvenanceMixin):
    """Normalized OHLCV price history series for an NSE ticker or benchmark."""

    ticker: str
    symbol: str
    period: str
    interval: str = "1d"
    exchange: str = "NSE"
    currency: str = "INR"
    bars: list[PriceBar] = Field(default_factory=list)


class TechnicalIndicatorsResult(MarketProvenanceMixin):
    """Deterministic technical indicator and candlestick pattern summary."""

    ticker: str
    rsi: float | str = "N/A"
    rsi_signal: str = "Unavailable"
    macd_signal: str = "Unavailable"
    ma_signal: str = "Unavailable"
    sma20: float | None = None
    sma50: float | None = None
    pattern: str = "No clear pattern"
    pattern_explanation: str = "Insufficient data to compute technical indicators."
    delay_label: str = "Computed deterministically from yfinance EOD OHLCV"
