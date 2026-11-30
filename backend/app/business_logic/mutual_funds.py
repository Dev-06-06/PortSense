"""Mutual fund NAV lookups (BharatStock primary + MFAPI fallback + MongoDB cache) and FD compounding."""

from __future__ import annotations

from datetime import datetime
import logging
import re

from cachetools import TTLCache

from app.fundamentals.bharatstock_adapter import BharatStockAdapter
from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_MUTUAL_FUNDS,
    get_cache_repository,
    utc_now,
)
from app.infrastructure.outbound_http import get_safe_http_client


logger = logging.getLogger(__name__)

_mf_cache: TTLCache = TTLCache(maxsize=200, ttl=3600)
MFAPI_BASE = "https://api.mfapi.in/mf"
_VALID_SCHEME_CODE_RE = re.compile(r"^[0-9]{1,12}$")


def _compute_fd_value(principal: float, annual_rate_pct: float, buy_date_str: str) -> float:
    """Compute quarterly-compounded fixed deposit value from buy date to today."""
    try:
        from datetime import date

        if hasattr(buy_date_str, "date"):
            buy_date_str = buy_date_str.date().isoformat()
        else:
            buy_date_str = str(buy_date_str or "")[:10]

        buy_date = datetime.strptime(buy_date_str[:10], "%Y-%m-%d").date()
        today = date.today()
        days = (today - buy_date).days
        if days <= 0:
            return principal
        years = days / 365.0
        rate = annual_rate_pct / 100.0
        value = principal * ((1 + rate / 4) ** (4 * years))
        return round(value, 2)
    except Exception as exc:
        logger.warning("FD value computation failed: %s", exc)
        return principal


async def get_mf_nav(scheme_code: str) -> dict:
    """Fetch current and previous NAV using L1/MongoDB cache, BharatStock primary, and MFAPI fallback."""
    normalized_code = str(scheme_code or "").strip()
    if not _VALID_SCHEME_CODE_RE.fullmatch(normalized_code):
        return {
            "currentNav": 0.0,
            "previousNav": 0.0,
            "schemeName": str(scheme_code),
            "source": "unavailable",
            "freshness": "unavailable",
        }

    cache_key = f"mf_nav_{normalized_code}"
    if cache_key in _mf_cache:
        return _mf_cache[cache_key]

    repo = get_cache_repository()
    mongo_cached = await repo.get(
        COLLECTION_MUTUAL_FUNDS,
        {"scheme_code": normalized_code},
        ttl_seconds=3600,
        l1_key=f"mf:{normalized_code}",
    )
    if mongo_cached is not None and float(mongo_cached.get("currentNav", 0.0) or 0.0) > 0:
        _mf_cache[cache_key] = mongo_cached
        return mongo_cached

    now_iso = utc_now().isoformat()
    bs = BharatStockAdapter()
    if bs.is_configured:
        try:
            bs_nav = await bs.fetch_mf_nav(normalized_code)
            if bs_nav and float(bs_nav.get("currentNav", 0.0) or 0.0) > 0:
                payload = {
                    "scheme_code": normalized_code,
                    "currentNav": float(bs_nav["currentNav"]),
                    "previousNav": float(bs_nav.get("previousNav") or bs_nav["currentNav"]),
                    "schemeName": bs_nav.get("schemeName") or normalized_code,
                    "source": "bharatstock",
                    "as_of": bs_nav.get("as_of") or now_iso,
                    "fetched_at": now_iso,
                    "freshness": "fresh",
                    "delay_label": "AMFI daily NAV via BharatStock",
                }
                await repo.upsert(
                    COLLECTION_MUTUAL_FUNDS,
                    {"scheme_code": normalized_code},
                    payload,
                    ttl_seconds=3600,
                    l1_key=f"mf:{normalized_code}",
                )
                _mf_cache[cache_key] = payload
                return payload
        except Exception as exc:
            logger.debug("BharatStock MF lookup failed for %s: %s", normalized_code, type(exc).__name__)

    try:
        client = get_safe_http_client()
        resp = await client.get(f"{MFAPI_BASE}/{normalized_code}")
        resp.raise_for_status()
        data = resp.json()

        nav_data = data.get("data", [])
        scheme_name = data.get("meta", {}).get("scheme_name", normalized_code)
        if not nav_data:
            return {"currentNav": 0.0, "previousNav": 0.0, "schemeName": scheme_name}

        current_nav = float(nav_data[0].get("nav", 0))
        previous_nav = (
            float(nav_data[1].get("nav", current_nav)) if len(nav_data) > 1 else current_nav
        )
        result = {
            "scheme_code": normalized_code,
            "currentNav": current_nav,
            "previousNav": previous_nav,
            "schemeName": scheme_name,
            "source": "mfapi",
            "as_of": str(nav_data[0].get("date") or now_iso),
            "fetched_at": now_iso,
            "freshness": "fresh",
            "delay_label": "AMFI daily NAV via MFAPI",
        }
        await repo.upsert(
            COLLECTION_MUTUAL_FUNDS,
            {"scheme_code": normalized_code},
            result,
            ttl_seconds=3600,
            l1_key=f"mf:{normalized_code}",
        )
        _mf_cache[cache_key] = result
        return result
    except Exception as exc:
        logger.warning("MFAPI fetch failed for %s: %s", normalized_code, type(exc).__name__)
        stale = await repo.get(
            COLLECTION_MUTUAL_FUNDS,
            {"scheme_code": normalized_code},
            ttl_seconds=3600,
            l1_key=f"mf:{normalized_code}",
            allow_stale=True,
        )
        if stale is not None:
            return stale
        return {"currentNav": 0.0, "previousNav": 0.0, "schemeName": str(scheme_code)}


async def search_mf_schemes(query: str) -> list[dict]:
    """Search mutual fund schemes by name via SafeHTTPClient."""
    cleaned_query = str(query or "").strip()
    if not cleaned_query:
        return []
    try:
        client = get_safe_http_client()
        resp = await client.get(f"{MFAPI_BASE}/search", params={"q": cleaned_query})
        resp.raise_for_status()
        results = resp.json()

        return [
            {
                "schemeCode": str(r.get("schemeCode", "")),
                "schemeName": r.get("schemeName", ""),
            }
            for r in results[:10]
        ]
    except Exception as exc:
        logger.warning("MF search failed: %s", type(exc).__name__)
        return []
