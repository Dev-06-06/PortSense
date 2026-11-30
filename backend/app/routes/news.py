"""Authenticated market news feed routes powered by NewsService and MongoDB cache."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.auth.verify_token import get_current_user
from app.news import get_news_service


router = APIRouter(tags=["news"])


@router.get("/feed")
async def get_news_feed(
    category: str = Query(
        default="all",
        pattern="^(all|market|banking|it|pharma|auto|energy|finance|mf|ipo|economy|sebi|policy|rupee)$",
    ),
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Fetch cached or live Indian financial news for a category via NewsData.io, GNews, and RSS."""
    feed = await get_news_service().get_category_news(
        category=category,
        force_refresh=refresh,
    )
    return feed.model_dump(mode="json")
