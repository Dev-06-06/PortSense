"""Authenticated API routes for NSE fundamentals, shareholding, corporate actions, and provider benchmark."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth.verify_token import get_current_user, require_admin
from app.fundamentals import get_fundamentals_service, run_provider_benchmark


router = APIRouter(tags=["fundamentals"])


@router.get("/benchmark/providers")
async def benchmark_fundamentals_providers(
    _admin_user: dict = Depends(require_admin),
):
    """Run the 10-NSE-stock BharatStock vs. IndianAPI benchmark report (ADMIN only)."""
    report = await run_provider_benchmark()
    return report.model_dump(mode="json")


@router.get("/{ticker}")
async def get_stock_fundamentals(
    ticker: str,
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return normalized NSE profile, ratios, financials, shareholding, and corporate actions."""
    try:
        bundle = await get_fundamentals_service().get_bundle(ticker, force_refresh=refresh)
        return bundle.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{ticker}/financials")
async def get_stock_financials(
    ticker: str,
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return cached or freshly fetched NSE financial statements and valuation ratios."""
    try:
        financials = await get_fundamentals_service().get_financials(ticker, force_refresh=refresh)
        return financials.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{ticker}/shareholding")
async def get_stock_shareholding(
    ticker: str,
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return cached or freshly fetched NSE quarterly promoter, FII, DII, and public shareholding."""
    try:
        shareholding = await get_fundamentals_service().get_shareholding(ticker, force_refresh=refresh)
        return shareholding.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{ticker}/corporate-actions")
async def get_stock_corporate_actions(
    ticker: str,
    refresh: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    """Return cached or freshly fetched dividends, splits, bonuses, and upcoming dates."""
    try:
        actions = await get_fundamentals_service().get_corporate_actions(ticker, force_refresh=refresh)
        return actions.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{ticker}/mf-holdings")
async def get_stock_mutual_fund_holdings(
    ticker: str,
    _current_user: dict = Depends(get_current_user),
):
    """Return mutual fund scheme holdings exposure for an NSE equity."""
    try:
        mf_holdings = await get_fundamentals_service().get_stock_mf_holdings(ticker)
        return mf_holdings.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
