"""Authenticated user watchlist endpoints backed by MarketDataService and NewsService."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import re

from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorCollection
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from app.auth.verify_token import get_current_user
from app.business_logic.sentiment_analysis import _get_stock_sentiment_cached
from app.business_logic.stock_data import get_stock_info
from app.database.dependencies import get_watchlist_collection
from app.infrastructure.outbound_http import get_safe_http_client
from app.market_data import get_market_data_service
from app.news import get_news_service


class WatchlistAdd(BaseModel):
    """Request schema for adding an NSE ticker or AMFI scheme code to a watchlist."""

    ticker: str


router = APIRouter(tags=["watchlist"])
_DEFAULT_GET_STOCK_INFO = get_stock_info
_DEFAULT_GET_SENTIMENT = _get_stock_sentiment_cached


def _normalize_ticker(ticker: str) -> str:
    """Normalize a watchlist symbol to uppercase NSE .NS or preserve AMFI numeric codes."""
    normalized = ticker.strip().upper()
    if normalized.isdigit():
        return normalized
    if not normalized.endswith((".NS", ".BO")):
        normalized = f"{normalized}.NS"
    return normalized


def _serialize_added_at(value: object) -> str:
    """Format watchlist creation timestamps as UTC ISO-8601 strings."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return datetime.now(timezone.utc).isoformat()


def _build_watchlist_entry(document: dict, stock_info: dict, sentiment: dict) -> dict:
    """Build a watchlist item response combining price change, sentiment, and provenance."""
    current_price = stock_info.get("currentPrice")
    previous_close = stock_info.get("previousClose")

    change_rs = None
    change_pct = None
    if current_price is not None and previous_close not in (None, 0):
        change_rs = round(float(current_price) - float(previous_close), 2)
        change_pct = round(
            ((float(current_price) - float(previous_close)) / float(previous_close)) * 100.0,
            2,
        )

    return {
        "ticker": str(document.get("ticker", "")).strip().upper(),
        "addedAt": _serialize_added_at(document.get("addedAt")),
        "currentPrice": float(current_price) if current_price is not None else None,
        "changePct": change_pct,
        "changeRs": change_rs,
        "sentimentBadge": str(sentiment.get("badge", "Neutral")) or "Neutral",
        "source": stock_info.get("source") or sentiment.get("source") or "yfinance",
        "as_of": stock_info.get("as_of") or sentiment.get("as_of"),
        "fetched_at": stock_info.get("fetched_at") or sentiment.get("fetched_at"),
        "freshness": stock_info.get("freshness") or sentiment.get("freshness") or "delayed",
    }


async def _validate_ticker(ticker: str) -> bool:
    """Validate whether a mutual fund scheme code or NSE ticker exists upstream."""
    if re.fullmatch(r"[0-9]{1,12}", ticker):
        try:
            client = get_safe_http_client()
            resp = await client.get(f"https://api.mfapi.in/mf/{ticker}")
            return resp.status_code == 200
        except Exception:
            return False
    if ticker.isdigit():
        return False

    return await get_market_data_service().ticker_exists(ticker)


@router.get("")
@router.get("/", include_in_schema=False)
async def get_watchlist(
    current_user: dict = Depends(get_current_user),
    watchlist_collection: AsyncIOMotorCollection = Depends(get_watchlist_collection),
):
    """Return all watchlist entries for the logged-in user with quotes and Gemini sentiment."""
    watchlist_docs: list[dict] = []
    async for document in watchlist_collection.find({"userId": current_user["_id"]}):
        watchlist_docs.append(document)

    if not watchlist_docs:
        return []

    tickers = [str(document.get("ticker", "")).strip().upper() for document in watchlist_docs]
    stock_tickers = [t for t in tickers if t.endswith((".NS", ".BO"))]

    if get_stock_info is not _DEFAULT_GET_STOCK_INFO:
        stock_infos_list = await asyncio.gather(
            *[asyncio.to_thread(get_stock_info, t) for t in stock_tickers]
        ) if stock_tickers else []
        stock_info_map = dict(zip(stock_tickers, stock_infos_list))
    else:
        snapshots = (
            await get_market_data_service().get_snapshots_batch(stock_tickers, include_extended=False)
            if stock_tickers
            else {}
        )
        stock_info_map = {
            t: {
                "currentPrice": snap.current_price,
                "previousClose": snap.previous_close,
                "source": snap.source,
                "as_of": snap.as_of,
                "fetched_at": snap.fetched_at,
                "freshness": snap.freshness,
            }
            for t, snap in snapshots.items()
        }

    if _get_stock_sentiment_cached is not _DEFAULT_GET_SENTIMENT:
        sentiments_list = await asyncio.gather(
            *[asyncio.to_thread(_get_stock_sentiment_cached, t) for t in tickers]
        )
    else:
        news_service = get_news_service()
        sent_objs = await asyncio.gather(
            *[news_service.get_stock_sentiment(t, strict_nse=False) for t in tickers],
            return_exceptions=True,
        )
        sentiments_list = [
            obj.model_dump(mode="json") if not isinstance(obj, Exception) else {"badge": "Neutral"}
            for obj in sent_objs
        ]

    return [
        _build_watchlist_entry(
            document,
            stock_info_map.get(ticker, {}) if ticker.endswith((".NS", ".BO")) else {},
            sentiment,
        )
        for document, ticker, sentiment in zip(watchlist_docs, tickers, sentiments_list)
    ]


@router.post("")
@router.post("/", include_in_schema=False)
async def add_watchlist_item(
    payload: WatchlistAdd,
    current_user: dict = Depends(get_current_user),
    watchlist_collection: AsyncIOMotorCollection = Depends(get_watchlist_collection),
):
    """Validate and add a user-owned watchlist symbol."""
    ticker = _normalize_ticker(payload.ticker)

    is_valid = await _validate_ticker(ticker)
    if not is_valid:
        raise HTTPException(
            status_code=404,
            detail=f"Ticker '{ticker}' not found on NSE. Check the symbol and try again.",
        )

    existing = await watchlist_collection.find_one(
        {"userId": current_user["_id"], "ticker": ticker}
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Already in watchlist",
        )

    document = {
        "userId": current_user["_id"],
        "ticker": ticker,
        "addedAt": datetime.now(timezone.utc),
    }

    try:
        await watchlist_collection.insert_one(document)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Already in watchlist",
        ) from exc

    return {"message": "Added to watchlist", "ticker": ticker}


@router.delete("/{ticker}")
async def remove_watchlist_item(
    ticker: str,
    current_user: dict = Depends(get_current_user),
    watchlist_collection: AsyncIOMotorCollection = Depends(get_watchlist_collection),
):
    """Delete a symbol from the authenticated user's watchlist."""
    normalized_ticker = ticker.strip().upper()
    await watchlist_collection.delete_one(
        {"userId": current_user["_id"], "ticker": normalized_ticker}
    )
    return {"message": "Removed from watchlist"}
