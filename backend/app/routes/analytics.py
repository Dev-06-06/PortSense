import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorCollection

from app.database.db import get_mongo_client
from app.database.dependencies import get_holdings_collection
from app.auth.verify_token import get_current_user
from app.business_logic.cache import get_cached, set_cached
from app.market_data import get_market_data_service
from app.business_logic.analytics import (
    compute_diversification,
    get_benchmark_comparison,
    get_correlation_matrix,
    get_portfolio_beta,
    get_stock_beta,
    get_sector,
)
from app.business_logic.concurrency import gather_in_threads_bounded
from app.business_logic.stock_data import get_stock_info
from app.business_logic.portfolio import get_holdings_with_current_values
from app.business_logic.risk_decomposition import compute_risk_decomposition
from app.business_logic.stress_test import run_stress_test
from app.market_data import is_supported_market_ticker as _is_market_ticker


logger = logging.getLogger(__name__)
router = APIRouter()


async def _get_user_tickers(user_id, holdings_collection: AsyncIOMotorCollection):

    tickers = []
    async for holding in holdings_collection.find({"userId": user_id}):
        if holding.get("assetType", "stock") != "stock":
            continue
        ticker = str(holding.get("ticker", "")).strip().upper()
        if _is_market_ticker(ticker):
            tickers.append(ticker)

    return tickers


