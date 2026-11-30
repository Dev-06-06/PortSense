"""Authorized execution boundary for the AI Centre business tools.

The executor timeout bounds the awaitable exposed to callers. Synchronous
market-data work runs in worker threads, so cancelling a timed-out await does
not terminate a worker thread already in progress.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import os
import re
from typing import Any

from bson import ObjectId
import httpx
from pydantic import ValidationError

from app.ai_centre.schemas.common import AuthenticatedUserContext, QueryContext
from app.ai_centre.tools.registry import get_tool_definition
from app.ai_centre.tools.schemas import (
    CorrelationAnalysisInput,
    CorrelationAnalysisOutput,
    MarketNewsInput,
    MarketNewsOutput,
    NewsArticle,
    RiskDecompositionOutput,
    SectorAllocationOutput,
    StockFundamentalsInput,
    StockFundamentalsOutput,
    StressTestInput,
    StressTestOutput,
    TechnicalIndicatorsInput,
    TechnicalIndicatorsOutput,
    ToolCall,
    ToolExecutionResult,
    ToolName,
    WebSearchInput,
    WebSearchOutput,
    WebSearchResult,
)
from app.business_logic.analytics import get_correlation_matrix, get_stock_beta
from app.business_logic.concurrency import gather_in_threads_bounded
from app.business_logic.portfolio import get_holdings_with_current_values
from app.business_logic.risk_decomposition import compute_risk_decomposition
from app.business_logic.sentiment_analysis import fetch_news_articles
from app.business_logic.stress_test import run_stress_test
from app.business_logic.technical_indicators import get_technical_indicators
from app.database.db import get_mongo_client
from app.database.dependencies import get_holdings_collection
from app.fundamentals import get_fundamentals_service
from app.infrastructure.mongodb.cache_repository import utc_now
from app.infrastructure.observability.audit import emit_audit_event
from app.market_data import get_market_data_service
from app.news import get_news_service
from app.routes.holdings import get_holdings_summary
from app.routes.stock_intel import _collect_fast_data

_DEFAULT_COLLECT_FAST_DATA = _collect_fast_data
_DEFAULT_GET_TECHNICAL_INDICATORS = get_technical_indicators
_DEFAULT_FETCH_NEWS_ARTICLES = fetch_news_articles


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
        """Authorize and run a registered read-only AI tool under the authenticated user."""
        if (
            context.authenticated_user.user_id
            != authenticated_user.user_id
        ):
            emit_audit_event(
                "ai_tool.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_tool",
                target_id=str(getattr(call.name, "value", call.name)),
                reason="authenticated_user_context_mismatch",
            )
            raise ToolExecutionError("Authenticated user context mismatch")

        try:
            definition = get_tool_definition(call.name)
        except ValueError:
            emit_audit_event(
                "ai_tool.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_tool",
                target_id=str(call.name),
                reason="unregistered_tool",
            )
            raise

        try:
            arguments = definition.input_model.model_validate(call.arguments)
        except ValidationError:
            raise

        if not definition.read_only:
            emit_audit_event(
                "ai_tool.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_tool",
                target_id=call.name.value,
                reason="non_readonly_tool_blocked",
            )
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
            now_iso = utc_now().isoformat()
            return {
                "total_value": summary["totalCurrentValue"],
                "pnl_percent": summary["totalPnlPercent"],
                "holdings_count": summary["holdingCount"],
                "total_invested": summary["totalInvested"],
                "total_pnl": summary["totalPnl"],
                "top_gainer": summary["topGainer"],
                "top_loser": summary["topLoser"],
                "source": "portfolio_service",
                "as_of": now_iso,
                "fetched_at": now_iso,
                "freshness": "delayed",
                "delay_label": "NSE delayed (~15m) / EOD via MarketDataService",
            }

        if name is ToolName.SECTOR_ALLOCATION:
            user = _trusted_user(authenticated_user)
            collection = self._collection()
            holdings = await get_holdings_with_current_values(
                user["_id"], collection
            )
            from app.business_logic.analytics import get_sector_breakdown

            breakdown = await get_sector_breakdown(holdings)
            now_iso = utc_now().isoformat()
            return SectorAllocationOutput(
                allocations=[
                    {
                        "sector": item["sector"],
                        "weight_percent": item["percentage"],
                    }
                    for item in breakdown
                ],
                source="portfolio_analytics",
                as_of=now_iso,
                fetched_at=now_iso,
                freshness="cached",
                delay_label="Computed deterministically from holdings and NSE master/sector cache",
            )

        if name is ToolName.CORRELATION_ANALYSIS:
            user = _trusted_user(authenticated_user)
            selected = await self._owned_stock_tickers(
                user["_id"], arguments,
            )
            corr = await asyncio.to_thread(get_correlation_matrix, selected)
            now_iso = utc_now().isoformat()
            return {
                **corr,
                "source": "yfinance",
                "as_of": now_iso,
                "fetched_at": now_iso,
                "freshness": "delayed",
                "delay_label": "6M daily Pearson correlation via yfinance",
            }

        if name is ToolName.RISK_DECOMPOSITION:
            user = _trusted_user(authenticated_user)
            collection = self._collection()
            holdings = await get_holdings_with_current_values(user["_id"], collection)
            stock_tickers = [
                str(h.get("ticker", "")).strip().upper()
                for h in holdings
                if str(h.get("assetType", "stock")).strip().lower() == "stock"
                and str(h.get("ticker", "")).strip().upper().endswith((".NS", ".BO"))
            ]
            close_data = (
                await get_market_data_service().get_close_matrix(
                    stock_tickers + ["^NSEI"], period="6M"
                )
                if stock_tickers
                else None
            )
            result = await asyncio.to_thread(
                compute_risk_decomposition,
                holdings,
                close_data=close_data,
            )
            now_iso = utc_now().isoformat()
            return RiskDecompositionOutput(
                **result,
                source="yfinance",
                as_of=now_iso,
                fetched_at=now_iso,
                freshness="delayed",
                delay_label="6M volatility decomposition vs ^NSEI via MarketDataService",
            )

        if name is ToolName.STRESS_TEST:
            typed = StressTestInput.model_validate(arguments)
            user = _trusted_user(authenticated_user)
            collection = self._collection()
            holdings = await get_holdings_with_current_values(user["_id"], collection)
            stock_tickers = [
                str(h.get("ticker", "")).strip().upper()
                for h in holdings
                if str(h.get("assetType", "stock")).strip().lower() == "stock"
                and str(h.get("ticker", "")).strip().upper().endswith((".NS", ".BO"))
            ]
            betas: dict[str, float] = {}
            if stock_tickers:
                close_data = await get_market_data_service().get_close_matrix(
                    stock_tickers + ["^NSEI"], period="6M"
                )
                beta_list = await gather_in_threads_bounded(
                    stock_tickers,
                    lambda ticker: get_stock_beta(ticker, close_data),
                    limit=5,
                )
                betas = {
                    ticker: (b if isinstance(b, (int, float)) and b > 0 else 1.0)
                    for ticker, b in zip(stock_tickers, beta_list)
                }
            scenarios = await run_stress_test(
                holdings,
                betas,
                db_client=get_mongo_client(),
                custom_shock=typed.custom_shock,
            )
            now_iso = utc_now().isoformat()
            return StressTestOutput(
                scenarios=scenarios,
                source="portfolio_stress_engine",
                as_of=now_iso,
                fetched_at=now_iso,
                freshness="cached",
                delay_label="Deterministic scenario stress test using 6M OLS stock betas",
            )

        if name is ToolName.STOCK_FUNDAMENTALS:
            typed = StockFundamentalsInput.model_validate(arguments)
            if _collect_fast_data is not _DEFAULT_COLLECT_FAST_DATA:
                data = await asyncio.to_thread(_collect_fast_data, typed.ticker)
            else:
                data = await get_fundamentals_service().get_stock_fundamentals_metrics(
                    typed.ticker
                )
            return StockFundamentalsOutput(
                ticker=typed.ticker,
                metrics=data,
                source=str(data.get("source") or "bharatstock"),
                as_of=str(data.get("as_of")) if data.get("as_of") is not None else None,
                fetched_at=str(data.get("fetched_at")) if data.get("fetched_at") is not None else utc_now().isoformat(),
                freshness=str(data.get("freshness") or "cached"),
                delay_label=str(data.get("delay_label") or "Fundamentals cache via FundamentalsService"),
            )

        if name is ToolName.TECHNICAL_INDICATORS:
            typed = TechnicalIndicatorsInput.model_validate(arguments)
            if get_technical_indicators is not _DEFAULT_GET_TECHNICAL_INDICATORS:
                data = await asyncio.to_thread(
                    get_technical_indicators, typed.ticker
                )
            else:
                tech = await get_market_data_service().get_technical_indicators(
                    typed.ticker,
                    strict_nse=False,
                )
                data = tech.model_dump(mode="json")
            return TechnicalIndicatorsOutput(
                ticker=typed.ticker,
                metrics=data,
                source=str(data.get("source") or "yfinance"),
                as_of=str(data.get("as_of")) if data.get("as_of") is not None else None,
                fetched_at=str(data.get("fetched_at")) if data.get("fetched_at") is not None else utc_now().isoformat(),
                freshness=str(data.get("freshness") or "delayed"),
                delay_label=str(data.get("delay_label") or "pandas-ta indicators from NSE 6M OHLCV"),
            )

        if name is ToolName.MARKET_NEWS:
            typed = MarketNewsInput.model_validate(arguments)
            feed_meta: dict[str, Any] = {}
            if fetch_news_articles is not _DEFAULT_FETCH_NEWS_ARTICLES:
                articles = await asyncio.to_thread(
                    fetch_news_articles, typed.ticker
                )
            else:
                feed = await get_news_service().get_ticker_news(
                    typed.ticker,
                    strict_nse=False,
                )
                articles = [item.model_dump(mode="json") for item in feed.articles]
                feed_meta = {
                    "source": feed.source if isinstance(getattr(feed, "source", None), str) else None,
                    "as_of": feed.as_of if isinstance(getattr(feed, "as_of", None), str) else None,
                    "fetched_at": feed.fetched_at if isinstance(getattr(feed, "fetched_at", None), str) else None,
                    "freshness": feed.freshness if isinstance(getattr(feed, "freshness", None), str) else None,
                    "delay_label": feed.delay_label if isinstance(getattr(feed, "delay_label", None), str) else None,
                }
            parsed_articles: list[NewsArticle] = []
            for article in articles[: typed.limit]:
                title = str(article.get("title", "")).strip()
                url = str(article.get("articleUrl") or article.get("url") or "").strip()
                if title and url:
                    parsed_articles.append(
                        NewsArticle(
                            title=title,
                            url=url,
                            published_at=(
                                str(article.get("pubDate", "")).strip() or None
                            ),
                        )
                    )
            return MarketNewsOutput(
                ticker=typed.ticker,
                articles=parsed_articles,
                source=feed_meta.get("source") or "news_service",
                as_of=feed_meta.get("as_of"),
                fetched_at=feed_meta.get("fetched_at") or utc_now().isoformat(),
                freshness=feed_meta.get("freshness") or "cached",
                delay_label=feed_meta.get("delay_label") or "Recent NSE market news",
            )

        if name is ToolName.WEB_SEARCH:
            typed = WebSearchInput.model_validate(arguments)
            results, source_label = await self._perform_web_search(
                typed.query, limit=typed.limit
            )
            return WebSearchOutput(
                query=typed.query,
                results=results,
                source=source_label,
                fetched_at=utc_now().isoformat(),
                freshness="live",
                delay_label="Live web search results",
            )

        raise ToolExecutionError(f"Unknown AI Centre tool: {name}")

    async def _perform_web_search(
        self, query: str, *, limit: int = 5
    ) -> tuple[list[WebSearchResult], str]:
        """Run a read-only live web search via Tavily (if configured) or DuckDuckGo."""
        tavily_key = (os.getenv("TAVILY_API_KEY") or "").strip()
        if tavily_key:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": tavily_key,
                        "query": query,
                        "max_results": limit,
                        "search_depth": "basic",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            items: list[WebSearchResult] = []
            for row in (data.get("results") or [])[:limit]:
                title = str(row.get("title") or "").strip()
                url = str(row.get("url") or "").strip()
                snippet = str(row.get("content") or "").strip()[:1000]
                if title and url:
                    items.append(WebSearchResult(title=title, url=url, snippet=snippet))
            return items, "tavily"

        async with httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; PortSenseBot/1.0)"},
        ) as client:
            resp = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
            )
            resp.raise_for_status()
            body = resp.text

        anchor_re = re.compile(
            r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippet_re = re.compile(
            r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>|<div[^>]*class="result__snippet"[^>]*>(.*?)</div>',
            re.IGNORECASE | re.DOTALL,
        )
        anchors = anchor_re.findall(body)
        snippets = snippet_re.findall(body)
        results: list[WebSearchResult] = []
        for idx, (raw_url, raw_title) in enumerate(anchors[:limit]):
            title = html_lib.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            url = html_lib.unescape(raw_url).strip()
            raw_snip = ""
            if idx < len(snippets):
                raw_snip = snippets[idx][0] or snippets[idx][1] or ""
            snippet = html_lib.unescape(re.sub(r"<[^>]+>", "", raw_snip)).strip()[:1000]
            if title and url:
                results.append(WebSearchResult(title=title, url=url, snippet=snippet))
        return results, "duckduckgo"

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
            emit_audit_event(
                "ai_tool.denied",
                outcome="denied",
                actor_user_id=str(user_id),
                target_type="ai_tool",
                target_id=ToolName.CORRELATION_ANALYSIS.value,
                reason="unowned_ticker_requested",
                metadata={"requested_count": len(selected)},
            )
            raise ToolExecutionError(
                "Correlation tickers must belong to the authenticated user"
            )
        return selected
