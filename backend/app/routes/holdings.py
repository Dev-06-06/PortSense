import asyncio
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from motor.motor_asyncio import AsyncIOMotorCollection
from pymongo.errors import DuplicateKeyError

from app.database.dependencies import get_holdings_collection
from app.auth.verify_token import get_current_user
from app.infrastructure.observability.audit import emit_audit_event
from app.market_data import get_market_data_service
from app.market_data.yfinance_adapter import YFinanceAdapter
from app.schemas.holding import HoldingCreate, HoldingUpdate
from app.business_logic.cache import invalidate_user
from app.business_logic.concurrency import gather_in_threads_bounded
from app.business_logic.stock_data import get_stock_info
from app.business_logic.mutual_funds import search_mf_schemes


router = APIRouter(tags=["holdings"])
_DEFAULT_GET_STOCK_INFO = get_stock_info


@router.get("/mf-search")
async def search_mutual_funds(
    q: str,
    current_user: dict = Depends(get_current_user),
):
    """Search mutual fund schemes by name via MFAPI."""
    if not q or len(q.strip()) < 2:
        return []
    results = await search_mf_schemes(q.strip())
    return results


@router.get("/mf-nav/{scheme_code}")
async def get_mf_nav_detail(
    scheme_code: str,
    current_user: dict = Depends(get_current_user),
):
    """Fetch mutual fund metadata and trailing returns for a valid numeric scheme code."""
    import re
    from app.infrastructure.outbound_http import get_safe_http_client

    _ = current_user
    normalized_code = str(scheme_code or "").strip()
    if not re.fullmatch(r"[0-9]{1,12}", normalized_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid mutual fund scheme code",
        )

    try:
        client = get_safe_http_client()
        resp = await client.get(f"https://api.mfapi.in/mf/{normalized_code}")
        resp.raise_for_status()
        data = resp.json()

        nav_data = data.get("data", [])
        scheme_name = data.get("meta", {}).get("scheme_name", normalized_code)
        fund_house = data.get("meta", {}).get("fund_house", "")
        scheme_category = data.get("meta", {}).get("scheme_category", "")
        scheme_type = data.get("meta", {}).get("scheme_type", "")

        # Compute returns from NAV history
        returns = {}
        periods = {"1W": 7, "1M": 30, "3M": 90, "1Y": 365}
        if nav_data:
            current_nav = float(nav_data[0]["nav"])
            for label, days in periods.items():
                if len(nav_data) > days:
                    past_nav = float(nav_data[days]["nav"])
                    if past_nav > 0:
                        returns[label] = round(
                            ((current_nav - past_nav) / past_nav) * 100, 2
                        )

        return {
            "schemeName": scheme_name,
            "fundHouse": fund_house,
            "schemeCategory": scheme_category,
            "schemeType": scheme_type,
            "currentNav": float(nav_data[0]["nav"]) if nav_data else 0,
            "navHistory": nav_data[:30],  # Last 30 days
            "returns": returns,
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch mutual fund data",
        ) from exc


def _normalize_ticker(ticker: str) -> str:
    """Normalize an equity ticker to uppercase NSE .NS suffix."""
    normalized = ticker.strip().upper()
    if not normalized.endswith(".NS"):
        normalized = f"{normalized}.NS"
    return normalized


def _ticker_exists(ticker: str) -> bool:
    """Synchronously check whether a ticker has recent OHLCV bars via YFinanceAdapter."""
    try:
        hist = YFinanceAdapter().fetch_price_history(ticker, period="5D", interval="1d")
        return bool(hist.get("bars"))
    except Exception:
        return False


_DEFAULT_TICKER_EXISTS = _ticker_exists


def _serialize_holding(holding: dict) -> dict:
    buy_date = holding.get("buyDate")
    if isinstance(buy_date, datetime):
        buy_date_value = buy_date.date().isoformat()
    elif hasattr(buy_date, "isoformat"):
        buy_date_value = buy_date.isoformat()
    else:
        buy_date_value = str(buy_date) if buy_date is not None else None

    created_at = holding.get("createdAt")
    if isinstance(created_at, datetime):
        created_at_value = created_at
    else:
        created_at_value = datetime.now(timezone.utc)

    return {
        "id": str(holding.get("_id")),
        "userId": str(holding.get("userId")),
        "ticker": holding.get("ticker", ""),
        "buyDate": buy_date_value,
        "buyPrice": float(holding.get("buyPrice", 0)),
        "quantity": int(holding.get("quantity", 0)),
        "assetType": holding.get("assetType", "stock"),
        "fdRate": holding.get("fdRate"),
        "fdMaturityDate": holding.get("fdMaturityDate"),
        "schemeName": holding.get("schemeName"),
        "createdAt": created_at_value,
    }


