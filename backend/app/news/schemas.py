"""Pydantic contracts for news feeds and Gemini-scored stock/portfolio sentiment."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class NewsProvenanceMixin(BaseModel):
    """Source, retrieval timestamp, and freshness metadata for news and sentiment outputs."""

    model_config = ConfigDict(extra="ignore")

    source: str = "gnews"
    as_of: str | None = None
    fetched_at: str | None = None
    freshness: str = "fresh"
    delay_label: str = "Recent Indian financial news"


class NewsArticleItem(BaseModel):
    """Normalized news article shape compatible with market news and sentiment flows."""

    title: str
    description: str = ""
    summary: str = ""
    url: str = ""
    articleUrl: str = ""
    image: str = ""
    pubDate: str = ""
    published_at: str | None = None
    source: str = ""
    sourceName: str = ""
    sourceUrl: str = ""


class NewsFeedResponse(NewsProvenanceMixin):
    """Normalized news feed payload for category or ticker news queries."""

    category: str | None = None
    ticker: str | None = None
    articles: list[NewsArticleItem] = Field(default_factory=list)
    count: int = 0


class SentimentHeadlineItem(BaseModel):
    """Single news headline scored by Gemini Flash sentiment analysis."""

    headline: str
    label: str = "neutral"
    score: float = 0.0
    pubDate: str = ""
    sourceName: str = ""
    articleUrl: str = ""
    summary: str | None = None


class StockSentimentResponse(NewsProvenanceMixin):
    """Aggregated sentiment verdict and scored headlines for a single NSE stock."""

    ticker: str
    badge: str = "Neutral"
    confidence: float = 0.0
    reason: str = "scored"
    headlines: list[SentimentHeadlineItem] = Field(default_factory=list)
    delay_label: str = "Gemini Flash sentiment on recent NSE news"


class PortfolioSentimentResponse(NewsProvenanceMixin):
    """Portfolio-wide sentiment roll-up across a user's stock holdings."""

    portfolioSignal: str = "Mixed"
    stocks: list[StockSentimentResponse] = Field(default_factory=list)
    delay_label: str = "Gemini Flash sentiment across portfolio holdings"
