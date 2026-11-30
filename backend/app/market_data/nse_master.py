"""NSE-only ticker normalization and NSE company master CSV (EQUITY_L.csv) service."""

from __future__ import annotations

import asyncio
import csv
from io import StringIO
import logging
from pathlib import Path
import re
import threading
from typing import Any

from app.core.config import MarketDataSettings, get_settings
from app.infrastructure.mongodb.cache_repository import (
    COLLECTION_COMPANIES,
    MongoCacheRepository,
    get_cache_repository,
    to_iso_utc,
    utc_now,
)
from app.infrastructure.outbound_http import SafeHTTPClient, get_safe_http_client
from app.market_data.schemas import NSECompanyRecord


logger = logging.getLogger(__name__)

_NSE_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&._-]{0,28}$")
_MARKET_TICKER_RE = re.compile(r"^[A-Z0-9\-_.]+\.(NS|BO)$")
_INDEX_OR_BENCHMARK_SYMBOLS = frozenset({"^NSEI", "^CNXIT", "^NSEBANK", "GC=F", "SI=F", "0P0000XVGB.BO"})
_MASTER_SYNC_KEY = "__NSE_MASTER_SYNC__"
LOCAL_NSE_MASTER_CSV_PATH = Path(__file__).resolve().parent / "EQUITY_L.csv"

