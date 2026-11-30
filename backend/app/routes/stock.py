"""Authenticated market data routes for NSE quotes, OHLCV history, technicals, and company master."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth.verify_token import get_current_user
from app.business_logic.stock_data import get_stock_info
from app.market_data import get_market_data_service, get_nse_master_service, normalize_nse_ticker


router = APIRouter(tags=["market"])
_DEFAULT_GET_STOCK_INFO = get_stock_info


@router.get("/companies/search")
async def search_nse_companies(
    q: str = Query(min_length=1, max_length=64),
    limit: int = Query(default=15, ge=1, le=50),
    _current_user: dict = Depends(get_current_user),
):
    """Search NSE equities by symbol, company name, or ISIN from the company master."""
    companies = await get_nse_master_service().search(q, limit=limit)
    return {
        "query": q,
        "count": len(companies),
        "companies": [item.model_dump(mode="json") for item in companies],
    }


@router.get("/companies/{ticker}")
async def get_nse_company_master(
    ticker: str,
    _current_user: dict = Depends(get_current_user),
):
    """Return the NSE company master record including ISIN for a ticker or ISIN."""
    record = await get_nse_master_service().get_company(ticker)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="NSE company not found",
        )
    return record.model_dump(mode="json")


@router.get("/benchmark")
async def get_nifty_benchmark_history(
    period: str = Query(default="1Y", pattern="^(1M|6M|1Y|5Y|60D|5D)$"),
    interval: str = Query(default="1d", pattern="^(1d|1wk)$"),
    _current_user: dict = Depends(get_current_user),
):
    """Return cached or freshly fetched Nifty 50 (^NSEI) benchmark OHLCV bars."""
    series = await get_market_data_service().get_benchmark_series(
        period=period,
        interval=interval,
    )
    return series.model_dump(mode="json")


@router.get("/price/{ticker}")
async def get_ticker_price(
    ticker: str,
    current_user: dict = Depends(get_current_user),
):
    """Return the latest NSE quote with provenance and delay metadata."""
    _ = current_user
    try:
        normalized = normalize_nse_ticker(ticker, allow_index=True, strict_nse=True)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if get_stock_info is not _DEFAULT_GET_STOCK_INFO:
        info = await asyncio.to_thread(get_stock_info, normalized)
        payload = {
            "ticker": normalized,
            "currentPrice": info.get("currentPrice", 0.0),
            "previousClose": info.get("previousClose", 0.0),
        }
        for key in ("source", "as_of", "fetched_at", "freshness", "delay_label"):
            if key in info:
                payload[key] = info[key]
        return payload

    snapshot = await get_market_data_service().get_snapshot(
        normalized,
        include_extended=False,
        strict_nse=True,
    )
    return {
        "ticker": snapshot.ticker,
        "currentPrice": snapshot.current_price if snapshot.current_price is not None else 0.0,
        "previousClose": (
            snapshot.previous_close
            if snapshot.previous_close is not None
            else (snapshot.current_price if snapshot.current_price is not None else 0.0)
        ),
        "source": snapshot.source,
        "as_of": snapshot.as_of,
        "fetched_at": snapshot.fetched_at,
        "freshness": snapshot.freshness,
        "delay_label": snapshot.delay_label,
    }


@router.get("/snapshot/{ticker}")
async def get_ticker_snapshot(
    ticker: str,
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return full normalized NSE price, volume, 52-week range, and market cap snapshot."""
    try:
        snapshot = await get_market_data_service().get_snapshot(
            ticker,
            force_refresh=refresh,
            include_extended=True,
            strict_nse=True,
        )
        return snapshot.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/history/{ticker}")
async def get_ticker_history(
    ticker: str,
    period: str = Query(default="1Y", pattern="^(1M|6M|1Y|5Y|60D|5D)$"),
    interval: str = Query(default="1d", pattern="^(1d|1wk)$"),
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return cached or freshly fetched NSE OHLCV price bars for 1M/6M/1Y/5Y windows."""
    try:
        history = await get_market_data_service().get_price_history(
            ticker,
            period=period,
            interval=interval,
            force_refresh=refresh,
            strict_nse=True,
        )
        return history.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/technicals/{ticker}")
async def get_ticker_technicals(
    ticker: str,
    _current_user: dict = Depends(get_current_user),
):
    """Return deterministic RSI, MACD, moving average, and candlestick pattern signals."""
    try:
        technicals = await get_market_data_service().get_technical_indicators(
            ticker,
            strict_nse=True,
        )
        return technicals.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
