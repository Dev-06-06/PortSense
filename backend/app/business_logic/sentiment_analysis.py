"""Gemini-powered stock news and sentiment module replacing FinBERT/HuggingFace."""

from __future__ import annotations

import asyncio
from collections import Counter
import logging
import threading
from typing import Any

from cachetools import TTLCache, cached as cachetools_cached

from app.infrastructure.mongodb.cache_repository import utc_now
from app.news.providers import (
    COMPANY_SEARCH_NAMES,
    SENTIMENT_QUERIES,
    GNewsAdapter,
    GoogleNewsRSSAdapter,
    NewsDataAdapter,
    _ticker_query_and_company,
    _truncate_text,
)
from app.news.sentiment import (
    aggregate_headline_sentiment,
    filter_and_deduplicate_headlines,
    score_headlines_with_gemini,
)
from app.news.service import get_news_service


logger = logging.getLogger(__name__)

_sentiment_cache: TTLCache = TTLCache(maxsize=100, ttl=900)
_sentiment_cache_lock = threading.Lock()


def _truncate(text: str, max_chars: int) -> str:
    """Truncate text cleanly at word boundaries."""
    return _truncate_text(text, max_chars)


def _to_badge(label: str) -> str:
    """Map raw sentiment label to UI badge string."""
    normalized = str(label).strip().lower()
    if normalized == "positive":
        return "Bullish"
    if normalized == "negative":
        return "Bearish"
    return "Neutral"


def _run_coro_sync(coro: Any) -> Any:
    """Execute an async coroutine safely from synchronous compatibility callers."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with threading.Lock():
        result_box: list[Any] = []
        error_box: list[BaseException] = []

        def _runner() -> None:
            try:
                result_box.append(asyncio.run(coro))
            except BaseException as exc:
                error_box.append(exc)

        thread = threading.Thread(target=_runner)
        thread.start()
        thread.join()
        if error_box:
            raise error_box[0]
        return result_box[0] if result_box else []


def fetch_news_articles(ticker: str) -> list[dict[str, Any]]:
    """Fetch recent ticker news via NewsData.io -> GNews -> Google News RSS through SafeHTTPClient."""
    normalized = str(ticker or "").strip().upper()
    query, company_name = _ticker_query_and_company(normalized)

    async def _fetch() -> list[dict[str, Any]]:
        nd = NewsDataAdapter()
        if nd.is_configured:
            items = await nd.search(query=f"{company_name} NSE stock", max_items=8)
            if items:
                return items
        gn = GNewsAdapter()
        if gn.is_configured:
            items = await gn.search(query=query, days_back=7, max_items=8)
            if items:
                return items
        return await GoogleNewsRSSAdapter().search(
            query=f"{company_name} NSE share price earnings",
            max_age_days=7,
            max_items=8,
            when="w",
        )

    try:
        return _run_coro_sync(_fetch())[:8]
    except Exception as exc:
        logger.warning("Failed to fetch news articles for %s: %s", normalized, type(exc).__name__)
        return []


def _filter_and_deduplicate_headlines(headlines: list[str], company_name: str) -> list[str]:
    """Filter noise headlines and deduplicate near-identical articles."""
    return filter_and_deduplicate_headlines(headlines, company_name)


def _aggregate_headline_sentiment(scored_headlines: list[dict]) -> tuple[str, float, list[dict]]:
    """Aggregate scored headline labels into an overall Bullish/Bearish/Neutral signal."""
    return aggregate_headline_sentiment(scored_headlines)


def get_stock_sentiment(ticker: str) -> dict[str, Any]:
    """Compute cached Gemini sentiment for one NSE stock ticker."""
    normalized_ticker = str(ticker).strip().upper()
    return _get_stock_sentiment_cached(normalized_ticker)


@cachetools_cached(cache=_sentiment_cache, lock=_sentiment_cache_lock)
def _get_stock_sentiment_cached(ticker: str) -> dict[str, Any]:
    """Fetch recent news and score headline sentiment using Gemini Flash."""
    articles = fetch_news_articles(ticker)
    now_iso = utc_now().isoformat()

    if not articles:
        return {
            "ticker": ticker,
            "badge": "Neutral",
            "confidence": 0.0,
            "reason": "no_articles",
            "headlines": [],
            "source": "unavailable",
            "as_of": None,
            "fetched_at": now_iso,
            "freshness": "unavailable",
            "delay_label": "No recent headlines to analyze",
        }

    _, company_name = _ticker_query_and_company(ticker)
    prepared = [_truncate_text(a.get("title", ""), 500) for a in articles if a.get("title")]
    inputs = filter_and_deduplicate_headlines(prepared, company_name) or prepared[:5]
    scored = score_headlines_with_gemini(inputs, ticker=ticker) if inputs else []
    score_map = {str(item.get("headline", "")): item for item in scored if item.get("headline")}

    headlines_out = []
    for article in articles:
        prepared_title = _truncate_text(article.get("title", ""), 500)
        sentiment = score_map.get(prepared_title)
        entry: dict[str, Any] = {
            "headline": article["title"],
            "label": sentiment["label"] if sentiment else "neutral",
            "score": sentiment["score"] if sentiment else 0.0,
            "pubDate": str(article.get("pubDate", "") or ""),
            "sourceName": str(article.get("sourceName") or article.get("source") or ""),
            "articleUrl": str(article.get("articleUrl") or article.get("url") or ""),
        }
        summary_text = str(article.get("summary") or article.get("description") or "").strip()
        if summary_text:
            entry["summary"] = _truncate_text(summary_text, 200)
        headlines_out.append(entry)

    if not scored:
        return {
            "ticker": ticker,
            "badge": "Neutral",
            "confidence": 0.0,
            "reason": "llm_unavailable",
            "headlines": headlines_out,
            "source": "gemini",
            "as_of": now_iso,
            "fetched_at": now_iso,
            "freshness": "fresh",
            "delay_label": "Gemini Flash sentiment",
        }

    badge, confidence, _ = aggregate_headline_sentiment(scored)
    return {
        "ticker": ticker,
        "badge": badge,
        "confidence": confidence,
        "reason": "neutral" if badge == "Neutral" else "scored",
        "headlines": headlines_out,
        "source": "gemini",
        "as_of": now_iso,
        "fetched_at": now_iso,
        "freshness": "fresh",
        "delay_label": "Gemini Flash sentiment on recent NSE headlines",
    }


async def get_portfolio_sentiment(tickers: list[str]) -> dict[str, Any]:
    """Compute portfolio-wide Gemini news sentiment via NewsService."""
    result = await get_news_service().get_portfolio_sentiment(tickers)
    return result.model_dump(mode="json")
