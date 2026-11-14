"""Authorized execution boundary for the AI Centre business tools.

The executor timeout bounds the awaitable exposed to callers. Synchronous
market-data work runs in worker threads, so cancelling a timed-out await does
not terminate a worker thread already in progress.
"""

from __future__ import annotations

import asyncio
from typing import Any

from bson import ObjectId
from pydantic import ValidationError

from app.ai_centre.schemas.common import AuthenticatedUserContext, QueryContext
from app.ai_centre.tools.registry import get_tool_definition
from app.ai_centre.tools.schemas import (
    CorrelationAnalysisInput,
    CorrelationAnalysisOutput,
    MarketNewsInput,
    MarketNewsOutput,
    NewsArticle,
    SectorAllocationOutput,
    StockFundamentalsOutput,
    StockFundamentalsInput,
    TechnicalIndicatorsInput,
    TechnicalIndicatorsOutput,
    ToolCall,
    ToolExecutionResult,
    ToolName,
)
from app.business_logic.analytics import get_correlation_matrix
from app.business_logic.portfolio import get_holdings_with_current_values
from app.business_logic.sentiment_analysis import fetch_news_articles
from app.business_logic.technical_indicators import get_technical_indicators
from app.database.dependencies import get_holdings_collection
from app.routes.holdings import get_holdings_summary
from app.routes.stock_intel import _collect_fast_data


class ToolExecutionError(RuntimeError):
    """Raised when a tool call cannot satisfy its typed execution contract."""


def _database_user_id(user_id: str) -> object:
    try:
        return ObjectId(user_id)
    except Exception:
        return user_id


def _trusted_user(user: AuthenticatedUserContext) -> dict[str, object]:
    return {"_id": _database_user_id(user.user_id)}


class BusinessToolExecutor:
    """Validate and execute only the tools present in the explicit registry."""

    def __init__(
        self,
        *,
        holdings_collection: Any | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._holdings_collection = holdings_collection
        self._timeout_seconds = timeout_seconds

    async def execute(
        self,
        call: ToolCall,
        *,
        context: QueryContext,
        authenticated_user: AuthenticatedUserContext,
    ) -> ToolExecutionResult:
        if (
            context.authenticated_user.user_id
            != authenticated_user.user_id
        ):
            raise ToolExecutionError("Authenticated user context mismatch")

        definition = get_tool_definition(call.name)
        try:
            arguments = definition.input_model.model_validate(call.arguments)
        except ValidationError:
            raise

        if not definition.read_only:
            raise ToolExecutionError(f"Tool is not read-only: {call.name.value}")

        try:
            output = await asyncio.wait_for(
                self._dispatch(
                    call.name,
                    arguments,
                    authenticated_user=authenticated_user,
                ),
                timeout=self._timeout_seconds,
            )
            validated_output = definition.output_model.model_validate(output)
            return ToolExecutionResult(
                name=call.name,
                success=True,
                output=validated_output,
            )
        except asyncio.TimeoutError:
            return ToolExecutionResult(
                name=call.name,
                success=False,
                error="Tool execution timed out",
            )
        except Exception as exc:
            return ToolExecutionResult(
                name=call.name,
                success=False,
                error=f"Tool execution failed: {type(exc).__name__}",
            )

    def _collection(self) -> Any:
        if self._holdings_collection is not None:
            return self._holdings_collection
        return get_holdings_collection()

    async def _dispatch(
        self,
        name: ToolName,
        arguments: Any,
        *,
        authenticated_user: AuthenticatedUserContext,
    ) -> Any:
        if name is ToolName.PORTFOLIO_SUMMARY:
            user = _trusted_user(authenticated_user)
            collection = self._collection()
            summary = await get_holdings_summary(user, collection)
            return {
                "total_value": summary["totalCurrentValue"],
                "pnl_percent": summary["totalPnlPercent"],
                "holdings_count": summary["holdingCount"],
                "total_invested": summary["totalInvested"],
                "total_pnl": summary["totalPnl"],
                "top_gainer": summary["topGainer"],
                "top_loser": summary["topLoser"],
            }

        if name is ToolName.SECTOR_ALLOCATION:
            user = _trusted_user(authenticated_user)
            collection = self._collection()
            holdings = await get_holdings_with_current_values(
                user["_id"], collection
            )
            from app.business_logic.analytics import get_sector_breakdown

            breakdown = await get_sector_breakdown(holdings)
            return SectorAllocationOutput(
                allocations=[
                    {
                        "sector": item["sector"],
                        "weight_percent": item["percentage"],
                    }
                    for item in breakdown
                ]
            )

        if name is ToolName.CORRELATION_ANALYSIS:
            user = _trusted_user(authenticated_user)
            selected = await self._owned_stock_tickers(
                user["_id"], arguments,
            )
            return await asyncio.to_thread(get_correlation_matrix, selected)

        if name is ToolName.STOCK_FUNDAMENTALS:
            typed = StockFundamentalsInput.model_validate(arguments)
            data = await asyncio.to_thread(_collect_fast_data, typed.ticker)
            return StockFundamentalsOutput(
                ticker=typed.ticker,
                metrics=data,
            )

        if name is ToolName.TECHNICAL_INDICATORS:
            typed = TechnicalIndicatorsInput.model_validate(arguments)
            data = await asyncio.to_thread(
                get_technical_indicators, typed.ticker
            )
            return TechnicalIndicatorsOutput(
                ticker=typed.ticker,
                metrics=data,
            )

        if name is ToolName.MARKET_NEWS:
            typed = MarketNewsInput.model_validate(arguments)
            articles = await asyncio.to_thread(
                fetch_news_articles, typed.ticker
            )
            return MarketNewsOutput(
                articles=[
                    NewsArticle(
                        title=str(article.get("title", "")).strip(),
                        url=str(article.get("url", "")).strip(),
                        published_at=(
                            str(article.get("pubDate", "")).strip() or None
                        ),
                    )
                    for article in articles[: typed.limit]
                    if str(article.get("title", "")).strip()
                    and str(article.get("url", "")).strip()
                ]
            )

        raise ToolExecutionError(f"Unknown AI Centre tool: {name}")

    async def _owned_stock_tickers(
        self,
        user_id: object,
        arguments: CorrelationAnalysisInput,
    ) -> list[str]:
        holdings = await self._collection().find(
            {"userId": user_id, "assetType": "stock"},
            {"ticker": 1, "assetType": 1, "_id": 0},
        ).to_list(length=21)
        owned = {
            str(item.get("ticker", "")).strip().upper()
            for item in holdings
            if str(item.get("assetType", "stock")).strip().lower() == "stock"
        }
        selected = arguments.tickers or sorted(owned)
        if len(holdings) > 20 and not arguments.tickers:
            raise ToolExecutionError(
                "Correlation analysis supports at most 20 owned stock tickers"
            )
        if any(ticker not in owned for ticker in selected):
            raise ToolExecutionError(
                "Correlation tickers must belong to the authenticated user"
            )
        return selected
