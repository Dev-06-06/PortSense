"""BharatStock primary fundamentals adapter communicating exclusively via SafeHTTPClient."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import FundamentalsSettings, get_settings
from app.infrastructure.outbound_http import SafeHTTPClient, get_safe_http_client
from app.market_data.nse_master import extract_nse_symbol


logger = logging.getLogger(__name__)


class BharatStockError(RuntimeError):
    """Base error raised when BharatStock cannot fulfill a request."""


class BharatStockNotConfiguredError(BharatStockError):
    """Raised when BHARATSTOCK_API_KEY is not configured."""


class BharatStockRateLimitError(BharatStockError):
    """Raised when BharatStock returns HTTP 429 rate-limit exceeded."""


class BharatStockAuthError(BharatStockError):
    """Raised when BharatStock rejects the API key (HTTP 401/403)."""


class BharatStockUpstreamError(BharatStockError):
    """Raised when BharatStock returns an unexpected HTTP or payload error."""


def _pick_first(mapping: dict[str, Any], *keys: str) -> Any:
    """Return the first non-None value from mapping matching any of keys."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _to_float(value: Any, digits: int | None = None) -> float | None:
    """Safely convert a scalar value into float with optional rounding."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = value.strip().rstrip("%").replace(",", "")
        if not cleaned or cleaned.lower() in {"n/a", "na", "null", "none", "-"}:
            return None
        value = cleaned
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return round(num, digits) if digits is not None else num


def _to_pct_str(value: Any) -> str | None:
    """Normalize percentage or decimal growth/margin metrics into a 'XX.X%' display string."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"n/a", "na", "null", "none", "-"}:
            return None
        if text.endswith("%"):
            return text
        num = _to_float(text)
    else:
        num = _to_float(value)
    if num is None:
        return None
    if abs(num) <= 1.0 and not isinstance(value, str):
        num = num * 100.0
    return f"{round(num, 1)}%"


def _unwrap_data(payload: Any) -> Any:
    """Extract the inner data payload if wrapped in a standard {data: ...} envelope."""
    if isinstance(payload, dict) and "data" in payload and payload["data"] is not None:
        return payload["data"]
    return payload


