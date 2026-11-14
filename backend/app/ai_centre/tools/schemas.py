"""Typed tool catalogue and execution boundary models."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Protocol
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai_centre.schemas.common import AuthenticatedUserContext, QueryContext, StrictModel


class ToolName(StrEnum):
    PORTFOLIO_SUMMARY = "portfolio_summary"
    SECTOR_ALLOCATION = "sector_allocation"
    CORRELATION_ANALYSIS = "correlation_analysis"
    STOCK_FUNDAMENTALS = "stock_fundamentals"
    TECHNICAL_INDICATORS = "technical_indicators"
    MARKET_NEWS = "market_news"


class ToolCategory(StrEnum):
    PORTFOLIO = "portfolio"
    STOCK = "stock"
    MARKET = "market"


class EmptyToolInput(StrictModel):
    """Input for tools that need no query-specific arguments."""


class PortfolioSummaryInput(EmptyToolInput):
    """Arguments for the authenticated portfolio summary."""


class SectorAllocationInput(EmptyToolInput):
    """Arguments for the authenticated sector allocation."""


class CorrelationAnalysisInput(StrictModel):
    """Optional subset of the authenticated user's stock holdings."""

    tickers: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("tickers")
    @classmethod
    def validate_tickers(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().upper() for value in values]
        if any(not _is_market_ticker(value) for value in normalized):
            raise ValueError("Tickers must use NSE or BSE format, such as RELIANCE.NS")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Tickers must be unique")
        return normalized


class TickerToolInput(StrictModel):
    ticker: str = Field(min_length=1, max_length=30)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _is_market_ticker(normalized):
            raise ValueError("Ticker must use NSE or BSE format, such as RELIANCE.NS")
        return normalized


class TechnicalIndicatorsInput(TickerToolInput):
    """Arguments for the fixed indicator set returned by business logic."""


class MarketNewsInput(TickerToolInput):
    limit: int = Field(default=8, ge=1, le=8)


class StockFundamentalsInput(TickerToolInput):
    """Arguments for one validated market ticker."""


class ToolOutput(StrictModel):
    """Base for typed tool outputs."""


class PortfolioSummaryOutput(ToolOutput):
    total_value: float | None = None
    pnl_percent: float | None = None
    holdings_count: int = Field(default=0, ge=0)
    total_invested: float | None = None
    total_pnl: float | None = None
    top_gainer: dict[str, float | str] | None = None
    top_loser: dict[str, float | str] | None = None


class SectorAllocation(StrictModel):
    sector: str = Field(min_length=1, max_length=100)
    weight_percent: float = Field(ge=0, le=100)


class SectorAllocationOutput(ToolOutput):
    allocations: list[SectorAllocation] = Field(default_factory=list, max_length=100)


class CorrelationPair(StrictModel):
    ticker1: str = Field(min_length=1, max_length=30)
    ticker2: str = Field(min_length=1, max_length=30)
    correlation: float = Field(ge=-1, le=1)
    strength: str | None = Field(default=None, max_length=50)


class CorrelationAnalysisOutput(ToolOutput):
    tickers: list[str] = Field(default_factory=list, max_length=20)
    matrix: list[list[float]] = Field(default_factory=list, max_length=20)
    pairs: list[CorrelationPair] = Field(default_factory=list, max_length=500)


class StockFundamentalsOutput(ToolOutput):
    ticker: str = Field(min_length=1, max_length=30)
    metrics: dict[str, float | str | bool | None] = Field(
        default_factory=dict, max_length=50
    )


class TechnicalIndicatorsOutput(StockFundamentalsOutput):
    pass


class NewsArticle(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(min_length=1, max_length=2000)
    published_at: str | None = None


class MarketNewsOutput(ToolOutput):
    articles: list[NewsArticle] = Field(default_factory=list, max_length=50)


class ToolDefinition(BaseModel):
    """Metadata for one explicitly registered, read-only backend tool."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid", frozen=True)

    name: ToolName
    description: str = Field(min_length=1, max_length=1000)
    input_model: type[BaseModel]
    output_model: type[ToolOutput]
    category: ToolCategory
    read_only: bool


class ToolCall(StrictModel):
    """Prepared tool input; it contains data, never executable code."""

    name: ToolName
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionResult(StrictModel):
    """Result envelope returned by a backend tool executor."""

    name: ToolName
    success: bool
    output: (
        PortfolioSummaryOutput
        | SectorAllocationOutput
        | CorrelationAnalysisOutput
        | StockFundamentalsOutput
        | TechnicalIndicatorsOutput
        | MarketNewsOutput
        | None
    ) = None
    error: str | None = Field(default=None, max_length=1000)


class ToolExecutor(Protocol):
    """Component contract for authorized backend tool execution."""

    async def execute(
        self,
        call: ToolCall,
        *,
        context: QueryContext,
        authenticated_user: AuthenticatedUserContext,
    ) -> ToolExecutionResult:
        """Execute a registered tool using trusted backend authorization."""


_MARKET_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,28}\.(NS|BO)$")


def _is_market_ticker(value: str) -> bool:
    return bool(_MARKET_TICKER_RE.fullmatch(value))
