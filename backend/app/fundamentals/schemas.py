"""Pydantic models for normalized NSE company profiles, financials, shareholding, and corporate actions."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FundamentalsProvenance(BaseModel):
    """Source, retrieval timestamp, and freshness metadata for fundamentals responses."""

    model_config = ConfigDict(extra="ignore")

    source: str = "bharatstock"
    as_of: str | None = None
    fetched_at: str | None = None
    freshness: str = "fresh"
    delay_label: str = "BharatStock normalized NSE filings"


class CompanyProfileData(FundamentalsProvenance):
    """Normalized NSE company profile and classification metadata."""

    ticker: str
    symbol: str
    company_name: str
    isin: str | None = None
    sector: str = "Unknown"
    industry: str = "Unknown"
    description: str | None = None
    market_cap: float | None = None
    exchange: str = "NSE"


class FinancialRatiosAndStatements(FundamentalsProvenance):
    """Normalized valuation ratios and quarterly/annual financial statements."""

    ticker: str
    symbol: str
    isin: str | None = None
    market_cap: float | None = None
    pe_ratio: float | None = None
    pb_ratio: float | None = None
    roe: float | None = None
    roce: float | None = None
    eps: float | None = None
    debt_equity: float | None = None
    revenue_growth: str | None = None
    profit_margins: str | None = None
    dividend_yield: float | None = None
    recommendation: str = "N/A"
    quarterly_results: list[dict[str, Any]] = Field(default_factory=list)
    annual_results: list[dict[str, Any]] = Field(default_factory=list)
    balance_sheet: list[dict[str, Any]] = Field(default_factory=list)
    cash_flow: list[dict[str, Any]] = Field(default_factory=list)


class ShareholdingPatternData(FundamentalsProvenance):
    """Normalized NSE quarterly shareholding breakdown across promoter, FII, DII, and retail."""

    ticker: str
    symbol: str
    promoter_pct: float | None = None
    fii_pct: float | None = None
    dii_pct: float | None = None
    mutual_fund_pct: float | None = None
    public_pct: float | None = None
    quarters: list[dict[str, Any]] = Field(default_factory=list)


class CorporateActionItem(BaseModel):
    """Single normalized corporate action entry (dividend, split, bonus, rights, buyback)."""

    action_type: str = "other"
    ex_date: str | None = None
    record_date: str | None = None
    details: str = ""
    amount: float | None = None


class CorporateActionsData(FundamentalsProvenance):
    """Corporate actions history and upcoming dividend/earnings dates for an NSE stock."""

    ticker: str
    symbol: str
    actions: list[CorporateActionItem] = Field(default_factory=list)
    next_dividend_date: str | None = None
    next_dividend_amount: float | None = None
    next_earnings: str | None = None


class StockMFHoldingsData(FundamentalsProvenance):
    """Mutual fund scheme holdings exposure for an NSE equity."""

    ticker: str
    symbol: str
    total_schemes: int | None = None
    total_fund_houses: int | None = None
    total_value_cr: float | None = None
    holdings: list[dict[str, Any]] = Field(default_factory=list)


class StockFundamentalsBundle(BaseModel):
    """Unified normalized fundamentals bundle combining profile, ratios, shareholding, and actions."""

    ticker: str
    symbol: str
    isin: str | None = None
    profile: CompanyProfileData
    financials: FinancialRatiosAndStatements
    shareholding: ShareholdingPatternData
    corporate_actions: CorporateActionsData
    source: str
    as_of: str | None = None
    fetched_at: str | None = None
    freshness: str = "fresh"
    delay_label: str = "BharatStock normalized NSE filings"


class BenchmarkStockResult(BaseModel):
    """Per-stock field coverage and latency metrics comparing BharatStock and IndianAPI."""

    ticker: str
    symbol: str
    bharatstock_ok: bool = False
    indianapi_ok: bool = False
    bharatstock_latency_ms: float | None = None
    indianapi_latency_ms: float | None = None
    bharatstock_error: str | None = None
    indianapi_error: str | None = None
    bharatstock_fields: dict[str, bool] = Field(default_factory=dict)
    indianapi_fields: dict[str, bool] = Field(default_factory=dict)


class ProviderBenchmarkReport(BaseModel):
    """Aggregate 10-stock NSE benchmark comparing BharatStock vs. IndianAPI."""

    benchmarked_at: str
    stocks_tested: list[str]
    required_fields: list[str]
    bharatstock_configured: bool
    indianapi_configured: bool
    bharatstock_coverage_pct: float
    indianapi_coverage_pct: float
    bharatstock_avg_latency_ms: float | None = None
    indianapi_avg_latency_ms: float | None = None
    field_coverage: dict[str, dict[str, Any]] = Field(default_factory=dict)
    backup_fields_for_indianapi: list[str] = Field(default_factory=list)
    per_stock: list[BenchmarkStockResult] = Field(default_factory=list)
