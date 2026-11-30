"""Reusable portfolio data preparation for analytics and AI tools."""

from __future__ import annotations

import re
from typing import Any

from motor.motor_asyncio import AsyncIOMotorCollection

from app.business_logic.concurrency import gather_in_threads_bounded
from app.business_logic.stock_data import get_stock_info
from app.market_data import get_market_data_service


_MARKET_TICKER_RE = re.compile(r"^[A-Z0-9\-_.]+\.(NS|BO)$")
_DEFAULT_GET_STOCK_INFO = get_stock_info


async def get_holdings_with_current_values(
    user_id: Any,
    holdings_collection: AsyncIOMotorCollection,
) -> list[dict]:
    """Load a user's holdings and attach current market values via MarketDataService."""
    holdings = []
    async for holding in holdings_collection.find({"userId": user_id}):
        holdings.append(holding)

    tickers = [str(holding.get("ticker", "")).strip().upper() for holding in holdings]
    market_tickers = [
        ticker
        for ticker in tickers
        if ticker.startswith("^") or _MARKET_TICKER_RE.fullmatch(ticker)
    ]

    if get_stock_info is not _DEFAULT_GET_STOCK_INFO:
        stock_infos = await gather_in_threads_bounded(
            market_tickers, get_stock_info, limit=5
        )
        stock_info_by_ticker = {
            ticker: info
            for ticker, info in zip(market_tickers, stock_infos)
            if isinstance(info, dict)
        }
    else:
        snapshots = await get_market_data_service().get_snapshots_batch(
            market_tickers, include_extended=False
        )
        stock_info_by_ticker = {
            ticker: {"currentPrice": snap.current_price}
            for ticker, snap in snapshots.items()
        }

    holdings_with_values = []
    for holding in holdings:
        buy_price = float(holding.get("buyPrice", 0) or 0)
        ticker = str(holding.get("ticker", "")).strip().upper()
        stock_info = stock_info_by_ticker.get(ticker, {})
        current_price = float((stock_info or {}).get("currentPrice") or buy_price)

        raw_quantity = holding.get("quantity", 0)
        try:
            quantity = int(float(raw_quantity))
        except (TypeError, ValueError):
            quantity = 0

        if quantity > 0 and current_price <= 0 and buy_price > 0:
            current_price = buy_price

        current_value = current_price * quantity
        if quantity > 0 and current_value <= 0 and buy_price > 0:
            current_value = buy_price * quantity
        holdings_with_values.append(
            {
                "ticker": holding.get("ticker", ""),
                "currentValue": current_value,
                "assetType": holding.get("assetType", "stock"),
            }
        )

    return holdings_with_values
