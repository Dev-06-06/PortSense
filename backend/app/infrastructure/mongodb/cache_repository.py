"""Two-tier L1 memory + L2 MongoDB cache repository for normalized market and fundamental data."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any


logger = logging.getLogger(__name__)

COLLECTION_COMPANIES = "companies"
COLLECTION_MARKET_SNAPSHOTS = "company_market_snapshots"
COLLECTION_PRICE_HISTORY = "company_price_history"
COLLECTION_FINANCIALS = "company_financials"
COLLECTION_SHAREHOLDING = "company_shareholding"
COLLECTION_CORPORATE_ACTIONS = "company_corporate_actions"
COLLECTION_NEWS = "company_news"
COLLECTION_MUTUAL_FUNDS = "mutual_funds_cache"


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def parse_utc_datetime(value: Any) -> datetime | None:
    """Parse a datetime or ISO-8601 string into a timezone-aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def to_iso_utc(value: Any) -> str | None:
    """Format a datetime or ISO string as a canonical UTC ISO-8601 string."""
    parsed = parse_utc_datetime(value)
    if parsed is not None:
        return parsed.astimezone(timezone.utc).isoformat()
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def compute_freshness_status(
    fetched_at: Any,
    ttl_seconds: int,
    *,
    now: datetime | None = None,
    delayed: bool = False,
) -> tuple[bool, str]:
    """Check whether cached data is still within its TTL and return a freshness label."""
    parsed = parse_utc_datetime(fetched_at)
    if parsed is None:
        return False, "stale"
    reference_now = now or utc_now()
    age_seconds = max(0.0, (reference_now - parsed).total_seconds())
    if age_seconds <= max(1, int(ttl_seconds)):
        return True, ("delayed" if delayed else "cached")
    return False, "stale"


