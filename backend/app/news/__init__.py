"""News package providing NewsService, NewsData/GNews/RSS adapters, and Gemini sentiment."""

from app.news.providers import (
    CATEGORY_QUERIES,
    COMPANY_SEARCH_NAMES,
    SENTIMENT_QUERIES,
    GNewsAdapter,
    GoogleNewsRSSAdapter,
    NewsDataAdapter,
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
from app.news.service import NewsService, get_news_service

__all__ = [
    "CATEGORY_QUERIES",
    "COMPANY_SEARCH_NAMES",
    "GNewsAdapter",
    "GoogleNewsRSSAdapter",
    "NewsArticleItem",
    "NewsDataAdapter",
    "NewsFeedResponse",
    "NewsService",
    "PortfolioSentimentResponse",
    "SENTIMENT_QUERIES",
    "SentimentHeadlineItem",
    "StockSentimentResponse",
    "aggregate_headline_sentiment",
    "filter_and_deduplicate_headlines",
    "get_news_service",
    "score_headlines_with_gemini",
]
