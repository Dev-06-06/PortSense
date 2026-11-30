"""Authenticated portfolio sentiment endpoints backed by NewsService and Gemini Flash."""

from __future__ import annotations

import asyncio
from collections import Counter
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from motor.motor_asyncio import AsyncIOMotorCollection

from app.auth.verify_token import get_current_user
from app.database.dependencies import get_holdings_collection
from app.news import get_news_service


router = APIRouter()


async def _load_user_stock_tickers(
    user_id: object,
    holdings_collection: AsyncIOMotorCollection,
) -> list[str]:
    """Load unique equity tickers owned by the authenticated user."""
    tickers: list[str] = []
    seen: set[str] = set()
    async for holding in holdings_collection.find({"userId": user_id}):
        asset_type = str(holding.get("assetType", "stock")).strip().lower()
        if asset_type in ("mutual_fund", "fd"):
            continue
        ticker = str(holding.get("ticker", "")).strip().upper()
        if ticker and ticker not in seen:
            seen.add(ticker)
            tickers.append(ticker)
    return tickers


@router.get("")
@router.get("/", include_in_schema=False)
async def get_sentiment(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Return Gemini-analyzed news sentiment for all equity holdings of the logged-in user."""
    tickers = await _load_user_stock_tickers(current_user.get("_id"), holdings_collection)
    result = await get_news_service().get_portfolio_sentiment(tickers)
    return result.model_dump(mode="json")


@router.get("/feed")
async def stream_sentiment(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Stream per-stock Gemini news sentiment updates over SSE for the user's equity holdings."""
    tickers = await _load_user_stock_tickers(current_user.get("_id"), holdings_collection)
    news_service = get_news_service()

    async def event_generator():
        """Yield incremental SSE stock sentiment events followed by a final portfolio summary."""
        yield ": ping\n\n"

        tasks = {
            asyncio.ensure_future(news_service.get_stock_sentiment(ticker, strict_nse=False)): ticker
            for ticker in tickers
        }
        pending = set(tasks.keys())
        all_results: list[dict] = []

        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                ticker = tasks[task]
                try:
                    result = task.result().model_dump(mode="json")
                except Exception:
                    result = {
                        "ticker": ticker,
                        "badge": "Neutral",
                        "confidence": 0.0,
                        "reason": "error",
                        "headlines": [],
                        "source": "unavailable",
                        "freshness": "unavailable",
                    }
                all_results.append(result)
                payload = json.dumps({"type": "stock", "data": result})
                yield f"data: {payload}\n\n"

        badge_counts = Counter(str(r.get("badge", "Neutral")) for r in all_results)
        bullish = badge_counts.get("Bullish", 0)
        bearish = badge_counts.get("Bearish", 0)
        if bullish > bearish:
            signal = "Overall Bullish"
        elif bearish > bullish:
            signal = "Overall Bearish"
        else:
            signal = "Mixed"

        done_payload = json.dumps({"type": "done", "portfolioSignal": signal})
        yield f"data: {done_payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream",
            "Connection": "keep-alive",
        },
    )
