"""NewsService orchestrating NewsData.io, GNews, RSS, Gemini sentiment, and MongoDB caching."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Sequence
import logging
import threading
from typing import Any

from app.core.config import NewsSettings, get_settings
from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_NEWS,
    MongoCacheRepository,
    get_cache_repository,
    utc_now,
)
from app.market_data.nse_master import normalize_nse_ticker
from app.news.providers import (
    CATEGORY_NEWSDATA_KEYWORDS,
    CATEGORY_QUERIES,
    GNewsAdapter,
    GoogleNewsRSSAdapter,
    NewsDataAdapter,
    _ticker_query_and_company,
    _truncate_text,
)
from app.news.schemas import (
    NewsArticleItem,
    NewsFeedResponse,
    PortfolioSentimentResponse,
    SentimentHeadlineItem,
    StockSentimentResponse,
)
from app.news.sentiment import (
    aggregate_headline_sentiment,
    filter_and_deduplicate_headlines,
    score_headlines_with_gemini,
)


logger = logging.getLogger(__name__)


class NewsService:
    """MongoDB-cached news and Gemini sentiment service across NewsData.io, GNews, and RSS."""

    def __init__(
        self,
        *,
        settings: NewsSettings | None = None,
        cache_repo: MongoCacheRepository | None = None,
        newsdata: NewsDataAdapter | None = None,
        gnews: GNewsAdapter | None = None,
        rss: GoogleNewsRSSAdapter | None = None,
        text_provider: Any | None = None,
    ) -> None:
        """Initialize NewsService with provider adapters, cache repository, and Gemini provider."""
        self._settings = settings or get_settings().news
        self._cache = cache_repo or get_cache_repository()
        self._newsdata = newsdata or NewsDataAdapter(settings=self._settings)
        self._gnews = gnews or GNewsAdapter(settings=self._settings)
        self._rss = rss or GoogleNewsRSSAdapter()
        self._text_provider = text_provider
        self._locks: dict[str, asyncio.Lock] = {}
        self._locks_guard = threading.Lock()

    def _get_lock(self, key: str) -> asyncio.Lock:
        """Return a per-key asyncio Lock so concurrent news fetches coalesce cleanly."""
        with self._locks_guard:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
            return self._locks[key]

    async def get_category_news(
        self,
        category: str = "all",
        *,
        force_refresh: bool = False,
    ) -> NewsFeedResponse:
        """Fetch and cache category market news via NewsData.io -> GNews -> Google News RSS."""
        cleaned_cat = str(category or "all").strip().lower()
        if cleaned_cat not in CATEGORY_QUERIES:
            cleaned_cat = "all"

        cache_key = f"category:{cleaned_cat}"
        l1_key = f"news:{cache_key}"
        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                ttl_seconds=self._settings.news_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None and cached.get("articles"):
                return NewsFeedResponse.model_validate(cached)

        async with self._get_lock(cache_key):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_NEWS,
                    {"cache_key": cache_key},
                    ttl_seconds=self._settings.news_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None and cached.get("articles"):
                    return NewsFeedResponse.model_validate(cached)

            articles: list[dict[str, Any]] = []
            provider_used = "unavailable"

            if self._newsdata.is_configured:
                nd_query = CATEGORY_NEWSDATA_KEYWORDS.get(cleaned_cat, "Indian stock market NSE")
                articles = await self._newsdata.search(
                    query=nd_query,
                    category=cleaned_cat,
                    max_items=10,
                )
                if articles:
                    provider_used = "newsdata.io"

            if not articles and self._gnews.is_configured:
                articles = await self._gnews.search(
                    query=CATEGORY_QUERIES[cleaned_cat],
                    days_back=7,
                    max_items=10,
                )
                if articles:
                    provider_used = "gnews"

            if not articles:
                articles = await self._rss.search(
                    query=CATEGORY_QUERIES[cleaned_cat],
                    max_age_days=7,
                    max_items=15,
                    when="d",
                )
                if articles:
                    provider_used = "google_news_rss"

            if not articles:
                stale = await self._cache.get(
                    COLLECTION_NEWS,
                    {"cache_key": cache_key},
                    ttl_seconds=self._settings.news_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None and stale.get("articles"):
                    return NewsFeedResponse.model_validate(stale)

                now_iso = utc_now().isoformat()
                return NewsFeedResponse(
                    category=cleaned_cat,
                    articles=[],
                    count=0,
                    source="unavailable",
                    as_of=None,
                    fetched_at=now_iso,
                    freshness="unavailable",
                    delay_label="No news articles available right now",
                )

            now_iso = utc_now().isoformat()
            latest_pub = next(
                (a.get("published_at") for a in articles if a.get("published_at")),
                now_iso,
            )
            payload = {
                "cache_key": cache_key,
                "scope": "category",
                "ticker": None,
                "category": cleaned_cat,
                "articles": articles,
                "count": len(articles),
                "source": provider_used,
                "as_of": latest_pub,
                "fetched_at": now_iso,
                "freshness": "fresh",
                "delay_label": f"Market news feed via {provider_used}",
            }
            stored = await self._cache.upsert(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                payload,
                ttl_seconds=self._settings.news_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return NewsFeedResponse.model_validate(stored)

    async def get_ticker_news(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = False,
    ) -> NewsFeedResponse:
        """Fetch and cache ticker-specific NSE news via NewsData.io -> GNews -> Google News RSS."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        query, company_name = _ticker_query_and_company(normalized)
        cache_key = f"ticker:{normalized}"
        l1_key = f"news:{cache_key}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                ttl_seconds=self._settings.news_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None and cached.get("articles") is not None:
                return NewsFeedResponse.model_validate(cached)

        async with self._get_lock(cache_key):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_NEWS,
                    {"cache_key": cache_key},
                    ttl_seconds=self._settings.news_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None and cached.get("articles") is not None:
                    return NewsFeedResponse.model_validate(cached)

            articles: list[dict[str, Any]] = []
            provider_used = "unavailable"

            if self._newsdata.is_configured:
                articles = await self._newsdata.search(
                    query=f"{company_name} NSE stock",
                    max_items=self._settings.max_articles_per_ticker,
                )
                if articles:
                    provider_used = "newsdata.io"

            if not articles and self._gnews.is_configured:
                articles = await self._gnews.search(
                    query=query,
                    days_back=7,
                    max_items=self._settings.max_articles_per_ticker,
                )
                if articles:
                    provider_used = "gnews"

            if not articles:
                articles = await self._rss.search(
                    query=f"{company_name} NSE share price earnings",
                    max_age_days=7,
                    max_items=self._settings.max_articles_per_ticker,
                    when="w",
                )
                if articles:
                    provider_used = "google_news_rss"

            articles = articles[: self._settings.max_articles_per_ticker]
            if not articles:
                stale = await self._cache.get(
                    COLLECTION_NEWS,
                    {"cache_key": cache_key},
                    ttl_seconds=self._settings.news_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None and stale.get("articles"):
                    return NewsFeedResponse.model_validate(stale)

                now_iso = utc_now().isoformat()
                return NewsFeedResponse(
                    ticker=normalized,
                    articles=[],
                    count=0,
                    source="unavailable",
                    as_of=None,
                    fetched_at=now_iso,
                    freshness="unavailable",
                    delay_label="No recent articles found",
                )

            now_iso = utc_now().isoformat()
            latest_pub = next(
                (a.get("published_at") for a in articles if a.get("published_at")),
                now_iso,
            )
            payload = {
                "cache_key": cache_key,
                "scope": "ticker",
                "ticker": normalized,
                "category": None,
                "articles": articles,
                "count": len(articles),
                "source": provider_used,
                "as_of": latest_pub,
                "fetched_at": now_iso,
                "freshness": "fresh",
                "delay_label": f"Ticker news via {provider_used}",
            }
            stored = await self._cache.upsert(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                payload,
                ttl_seconds=self._settings.news_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return NewsFeedResponse.model_validate(stored)

    async def get_stock_sentiment(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = False,
    ) -> StockSentimentResponse:
        """Analyze recent ticker headlines with Gemini Flash and cache the result in MongoDB."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        cache_key = f"sentiment:{normalized}"
        l1_key = f"news:{cache_key}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                ttl_seconds=self._settings.sentiment_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None:
                return StockSentimentResponse.model_validate(cached)

        async with self._get_lock(cache_key):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_NEWS,
                    {"cache_key": cache_key},
                    ttl_seconds=self._settings.sentiment_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None:
                    return StockSentimentResponse.model_validate(cached)

            news_feed = await self.get_ticker_news(
                normalized,
                force_refresh=force_refresh,
                strict_nse=strict_nse,
            )
            articles = [a.model_dump() for a in news_feed.articles]
            now_iso = utc_now().isoformat()

            if not articles:
                return StockSentimentResponse(
                    ticker=normalized,
                    badge="Neutral",
                    confidence=0.0,
                    reason="no_articles",
                    headlines=[],
                    source=news_feed.source,
                    as_of=news_feed.as_of,
                    fetched_at=now_iso,
                    freshness=news_feed.freshness,
                    delay_label="No recent headlines to analyze",
                )

            _, company_name = _ticker_query_and_company(normalized)
            raw_titles = [_truncate_text(a.get("title", ""), 500) for a in articles if a.get("title")]
            filtered_titles = filter_and_deduplicate_headlines(raw_titles, company_name)
            if not filtered_titles and raw_titles:
                filtered_titles = raw_titles[:5]

            scored = await asyncio.to_thread(
                score_headlines_with_gemini,
                filtered_titles,
                ticker=normalized,
                text_provider=self._text_provider,
            )
            score_map = {item["headline"]: item for item in scored if item.get("headline")}

            headlines_out: list[dict[str, Any]] = []
            for art in articles:
                title = str(art.get("title", "")).strip()
                prepared_title = _truncate_text(title, 500)
                sent = score_map.get(prepared_title, {})
                entry: dict[str, Any] = {
                    "headline": title,
                    "label": sent.get("label", "neutral"),
                    "score": float(sent.get("score", 0.0)),
                    "pubDate": str(art.get("pubDate") or ""),
                    "sourceName": str(art.get("sourceName") or art.get("source") or ""),
                    "articleUrl": str(art.get("articleUrl") or art.get("url") or ""),
                }
                summary = str(art.get("summary") or art.get("description") or "").strip()
                if summary:
                    entry["summary"] = _truncate_text(summary, 200)
                headlines_out.append(entry)

            if not scored:
                badge, confidence, reason = "Neutral", 0.0, "llm_unavailable"
            else:
                badge, confidence, _ = aggregate_headline_sentiment(scored)
                reason = "neutral" if badge == "Neutral" else "scored"

            payload = {
                "cache_key": cache_key,
                "scope": "sentiment",
                "ticker": normalized,
                "badge": badge,
                "confidence": confidence,
                "reason": reason,
                "headlines": headlines_out,
                "source": f"{news_feed.source}+gemini",
                "as_of": news_feed.as_of or now_iso,
                "fetched_at": now_iso,
                "freshness": "fresh",
                "delay_label": f"Gemini Flash sentiment on {news_feed.source} headlines",
            }
            stored = await self._cache.upsert(
                COLLECTION_NEWS,
                {"cache_key": cache_key},
                payload,
                ttl_seconds=self._settings.sentiment_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return StockSentimentResponse.model_validate(stored)

    async def get_portfolio_sentiment(
        self,
        tickers: Sequence[str],
        *,
        concurrency_limit: int = 4,
    ) -> PortfolioSentimentResponse:
        """Compute bounded-concurrency sentiment across all stock tickers in a portfolio."""
        unique = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
        now_iso = utc_now().isoformat()
        if not unique:
            return PortfolioSentimentResponse(
                portfolioSignal="Mixed",
                stocks=[],
                source="gemini",
                as_of=now_iso,
                fetched_at=now_iso,
                freshness="fresh",
            )

        semaphore = asyncio.Semaphore(max(1, concurrency_limit))

        async def _analyze(t: str) -> StockSentimentResponse:
            async with semaphore:
                try:
                    return await self.get_stock_sentiment(t, strict_nse=False)
                except Exception:
                    return StockSentimentResponse(
                        ticker=t,
                        badge="Neutral",
                        confidence=0.0,
                        reason="error",
                        headlines=[],
                        source="unavailable",
                        as_of=None,
                        fetched_at=now_iso,
                        freshness="unavailable",
                    )

        results = await asyncio.gather(*[_analyze(t) for t in unique])
        counts = Counter(item.badge for item in results)
        bullish = counts.get("Bullish", 0)
        bearish = counts.get("Bearish", 0)
        if bullish > bearish:
            signal = "Overall Bullish"
        elif bearish > bullish:
            signal = "Overall Bearish"
        else:
            signal = "Mixed"

        sources = [r.source for r in results if r.source and r.source != "unavailable"]
        merged_source = "+".join(dict.fromkeys(sources)) if sources else "gemini"
        return PortfolioSentimentResponse(
            portfolioSignal=signal,
            stocks=list(results),
            source=merged_source,
            as_of=now_iso,
            fetched_at=now_iso,
            freshness="fresh",
        )


_default_news_service: NewsService | None = None
_news_service_lock = threading.Lock()


def get_news_service() -> NewsService:
    """Return the shared singleton NewsService instance."""
    global _default_news_service
    if _default_news_service is None:
        with _news_service_lock:
            if _default_news_service is None:
                _default_news_service = NewsService()
    return _default_news_service