async def _build_enriched_holdings(
    current_user: dict,
    holdings_collection: AsyncIOMotorCollection,
) -> list[dict]:
    from app.business_logic.mutual_funds import get_mf_nav, _compute_fd_value

    raw_holdings = []
    async for holding in holdings_collection.find({"userId": current_user.get("_id")}):
        raw_holdings.append(holding)

    if not raw_holdings:
        return []

    # Separate by asset type.
    # Older records may be missing the assetType field entirely, so we infer it:
    #   - purely-numeric ticker (e.g. "120503") → mutual_fund
    #   - fdRate field present                  → fd
    #   - schemeName field present              → mutual_fund
    #   - everything else                       → stock
    def _infer_type(h: dict) -> str:
        explicit = h.get("assetType")
        if explicit:
            return explicit
        ticker = str(h.get("ticker", ""))
        if ticker.isdigit():
            return "mutual_fund"
        if h.get("fdRate") is not None:
            return "fd"
        if h.get("schemeName"):
            return "mutual_fund"
        return "stock"

    # Normalize missing assetType on older records, then split stock vs non-stock.
    # Keep the split criteria explicit so only stocks are passed to market pricing.
    for holding in raw_holdings:
        if not holding.get("assetType"):
            holding["assetType"] = _infer_type(holding)

    stock_holdings = [
        h for h in raw_holdings
        if str(h.get("assetType", "stock")).lower() == "stock"
    ]
    non_stock_holdings = [
        h for h in raw_holdings
        if str(h.get("assetType", "stock")).lower() != "stock"
    ]

    mf_holdings = [
        h for h in non_stock_holdings
        if str(h.get("assetType", "")).lower() == "mutual_fund"
    ]

    # Fetch stock prices via MarketDataService (unless get_stock_info was mocked in tests)
    stock_tickers = [h.get("ticker", "") for h in stock_holdings]
    if get_stock_info is not _DEFAULT_GET_STOCK_INFO:
        stock_infos = (
            await gather_in_threads_bounded(stock_tickers, get_stock_info, limit=5)
            if stock_tickers
            else []
        )
    else:
        snapshots = (
            await get_market_data_service().get_snapshots_batch(stock_tickers, include_extended=False)
            if stock_tickers
            else {}
        )
        stock_infos = [
            {
                "currentPrice": (snapshots[t].current_price if t in snapshots and snapshots[t].current_price is not None else 0.0),
                "previousClose": (snapshots[t].previous_close if t in snapshots and snapshots[t].previous_close is not None else 0.0),
                "source": snapshots[t].source if t in snapshots else "yfinance",
                "as_of": snapshots[t].as_of if t in snapshots else None,
                "fetched_at": snapshots[t].fetched_at if t in snapshots else None,
                "freshness": snapshots[t].freshness if t in snapshots else "unavailable",
            }
            for t in stock_tickers
        ]

    # Fetch MF NAVs in parallel
    mf_navs = await asyncio.gather(
        *[get_mf_nav(str(h.get("ticker", ""))) for h in mf_holdings]
    ) if mf_holdings else []

    enriched_by_id = {}

    # Process stocks
    for holding, stock_info in zip(stock_holdings, stock_infos):
        current_price = float(stock_info.get("currentPrice", 0.0))
        previous_close = float(stock_info.get("previousClose", 0.0))
        quantity = float(holding.get("quantity", 0))
        buy_price = float(holding.get("buyPrice", 0.0))

        current_value = current_price * quantity
        invested = buy_price * quantity
        pnl = current_value - invested
        pnl_percent = (pnl / invested * 100.0) if invested else 0.0
        day_change = (current_price - previous_close) * quantity

        serialized = _serialize_holding(holding)
        serialized.update({
            "currentPrice": current_price,
            "currentValue": current_value,
            "invested": invested,
            "pnl": pnl,
            "pnlPercent": pnl_percent,
            "dayChange": day_change,
            "assetType": "stock",
            "source": stock_info.get("source", "yfinance"),
            "as_of": stock_info.get("as_of"),
            "fetched_at": stock_info.get("fetched_at"),
            "freshness": stock_info.get("freshness", "delayed"),
        })
        enriched_by_id[str(holding.get("_id"))] = serialized

    mf_nav_map = {
        str(holding.get("_id")): nav_data
        for holding, nav_data in zip(mf_holdings, mf_navs)
    }

    # Process non-stocks with existing MF/FD pricing logic.
    for holding in non_stock_holdings:
        asset_type = str(holding.get("assetType", "")).lower()

        if asset_type == "mutual_fund":
            nav_data = mf_nav_map.get(str(holding.get("_id")), {})
            current_nav = float(nav_data.get("currentNav", 0.0))
            previous_nav = float(nav_data.get("previousNav", current_nav))
            quantity = float(holding.get("quantity", 0))
            buy_nav = float(holding.get("buyPrice", 0.0))

            current_value = current_nav * quantity
            invested = buy_nav * quantity
            pnl = current_value - invested
            pnl_percent = (pnl / invested * 100.0) if invested else 0.0
            day_change = (current_nav - previous_nav) * quantity

            serialized = _serialize_holding(holding)
            serialized.update({
                "currentPrice": current_nav,
                "currentValue": current_value,
                "invested": invested,
                "pnl": pnl,
                "pnlPercent": pnl_percent,
                "dayChange": day_change,
                "assetType": "mutual_fund",
                "schemeName": nav_data.get("schemeName") or holding.get("schemeName", ""),
            })
            enriched_by_id[str(holding.get("_id"))] = serialized
            continue

        if asset_type == "fd":
            buy_price = float(holding.get("buyPrice", 0.0))  # principal
            fd_rate = float(holding.get("fdRate", 7.0))
            buy_date = holding.get("buyDate")
            buy_date_str = buy_date.isoformat() if hasattr(buy_date, "isoformat") else str(buy_date)

            current_value = _compute_fd_value(buy_price, fd_rate, buy_date_str)
            invested = buy_price
            pnl = current_value - invested
            pnl_percent = (pnl / invested * 100.0) if invested else 0.0

            serialized = _serialize_holding(holding)
            serialized.update({
                "currentPrice": current_value,  # FD has no unit price - use total value
                "currentValue": current_value,
                "invested": invested,
                "pnl": pnl,
                "pnlPercent": pnl_percent,
                "dayChange": 0.0,  # FDs don't have day change
                "assetType": "fd",
                "fdRate": fd_rate,
            })
            enriched_by_id[str(holding.get("_id"))] = serialized
            continue

    # Preserve original order from database fetch.
    holdings = [
        enriched_by_id[str(holding.get("_id"))]
        for holding in raw_holdings
        if str(holding.get("_id")) in enriched_by_id
    ]

    return holdings


