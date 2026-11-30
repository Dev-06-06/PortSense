"""IndianAPI backup fundamentals adapter communicating exclusively via SafeHTTPClient."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import FundamentalsSettings, get_settings
from app.fundamentals.bharatstock_adapter import _pick_first, _to_float, _to_pct_str
from app.infrastructure.outbound_http import SafeHTTPClient, get_safe_http_client
from app.market_data.nse_master import extract_nse_symbol


logger = logging.getLogger(__name__)


class IndianAPIError(RuntimeError):
    """Base error raised when the IndianAPI backup provider fails."""


class IndianAPINotConfiguredError(IndianAPIError):
    """Raised when INDIANAPI_KEY is not configured."""


class IndianAPIRateLimitError(IndianAPIError):
    """Raised when IndianAPI returns HTTP 429 rate-limit exceeded."""


class IndianAPIUpstreamError(IndianAPIError):
    """Raised when IndianAPI returns an unexpected HTTP or JSON error."""


class IndianAPIAdapter:
    """Async backup REST adapter normalizing IndianAPI responses to PortSense schemas."""

    provider_name = "indianapi"

    def __init__(
        self,
        *,
        settings: FundamentalsSettings | None = None,
        http_client: SafeHTTPClient | None = None,
    ) -> None:
        """Initialize the IndianAPI backup adapter with typed settings and SafeHTTPClient."""
        self._settings = settings or get_settings().fundamentals
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        """Return whether an IndianAPI key is available."""
        return bool(self._settings.indianapi_api_key)

    def _client(self) -> SafeHTTPClient:
        """Return the configured SafeHTTPClient instance."""
        return self._http_client or get_safe_http_client(
            timeout_seconds=self._settings.timeout_seconds
        )

    async def fetch_stock(self, ticker: str) -> dict[str, Any]:
        """Fetch raw company payload from GET /stock?name={symbol} via SafeHTTPClient."""
        api_key = self._settings.indianapi_api_key
        if not api_key:
            raise IndianAPINotConfiguredError("INDIANAPI_KEY is not configured")

        symbol = extract_nse_symbol(ticker)
        url = f"{self._settings.indianapi_base_url}/stock"
        resp = await self._client().get(
            url,
            params={"name": symbol},
            headers={
                "X-Api-Key": api_key,
                "Accept": "application/json",
            },
        )
        if resp.status_code == 429:
            raise IndianAPIRateLimitError("IndianAPI rate limit exceeded")
        if resp.status_code == 404:
            return {}
        if resp.status_code >= 400:
            raise IndianAPIUpstreamError(f"IndianAPI returned HTTP {resp.status_code}")

        try:
            payload = resp.json()
        except Exception as exc:
            raise IndianAPIUpstreamError("IndianAPI returned invalid JSON") from exc

        return payload if isinstance(payload, dict) else {}

    def normalize_stock_payload(self, ticker: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize an IndianAPI /stock JSON payload into profile, financials, shareholding, and actions."""
        if not payload:
            return {}

        symbol = extract_nse_symbol(ticker)
        profile = payload.get("companyProfile") if isinstance(payload.get("companyProfile"), dict) else {}
        metrics = payload.get("keyMetrics") if isinstance(payload.get("keyMetrics"), dict) else {}
        financials = payload.get("financials") if isinstance(payload.get("financials"), dict) else {}
        shareholding = payload.get("shareholding") if isinstance(payload.get("shareholding"), (dict, list)) else {}
        corp_data = payload.get("stockCorporateActionData") if isinstance(payload.get("stockCorporateActionData"), (dict, list)) else {}
        analyst = payload.get("analystView") if isinstance(payload.get("analystView"), dict) else {}

        # Extract shareholding breakdown whether list of categories or nested dict.
        promoter_pct = None
        fii_pct = None
        dii_pct = None
        mf_pct = None
        public_pct = None
        quarters: list[dict[str, Any]] = []
        if isinstance(shareholding, dict):
            promoter_pct = _to_float(_pick_first(shareholding, "promoter", "promoter_pct", "promoters"), digits=2)
            fii_pct = _to_float(_pick_first(shareholding, "fii", "fii_pct", "fiis", "fpi"), digits=2)
            dii_pct = _to_float(_pick_first(shareholding, "dii", "dii_pct", "diis"), digits=2)
            mf_pct = _to_float(_pick_first(shareholding, "mutualFunds", "mutual_funds", "mf"), digits=2)
            public_pct = _to_float(_pick_first(shareholding, "public", "public_pct", "retail"), digits=2)
        elif isinstance(shareholding, list):
            for entry in shareholding:
                if not isinstance(entry, dict):
                    continue
                cat = str(_pick_first(entry, "categoryName", "category", "name") or "").lower()
                cats = entry.get("categories") if isinstance(entry.get("categories"), list) else []
                val = _to_float(_pick_first(entry, "holding", "percentage", "value") or (cats[0].get("percentage") if cats and isinstance(cats[0], dict) else None), digits=2)
                if "promoter" in cat and promoter_pct is None:
                    promoter_pct = val
                elif ("fii" in cat or "fpi" in cat or "foreign" in cat) and fii_pct is None:
                    fii_pct = val
                elif "dii" in cat and dii_pct is None:
                    dii_pct = val
                elif "mutual" in cat and mf_pct is None:
                    mf_pct = val
                elif "public" in cat and public_pct is None:
                    public_pct = val
                quarters.append(entry)

        actions: list[dict[str, Any]] = []
        next_dividend_date: str | None = None
        next_dividend_amount: float | None = None
        raw_actions = corp_data if isinstance(corp_data, list) else (
            corp_data.get("dividend") or corp_data.get("actions") or []
        )
        if isinstance(raw_actions, list):
            for item in raw_actions:
                if not isinstance(item, dict):
                    continue
                action_type = str(_pick_first(item, "type", "actionType", "purpose") or "dividend").lower()
                ex_date = _pick_first(item, "exDate", "ex_date", "date")
                amount = _to_float(_pick_first(item, "value", "amount", "dividend"), digits=2)
                actions.append(
                    {
                        "action_type": action_type,
                        "ex_date": str(ex_date) if ex_date else None,
                        "record_date": str(_pick_first(item, "recordDate", "record_date") or "") or None,
                        "details": str(_pick_first(item, "remarks", "details", "purpose") or "").strip(),
                        "amount": amount,
                    }
                )
                if "dividend" in action_type and next_dividend_date is None and ex_date:
                    next_dividend_date = str(ex_date)
                    next_dividend_amount = amount

        quarterly = financials.get("quarterly") if isinstance(financials.get("quarterly"), list) else []
        annual = financials.get("annual") if isinstance(financials.get("annual"), list) else []
        balance_sheet = financials.get("balanceSheet") if isinstance(financials.get("balanceSheet"), list) else []
        cash_flow = financials.get("cashFlow") if isinstance(financials.get("cashFlow"), list) else []

        recommendation = str(
            _pick_first(analyst, "rating", "recommendation", "consensus")
            or payload.get("recosBar")
            or "N/A"
        )
        if isinstance(payload.get("recosBar"), dict):
            recommendation = str(payload["recosBar"].get("recommendation") or "N/A")

        return {
            "symbol": symbol,
            "ticker": f"{symbol}.NS",
            "profile": {
                "symbol": symbol,
                "ticker": f"{symbol}.NS",
                "company_name": str(payload.get("companyName") or symbol).strip(),
                "isin": _pick_first(profile, "isInId", "isin", "isinId") or payload.get("isin"),
                "sector": str(_pick_first(profile, "sector", "mgIndustry") or payload.get("industry") or "Unknown").strip() or "Unknown",
                "industry": str(payload.get("industry") or _pick_first(profile, "mgIndustry") or "Unknown").strip() or "Unknown",
                "description": _pick_first(profile, "companyDescription", "description"),
                "market_cap": _to_float(_pick_first(metrics, "marketCap", "market_cap")),
                "source": self.provider_name,
            },
            "financials": {
                "symbol": symbol,
                "ticker": f"{symbol}.NS",
                "market_cap": _to_float(_pick_first(metrics, "marketCap", "market_cap")),
                "pe_ratio": _to_float(_pick_first(metrics, "peRatio", "pe_ratio", "pe"), digits=2),
                "pb_ratio": _to_float(_pick_first(metrics, "pbRatio", "pb_ratio", "pb"), digits=2),
                "roe": _to_float(_pick_first(metrics, "roe"), digits=2),
                "roce": _to_float(_pick_first(metrics, "roce"), digits=2),
                "eps": _to_float(_pick_first(metrics, "eps"), digits=2),
                "debt_equity": _to_float(_pick_first(metrics, "debtToEquity", "debt_equity"), digits=2),
                "revenue_growth": _to_pct_str(_pick_first(metrics, "revenueGrowth", "revenue_growth")),
                "profit_margins": _to_pct_str(_pick_first(metrics, "profitMargins", "profit_margins", "netProfitMargin")),
                "dividend_yield": _to_float(_pick_first(metrics, "dividendYield", "dividend_yield"), digits=2),
                "recommendation": recommendation,
                "quarterly_results": quarterly,
                "annual_results": annual,
                "balance_sheet": balance_sheet,
                "cash_flow": cash_flow,
                "source": self.provider_name,
            },
            "shareholding": {
                "symbol": symbol,
                "ticker": f"{symbol}.NS",
                "promoter_pct": promoter_pct,
                "fii_pct": fii_pct,
                "dii_pct": dii_pct,
                "mutual_fund_pct": mf_pct,
                "public_pct": public_pct,
                "quarters": quarters,
                "source": self.provider_name,
            },
            "corporate_actions": {
                "symbol": symbol,
                "ticker": f"{symbol}.NS",
                "actions": actions,
                "next_dividend_date": next_dividend_date,
                "next_dividend_amount": next_dividend_amount,
                "next_earnings": None,
                "source": self.provider_name,
            },
        }
