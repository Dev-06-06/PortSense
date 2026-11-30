"""Central, explicit AI Centre tool registry."""

from __future__ import annotations

from types import MappingProxyType

from app.ai_centre.tools.schemas import (
    CorrelationAnalysisInput,
    CorrelationAnalysisOutput,
    MarketNewsInput,
    MarketNewsOutput,
    PortfolioSummaryInput,
    PortfolioSummaryOutput,
    RiskDecompositionInput,
    RiskDecompositionOutput,
    SectorAllocationInput,
    SectorAllocationOutput,
    StockFundamentalsInput,
    StockFundamentalsOutput,
    StressTestInput,
    StressTestOutput,
    TechnicalIndicatorsInput,
    TechnicalIndicatorsOutput,
    TickerToolInput,
    ToolCategory,
    ToolDefinition,
    ToolName,
    WebSearchInput,
    WebSearchOutput,
)


_TOOL_DEFINITIONS = MappingProxyType(
    {
        ToolName.PORTFOLIO_SUMMARY: ToolDefinition(
            name=ToolName.PORTFOLIO_SUMMARY,
            description="Read-only summary of the authenticated user's portfolio.",
            input_model=PortfolioSummaryInput,
            output_model=PortfolioSummaryOutput,
            category=ToolCategory.PORTFOLIO,
            read_only=True,
        ),
        ToolName.SECTOR_ALLOCATION: ToolDefinition(
            name=ToolName.SECTOR_ALLOCATION,
            description="Read-only sector allocation for the authenticated user's portfolio.",
            input_model=SectorAllocationInput,
            output_model=SectorAllocationOutput,
            category=ToolCategory.PORTFOLIO,
            read_only=True,
        ),
        ToolName.CORRELATION_ANALYSIS: ToolDefinition(
            name=ToolName.CORRELATION_ANALYSIS,
            description="Read-only correlation analysis for the authenticated user's holdings.",
            input_model=CorrelationAnalysisInput,
            output_model=CorrelationAnalysisOutput,
            category=ToolCategory.PORTFOLIO,
            read_only=True,
        ),
        ToolName.RISK_DECOMPOSITION: ToolDefinition(
            name=ToolName.RISK_DECOMPOSITION,
            description="Read-only deterministic volatility, beta, systematic, and idiosyncratic risk decomposition.",
            input_model=RiskDecompositionInput,
            output_model=RiskDecompositionOutput,
            category=ToolCategory.PORTFOLIO,
            read_only=True,
        ),
        ToolName.STRESS_TEST: ToolDefinition(
            name=ToolName.STRESS_TEST,
            description="Read-only deterministic portfolio stress-test scenarios against market and sector shocks.",
            input_model=StressTestInput,
            output_model=StressTestOutput,
            category=ToolCategory.PORTFOLIO,
            read_only=True,
        ),
        ToolName.STOCK_FUNDAMENTALS: ToolDefinition(
            name=ToolName.STOCK_FUNDAMENTALS,
            description="Read-only fundamentals for one stock ticker.",
            input_model=StockFundamentalsInput,
            output_model=StockFundamentalsOutput,
            category=ToolCategory.STOCK,
            read_only=True,
        ),
        ToolName.TECHNICAL_INDICATORS: ToolDefinition(
            name=ToolName.TECHNICAL_INDICATORS,
            description="Read-only technical indicators for one stock ticker.",
            input_model=TechnicalIndicatorsInput,
            output_model=TechnicalIndicatorsOutput,
            category=ToolCategory.STOCK,
            read_only=True,
        ),
        ToolName.MARKET_NEWS: ToolDefinition(
            name=ToolName.MARKET_NEWS,
            description="Read-only recent market news for a stock ticker.",
            input_model=MarketNewsInput,
            output_model=MarketNewsOutput,
            category=ToolCategory.MARKET,
            read_only=True,
        ),
        ToolName.WEB_SEARCH: ToolDefinition(
            name=ToolName.WEB_SEARCH,
            description="Read-only live web search for current financial news, macro events, RBI/SEBI updates, or company information.",
            input_model=WebSearchInput,
            output_model=WebSearchOutput,
            category=ToolCategory.MARKET,
            read_only=True,
        ),
    }
)


def get_tool_definition(name: ToolName | str) -> ToolDefinition:
    """Return a registered definition or reject an unknown tool name."""

    try:
        return _TOOL_DEFINITIONS[ToolName(name)]
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Unknown AI Centre tool: {name}") from exc


def list_tool_definitions() -> tuple[ToolDefinition, ...]:
    """Return all explicitly registered tool definitions."""

    return tuple(_TOOL_DEFINITIONS.values())