@router.get("/summary")
async def get_holdings_summary(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    holdings = await _build_enriched_holdings(current_user, holdings_collection)

    total_invested = sum(float(holding.get("invested", 0.0)) for holding in holdings)
    total_current_value = sum(float(holding.get("currentValue", 0.0)) for holding in holdings)
    total_pnl = total_current_value - total_invested
    total_pnl_percent = (total_pnl / total_invested * 100.0) if total_invested > 0 else 0.0

    top_gainer = None
    top_loser = None
    if holdings:
        gainer = max(holdings, key=lambda item: float(item.get("pnlPercent", 0.0)))
        loser = min(holdings, key=lambda item: float(item.get("pnlPercent", 0.0)))
        top_gainer = {
            "ticker": gainer.get("ticker", ""),
            "pnlPercent": float(gainer.get("pnlPercent", 0.0)),
        }
        top_loser = {
            "ticker": loser.get("ticker", ""),
            "pnlPercent": float(loser.get("pnlPercent", 0.0)),
        }

    return {
        "totalInvested": total_invested,
        "totalCurrentValue": total_current_value,
        "totalPnl": total_pnl,
        "totalPnlPercent": total_pnl_percent,
        "topGainer": top_gainer,
        "topLoser": top_loser,
        "holdingCount": len(holdings),
    }


@router.get("/since")
async def get_holdings_since(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    from datetime import date, datetime

    user_id = current_user.get("_id")
    holdings = []
    async for h in holdings_collection.find({"userId": user_id}):
        holdings.append(h)

    if not holdings:
        return {
            "earliestBuyDate": None,
            "totalDaysInvested": 0,
            "longestHeldTicker": None,
            "longestHeldDays": 0,
            "totalHoldings": 0,
        }

    today = date.today()

    def to_date(val):
        try:
            if isinstance(val, datetime):
                return val.date()
            if isinstance(val, date):
                return val
            return datetime.strptime(str(val)[:10], "%Y-%m-%d").date()
        except Exception:
            return None

    dated = []
    for h in holdings:
        d = to_date(h.get("buyDate"))
        if d:
            ticker = str(h.get("schemeName") or h.get("ticker") or "Unknown")
            days = (today - d).days
            dated.append({"ticker": ticker, "buyDate": d, "days": days})

    if not dated:
        return {
            "earliestBuyDate": None,
            "totalDaysInvested": 0,
            "longestHeldTicker": None,
            "longestHeldDays": 0,
            "totalHoldings": len(holdings),
        }

    earliest = min(dated, key=lambda x: x["buyDate"])
    longest = max(dated, key=lambda x: x["days"])

    return {
        "earliestBuyDate": earliest["buyDate"].isoformat(),
        "totalDaysInvested": (today - earliest["buyDate"]).days,
        "longestHeldTicker": longest["ticker"].replace(".NS", ""),
        "longestHeldDays": longest["days"],
        "totalHoldings": len(holdings),
    }


@router.get("/dashboard")
async def get_dashboard(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    holdings = await _build_enriched_holdings(current_user, holdings_collection)

    total_invested = sum(float(h.get("invested", 0.0)) for h in holdings)
    total_current_value = sum(float(h.get("currentValue", 0.0)) for h in holdings)
    total_pnl = total_current_value - total_invested
    total_pnl_percent = (total_pnl / total_invested * 100.0) if total_invested > 0 else 0.0

    top_gainer = None
    top_loser = None
    if holdings:
        gainer = max(holdings, key=lambda h: float(h.get("pnlPercent", 0.0)))
        loser = min(holdings, key=lambda h: float(h.get("pnlPercent", 0.0)))
        top_gainer = {"ticker": gainer.get("ticker"), "pnlPercent": float(gainer.get("pnlPercent", 0.0))}
        top_loser = {"ticker": loser.get("ticker"), "pnlPercent": float(loser.get("pnlPercent", 0.0))}

    return {
        "holdings": holdings,
        "summary": {
            "totalInvested": total_invested,
            "totalCurrentValue": total_current_value,
            "totalPnl": total_pnl,
            "totalPnlPercent": total_pnl_percent,
            "topGainer": top_gainer,
            "topLoser": top_loser,
            "holdingCount": len(holdings),
        },
    }


@router.get("")
@router.get("/", include_in_schema=False)
async def get_holdings(
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    return await _build_enriched_holdings(current_user, holdings_collection)


@router.post("")
@router.post("/", include_in_schema=False)
async def create_holding(
    payload: HoldingCreate,
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    asset_type = payload.assetType or "stock"

    if asset_type == "stock":
        ticker = _normalize_ticker(payload.ticker)
        exists = (
            await asyncio.to_thread(_ticker_exists, ticker)
            if _ticker_exists is not _DEFAULT_TICKER_EXISTS
            else await get_market_data_service().ticker_exists(ticker)
        )
        if not exists:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid NSE ticker",
            )
    elif asset_type == "mutual_fund":
        ticker = str(payload.ticker).strip()
        # Validate scheme code exists on MFAPI
        from app.business_logic.mutual_funds import get_mf_nav
        nav = await get_mf_nav(ticker)
        if nav.get("currentNav", 0) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid MF scheme code. Check MFAPI for valid codes.",
            )
    elif asset_type == "fd":
        ticker = str(payload.ticker).strip().upper()
        if not ticker:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FD name/bank cannot be empty",
            )
        if not payload.fdRate or payload.fdRate <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FD rate must be greater than 0",
            )
    else:
        ticker = payload.ticker.strip()

    new_holding = {
        "userId": current_user.get("_id"),
        "ticker": ticker,
        "buyDate": datetime.combine(payload.buyDate, datetime.min.time()),
        "buyPrice": payload.buyPrice,
        "quantity": float(payload.quantity),
        "assetType": asset_type,
        "createdAt": datetime.now(timezone.utc),
    }

    if asset_type == "mutual_fund" and payload.schemeName:
        new_holding["schemeName"] = payload.schemeName
    if asset_type == "fd":
        new_holding["fdRate"] = payload.fdRate
        if payload.fdMaturityDate:
            new_holding["fdMaturityDate"] = datetime.combine(
                payload.fdMaturityDate, datetime.min.time()
            )

    try:
        insert_result = await holdings_collection.insert_one(new_holding)
    except DuplicateKeyError:
        # For FDs, allow duplicates (same bank, different FDs)
        # Remove unique constraint workaround: insert with no duplicate check for FD
        if asset_type == "fd":
            insert_result = await holdings_collection.insert_one(new_holding)
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Holding already exists for this ticker",
            )

    inserted_holding = await holdings_collection.find_one({"_id": insert_result.inserted_id})
    invalidate_user(str(current_user.get("_id")))
    return _serialize_holding(inserted_holding)