class BharatStockAdapter:
    """Async REST adapter for BharatStock NSE profiles, financials, shareholding, and actions."""

    provider_name = "bharatstock"

    def __init__(
        self,
        *,
        settings: FundamentalsSettings | None = None,
        http_client: SafeHTTPClient | None = None,
    ) -> None:
        """Initialize the BharatStock adapter with typed settings and an SSRF-safe client."""
        self._settings = settings or get_settings().fundamentals
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        """Return whether a BharatStock API key is available."""
        return bool(self._settings.bharatstock_api_key)

    def _client(self) -> SafeHTTPClient:
        """Return the configured SafeHTTPClient instance."""
        return self._http_client or get_safe_http_client(
            timeout_seconds=self._settings.timeout_seconds
        )

    async def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        """Perform an authenticated GET request against BharatStock via SafeHTTPClient."""
        api_key = self._settings.bharatstock_api_key
        if not api_key:
            raise BharatStockNotConfiguredError("BHARATSTOCK_API_KEY is not configured")

        url = f"{self._settings.bharatstock_base_url}{path}"
        resp = await self._client().get(
            url,
            params=params,
            headers={
                "X-API-Key": api_key,
                "Accept": "application/json",
            },
        )
        if resp.status_code == 429:
            raise BharatStockRateLimitError("BharatStock rate limit exceeded")
        if resp.status_code in (401, 403):
            raise BharatStockAuthError("BharatStock authentication failed")
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise BharatStockUpstreamError(f"BharatStock returned HTTP {resp.status_code}")

        try:
            return resp.json()
        except Exception as exc:
            raise BharatStockUpstreamError("BharatStock returned invalid JSON") from exc

    async def fetch_stock_overview(self, ticker: str) -> dict[str, Any]:
        """Fetch normalized company profile and headline ratios from GET /v1/stocks/{symbol}."""
        symbol = extract_nse_symbol(ticker)
        raw = await self._get_json(f"/stocks/{symbol}")
        data = _unwrap_data(raw)
        if not isinstance(data, dict):
            return {}

        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        as_of = _pick_first(data, "as_of", "as_of_date", "updated_at", "date")
        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "company_name": str(
                _pick_first(data, "company_name", "companyName", "name") or symbol
            ).strip(),
            "isin": _pick_first(data, "isin", "isin_code", "isinNumber"),
            "sector": str(_pick_first(data, "sector", "broad_sector") or "Unknown").strip() or "Unknown",
            "industry": str(_pick_first(data, "industry", "sub_industry") or "Unknown").strip() or "Unknown",
            "description": _pick_first(data, "description", "about", "summary"),
            "market_cap": _to_float(_pick_first(data, "market_cap", "marketCap") or _pick_first(metrics, "market_cap", "marketCap")),
            "pe_ratio": _to_float(_pick_first(metrics, "pe_ratio", "pe", "trailing_pe") or _pick_first(data, "pe_ratio", "pe"), digits=2),
            "pb_ratio": _to_float(_pick_first(metrics, "pb_ratio", "pb", "price_to_book") or _pick_first(data, "pb_ratio", "pb"), digits=2),
            "roe": _to_float(_pick_first(metrics, "roe", "return_on_equity") or _pick_first(data, "roe"), digits=2),
            "roce": _to_float(_pick_first(metrics, "roce", "return_on_capital_employed") or _pick_first(data, "roce"), digits=2),
            "eps": _to_float(_pick_first(metrics, "eps", "trailing_eps") or _pick_first(data, "eps"), digits=2),
            "debt_equity": _to_float(_pick_first(metrics, "debt_equity", "debt_to_equity", "de_ratio") or _pick_first(data, "debt_equity", "debt_to_equity"), digits=2),
            "dividend_yield": _to_float(_pick_first(metrics, "dividend_yield", "div_yield") or _pick_first(data, "dividend_yield"), digits=2),
            "revenue_growth": _to_pct_str(_pick_first(metrics, "revenue_growth", "sales_growth") or _pick_first(data, "revenue_growth")),
            "profit_margins": _to_pct_str(_pick_first(metrics, "profit_margins", "net_profit_margin", "pat_margin") or _pick_first(data, "profit_margins")),
            "recommendation": str(_pick_first(metrics, "recommendation", "analyst_rating") or _pick_first(data, "recommendation") or "N/A"),
            "as_of": str(as_of) if as_of else None,
            "source": self.provider_name,
        }

    async def fetch_financials(self, ticker: str) -> dict[str, Any]:
        """Fetch quarterly/annual financial statements and ratios from GET /v1/stocks/{symbol}/financials."""
        symbol = extract_nse_symbol(ticker)
        raw = await self._get_json(f"/stocks/{symbol}/financials")
        data = _unwrap_data(raw)
        if not isinstance(data, dict):
            return {}

        ratios = data.get("ratios") if isinstance(data.get("ratios"), dict) else {}
        quarterly = data.get("quarterly") or data.get("quarterly_results") or []
        annual = data.get("annual") or data.get("annual_results") or []
        balance_sheet = data.get("balance_sheet") or data.get("balanceSheet") or []
        cash_flow = data.get("cash_flow") or data.get("cashFlow") or []

        # BharatStock may return flat statement lists with a period_type field.
        statements = data.get("statements")
        if isinstance(statements, list):
            for item in statements:
                if not isinstance(item, dict):
                    continue
                ptype = str(item.get("period_type", "")).lower()
                if ptype == "quarterly":
                    quarterly.append(item)
                elif ptype == "annual":
                    annual.append(item)

        as_of = _pick_first(data, "as_of", "as_of_date", "period_ending")
        if not as_of and isinstance(quarterly, list) and quarterly:
            as_of = _pick_first(quarterly[0], "period_ending", "as_of", "date")
        if not as_of and isinstance(annual, list) and annual:
            as_of = _pick_first(annual[0], "period_ending", "as_of", "date")

        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "pe_ratio": _to_float(_pick_first(ratios, "pe_ratio", "pe"), digits=2),
            "pb_ratio": _to_float(_pick_first(ratios, "pb_ratio", "pb"), digits=2),
            "roe": _to_float(_pick_first(ratios, "roe"), digits=2),
            "roce": _to_float(_pick_first(ratios, "roce"), digits=2),
            "eps": _to_float(_pick_first(ratios, "eps"), digits=2),
            "debt_equity": _to_float(_pick_first(ratios, "debt_equity", "debt_to_equity"), digits=2),
            "revenue_growth": _to_pct_str(_pick_first(ratios, "revenue_growth", "sales_growth") or data.get("revenue_growth")),
            "profit_margins": _to_pct_str(_pick_first(ratios, "profit_margins", "net_profit_margin") or data.get("profit_margins")),
            "quarterly_results": quarterly if isinstance(quarterly, list) else [],
            "annual_results": annual if isinstance(annual, list) else [],
            "balance_sheet": balance_sheet if isinstance(balance_sheet, list) else [],
            "cash_flow": cash_flow if isinstance(cash_flow, list) else [],
            "as_of": str(as_of) if as_of else None,
            "source": self.provider_name,
        }

    async def fetch_shareholding(self, ticker: str) -> dict[str, Any]:
        """Fetch promoter, FII, DII, mutual fund, and public shareholding from GET /v1/stocks/{symbol}/shareholding."""
        symbol = extract_nse_symbol(ticker)
        raw = await self._get_json(f"/stocks/{symbol}/shareholding")
        data = _unwrap_data(raw)
        if not data:
            return {}

        quarters: list[dict[str, Any]] = []
        latest: dict[str, Any] = {}
        if isinstance(data, list):
            quarters = [q for q in data if isinstance(q, dict)]
            latest = quarters[0] if quarters else {}
        elif isinstance(data, dict):
            raw_quarters = data.get("quarters") or data.get("history") or data.get("records")
            if isinstance(raw_quarters, list):
                quarters = [q for q in raw_quarters if isinstance(q, dict)]
            latest = data.get("latest") if isinstance(data.get("latest"), dict) else (quarters[0] if quarters else data)

        public_block = latest.get("public_breakdown") if isinstance(latest.get("public_breakdown"), dict) else {}
        as_of = _pick_first(latest, "as_of_date", "as_of", "quarter_end", "date")
        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "promoter_pct": _to_float(_pick_first(latest, "promoter", "promoter_pct", "promoters"), digits=2),
            "fii_pct": _to_float(_pick_first(latest, "fii", "fii_pct", "fiis") or _pick_first(public_block, "fii", "fii_pct"), digits=2),
            "dii_pct": _to_float(_pick_first(latest, "dii", "dii_pct", "diis") or _pick_first(public_block, "dii", "dii_pct"), digits=2),
            "mutual_fund_pct": _to_float(_pick_first(latest, "mutual_funds", "mutual_fund_pct", "mf") or _pick_first(public_block, "mutual_funds", "mf"), digits=2),
            "public_pct": _to_float(_pick_first(latest, "public", "public_pct", "retail"), digits=2),
            "quarters": quarters,
            "as_of": str(as_of) if as_of else None,
            "source": self.provider_name,
        }

    async def fetch_corporate_actions(self, ticker: str) -> dict[str, Any]:
        """Fetch dividend, split, bonus, rights, and buyback actions from GET /v1/stocks/{symbol}/corporate-actions."""
        symbol = extract_nse_symbol(ticker)
        raw = await self._get_json(f"/stocks/{symbol}/corporate-actions")
        data = _unwrap_data(raw)
        if not data:
            return {}

        raw_actions = data if isinstance(data, list) else (data.get("actions") or data.get("corporate_actions") or [])
        actions: list[dict[str, Any]] = []
        next_dividend_date: str | None = None
        next_dividend_amount: float | None = None

        for item in raw_actions:
            if not isinstance(item, dict):
                continue
            action_type = str(_pick_first(item, "action_type", "type", "purpose") or "other").strip().lower()
            ex_date = _pick_first(item, "ex_date", "exDate")
            record_date = _pick_first(item, "record_date", "recordDate")
            details = str(_pick_first(item, "details", "purpose", "description") or "").strip()
            amount = _to_float(_pick_first(item, "amount", "dividend_amount", "cash_amount"), digits=2)
            actions.append(
                {
                    "action_type": action_type,
                    "ex_date": str(ex_date) if ex_date else None,
                    "record_date": str(record_date) if record_date else None,
                    "details": details,
                    "amount": amount,
                }
            )
            if "dividend" in action_type and next_dividend_date is None and ex_date:
                next_dividend_date = str(ex_date)
                next_dividend_amount = amount

        as_of = actions[0]["ex_date"] if actions and actions[0].get("ex_date") else None
        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "actions": actions,
            "next_dividend_date": next_dividend_date,
            "next_dividend_amount": next_dividend_amount,
            "next_earnings": data.get("next_earnings") if isinstance(data, dict) else None,
            "as_of": as_of,
            "source": self.provider_name,
        }

    async def fetch_stock_mf_holdings(self, ticker: str) -> dict[str, Any]:
        """Fetch mutual fund scheme holdings for an NSE stock from GET /v1/stocks/{symbol}/mf-holdings."""
        symbol = extract_nse_symbol(ticker)
        raw = await self._get_json(f"/stocks/{symbol}/mf-holdings")
        data = _unwrap_data(raw)
        if not isinstance(data, dict):
            return {}

        holdings = data.get("holdings") or data.get("schemes") or []
        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "total_schemes": data.get("total_schemes") or (len(holdings) if isinstance(holdings, list) else None),
            "total_fund_houses": data.get("total_fund_houses"),
            "total_value_cr": _to_float(data.get("total_value_cr"), digits=2),
            "holdings": holdings if isinstance(holdings, list) else [],
            "as_of": str(_pick_first(data, "as_of", "as_of_date") or "") or None,
            "source": self.provider_name,
        }

    async def fetch_mf_nav(self, scheme_code: str) -> dict[str, Any] | None:
        """Fetch mutual fund scheme NAV from BharatStock when configured and supported."""
        raw = await self._get_json(f"/mutual-funds/{scheme_code}")
        data = _unwrap_data(raw)
        if not isinstance(data, dict):
            return None
        current_nav = _to_float(_pick_first(data, "nav", "current_nav", "currentNav"))
        if current_nav is None or current_nav <= 0:
            return None
        previous_nav = _to_float(_pick_first(data, "previous_nav", "previousNav")) or current_nav
        return {
            "currentNav": current_nav,
            "previousNav": previous_nav,
            "schemeName": str(_pick_first(data, "scheme_name", "schemeName", "name") or scheme_code),
            "as_of": str(_pick_first(data, "nav_date", "as_of", "date") or "") or None,
            "source": self.provider_name,
        }
