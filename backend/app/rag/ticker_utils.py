"""Reusable ticker normalization and query-variant helpers for RAG flows."""

from __future__ import annotations

from collections.abc import Iterable
import re

EXCHANGE_SUFFIXES: tuple[str, ...] = (".NS", ".BO")

EXCHANGE_OR_INDEX_IDENTIFIERS: frozenset[str] = frozenset(
    {
        "NIFTY",
        "NIFTY50",
        "NIFTY 50",
        "SENSEX",
        "BANKNIFTY",
        "NSE",
        "BSE",
        "INDIA",
        "MARKET",
        "MACRO",
        "RBI",
        "SEBI",
    }
)

DOCUMENT_PLACEHOLDER_LABELS: frozenset[str] = frozenset(
    {
        "GENERAL",
        "GENRAL",
        "FAQ",
        "POLICY",
        "DOCUMENT",
        "DOC",
        "UNKNOWN",
        "NONE",
        "ALL",
        "AUTO",
        "N/A",
        "NA",
    }
)

# Listed exchange companies whose bare symbol collides with an exchange name.
LISTED_EXCHANGE_COMPANY_BASES: frozenset[str] = frozenset({"BSE"})

GENERIC_IDENTIFIERS: frozenset[str] = (
    EXCHANGE_OR_INDEX_IDENTIFIERS | DOCUMENT_PLACEHOLDER_LABELS
)

_BARE_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&_-]{0,25}$")


def normalize_ticker(ticker: str | None) -> str:
    """Normalize whitespace and casing while preserving suffixes and generic tags."""
    if ticker is None:
        return ""
    return str(ticker).strip().upper()


def strip_exchange_suffix(ticker: str | None) -> str:
    """Return the base symbol without trailing .NS or .BO suffix."""
    normalized = normalize_ticker(ticker)
    for suffix in EXCHANGE_SUFFIXES:
        if normalized.endswith(suffix):
            return normalized[: -len(suffix)]
    return normalized


def is_generic_identifier(ticker: str | None) -> bool:
    """Return whether a normalized ticker represents a generic or index identifier."""
    normalized = normalize_ticker(ticker)
    if not normalized:
        return False
    return normalized.startswith("^") or normalized in GENERIC_IDENTIFIERS


def expand_ticker_variants(tickers: Iterable[str] | None) -> list[str]:
    """Expand tickers for retrieval without making cross-exchange assumptions.

    - Generic identifiers (e.g. NIFTY, SENSEX, ^NSEI) stay exact.
    - Explicit exchange tickers (e.g. RELIANCE.NS, TCS.BO) match themselves and
      their bare base symbol (e.g. RELIANCE), without cross-matching .NS <-> .BO.
    - Bare equity symbols (e.g. INFY) match themselves plus .NS and .BO variants.
    """
    if not tickers:
        return []

    variants: list[str] = []
    seen: set[str] = set()

    def _add(value: str) -> None:
        if value and value not in seen:
            seen.add(value)
            variants.append(value)

    for raw in tickers:
        normalized = normalize_ticker(raw)
        if not normalized:
            continue

        _add(normalized)
        if is_generic_identifier(normalized):
            continue

        if normalized.endswith(EXCHANGE_SUFFIXES):
            _add(strip_exchange_suffix(normalized))
            continue

        if "." not in normalized and _BARE_SYMBOL_RE.fullmatch(normalized):
            for suffix in EXCHANGE_SUFFIXES:
                _add(f"{normalized}{suffix}")

    return variants


def tickers_match(
    document_ticker: str | None,
    filter_tickers: Iterable[str] | None,
) -> bool:
    """Return whether a document's ticker matches any normalized filter variant."""
    expanded = expand_ticker_variants(filter_tickers)
    if not expanded:
        return True
    normalized_doc = normalize_ticker(document_ticker)
    if not normalized_doc:
        return False
    return normalized_doc in set(expanded)