@router.put("/{holding_id}")
async def update_holding(
    holding_id: str,
    data: HoldingUpdate,
    request: Request,
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Update a user-owned holding after enforcing tenant ownership."""
    try:
        object_id = ObjectId(holding_id)
    except InvalidId as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid holding id",
        ) from exc

    update_fields: dict[str, object] = {}
    if "buyPrice" in data.model_fields_set and data.buyPrice is not None:
        update_fields["buyPrice"] = float(data.buyPrice)
    if "quantity" in data.model_fields_set and data.quantity is not None:
        update_fields["quantity"] = float(data.quantity)
    if "buyDate" in data.model_fields_set and data.buyDate is not None:
        update_fields["buyDate"] = datetime.combine(data.buyDate, datetime.min.time())
    if "fdRate" in data.model_fields_set and data.fdRate is not None:
        update_fields["fdRate"] = float(data.fdRate)
    if "fdMaturityDate" in data.model_fields_set and data.fdMaturityDate is not None:
        update_fields["fdMaturityDate"] = datetime.combine(
            data.fdMaturityDate, datetime.min.time()
        )
    if "mfCategory" in data.model_fields_set and data.mfCategory is not None:
        update_fields["mfCategory"] = data.mfCategory
    if "schemeName" in data.model_fields_set and data.schemeName is not None:
        scheme_name = data.schemeName.strip()
        if scheme_name:
            update_fields["schemeName"] = scheme_name

    if not update_fields:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields provided to update",
        )

    result = await holdings_collection.update_one(
        {
            "_id": object_id,
            "userId": current_user.get("_id"),
        },
        {"$set": update_fields},
    )

    if result.matched_count == 0:
        emit_audit_event(
            "ownership.denied",
            outcome="denied",
            actor_user_id=str(current_user.get("_id")),
            target_type="holding",
            target_id=holding_id,
            reason="holding_not_found_or_not_owned",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Holding not found",
        )

    invalidate_user(str(current_user.get("_id")))
    return {"message": "Updated"}


@router.delete("/{holding_id}")
async def delete_holding(
    holding_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Delete a user-owned holding and audit any ownership denial."""

    try:
        object_id = ObjectId(holding_id)
    except InvalidId as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid holding id",
        ) from exc

    existing_holding = await holdings_collection.find_one({"_id": object_id})
    if existing_holding is None or existing_holding.get("userId") != current_user.get("_id"):
        emit_audit_event(
            "ownership.denied",
            outcome="denied",
            actor_user_id=str(current_user.get("_id")),
            target_type="holding",
            target_id=holding_id,
            reason="holding_access_denied",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this holding",
        )

    await holdings_collection.delete_one(
        {"_id": object_id, "userId": current_user.get("_id")}
    )
    invalidate_user(str(current_user.get("_id")))
    return {"message": "Holding deleted"}
