"""10-NSE-stock benchmark comparing BharatStock (primary) vs. IndianAPI (backup)."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from app.fundamentals.bharatstock_adapter import BharatStockAdapter
from app.fundamentals.indianapi_adapter import IndianAPIAdapter
from app.fundamentals.schemas import BenchmarkStockResult, ProviderBenchmarkReport
from app.infrastructure.mongodb.cache_repository import utc_now
from app.market_data.nse_master import extract_nse_symbol, normalize_nse_ticker


DEFAULT_BENCHMARK_STOCKS: tuple[str, ...] = (
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "SUNPHARMA.NS",
    "TATAMOTORS.NS",
    "ITC.NS",
    "LT.NS",
    "TATASTEEL.NS",
)

REQUIRED_NSE_FIELDS: tuple[str, ...] = (
    "company_name",
    "isin",
    "sector",
    "industry",
    "market_cap",
    "pe_ratio",
    "pb_ratio",
    "roe",
    "debt_equity",
    "revenue_growth",
    "profit_margins",
    "financial_statements",
    "shareholding",
    "corporate_actions",
)


def _has_value(value: Any) -> bool:
    """Return whether a normalized field value counts as populated for benchmarking."""
    if value is None:
        return False
    if isinstance(value, str):
        cleaned = value.strip().lower()
        return bool(cleaned) and cleaned not in {"unknown", "n/a", "na", "none"}
    if isinstance(value, (list, dict)):
        return len(value) > 0
    return True


def _extract_bharatstock_field_map(
    overview: dict[str, Any],
    financials: dict[str, Any],
    shareholding: dict[str, Any],
    actions: dict[str, Any],
) -> dict[str, bool]:
    """Evaluate required NSE field presence from BharatStock adapter outputs."""
    has_statements = bool(
        financials.get("quarterly_results")
        or financials.get("annual_results")
        or financials.get("balance_sheet")
        or financials.get("cash_flow")
    )
    has_shareholding = any(
        _has_value(shareholding.get(k))
        for k in ("promoter_pct", "fii_pct", "dii_pct", "public_pct")
    )
    has_actions = bool(actions.get("actions")) or _has_value(actions.get("next_dividend_date"))
    return {
        "company_name": _has_value(overview.get("company_name")),
        "isin": _has_value(overview.get("isin")),
        "sector": _has_value(overview.get("sector")),
        "industry": _has_value(overview.get("industry")),
        "market_cap": _has_value(overview.get("market_cap")),
        "pe_ratio": _has_value(overview.get("pe_ratio") or financials.get("pe_ratio")),
        "pb_ratio": _has_value(overview.get("pb_ratio") or financials.get("pb_ratio")),
        "roe": _has_value(overview.get("roe") or financials.get("roe")),
        "debt_equity": _has_value(overview.get("debt_equity") or financials.get("debt_equity")),
        "revenue_growth": _has_value(overview.get("revenue_growth") or financials.get("revenue_growth")),
        "profit_margins": _has_value(overview.get("profit_margins") or financials.get("profit_margins")),
        "financial_statements": has_statements,
        "shareholding": has_shareholding,
        "corporate_actions": has_actions,
    }


def _extract_indianapi_field_map(normalized: dict[str, Any]) -> dict[str, bool]:
    """Evaluate required NSE field presence from normalized IndianAPI output."""
    profile = normalized.get("profile") or {}
    fin = normalized.get("financials") or {}
    sh = normalized.get("shareholding") or {}
    ca = normalized.get("corporate_actions") or {}
    has_statements = bool(
        fin.get("quarterly_results")
        or fin.get("annual_results")
        or fin.get("balance_sheet")
        or fin.get("cash_flow")
    )
    has_shareholding = any(
        _has_value(sh.get(k))
        for k in ("promoter_pct", "fii_pct", "dii_pct", "public_pct")
    )
    has_actions = bool(ca.get("actions")) or _has_value(ca.get("next_dividend_date"))
    return {
        "company_name": _has_value(profile.get("company_name")),
        "isin": _has_value(profile.get("isin")),
        "sector": _has_value(profile.get("sector")),
        "industry": _has_value(profile.get("industry")),
        "market_cap": _has_value(profile.get("market_cap") or fin.get("market_cap")),
        "pe_ratio": _has_value(fin.get("pe_ratio")),
        "pb_ratio": _has_value(fin.get("pb_ratio")),
        "roe": _has_value(fin.get("roe")),
        "debt_equity": _has_value(fin.get("debt_equity")),
        "revenue_growth": _has_value(fin.get("revenue_growth")),
        "profit_margins": _has_value(fin.get("profit_margins")),
        "financial_statements": has_statements,
        "shareholding": has_shareholding,
        "corporate_actions": has_actions,
    }


async def run_provider_benchmark(
    *,
    tickers: tuple[str, ...] | list[str] = DEFAULT_BENCHMARK_STOCKS,
    bharatstock_adapter: BharatStockAdapter | None = None,
    indianapi_adapter: IndianAPIAdapter | None = None,
) -> ProviderBenchmarkReport:
    """Benchmark BharatStock vs. IndianAPI across 10 NSE stocks and identify required backup fields."""
    bs = bharatstock_adapter or BharatStockAdapter()
    ia = indianapi_adapter or IndianAPIAdapter()
    normalized_tickers = [normalize_nse_ticker(t) for t in tickers]

    per_stock: list[BenchmarkStockResult] = []
    bs_latencies: list[float] = []
    ia_latencies: list[float] = []

    for ticker in normalized_tickers:
        symbol = extract_nse_symbol(ticker)
        row = BenchmarkStockResult(ticker=ticker, symbol=symbol)

        if bs.is_configured:
            t0 = time.perf_counter()
            try:
                overview, financials, shareholding, actions = await asyncio.gather(
                    bs.fetch_stock_overview(ticker),
                    bs.fetch_financials(ticker),
                    bs.fetch_shareholding(ticker),
                    bs.fetch_corporate_actions(ticker),
                )
                row.bharatstock_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                bs_latencies.append(row.bharatstock_latency_ms)
                row.bharatstock_fields = _extract_bharatstock_field_map(
                    overview, financials, shareholding, actions
                )
                row.bharatstock_ok = any(row.bharatstock_fields.values())
            except Exception as exc:
                row.bharatstock_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                row.bharatstock_error = type(exc).__name__
                row.bharatstock_fields = {f: False for f in REQUIRED_NSE_FIELDS}
        else:
            row.bharatstock_error = "not_configured"
            row.bharatstock_fields = {f: False for f in REQUIRED_NSE_FIELDS}

        if ia.is_configured:
            t0 = time.perf_counter()
            try:
                raw_ia = await ia.fetch_stock(ticker)
                norm_ia = ia.normalize_stock_payload(ticker, raw_ia)
                row.indianapi_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                ia_latencies.append(row.indianapi_latency_ms)
                row.indianapi_fields = _extract_indianapi_field_map(norm_ia)
                row.indianapi_ok = any(row.indianapi_fields.values())
            except Exception as exc:
                row.indianapi_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                row.indianapi_error = type(exc).__name__
                row.indianapi_fields = {f: False for f in REQUIRED_NSE_FIELDS}
        else:
            row.indianapi_error = "not_configured"
            row.indianapi_fields = {f: False for f in REQUIRED_NSE_FIELDS}

        per_stock.append(row)

    total_stocks = max(1, len(per_stock))
    field_coverage: dict[str, dict[str, Any]] = {}
    backup_fields: list[str] = []
    bs_total_hits = 0
    ia_total_hits = 0

    for field in REQUIRED_NSE_FIELDS:
        bs_hits = sum(1 for item in per_stock if item.bharatstock_fields.get(field, False))
        ia_hits = sum(1 for item in per_stock if item.indianapi_fields.get(field, False))
        bs_total_hits += bs_hits
        ia_total_hits += ia_hits

        bs_pct = round((bs_hits / total_stocks) * 100.0, 1)
        ia_pct = round((ia_hits / total_stocks) * 100.0, 1)
        use_indianapi_backup = bs_hits < len(per_stock) and ia_hits > bs_hits
        if use_indianapi_backup:
            backup_fields.append(field)

        field_coverage[field] = {
            "bharatstock_hits": bs_hits,
            "bharatstock_pct": bs_pct,
            "indianapi_hits": ia_hits,
            "indianapi_pct": ia_pct,
            "indianapi_backup_recommended": use_indianapi_backup,
        }

    total_cells = total_stocks * len(REQUIRED_NSE_FIELDS)
    return ProviderBenchmarkReport(
        benchmarked_at=utc_now().isoformat(),
        stocks_tested=normalized_tickers,
        required_fields=list(REQUIRED_NSE_FIELDS),
        bharatstock_configured=bs.is_configured,
        indianapi_configured=ia.is_configured,
        bharatstock_coverage_pct=round((bs_total_hits / total_cells) * 100.0, 1),
        indianapi_coverage_pct=round((ia_total_hits / total_cells) * 100.0, 1),
        bharatstock_avg_latency_ms=(
            round(sum(bs_latencies) / len(bs_latencies), 2) if bs_latencies else None
        ),
        indianapi_avg_latency_ms=(
            round(sum(ia_latencies) / len(ia_latencies), 2) if ia_latencies else None
        ),
        field_coverage=field_coverage,
        backup_fields_for_indianapi=backup_fields,
        per_stock=per_stock,
    )


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    report = asyncio.run(run_provider_benchmark())
    print(json.dumps(report.model_dump(mode="json"), indent=2))
