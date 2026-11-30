"""LangChain @tool wrappers bound to deterministic domain services via RunnableConfig."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.ai_centre.schemas.common import AuthenticatedUserContext, QueryContext
from app.ai_centre.tools.executor import BusinessToolExecutor, ToolExecutionError
from app.ai_centre.tools.schemas import ToolCall, ToolExecutionResult, ToolName
from app.infrastructure.observability.audit import emit_audit_event


def _extract_trusted_context(
    config: RunnableConfig | None,
    *,
    tool_name: ToolName,
) -> tuple[AuthenticatedUserContext, QueryContext, BusinessToolExecutor]:
    configurable = config.get("configurable") if isinstance(config, dict) else None
    if not isinstance(configurable, dict):
        configurable = {}

    authenticated_user = configurable.get("authenticated_user")
    if not isinstance(authenticated_user, AuthenticatedUserContext):
        emit_audit_event(
            "ai_tool.denied",
            outcome="denied",
            target_type="ai_tool",
            target_id=tool_name.value,
            reason="missing_authenticated_user_in_runnable_config",
        )
        raise ToolExecutionError("Missing authenticated_user in RunnableConfig")

    query_context = configurable.get("query_context")
    if not isinstance(query_context, QueryContext):
        query_context = QueryContext(
            original_query=f"Execute {tool_name.value}",
            rewritten_query=f"Execute {tool_name.value}",
            authenticated_user=authenticated_user,
        )

    executor = configurable.get("tool_executor")
    if executor is None:
        executor = BusinessToolExecutor()

    return authenticated_user, query_context, executor


async def _run_bound_tool(
    tool_name: ToolName,
    arguments: dict[str, Any],
    config: RunnableConfig | None,
) -> dict[str, Any]:
    authenticated_user, query_context, executor = _extract_trusted_context(
        config,
        tool_name=tool_name,
    )
    result: ToolExecutionResult = await executor.execute(
        ToolCall(name=tool_name, arguments=arguments),
        context=query_context,
        authenticated_user=authenticated_user,
    )
    return result.model_dump(mode="json")


@tool("portfolio_summary")
async def portfolio_summary_tool(config: RunnableConfig) -> dict[str, Any]:
    """Return a deterministic read-only summary of the authenticated user's portfolio."""
    return await _run_bound_tool(ToolName.PORTFOLIO_SUMMARY, {}, config)


@tool("sector_allocation")
async def sector_allocation_tool(config: RunnableConfig) -> dict[str, Any]:
    """Return deterministic sector allocation weights for the authenticated user's portfolio."""
    return await _run_bound_tool(ToolName.SECTOR_ALLOCATION, {}, config)


@tool("correlation_analysis")
async def correlation_analysis_tool(
    tickers: list[str] | None = None,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Return deterministic 6M pairwise Pearson correlations for owned NSE stock holdings."""
    args: dict[str, Any] = {}
    if tickers:
        args["tickers"] = tickers
    return await _run_bound_tool(ToolName.CORRELATION_ANALYSIS, args, config)


@tool("risk_decomposition")
async def risk_decomposition_tool(config: RunnableConfig) -> dict[str, Any]:
    """Decompose portfolio volatility into systematic, sector concentration, and idiosyncratic risk."""
    return await _run_bound_tool(ToolName.RISK_DECOMPOSITION, {}, config)


@tool("stress_test")
async def stress_test_tool(
    custom_shock: float | None = None,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Run deterministic portfolio stress-test scenarios and optional custom market shock."""
    args: dict[str, Any] = {}
    if custom_shock is not None:
        args["custom_shock"] = custom_shock
    return await _run_bound_tool(ToolName.STRESS_TEST, args, config)


@tool("stock_fundamentals")
async def stock_fundamentals_tool(
    ticker: str,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Fetch normalized NSE fundamentals (PE, PB, ROE, margins, recommendation) for one ticker."""
    return await _run_bound_tool(ToolName.STOCK_FUNDAMENTALS, {"ticker": ticker}, config)


@tool("technical_indicators")
async def technical_indicators_tool(
    ticker: str,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Compute deterministic pandas-ta technical indicators (RSI, MACD, SMA20/50, pattern) for one ticker."""
    return await _run_bound_tool(ToolName.TECHNICAL_INDICATORS, {"ticker": ticker}, config)


@tool("market_news")
async def market_news_tool(
    ticker: str,
    limit: int = 8,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Fetch recent cached financial news headlines for one NSE stock ticker."""
    return await _run_bound_tool(
        ToolName.MARKET_NEWS,
        {"ticker": ticker, "limit": limit},
        config,
    )


@tool("web_search")
async def web_search_tool(
    query: str,
    limit: int = 5,
    *,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Run a live read-only web search for current financial news, macro events, or company info."""
    return await _run_bound_tool(
        ToolName.WEB_SEARCH,
        {"query": query, "limit": limit},
        config,
    )


def get_portfolio_risk_langchain_tools() -> tuple[Any, ...]:
    """Return the read-only LangChain @tool set bound to the Portfolio & Risk Agent."""
    return (
        portfolio_summary_tool,
        sector_allocation_tool,
        correlation_analysis_tool,
        risk_decomposition_tool,
        stress_test_tool,
    )


def get_market_research_langchain_tools() -> tuple[Any, ...]:
    """Return the read-only LangChain @tool set bound to the Market & Research Agent."""
    return (
        stock_fundamentals_tool,
        technical_indicators_tool,
        market_news_tool,
        web_search_tool,
    )


def get_all_langchain_tools() -> tuple[Any, ...]:
    """Return all registered read-only LangChain @tool wrappers."""
    return (
        *get_portfolio_risk_langchain_tools(),
        *get_market_research_langchain_tools(),
    )
