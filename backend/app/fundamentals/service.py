"""FundamentalsService coordinating BharatStock primary, IndianAPI backup, and MongoDB caching."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
import logging
import threading
from typing import Any

from app.core.config import FundamentalsSettings, get_settings
from app.fundamentals.bharatstock_adapter import BharatStockAdapter, _to_float, _to_pct_str
from app.fundamentals.indianapi_adapter import IndianAPIAdapter
from app.fundamentals.schemas import (
    CompanyProfileData,
    CorporateActionsData,
    FinancialRatiosAndStatements,
    ShareholdingPatternData,
    StockFundamentalsBundle,
    StockMFHoldingsData,
)
from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_COMPANIES,
    COLLECTION_CORPORATE_ACTIONS,
    COLLECTION_FINANCIALS,
    COLLECTION_SHAREHOLDING,
    MongoCacheRepository,
    get_cache_repository,
    utc_now,
)
from app.market_data.nse_master import (
    NSEMasterService,
    extract_nse_symbol,
    get_nse_master_service,
    normalize_nse_ticker,
)
from app.market_data.yfinance_adapter import YFinanceAdapter


logger = logging.getLogger(__name__)


def _extract_calendar_value(calendar: Any, keys: list[str]) -> Any:
    """Safely look up a key in yfinance's dict or DataFrame calendar object."""
    if calendar is None:
        return None
    lowered_keys = {key.lower() for key in keys}
    if isinstance(calendar, dict):
        for key, value in calendar.items():
            if str(key).strip().lower() in lowered_keys:
                return value
    try:
        index = getattr(calendar, "index", None)
        if index is not None:
            for idx in index:
                if str(idx).strip().lower() in lowered_keys:
                    row = calendar.loc[idx]
                    return row.iloc[0] if hasattr(row, "iloc") else row
    except Exception:
        pass
    return None


def _format_calendar_date(value: Any) -> str | None:
    """Convert date/datetime/Timestamp values from calendars into ISO date strings."""
    if value is None:
        return None
    if isinstance(value, list):
        value = value[0] if value else None
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "to_pydatetime"):
        try:
            return value.to_pydatetime().date().isoformat()
        except Exception:
            pass
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    text = str(value).strip()
    return text or None