# Representative NSE equity seed entries with verified ISINs for offline/cold-start resolution.
SEED_NSE_COMPANIES: tuple[dict[str, Any], ...] = (
    {"symbol": "RELIANCE", "ticker": "RELIANCE.NS", "company_name": "Reliance Industries Limited", "isin": "INE002A01018", "sector": "Energy", "industry": "Oil & Gas Refining & Marketing"},
    {"symbol": "TCS", "ticker": "TCS.NS", "company_name": "Tata Consultancy Services Limited", "isin": "INE467B01029", "sector": "IT", "industry": "Information Technology Services"},
    {"symbol": "HDFCBANK", "ticker": "HDFCBANK.NS", "company_name": "HDFC Bank Limited", "isin": "INE040A01034", "sector": "Banking", "industry": "Private Sector Bank"},
    {"symbol": "INFY", "ticker": "INFY.NS", "company_name": "Infosys Limited", "isin": "INE009A01021", "sector": "IT", "industry": "Information Technology Services"},
    {"symbol": "ICICIBANK", "ticker": "ICICIBANK.NS", "company_name": "ICICI Bank Limited", "isin": "INE090A01021", "sector": "Banking", "industry": "Private Sector Bank"},
    {"symbol": "SBIN", "ticker": "SBIN.NS", "company_name": "State Bank of India", "isin": "INE062A01020", "sector": "Banking", "industry": "Public Sector Bank"},
    {"symbol": "AXISBANK", "ticker": "AXISBANK.NS", "company_name": "Axis Bank Limited", "isin": "INE238A01034", "sector": "Banking", "industry": "Private Sector Bank"},
    {"symbol": "KOTAKBANK", "ticker": "KOTAKBANK.NS", "company_name": "Kotak Mahindra Bank Limited", "isin": "INE237A01028", "sector": "Banking", "industry": "Private Sector Bank"},
    {"symbol": "WIPRO", "ticker": "WIPRO.NS", "company_name": "Wipro Limited", "isin": "INE075A01022", "sector": "IT", "industry": "Information Technology Services"},
    {"symbol": "HCLTECH", "ticker": "HCLTECH.NS", "company_name": "HCL Technologies Limited", "isin": "INE860A01027", "sector": "IT", "industry": "Information Technology Services"},
    {"symbol": "TECHM", "ticker": "TECHM.NS", "company_name": "Tech Mahindra Limited", "isin": "INE669C01036", "sector": "IT", "industry": "Information Technology Services"},
    {"symbol": "SUNPHARMA", "ticker": "SUNPHARMA.NS", "company_name": "Sun Pharmaceutical Industries Limited", "isin": "INE044A01036", "sector": "Pharma", "industry": "Pharmaceuticals"},
    {"symbol": "DRREDDY", "ticker": "DRREDDY.NS", "company_name": "Dr. Reddy's Laboratories Limited", "isin": "INE089A01023", "sector": "Pharma", "industry": "Pharmaceuticals"},
    {"symbol": "CIPLA", "ticker": "CIPLA.NS", "company_name": "Cipla Limited", "isin": "INE059A01026", "sector": "Pharma", "industry": "Pharmaceuticals"},
    {"symbol": "DIVISLAB", "ticker": "DIVISLAB.NS", "company_name": "Divi's Laboratories Limited", "isin": "INE361B01024", "sector": "Pharma", "industry": "Pharmaceuticals"},
    {"symbol": "TATAMOTORS", "ticker": "TATAMOTORS.NS", "company_name": "Tata Motors Limited", "isin": "INE155A01022", "sector": "Auto", "industry": "Automobiles"},
    {"symbol": "MARUTI", "ticker": "MARUTI.NS", "company_name": "Maruti Suzuki India Limited", "isin": "INE585B01010", "sector": "Auto", "industry": "Automobiles"},
    {"symbol": "ITC", "ticker": "ITC.NS", "company_name": "ITC Limited", "isin": "INE154A01025", "sector": "FMCG", "industry": "Diversified FMCG"},
    {"symbol": "HINDUNILVR", "ticker": "HINDUNILVR.NS", "company_name": "Hindustan Unilever Limited", "isin": "INE030A01027", "sector": "FMCG", "industry": "Personal Care"},
    {"symbol": "NESTLEIND", "ticker": "NESTLEIND.NS", "company_name": "Nestle India Limited", "isin": "INE239A01024", "sector": "FMCG", "industry": "Packaged Foods"},
    {"symbol": "LT", "ticker": "LT.NS", "company_name": "Larsen & Toubro Limited", "isin": "INE018A01030", "sector": "Infrastructure", "industry": "Engineering & Construction"},
    {"symbol": "TATASTEEL", "ticker": "TATASTEEL.NS", "company_name": "Tata Steel Limited", "isin": "INE081A01020", "sector": "Materials", "industry": "Steel"},
    {"symbol": "JSWSTEEL", "ticker": "JSWSTEEL.NS", "company_name": "JSW Steel Limited", "isin": "INE019A01038", "sector": "Materials", "industry": "Steel"},
    {"symbol": "HINDALCO", "ticker": "HINDALCO.NS", "company_name": "Hindalco Industries Limited", "isin": "INE038A01020", "sector": "Materials", "industry": "Aluminium & Copper"},
    {"symbol": "BAJFINANCE", "ticker": "BAJFINANCE.NS", "company_name": "Bajaj Finance Limited", "isin": "INE296A01024", "sector": "NBFC", "industry": "Consumer Finance"},
    {"symbol": "BAJAJFINSV", "ticker": "BAJAJFINSV.NS", "company_name": "Bajaj Finserv Limited", "isin": "INE918I01026", "sector": "NBFC", "industry": "Financial Services"},
    {"symbol": "ONGC", "ticker": "ONGC.NS", "company_name": "Oil and Natural Gas Corporation Limited", "isin": "INE213A01029", "sector": "Energy", "industry": "Oil & Gas Exploration"},
    {"symbol": "NTPC", "ticker": "NTPC.NS", "company_name": "NTPC Limited", "isin": "INE733E01010", "sector": "Energy", "industry": "Power Generation"},
    {"symbol": "POWERGRID", "ticker": "POWERGRID.NS", "company_name": "Power Grid Corporation of India Limited", "isin": "INE752E01010", "sector": "Energy", "industry": "Power Transmission"},
    {"symbol": "COALINDIA", "ticker": "COALINDIA.NS", "company_name": "Coal India Limited", "isin": "INE522F01014", "sector": "Materials", "industry": "Coal Mining"},
    {"symbol": "BHARTIARTL", "ticker": "BHARTIARTL.NS", "company_name": "Bharti Airtel Limited", "isin": "INE397D01024", "sector": "Telecom", "industry": "Telecommunications"},
    {"symbol": "TITAN", "ticker": "TITAN.NS", "company_name": "Titan Company Limited", "isin": "INE280A01028", "sector": "Consumer Discretionary", "industry": "Jewellery & Watches"},
    {"symbol": "ASIANPAINT", "ticker": "ASIANPAINT.NS", "company_name": "Asian Paints Limited", "isin": "INE021A01026", "sector": "Materials", "industry": "Paints"},
    {"symbol": "ULTRACEMCO", "ticker": "ULTRACEMCO.NS", "company_name": "UltraTech Cement Limited", "isin": "INE481G01011", "sector": "Materials", "industry": "Cement"},
    {"symbol": "ADANIENT", "ticker": "ADANIENT.NS", "company_name": "Adani Enterprises Limited", "isin": "INE423A01024", "sector": "Conglomerate", "industry": "Trading & Infrastructure"},
    {"symbol": "ADANIPOWER", "ticker": "ADANIPOWER.NS", "company_name": "Adani Power Limited", "isin": "INE814H01011", "sector": "Energy", "industry": "Power Generation"},
    {"symbol": "HAL", "ticker": "HAL.NS", "company_name": "Hindustan Aeronautics Limited", "isin": "INE066F01020", "sector": "Defence", "industry": "Aerospace & Defence"},
    {"symbol": "BEL", "ticker": "BEL.NS", "company_name": "Bharat Electronics Limited", "isin": "INE263A01024", "sector": "Defence", "industry": "Aerospace & Defence"},
    {"symbol": "IRCTC", "ticker": "IRCTC.NS", "company_name": "Indian Railway Catering and Tourism Corporation Limited", "isin": "INE335Y01020", "sector": "Consumer Discretionary", "industry": "Travel & Ticketing"},
    {"symbol": "ZOMATO", "ticker": "ZOMATO.NS", "company_name": "Zomato Limited", "isin": "INE758T01015", "sector": "Consumer Discretionary", "industry": "Food Delivery & Quick Commerce"},
    {"symbol": "ETERNAL", "ticker": "ETERNAL.NS", "company_name": "Eternal Limited", "isin": "INE758T01015", "sector": "Consumer Discretionary", "industry": "Food Delivery & Quick Commerce"},
    {"symbol": "BSE", "ticker": "BSE.NS", "company_name": "BSE Limited", "isin": "INE118H01025", "sector": "Financial Services", "industry": "Stock Exchange"},
)