@router.get("/sectors")
async def sectors_breakdown(
    current_user=Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    user_id = str(current_user.get("_id"))
    cached = get_cached(user_id, "sectors")
    if cached is not None:
        return cached

    try:
        holdings = await holdings_collection.find(
            {"userId": current_user["_id"]}
        ).to_list(None)

        if not holdings:
            return {"sectors": []}

        sector_weights = {}
        total_value = 0

        mongo_client = get_mongo_client()
        if mongo_client is None:
            raise HTTPException(status_code=500, detail="Database unavailable")

        tickers = [str(h.get("ticker", "")).strip().upper() for h in holdings]
        sectors = await asyncio.gather(
            *[get_sector(ticker, db_client=mongo_client) for ticker in tickers]
        )

        for h, sector in zip(holdings, sectors):
            ticker = h.get("ticker", "")
            value = h.get("quantity", 0) * h.get("buyPrice", 0)
            sector_weights[sector] = sector_weights.get(sector, 0) + value
            total_value += value

        if total_value == 0:
            result = {"sectors": []}
            set_cached(user_id, "sectors", result)
            return result

        result = {
            "sectors": [
                {
                    "sector": s,
                    "value": round(v, 2),
                    "weight": round(v / total_value * 100, 1),
                    "isOverweight": (v / total_value * 100) > 30,
                }
                for s, v in sector_weights.items()
            ]
        }
        set_cached(user_id, "sectors", result)
        return result

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute sector breakdown")
        raise HTTPException(status_code=500, detail="Failed to compute sector breakdown") from exc


@router.get("/beta")
async def get_beta_analytics(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Compute weighted portfolio beta against Nifty 50 for the current user."""
    user_id = str(current_user.get("_id"))
    cached = get_cached(user_id, "beta")
    if cached is not None:
        return cached

    try:
        holdings_with_values = await get_holdings_with_current_values(
            current_user.get("_id"),
            holdings_collection,
        )
        result = await get_portfolio_beta(holdings_with_values)
        set_cached(user_id, "beta", result)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute portfolio beta")
        raise HTTPException(status_code=500, detail="Failed to compute portfolio beta") from exc


@router.get("/diversification")
async def get_diversification(
    current_user=Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Compute diversification subscores across sector, stock count, and correlation."""
    user_id = str(current_user.get("_id"))
    cached = get_cached(user_id, "diversification")
    if cached is not None:
        return cached

    try:
        holdings = await holdings_collection.find(
            {"userId": current_user["_id"]}
        ).to_list(None)

        if not holdings:
            result = {
                "score": 0,
                "sectorScore": 0,
                "stockCountScore": 0,
                "correlationScore": 0,
                "message": "No holdings"
            }
            set_cached(user_id, "diversification", result)
            return result

        if len(holdings) < 2:
            result = {
                "score": 0,
                "sectorScore": 0,
                "stockCountScore": 0,
                "correlationScore": 0,
                "message": "Add at least 2 stocks to calculate diversification"
            }
            set_cached(user_id, "diversification", result)
            return result

        mongo_client = get_mongo_client()
        if mongo_client is None:
            raise HTTPException(status_code=500, detail="Database unavailable")

        result = await compute_diversification(holdings, db_client=mongo_client)
        set_cached(user_id, "diversification", result)
        return result

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute diversification")
        raise HTTPException(status_code=500, detail="Failed to compute diversification") from exc


@router.get("/health-score")
async def get_health_score(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    try:
        user_id = current_user["_id"]
        holdings_count = await holdings_collection.count_documents(
            {"userId": user_id}
        )
        if holdings_count == 0:
            return {
                "score": 0,
                "label": "No Holdings",
                "color": "#64748b",
                "breakdown": {
                    "diversification": 0,
                    "beta": 0,
                    "sector": 0,
                },
                "maxScores": {
                    "diversification": 40,
                    "beta": 30,
                    "sector": 30,
                }
            }

        div_data, beta_data, sector_data = await asyncio.gather(
            get_diversification(current_user, holdings_collection),
            get_beta_analytics(current_user, holdings_collection),
            sectors_breakdown(current_user, holdings_collection),
            return_exceptions=True,
        )

        # Diversification component (40 pts)
        div_score = 0.0
        if not isinstance(div_data, Exception):
            raw = float((div_data or {}).get("score", 0) or 0)
            div_score = (raw / 10.0) * 40.0

        # Beta component (30 pts)
        beta_score = 0.0
        if not isinstance(beta_data, Exception):
            beta = float((beta_data or {}).get("portfolioBeta", 1.0) or 1.0)
            if beta < 0.8:
                beta_factor = 1.0
            elif beta <= 1.2:
                beta_factor = 0.8
            elif beta <= 1.6:
                beta_factor = 0.5
            else:
                beta_factor = 0.2
            beta_score = beta_factor * 30.0

        # Sector concentration component (30 pts)
        sector_score = 0.0
        if not isinstance(sector_data, Exception):
            sectors = (sector_data or {}).get("sectors", [])
            overweight = sum(1 for s in sectors if s.get("isOverweight"))
            if overweight == 0:
                sector_factor = 1.0
            elif overweight == 1:
                sector_factor = 0.6
            else:
                sector_factor = 0.3
            sector_score = sector_factor * 30.0

        total = round(div_score + beta_score + sector_score, 1)

        if total >= 80:
            label = "Excellent"
            color = "#22c55e"
        elif total >= 60:
            label = "Good"
            color = "#f97316"
        elif total >= 40:
            label = "Fair"
            color = "#f59e0b"
        else:
            label = "Needs Work"
            color = "#ef4444"

        return {
            "score": total,
            "label": label,
            "color": color,
            "breakdown": {
                "diversification": round(div_score, 1),
                "beta": round(beta_score, 1),
                "sector": round(sector_score, 1),
            },
            "maxScores": {
                "diversification": 40,
                "beta": 30,
                "sector": 30,
            },
        }

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute health score")
        raise HTTPException(status_code=500, detail="Failed to compute health score") from exc


@router.get("/correlation")
async def get_correlation_analytics(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Compute the pairwise return correlation matrix for the user's stock holdings."""
    user_id = str(current_user.get("_id"))
    cached = get_cached(user_id, "correlation")
    if cached is not None:
        return cached

    try:
        tickers = await _get_user_tickers(current_user.get("_id"), holdings_collection)
        result = await asyncio.to_thread(get_correlation_matrix, tickers)
        set_cached(user_id, "correlation", result)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute correlation matrix")
        raise HTTPException(status_code=500, detail="Failed to compute correlation matrix") from exc


@router.get("/benchmark")
async def get_benchmark_analytics(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Compare portfolio performance against the Nifty 50 benchmark."""
    user_id = str(current_user.get("_id"))
    cache_key = f"benchmark_v2_{user_id}"
    cached = get_cached(user_id, cache_key)
    if cached is not None:
        return cached

    try:
        holdings = []
        async for holding in holdings_collection.find({"userId": current_user.get("_id")}):
            holdings.append(holding)

        result = await get_benchmark_comparison(holdings)
        set_cached(user_id, cache_key, result)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute benchmark comparison")
        raise HTTPException(status_code=500, detail="Failed to compute benchmark comparison") from exc


@router.get("/stress-test")
async def get_stress_test(
    custom_shock: float | None = None,
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    try:
        holdings_with_values = await get_holdings_with_current_values(
            current_user.get("_id"),
            holdings_collection,
        )

        if not holdings_with_values:
            return {"scenarios": []}

        tickers = [
            str(h.get("ticker", "")).strip().upper()
            for h in holdings_with_values
            if _is_market_ticker(str(h.get("ticker", "")).strip().upper())
        ]

        if not tickers:
            return {"scenarios": []}

        all_tickers = tickers + ["^NSEI"]
        close_data = await get_market_data_service().get_close_matrix(
            all_tickers,
            period="6M",
        )

        beta_list = await gather_in_threads_bounded(
            tickers,
            lambda ticker: get_stock_beta(ticker, close_data),
            limit=5,
        )
        # Replace None/failed betas with default 1.0
        beta_list = [
            b if isinstance(b, (int, float)) and b > 0 else 1.0
            for b in beta_list
        ]
        betas = dict(zip(tickers, beta_list))

        mongo_client = get_mongo_client()
        results = await run_stress_test(
            holdings_with_values,
            betas,
            db_client=mongo_client,
            custom_shock=custom_shock,
        )
        return {"scenarios": results}

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to run portfolio stress test")
        raise HTTPException(status_code=500, detail="Failed to run portfolio stress test") from exc


@router.get("/risk-decomposition")
async def get_risk_decomposition(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Decompose portfolio volatility into systematic, sector, and idiosyncratic risk."""
    user_id = str(current_user.get("_id"))
    cached = get_cached(user_id, "risk-decomposition")
    if cached is not None:
        return cached

    try:
        holdings_with_values = await get_holdings_with_current_values(
            current_user.get("_id"),
            holdings_collection,
        )
        stock_tickers = [
            str(h.get("ticker", "")).strip().upper()
            for h in holdings_with_values
            if str(h.get("assetType", "stock")).strip().lower() == "stock"
            and _is_market_ticker(str(h.get("ticker", "")).strip().upper())
        ]
        close_data = (
            await get_market_data_service().get_close_matrix(stock_tickers + ["^NSEI"], period="6M")
            if stock_tickers
            else None
        )
        result = await asyncio.to_thread(
            compute_risk_decomposition,
            holdings_with_values,
            close_data=close_data,
        )
        set_cached(user_id, "risk-decomposition", result)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute risk decomposition")
        raise HTTPException(status_code=500, detail="Failed to compute risk decomposition") from exc