def _is_missing_metric(value: Any) -> bool:
    """Return whether a normalized fundamental metric is absent or placeholder."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"", "n/a", "na", "unknown", "none"}
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _merge_missing(target: dict[str, Any], backup: dict[str, Any], keys: tuple[str, ...]) -> bool:
    """Fill missing fields in target from backup and return whether any field was filled."""
    used_backup = False
    for key in keys:
        if _is_missing_metric(target.get(key)) and not _is_missing_metric(backup.get(key)):
            target[key] = backup[key]
            used_backup = True
    return used_backup


class FundamentalsService:
    """Heavy MongoDB-cached NSE fundamentals service with BharatStock primary and IndianAPI backup."""

    def __init__(
        self,
        *,
        settings: FundamentalsSettings | None = None,
        cache_repo: MongoCacheRepository | None = None,
        bharatstock: BharatStockAdapter | None = None,
        indianapi: IndianAPIAdapter | None = None,
        yfinance_adapter: YFinanceAdapter | None = None,
        nse_master: NSEMasterService | None = None,
    ) -> None:
        """Initialize FundamentalsService with primary, backup, fallback, and cache dependencies."""
        self._settings = settings or get_settings().fundamentals
        self._cache = cache_repo or get_cache_repository()
        self._bharatstock = bharatstock or BharatStockAdapter(settings=self._settings)
        self._indianapi = indianapi or IndianAPIAdapter(settings=self._settings)
        self._yfinance = yfinance_adapter or YFinanceAdapter()
        self._nse_master = nse_master or get_nse_master_service()
        self._locks: dict[str, asyncio.Lock] = {}
        self._locks_guard = threading.Lock()
        self._indianapi_inflight: dict[str, dict[str, Any]] = {}

    def _get_lock(self, key: str) -> asyncio.Lock:
        """Return a per-key asyncio Lock to avoid duplicate upstream provider calls."""
        with self._locks_guard:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
            return self._locks[key]

    async def _fetch_indianapi_normalized(self, ticker: str) -> dict[str, Any]:
        """Fetch and normalize IndianAPI backup payload once when needed for a ticker."""
        if not self._indianapi.is_configured:
            return {}
        try:
            raw = await self._indianapi.fetch_stock(ticker)
            return self._indianapi.normalize_stock_payload(ticker, raw)
        except Exception as exc:
            logger.warning("IndianAPI backup failed for %s: %s", ticker, type(exc).__name__)
            return {}

    async def _fetch_yfinance_supplement(self, ticker: str) -> dict[str, Any]:
        """Fetch supplemental yfinance profile, ratios, and calendar dates when enabled."""
        if not self._settings.yfinance_fallback_enabled:
            return {}
        try:
            raw = await asyncio.to_thread(self._yfinance.fetch_supplemental_info, ticker)
        except Exception:
            return {}
        info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
        calendar = raw.get("calendar")
        if not info and calendar is None:
            return {}

        raw_de = _to_float(info.get("debtToEquity"))
        debt_equity = round(raw_de / 100.0, 2) if raw_de is not None else None
        analyst = info.get("recommendationKey") or info.get("averageAnalystRating")
        recommendation = str(analyst).replace("-", " ").title() if analyst else "N/A"
        next_div_date = _format_calendar_date(
            _extract_calendar_value(
                calendar, ["Dividend Date", "Ex-Dividend Date", "Next Dividend Date"]
            )
        )
        next_div_amt = _to_float(
            _extract_calendar_value(calendar, ["Dividend", "Dividend Value", "Dividend Amount"]),
            digits=2,
        )
        if next_div_amt is None:
            next_div_amt = _to_float(info.get("dividendRate"), digits=2)
        next_earnings = _format_calendar_date(
            _extract_calendar_value(calendar, ["Earnings Date", "Next Earnings Date"])
        )
        return {
            "company_name": str(info.get("longName") or info.get("shortName") or "").strip() or None,
            "sector": str(info.get("sector") or "").strip() or None,
            "industry": str(info.get("industry") or "").strip() or None,
            "description": str(info.get("longBusinessSummary") or "").strip() or None,
            "market_cap": _to_float(info.get("marketCap")),
            "pe_ratio": _to_float(info.get("trailingPE"), digits=2),
            "pb_ratio": _to_float(info.get("priceToBook"), digits=2),
            "roe": _to_float(info.get("returnOnEquity"), digits=2),
            "eps": _to_float(info.get("trailingEps"), digits=2),
            "debt_equity": debt_equity,
            "revenue_growth": _to_pct_str(info.get("revenueGrowth")),
            "profit_margins": _to_pct_str(info.get("profitMargins")),
            "dividend_yield": _to_float(info.get("dividendYield"), digits=2),
            "recommendation": recommendation,
            "next_dividend_date": next_div_date,
            "next_dividend_amount": next_div_amt,
            "next_earnings": next_earnings,
        }

    async def get_company_profile(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> CompanyProfileData:
        """Return cached or freshly fetched NSE company profile with ISIN and sector."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        l1_key = f"fund_profile:{normalized}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_COMPANIES,
                {"ticker": normalized},
                ttl_seconds=self._settings.profile_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None and cached.get("profile_cached"):
                return CompanyProfileData.model_validate(cached)

        async with self._get_lock(f"prof:{normalized}"):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_COMPANIES,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.profile_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None and cached.get("profile_cached"):
                    return CompanyProfileData.model_validate(cached)

            master = await self._nse_master.get_company(normalized)
            result: dict[str, Any] = {
                "ticker": normalized,
                "symbol": symbol,
                "company_name": master.company_name if master else symbol,
                "isin": master.isin if master else None,
                "sector": (master.sector if master and master.sector else "Unknown"),
                "industry": (master.industry if master and master.industry else "Unknown"),
                "description": None,
                "market_cap": None,
                "exchange": "NSE",
            }
            sources: list[str] = []
            as_of: str | None = None

            if self._bharatstock.is_configured:
                try:
                    bs_ov = await self._bharatstock.fetch_stock_overview(normalized)
                    if bs_ov:
                        _merge_missing(
                            result,
                            bs_ov,
                            ("company_name", "isin", "sector", "industry", "description", "market_cap"),
                        )
                        if bs_ov.get("sector") and bs_ov["sector"] != "Unknown":
                            result["sector"] = bs_ov["sector"]
                        if bs_ov.get("industry") and bs_ov["industry"] != "Unknown":
                            result["industry"] = bs_ov["industry"]
                        sources.append("bharatstock")
                        as_of = bs_ov.get("as_of") or as_of
                except Exception as exc:
                    logger.warning("BharatStock overview failed for %s: %s", normalized, type(exc).__name__)

            needs_backup = any(
                _is_missing_metric(result.get(k))
                for k in ("isin", "sector", "industry", "market_cap")
            )
            if needs_backup and self._indianapi.is_configured:
                ia_norm = await self._fetch_indianapi_normalized(normalized)
                ia_prof = ia_norm.get("profile") or {}
                if ia_prof and _merge_missing(
                    result,
                    ia_prof,
                    ("company_name", "isin", "sector", "industry", "description", "market_cap"),
                ):
                    sources.append("indianapi")

            if any(_is_missing_metric(result.get(k)) for k in ("sector", "industry", "market_cap")):
                yf_supp = await self._fetch_yfinance_supplement(normalized)
                if yf_supp and _merge_missing(
                    result,
                    yf_supp,
                    ("company_name", "sector", "industry", "description", "market_cap"),
                ):
                    sources.append("yfinance_fallback")

            if not sources:
                stale = await self._cache.get(
                    COLLECTION_COMPANIES,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.profile_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None and stale.get("profile_cached"):
                    return CompanyProfileData.model_validate(stale)
                source_str = master.source if master else "unavailable"
                freshness = "cached" if master else "unavailable"
            else:
                source_str = "+".join(dict.fromkeys(sources))
                freshness = "fresh"

            now_iso = utc_now().isoformat()
            result.update(
                {
                    "profile_cached": True,
                    "source": source_str,
                    "as_of": as_of or now_iso,
                    "fetched_at": now_iso,
                    "freshness": freshness,
                    "delay_label": f"Company profile via {source_str}",
                }
            )
            if sources:
                stored = await self._cache.upsert(
                    COLLECTION_COMPANIES,
                    {"ticker": normalized},
                    result,
                    ttl_seconds=self._settings.profile_ttl_seconds,
                    l1_key=l1_key,
                )
                stored["freshness"] = "fresh"
                return CompanyProfileData.model_validate(stored)
            return CompanyProfileData.model_validate(result)

    async def get_financials(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> FinancialRatiosAndStatements:
        """Return cached or freshly fetched valuation ratios and financial statements."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        l1_key = f"fund_fin:{normalized}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_FINANCIALS,
                {"ticker": normalized},
                ttl_seconds=self._settings.financials_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None:
                return FinancialRatiosAndStatements.model_validate(cached)

        async with self._get_lock(f"fin:{normalized}"):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_FINANCIALS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.financials_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None:
                    return FinancialRatiosAndStatements.model_validate(cached)

            master = await self._nse_master.get_company(normalized)
            merged: dict[str, Any] = {
                "ticker": normalized,
                "symbol": symbol,
                "isin": master.isin if master else None,
                "market_cap": None,
                "pe_ratio": None,
                "pb_ratio": None,
                "roe": None,
                "roce": None,
                "eps": None,
                "debt_equity": None,
                "revenue_growth": None,
                "profit_margins": None,
                "dividend_yield": None,
                "recommendation": "N/A",
                "quarterly_results": [],
                "annual_results": [],
                "balance_sheet": [],
                "cash_flow": [],
            }
            sources: list[str] = []
            as_of: str | None = None

            if self._bharatstock.is_configured:
                try:
                    bs_ov, bs_fin = await asyncio.gather(
                        self._bharatstock.fetch_stock_overview(normalized),
                        self._bharatstock.fetch_financials(normalized),
                    )
                    for part in (bs_ov, bs_fin):
                        if part:
                            _merge_missing(
                                merged,
                                part,
                                (
                                    "isin",
                                    "market_cap",
                                    "pe_ratio",
                                    "pb_ratio",
                                    "roe",
                                    "roce",
                                    "eps",
                                    "debt_equity",
                                    "revenue_growth",
                                    "profit_margins",
                                    "dividend_yield",
                                    "recommendation",
                                    "quarterly_results",
                                    "annual_results",
                                    "balance_sheet",
                                    "cash_flow",
                                ),
                            )
                            if not as_of and part.get("as_of"):
                                as_of = part["as_of"]
                    if bs_ov or bs_fin:
                        sources.append("bharatstock")
                except Exception as exc:
                    logger.warning("BharatStock financials failed for %s: %s", normalized, type(exc).__name__)

            needs_backup = any(
                _is_missing_metric(merged.get(k))
                for k in ("pe_ratio", "debt_equity", "revenue_growth", "profit_margins", "quarterly_results")
            )
            if needs_backup and self._indianapi.is_configured:
                ia_norm = await self._fetch_indianapi_normalized(normalized)
                ia_fin = ia_norm.get("financials") or {}
                if ia_fin and _merge_missing(
                    merged,
                    ia_fin,
                    (
                        "market_cap",
                        "pe_ratio",
                        "pb_ratio",
                        "roe",
                        "roce",
                        "eps",
                        "debt_equity",
                        "revenue_growth",
                        "profit_margins",
                        "dividend_yield",
                        "recommendation",
                        "quarterly_results",
                        "annual_results",
                        "balance_sheet",
                        "cash_flow",
                    ),
                ):
                    sources.append("indianapi")

            still_missing_ratios = any(
                _is_missing_metric(merged.get(k))
                for k in ("pe_ratio", "debt_equity", "revenue_growth", "profit_margins", "market_cap")
            )
            if still_missing_ratios:
                yf_supp = await self._fetch_yfinance_supplement(normalized)
                if yf_supp and _merge_missing(
                    merged,
                    yf_supp,
                    (
                        "market_cap",
                        "pe_ratio",
                        "pb_ratio",
                        "roe",
                        "eps",
                        "debt_equity",
                        "revenue_growth",
                        "profit_margins",
                        "dividend_yield",
                        "recommendation",
                    ),
                ):
                    sources.append("yfinance_fallback")

            if not sources:
                stale = await self._cache.get(
                    COLLECTION_FINANCIALS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.financials_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None:
                    return FinancialRatiosAndStatements.model_validate(stale)
                now_iso = utc_now().isoformat()
                merged.update(
                    {
                        "source": "unavailable",
                        "as_of": None,
                        "fetched_at": now_iso,
                        "freshness": "unavailable",
                        "delay_label": "No fundamentals provider configured or reachable",
                    }
                )
                return FinancialRatiosAndStatements.model_validate(merged)

            now_iso = utc_now().isoformat()
            source_str = "+".join(dict.fromkeys(sources))
            merged.update(
                {
                    "source": source_str,
                    "as_of": as_of or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "fresh",
                    "delay_label": f"Financial statements & ratios via {source_str}",
                }
            )
            stored = await self._cache.upsert(
                COLLECTION_FINANCIALS,
                {"ticker": normalized},
                merged,
                ttl_seconds=self._settings.financials_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return FinancialRatiosAndStatements.model_validate(stored)

    async def get_shareholding(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> ShareholdingPatternData:
        """Return cached or freshly fetched NSE quarterly shareholding pattern."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        l1_key = f"fund_sh:{normalized}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_SHAREHOLDING,
                {"ticker": normalized},
                ttl_seconds=self._settings.shareholding_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None:
                return ShareholdingPatternData.model_validate(cached)

        async with self._get_lock(f"sh:{normalized}"):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_SHAREHOLDING,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.shareholding_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None:
                    return ShareholdingPatternData.model_validate(cached)

            merged: dict[str, Any] = {
                "ticker": normalized,
                "symbol": symbol,
                "promoter_pct": None,
                "fii_pct": None,
                "dii_pct": None,
                "mutual_fund_pct": None,
                "public_pct": None,
                "quarters": [],
            }
            sources: list[str] = []
            as_of: str | None = None

            if self._bharatstock.is_configured:
                try:
                    bs_sh = await self._bharatstock.fetch_shareholding(normalized)
                    if bs_sh and any(
                        not _is_missing_metric(bs_sh.get(k))
                        for k in ("promoter_pct", "fii_pct", "dii_pct", "public_pct")
                    ):
                        _merge_missing(
                            merged,
                            bs_sh,
                            ("promoter_pct", "fii_pct", "dii_pct", "mutual_fund_pct", "public_pct", "quarters"),
                        )
                        sources.append("bharatstock")
                        as_of = bs_sh.get("as_of")
                except Exception as exc:
                    logger.warning("BharatStock shareholding failed for %s: %s", normalized, type(exc).__name__)

            if any(_is_missing_metric(merged.get(k)) for k in ("promoter_pct", "fii_pct", "dii_pct")) and self._indianapi.is_configured:
                ia_norm = await self._fetch_indianapi_normalized(normalized)
                ia_sh = ia_norm.get("shareholding") or {}
                if ia_sh and _merge_missing(
                    merged,
                    ia_sh,
                    ("promoter_pct", "fii_pct", "dii_pct", "mutual_fund_pct", "public_pct", "quarters"),
                ):
                    sources.append("indianapi")

            if not sources:
                stale = await self._cache.get(
                    COLLECTION_SHAREHOLDING,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.shareholding_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None:
                    return ShareholdingPatternData.model_validate(stale)
                now_iso = utc_now().isoformat()
                merged.update(
                    {
                        "source": "unavailable",
                        "as_of": None,
                        "fetched_at": now_iso,
                        "freshness": "unavailable",
                        "delay_label": "Shareholding requires BharatStock or IndianAPI key",
                    }
                )
                return ShareholdingPatternData.model_validate(merged)

            now_iso = utc_now().isoformat()
            source_str = "+".join(dict.fromkeys(sources))
            merged.update(
                {
                    "source": source_str,
                    "as_of": as_of or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "fresh",
                    "delay_label": f"SEBI quarterly shareholding via {source_str}",
                }
            )
            stored = await self._cache.upsert(
                COLLECTION_SHAREHOLDING,
                {"ticker": normalized},
                merged,
                ttl_seconds=self._settings.shareholding_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return ShareholdingPatternData.model_validate(stored)

    async def get_corporate_actions(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> CorporateActionsData:
        """Return cached or freshly fetched corporate actions and upcoming dividend/earnings dates."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        l1_key = f"fund_actions:{normalized}"

        if not force_refresh:
            cached = await self._cache.get(
                COLLECTION_CORPORATE_ACTIONS,
                {"ticker": normalized},
                ttl_seconds=self._settings.corporate_actions_ttl_seconds,
                l1_key=l1_key,
            )
            if cached is not None:
                return CorporateActionsData.model_validate(cached)

        async with self._get_lock(f"act:{normalized}"):
            if not force_refresh:
                cached = await self._cache.get(
                    COLLECTION_CORPORATE_ACTIONS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.corporate_actions_ttl_seconds,
                    l1_key=l1_key,
                )
                if cached is not None:
                    return CorporateActionsData.model_validate(cached)

            merged: dict[str, Any] = {
                "ticker": normalized,
                "symbol": symbol,
                "actions": [],
                "next_dividend_date": None,
                "next_dividend_amount": None,
                "next_earnings": None,
            }
            sources: list[str] = []
            as_of: str | None = None

            if self._bharatstock.is_configured:
                try:
                    bs_ca = await self._bharatstock.fetch_corporate_actions(normalized)
                    if bs_ca:
                        _merge_missing(
                            merged,
                            bs_ca,
                            ("actions", "next_dividend_date", "next_dividend_amount", "next_earnings"),
                        )
                        sources.append("bharatstock")
                        as_of = bs_ca.get("as_of")
                except Exception as exc:
                    logger.warning("BharatStock corporate actions failed for %s: %s", normalized, type(exc).__name__)

            if _is_missing_metric(merged.get("actions")) and self._indianapi.is_configured:
                ia_norm = await self._fetch_indianapi_normalized(normalized)
                ia_ca = ia_norm.get("corporate_actions") or {}
                if ia_ca and _merge_missing(
                    merged,
                    ia_ca,
                    ("actions", "next_dividend_date", "next_dividend_amount", "next_earnings"),
                ):
                    sources.append("indianapi")

            if any(merged.get(k) is None for k in ("next_dividend_date", "next_earnings")):
                yf_supp = await self._fetch_yfinance_supplement(normalized)
                if yf_supp and _merge_missing(
                    merged,
                    yf_supp,
                    ("next_dividend_date", "next_dividend_amount", "next_earnings"),
                ):
                    sources.append("yfinance_fallback")

            if not sources:
                stale = await self._cache.get(
                    COLLECTION_CORPORATE_ACTIONS,
                    {"ticker": normalized},
                    ttl_seconds=self._settings.corporate_actions_ttl_seconds,
                    l1_key=l1_key,
                    allow_stale=True,
                )
                if stale is not None:
                    return CorporateActionsData.model_validate(stale)
                now_iso = utc_now().isoformat()
                merged.update(
                    {
                        "source": "unavailable",
                        "as_of": None,
                        "fetched_at": now_iso,
                        "freshness": "unavailable",
                        "delay_label": "Corporate actions unavailable",
                    }
                )
                return CorporateActionsData.model_validate(merged)

            now_iso = utc_now().isoformat()
            source_str = "+".join(dict.fromkeys(sources))
            merged.update(
                {
                    "source": source_str,
                    "as_of": as_of or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "fresh",
                    "delay_label": f"Corporate actions via {source_str}",
                }
            )
            stored = await self._cache.upsert(
                COLLECTION_CORPORATE_ACTIONS,
                {"ticker": normalized},
                merged,
                ttl_seconds=self._settings.corporate_actions_ttl_seconds,
                l1_key=l1_key,
            )
            stored["freshness"] = "fresh"
            return CorporateActionsData.model_validate(stored)

    async def get_stock_mf_holdings(
        self,
        ticker: str,
        *,
        strict_nse: bool = True,
    ) -> StockMFHoldingsData:
        """Fetch mutual fund ownership details for an NSE stock via BharatStock."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        now_iso = utc_now().isoformat()

        if self._bharatstock.is_configured:
            try:
                raw = await self._bharatstock.fetch_stock_mf_holdings(normalized)
                if raw:
                    return StockMFHoldingsData(
                        ticker=normalized,
                        symbol=symbol,
                        total_schemes=raw.get("total_schemes"),
                        total_fund_houses=raw.get("total_fund_houses"),
                        total_value_cr=raw.get("total_value_cr"),
                        holdings=raw.get("holdings") or [],
                        source="bharatstock",
                        as_of=raw.get("as_of") or now_iso,
                        fetched_at=now_iso,
                        freshness="fresh",
                        delay_label="AMFI/AMC monthly MF disclosures via BharatStock",
                    )
            except Exception as exc:
                logger.warning("BharatStock MF holdings failed for %s: %s", normalized, type(exc).__name__)

        return StockMFHoldingsData(
            ticker=normalized,
            symbol=symbol,
            source="unavailable",
            as_of=None,
            fetched_at=now_iso,
            freshness="unavailable",
            delay_label="Mutual fund stock holdings require BHARATSTOCK_API_KEY",
        )

    async def get_bundle(
        self,
        ticker: str,
        *,
        force_refresh: bool = False,
        strict_nse: bool = True,
    ) -> StockFundamentalsBundle:
        """Fetch profile, ratios/financials, shareholding, and corporate actions concurrently."""
        normalized = normalize_nse_ticker(ticker, strict_nse=strict_nse)
        symbol = extract_nse_symbol(normalized)
        profile, financials, shareholding, actions = await asyncio.gather(
            self.get_company_profile(normalized, force_refresh=force_refresh, strict_nse=strict_nse),
            self.get_financials(normalized, force_refresh=force_refresh, strict_nse=strict_nse),
            self.get_shareholding(normalized, force_refresh=force_refresh, strict_nse=strict_nse),
            self.get_corporate_actions(normalized, force_refresh=force_refresh, strict_nse=strict_nse),
        )
        sources = [
            s
            for s in (profile.source, financials.source, shareholding.source, actions.source)
            if s and s != "unavailable"
        ]
        merged_source = "+".join(dict.fromkeys(sources)) if sources else "unavailable"
        return StockFundamentalsBundle(
            ticker=normalized,
            symbol=symbol,
            isin=profile.isin or financials.isin,
            profile=profile,
            financials=financials,
            shareholding=shareholding,
            corporate_actions=actions,
            source=merged_source,
            as_of=financials.as_of or profile.as_of,
            fetched_at=financials.fetched_at or profile.fetched_at,
            freshness=financials.freshness,
            delay_label=f"Fundamentals via {merged_source}",
        )

    async def get_stock_fundamentals_metrics(self, ticker: str) -> dict[str, Any]:
        """Return a flat scalar metrics dict for AI Centre tool contracts without nested structures."""
        bundle = await self.get_bundle(ticker, strict_nse=False)
        fin = bundle.financials
        prof = bundle.profile
        sh = bundle.shareholding
        ca = bundle.corporate_actions
        return {
            "company_name": prof.company_name,
            "isin": bundle.isin,
            "sector": prof.sector,
            "industry": prof.industry,
            "market_cap": fin.market_cap or prof.market_cap,
            "pe_ratio": fin.pe_ratio if fin.pe_ratio is not None else 0.0,
            "pb_ratio": fin.pb_ratio,
            "roe": fin.roe,
            "roce": fin.roce,
            "eps": fin.eps,
            "debt_equity": fin.debt_equity if fin.debt_equity is not None else "N/A",
            "revenue_growth": fin.revenue_growth or "N/A",
            "profit_margins": fin.profit_margins or "N/A",
            "dividend_yield": fin.dividend_yield,
            "recommendation": fin.recommendation or "N/A",
            "promoter_pct": sh.promoter_pct,
            "fii_pct": sh.fii_pct,
            "dii_pct": sh.dii_pct,
            "next_dividend_date": ca.next_dividend_date,
            "next_dividend_amount": ca.next_dividend_amount,
            "next_earnings": ca.next_earnings,
            "source": bundle.source,
            "as_of": bundle.as_of,
            "fetched_at": bundle.fetched_at,
            "freshness": bundle.freshness,
            "delay_label": bundle.delay_label,
        }


_default_fundamentals_service: FundamentalsService | None = None
_fundamentals_lock = threading.Lock()


def get_fundamentals_service() -> FundamentalsService:
    """Return the shared singleton FundamentalsService instance."""
    global _default_fundamentals_service
    if _default_fundamentals_service is None:
        with _fundamentals_lock:
            if _default_fundamentals_service is None:
                _default_fundamentals_service = FundamentalsService()
    return _default_fundamentals_service