def is_index_or_benchmark_symbol(ticker: str) -> bool:
    """Return whether a ticker is an allowed index, commodity, or comparison proxy symbol."""
    normalized = str(ticker or "").strip().upper()
    return normalized.startswith("^") or normalized in _INDEX_OR_BENCHMARK_SYMBOLS


def is_supported_market_ticker(ticker: str | None) -> bool:
    """Return whether a ticker is an index (^...) or NSE/BSE equity symbol (.NS/.BO)."""
    normalized = str(ticker or "").strip().upper()
    if not normalized:
        return False
    if normalized.startswith("^"):
        return True
    return bool(_MARKET_TICKER_RE.fullmatch(normalized))


def normalize_nse_ticker(
    ticker: str | None,
    *,
    allow_index: bool = False,
    strict_nse: bool = True,
) -> str:
    """Normalize a stock symbol into NSE canonical SYMBOL.NS format."""
    cleaned = str(ticker or "").strip().upper()
    if not cleaned:
        raise ValueError("Ticker symbol cannot be empty")

    if allow_index and is_index_or_benchmark_symbol(cleaned):
        return cleaned

    if cleaned.endswith(".BO"):
        if strict_nse:
            raise ValueError("Only NSE (.NS) equity symbols are supported")
        return cleaned

    if cleaned.endswith(".NS"):
        base = cleaned[:-3]
        if not base or not _NSE_SYMBOL_RE.fullmatch(base):
            raise ValueError(f"Invalid NSE ticker symbol: {cleaned}")
        return f"{base}.NS"

    if "." in cleaned or not _NSE_SYMBOL_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid NSE ticker symbol: {cleaned}")

    return f"{cleaned}.NS"


def extract_nse_symbol(ticker: str | None) -> str:
    """Return the bare NSE symbol without trailing .NS suffix."""
    cleaned = str(ticker or "").strip().upper()
    if cleaned.endswith(".NS"):
        return cleaned[:-3]
    if cleaned.endswith(".BO"):
        return cleaned[:-3]
    return cleaned