class MongoCacheRepository:
    """Read-through L1 in-memory + L2 MongoDB cache preserving provenance and freshness."""

    def __init__(
        self,
        database: Any | None = None,
        *,
        l1_maxsize: int = 512,
    ) -> None:
        """Initialize the cache repository with an optional injected MongoDB database."""
        self._database = database
        self._l1_maxsize = max(32, int(l1_maxsize))
        self._l1: dict[str, tuple[float, float, dict[str, Any]]] = {}
        self._l1_lock = threading.Lock()

    def _resolve_database(self) -> Any | None:
        """Return the injected MongoDB database or the active global database if connected."""
        if self._database is not None:
            return self._database
        from app.database.db import get_database, get_mongo_client

        if get_mongo_client() is None:
            return None
        try:
            return get_database()
        except Exception:
            return None

    def _l1_get(
        self,
        l1_key: str,
        ttl_seconds: int,
        *,
        allow_stale: bool = False,
    ) -> tuple[dict[str, Any] | None, bool]:
        """Retrieve a cloned document from L1 memory cache if present and eligible."""
        now_mono = time.monotonic()
        with self._l1_lock:
            entry = self._l1.get(l1_key)
            if entry is None:
                return None, False
            stored_mono, _stored_ttl, doc = entry
            is_fresh = (now_mono - stored_mono) <= max(1, int(ttl_seconds))
            if is_fresh or allow_stale:
                return copy.deepcopy(doc), is_fresh
            return None, False

    def _l1_set(self, l1_key: str, ttl_seconds: int, doc: dict[str, Any]) -> None:
        """Store a cloned document in the bounded L1 memory cache."""
        now_mono = time.monotonic()
        with self._l1_lock:
            if len(self._l1) >= self._l1_maxsize and l1_key not in self._l1:
                oldest_key = min(self._l1.items(), key=lambda item: item[1][0])[0]
                self._l1.pop(oldest_key, None)
            self._l1[l1_key] = (now_mono, float(ttl_seconds), copy.deepcopy(doc))

    def clear_l1(self) -> None:
        """Clear all entries from the in-process L1 memory cache."""
        with self._l1_lock:
            self._l1.clear()

    async def get(
        self,
        collection_name: str,
        key_filter: dict[str, Any],
        *,
        ttl_seconds: int,
        l1_key: str | None = None,
        allow_stale: bool = False,
        delayed: bool = False,
    ) -> dict[str, Any] | None:
        """Fetch a cached document from L1 memory or L2 MongoDB with freshness metadata."""
        effective_l1_key = l1_key or f"{collection_name}:{sorted(key_filter.items())}"
        l1_doc, l1_fresh = self._l1_get(effective_l1_key, ttl_seconds, allow_stale=False)
        if l1_doc is not None and l1_fresh:
            l1_doc["fetched_at"] = to_iso_utc(l1_doc.get("fetched_at"))
            l1_doc["as_of"] = to_iso_utc(l1_doc.get("as_of")) or l1_doc["fetched_at"]
            l1_doc["freshness"] = "delayed" if delayed else "cached"
            return l1_doc

        db = self._resolve_database()
        if db is not None:
            try:
                doc = await db[collection_name].find_one(key_filter, {"_id": 0})
            except Exception as exc:
                logger.warning(
                    "Mongo cache read failed for %s: %s",
                    collection_name,
                    type(exc).__name__,
                )
                doc = None

            if isinstance(doc, dict):
                is_fresh, label = compute_freshness_status(
                    doc.get("fetched_at"),
                    ttl_seconds,
                    delayed=delayed,
                )
                normalized = dict(doc)
                normalized["fetched_at"] = to_iso_utc(normalized.get("fetched_at"))
                normalized["as_of"] = (
                    to_iso_utc(normalized.get("as_of")) or normalized["fetched_at"]
                )
                normalized["freshness"] = label
                if is_fresh:
                    self._l1_set(effective_l1_key, ttl_seconds, normalized)
                    return normalized
                if allow_stale:
                    normalized["freshness"] = "stale"
                    return normalized

        if allow_stale:
            l1_stale, _ = self._l1_get(effective_l1_key, ttl_seconds, allow_stale=True)
            if l1_stale is not None:
                l1_stale["fetched_at"] = to_iso_utc(l1_stale.get("fetched_at"))
                l1_stale["as_of"] = to_iso_utc(l1_stale.get("as_of")) or l1_stale["fetched_at"]
                l1_stale["freshness"] = "stale"
                return l1_stale

        return None

    async def upsert(
        self,
        collection_name: str,
        key_filter: dict[str, Any],
        document: dict[str, Any],
        *,
        ttl_seconds: int = 3600,
        l1_key: str | None = None,
    ) -> dict[str, Any]:
        """Persist a normalized document into L1 memory and L2 MongoDB cache."""
        now_dt = utc_now()
        fetched_dt = parse_utc_datetime(document.get("fetched_at")) or now_dt
        as_of_value = document.get("as_of") or fetched_dt.isoformat()

        stored_doc = copy.deepcopy(document)
        stored_doc.update(key_filter)
        stored_doc["fetched_at"] = fetched_dt
        stored_doc["as_of"] = as_of_value

        db = self._resolve_database()
        if db is not None:
            try:
                await db[collection_name].update_one(
                    key_filter,
                    {"$set": stored_doc},
                    upsert=True,
                )
            except Exception as exc:
                logger.warning(
                    "Mongo cache write failed for %s: %s",
                    collection_name,
                    type(exc).__name__,
                )

        public_doc = copy.deepcopy(stored_doc)
        public_doc["fetched_at"] = fetched_dt.isoformat()
        public_doc["as_of"] = to_iso_utc(as_of_value) or public_doc["fetched_at"]

        effective_l1_key = l1_key or f"{collection_name}:{sorted(key_filter.items())}"
        self._l1_set(effective_l1_key, ttl_seconds, public_doc)
        return public_doc


_default_cache_repository: MongoCacheRepository | None = None
_repo_lock = threading.Lock()


def get_cache_repository() -> MongoCacheRepository:
    """Return the shared default two-tier MongoCacheRepository instance."""
    global _default_cache_repository
    if _default_cache_repository is None:
        with _repo_lock:
            if _default_cache_repository is None:
                _default_cache_repository = MongoCacheRepository()
    return _default_cache_repository