def parse_nse_equity_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse the official NSE EQUITY_L.csv master file into normalized NSE company dicts."""
    if not csv_text or not csv_text.strip():
        return []

    reader = csv.DictReader(StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return []

    records: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    for row in reader:
        normalized_row = {
            str(k).strip().upper(): str(v).strip()
            for k, v in row.items()
            if k is not None
        }
        symbol = normalized_row.get("SYMBOL", "").upper()
        if not symbol or symbol in seen_symbols or not _NSE_SYMBOL_RE.fullmatch(symbol):
            continue
        seen_symbols.add(symbol)

        face_value: float | None = None
        raw_fv = normalized_row.get("FACE VALUE", "")
        if raw_fv:
            try:
                face_value = float(raw_fv)
            except ValueError:
                face_value = None

        records.append(
            {
                "symbol": symbol,
                "ticker": f"{symbol}.NS",
                "company_name": normalized_row.get("NAME OF COMPANY") or symbol,
                "series": normalized_row.get("SERIES") or "EQ",
                "listing_date": normalized_row.get("DATE OF LISTING") or None,
                "isin": normalized_row.get("ISIN NUMBER") or None,
                "face_value": face_value,
                "exchange": "NSE",
            }
        )
    return records


class NSEMasterService:
    """Manage NSE-only SYMBOL.NS, company name, and ISIN lookups backed by EQUITY_L.csv and MongoDB."""

    def __init__(
        self,
        *,
        settings: MarketDataSettings | None = None,
        cache_repo: MongoCacheRepository | None = None,
        http_client: SafeHTTPClient | None = None,
    ) -> None:
        """Initialize the NSE company master service with seed records and cache hooks."""
        self._settings = settings or get_settings().market_data
        self._cache = cache_repo or get_cache_repository()
        self._http_client = http_client
        self._refresh_lock = asyncio.Lock()
        self._memory_by_ticker: dict[str, dict[str, Any]] = {}
        self._memory_by_isin: dict[str, dict[str, Any]] = {}
        self._last_csv_sync_iso: str | None = None
        self._load_seed_records()

    def _load_seed_records(self) -> None:
        """Load built-in NSE seed companies and bundled EQUITY_L.csv for instant offline resolution."""
        for item in SEED_NSE_COMPANIES:
            record = {
                "symbol": item["symbol"],
                "ticker": item["ticker"],
                "company_name": item["company_name"],
                "isin": item.get("isin"),
                "series": "EQ",
                "listing_date": None,
                "face_value": None,
                "sector": item.get("sector"),
                "industry": item.get("industry"),
                "exchange": "NSE",
                "source": "nse_master_seed",
                "as_of": None,
                "fetched_at": None,
                "freshness": "cached",
                "delay_label": "Bundled NSE master seed",
            }
            self._memory_by_ticker[record["ticker"]] = record
            if record["isin"]:
                self._memory_by_isin[record["isin"]] = record

        if LOCAL_NSE_MASTER_CSV_PATH.is_file():
            try:
                csv_text = LOCAL_NSE_MASTER_CSV_PATH.read_text(encoding="utf-8-sig", errors="replace")
                for row in parse_nse_equity_csv(csv_text):
                    ticker = row["ticker"]
                    existing = self._memory_by_ticker.get(ticker, {})
                    record = {
                        "symbol": row["symbol"],
                        "ticker": ticker,
                        "company_name": row.get("company_name") or existing.get("company_name") or row["symbol"],
                        "isin": row.get("isin") or existing.get("isin"),
                        "series": row.get("series") or "EQ",
                        "listing_date": row.get("listing_date"),
                        "face_value": row.get("face_value"),
                        "sector": existing.get("sector"),
                        "industry": existing.get("industry"),
                        "exchange": "NSE",
                        "source": "nse_master_csv_local",
                        "as_of": None,
                        "fetched_at": None,
                        "freshness": "cached",
                        "delay_label": "Bundled NSE EQUITY_L.csv",
                    }
                    self._memory_by_ticker[ticker] = record
                    if record["isin"]:
                        self._memory_by_isin[str(record["isin"]).upper()] = record
            except Exception as exc:
                logger.warning("Failed loading local NSE master CSV (%s): %s", LOCAL_NSE_MASTER_CSV_PATH, type(exc).__name__)

    async def refresh_from_csv(self, *, force: bool = False) -> int:
        """Download and parse NSE EQUITY_L.csv via SafeHTTPClient and cache records in MongoDB."""
        async with self._refresh_lock:
            if not force:
                marker = await self._cache.get(
                    COLLECTION_COMPANIES,
                    {"ticker": _MASTER_SYNC_KEY},
                    ttl_seconds=self._settings.master_csv_ttl_seconds,
                    l1_key="nse_master:sync_marker",
                )
                if marker is not None and len(self._memory_by_ticker) > len(SEED_NSE_COMPANIES):
                    return 0

            client = self._http_client or get_safe_http_client(timeout_seconds=15.0)
            urls = [self._settings.nse_master_csv_url]
            fallback_url = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
            if fallback_url not in urls:
                urls.append(fallback_url)

            csv_text = ""
            headers = {
                "User-Agent": "Mozilla/5.0 (compatible; PortSense/3.0)",
                "Accept": "text/csv,application/csv,text/plain,*/*",
            }
            for url in urls:
                try:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 200 and resp.text:
                        csv_text = resp.text
                        break
                except Exception as exc:
                    logger.debug("NSE master CSV fetch attempt failed (%s): %s", url, type(exc).__name__)
                    continue

            if not csv_text and LOCAL_NSE_MASTER_CSV_PATH.is_file():
                try:
                    csv_text = LOCAL_NSE_MASTER_CSV_PATH.read_text(encoding="utf-8-sig", errors="replace")
                except Exception as exc:
                    logger.debug("Local NSE master CSV read failed: %s", type(exc).__name__)

            if not csv_text:
                return 0

            parsed = parse_nse_equity_csv(csv_text)
            if not parsed:
                return 0

            now_iso = utc_now().isoformat()
            self._last_csv_sync_iso = now_iso
            count = await self.ingest_master_records(parsed, fetched_at_iso=now_iso)
            await self._cache.upsert(
                COLLECTION_COMPANIES,
                {"ticker": _MASTER_SYNC_KEY},
                {
                    "symbol": _MASTER_SYNC_KEY,
                    "ticker": _MASTER_SYNC_KEY,
                    "company_name": "NSE Master Sync Marker",
                    "count": count,
                    "source": "nse_master_csv",
                    "as_of": now_iso,
                    "fetched_at": now_iso,
                },
                ttl_seconds=self._settings.master_csv_ttl_seconds,
                l1_key="nse_master:sync_marker",
            )
            return count

    async def ingest_master_records(
        self,
        records: list[dict[str, Any]],
        *,
        fetched_at_iso: str | None = None,
    ) -> int:
        """Store parsed NSE master company records in memory and MongoDB companies collection."""
        now_dt = utc_now()
        now_iso = fetched_at_iso or now_dt.isoformat()
        db = self._cache._resolve_database()
        persisted = 0

        for row in records:
            ticker = normalize_nse_ticker(row.get("ticker") or row.get("symbol"))
            symbol = extract_nse_symbol(ticker)
            seed_existing = self._memory_by_ticker.get(ticker, {})
            doc = {
                "symbol": symbol,
                "ticker": ticker,
                "company_name": row.get("company_name") or seed_existing.get("company_name") or symbol,
                "isin": row.get("isin") or seed_existing.get("isin"),
                "series": row.get("series") or "EQ",
                "listing_date": row.get("listing_date"),
                "face_value": row.get("face_value"),
                "sector": row.get("sector") or seed_existing.get("sector"),
                "industry": row.get("industry") or seed_existing.get("industry"),
                "exchange": "NSE",
                "source": "nse_master_csv",
                "as_of": now_iso,
                "fetched_at": now_iso,
                "freshness": "fresh",
                "delay_label": "Official NSE company master CSV",
            }
            self._memory_by_ticker[ticker] = doc
            if doc["isin"]:
                self._memory_by_isin[str(doc["isin"]).upper()] = doc
            persisted += 1

        if db is not None and persisted > 0:
            try:
                from pymongo import UpdateOne

                ops = []
                for row in records:
                    ticker = normalize_nse_ticker(row.get("ticker") or row.get("symbol"))
                    cached_doc = dict(self._memory_by_ticker[ticker])
                    cached_doc["fetched_at"] = now_dt
                    ops.append(
                        UpdateOne(
                            {"ticker": ticker},
                            {"$set": cached_doc},
                            upsert=True,
                        )
                    )
                if ops:
                    await db[COLLECTION_COMPANIES].bulk_write(ops, ordered=False)
            except Exception as exc:
                logger.warning("Failed bulk persisting NSE master records: %s", type(exc).__name__)

        return persisted

    async def get_company(self, ticker_or_symbol_or_isin: str) -> NSECompanyRecord | None:
        """Resolve an NSE ticker, bare symbol, or ISIN to a normalized NSECompanyRecord."""
        raw = str(ticker_or_symbol_or_isin or "").strip().upper()
        if not raw:
            return None

        if raw.startswith("INE") and len(raw) == 12:
            if raw in self._memory_by_isin:
                return NSECompanyRecord.model_validate(self._memory_by_isin[raw])
            db = self._cache._resolve_database()
            if db is not None:
                doc = await db[COLLECTION_COMPANIES].find_one({"isin": raw}, {"_id": 0})
                if isinstance(doc, dict):
                    doc["fetched_at"] = to_iso_utc(doc.get("fetched_at"))
                    doc["as_of"] = to_iso_utc(doc.get("as_of")) or doc["fetched_at"]
                    return NSECompanyRecord.model_validate(doc)
            return None

        try:
            ticker = normalize_nse_ticker(raw)
        except ValueError:
            return None

        cached = await self._cache.get(
            COLLECTION_COMPANIES,
            {"ticker": ticker},
            ttl_seconds=self._settings.master_csv_ttl_seconds,
            l1_key=f"company_master:{ticker}",
            allow_stale=True,
        )
        if cached is not None:
            return NSECompanyRecord.model_validate(cached)

        mem = self._memory_by_ticker.get(ticker)
        if mem is not None:
            return NSECompanyRecord.model_validate(mem)

        return None

    async def resolve_isin(self, ticker_or_symbol: str) -> str | None:
        """Look up the ISIN code for an NSE symbol or ticker."""
        record = await self.get_company(ticker_or_symbol)
        return record.isin if record is not None else None

    async def search(self, query: str, *, limit: int = 15) -> list[NSECompanyRecord]:
        """Search NSE companies by symbol, ticker, ISIN, or company name."""
        cleaned = str(query or "").strip()
        if not cleaned:
            return []
        upper_q = cleaned.upper()
        lower_q = cleaned.lower()
        cap = max(1, min(int(limit), 50))

        results_by_ticker: dict[str, NSECompanyRecord] = {}
        db = self._cache._resolve_database()
        if db is not None:
            try:
                escaped = re.escape(cleaned)
                cursor = db[COLLECTION_COMPANIES].find(
                    {
                        "ticker": {"$ne": _MASTER_SYNC_KEY},
                        "$or": [
                            {"symbol": {"$regex": f"^{escaped}", "$options": "i"}},
                            {"isin": upper_q},
                            {"company_name": {"$regex": escaped, "$options": "i"}},
                        ],
                    },
                    {"_id": 0},
                ).limit(cap)
                docs = await cursor.to_list(length=cap)
                for doc in docs:
                    doc["fetched_at"] = to_iso_utc(doc.get("fetched_at"))
                    doc["as_of"] = to_iso_utc(doc.get("as_of")) or doc["fetched_at"]
                    rec = NSECompanyRecord.model_validate(doc)
                    results_by_ticker[rec.ticker] = rec
            except Exception as exc:
                logger.debug("MongoDB NSE company search failed: %s", type(exc).__name__)

        if len(results_by_ticker) < cap:
            for ticker, item in self._memory_by_ticker.items():
                if ticker in results_by_ticker:
                    continue
                symbol = str(item.get("symbol", "")).upper()
                isin = str(item.get("isin") or "").upper()
                name = str(item.get("company_name", "")).lower()
                if symbol.startswith(upper_q) or upper_q in symbol or upper_q == isin or lower_q in name:
                    results_by_ticker[ticker] = NSECompanyRecord.model_validate(item)
                    if len(results_by_ticker) >= cap:
                        break

        sorted_results = sorted(
            results_by_ticker.values(),
            key=lambda r: (0 if r.symbol.startswith(upper_q) else 1, r.symbol),
        )
        return sorted_results[:cap]


_default_nse_master: NSEMasterService | None = None
_master_lock = threading.Lock()


def get_nse_master_service() -> NSEMasterService:
    """Return the shared singleton NSEMasterService instance."""
    global _default_nse_master
    if _default_nse_master is None:
        with _master_lock:
            if _default_nse_master is None:
                _default_nse_master = NSEMasterService()
    return _default_nse_master
