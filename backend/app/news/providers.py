"""News provider adapters (NewsData.io, GNews, and Google News RSS) using SafeHTTPClient."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import email.utils as _email_utils
import html
import logging
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

import feedparser

from app.core.config import NewsSettings, get_settings
from app.infrastructure.outbound_http import SafeHTTPClient, get_safe_http_client


logger = logging.getLogger(__name__)

COMPANY_SEARCH_NAMES: dict[str, str] = {
    "RELIANCE.NS": "Reliance Industries stock NSE",
    "INFY.NS": "Infosys stock NSE",
    "TCS.NS": "TCS Tata Consultancy stock NSE",
    "HDFCBANK.NS": "HDFC Bank stock NSE",
    "ICICIBANK.NS": "ICICI Bank stock NSE",
    "SBIN.NS": "State Bank India SBI stock NSE",
    "AXISBANK.NS": "Axis Bank stock NSE",
    "KOTAKBANK.NS": "Kotak Mahindra Bank stock NSE",
    "TATASTEEL.NS": "Tata Steel stock NSE",
    "JSWSTEEL.NS": "JSW Steel stock NSE",
    "ADANIPOWER.NS": "Adani Power stock NSE",
    "ADANIENT.NS": "Adani Enterprises stock NSE",
    "SUNPHARMA.NS": "Sun Pharma stock NSE",
    "DRREDDY.NS": "Dr Reddys stock NSE",
    "CIPLA.NS": "Cipla stock NSE",
    "WIPRO.NS": "Wipro stock NSE",
    "HCLTECH.NS": "HCL Technologies stock NSE",
    "TECHM.NS": "Tech Mahindra stock NSE",
    "BAJFINANCE.NS": "Bajaj Finance stock NSE",
    "BAJAJFINSV.NS": "Bajaj Finserv stock NSE",
    "MARUTI.NS": "Maruti Suzuki stock NSE",
    "TATAMOTORS.NS": "Tata Motors stock NSE",
    "ONGC.NS": "ONGC oil stock NSE",
    "NTPC.NS": "NTPC power stock NSE",
    "POWERGRID.NS": "Power Grid stock NSE",
    "LT.NS": "Larsen Toubro L&T stock NSE",
    "HINDUNILVR.NS": "Hindustan Unilever stock NSE",
    "ITC.NS": "ITC stock NSE",
    "TITAN.NS": "Titan stock NSE",
    "ASIANPAINT.NS": "Asian Paints stock NSE",
    "ZOMATO.NS": "Zomato stock NSE",
    "BHARTIARTL.NS": "Bharti Airtel stock NSE",
    "COALINDIA.NS": "Coal India stock NSE",
    "ULTRACEMCO.NS": "UltraTech Cement stock NSE",
    "NESTLEIND.NS": "Nestle India stock NSE",
    "DIVISLAB.NS": "Divis Laboratories stock NSE",
}

SENTIMENT_QUERIES: dict[str, str] = {
    "RELIANCE.NS": "Reliance Industries OR RIL share price OR earnings OR results OR Jio OR NSE",
    "INFY.NS": "Infosys OR INFY share price OR earnings OR results OR guidance OR IT sector OR NSE",
    "TCS.NS": '"Tata Consultancy" OR TCS share price OR earnings OR results OR revenue OR NSE',
    "HDFCBANK.NS": '"HDFC Bank" share price OR earnings OR results OR NPA OR deposits OR NSE',
    "ICICIBANK.NS": '"ICICI Bank" share price OR earnings OR results OR NPA OR loans OR NSE',
    "SBIN.NS": '"State Bank" OR SBI share price OR earnings OR results OR NPA OR profit OR NSE',
    "AXISBANK.NS": '"Axis Bank" share price OR earnings OR results OR NPA OR credit OR NSE',
    "KOTAKBANK.NS": '"Kotak Bank" OR "Kotak Mahindra" share price OR earnings OR results OR NSE',
    "WIPRO.NS": "Wipro share price OR earnings OR results OR guidance OR deal wins OR NSE",
    "HCLTECH.NS": '"HCL Tech" OR HCLTech share price OR earnings OR results OR deal wins OR NSE',
    "TECHM.NS": '"Tech Mahindra" share price OR earnings OR results OR deal wins OR NSE',
    "TATASTEEL.NS": '"Tata Steel" share price OR earnings OR results OR steel OR capacity OR NSE',
    "JSWSTEEL.NS": '"JSW Steel" share price OR earnings OR results OR steel OR production OR NSE',
    "SUNPHARMA.NS": '"Sun Pharma" OR "Sun Pharmaceutical" share price OR earnings OR FDA OR NSE',
    "DRREDDY.NS": '"Dr Reddy" share price OR earnings OR results OR FDA OR generic OR NSE',
    "CIPLA.NS": "Cipla share price OR earnings OR results OR FDA OR drug approval OR NSE",
    "HINDUNILVR.NS": '"Hindustan Unilever" OR HUL share price OR earnings OR FMCG OR NSE',
    "ITC.NS": "ITC share price OR earnings OR results OR FMCG OR dividend OR NSE",
    "BAJFINANCE.NS": '"Bajaj Finance" share price OR earnings OR results OR AUM OR NBFC OR NSE',
    "BAJAJFINSV.NS": '"Bajaj Finserv" share price OR earnings OR results OR insurance OR NSE',
    "MARUTI.NS": 'Maruti OR "Maruti Suzuki" share price OR earnings OR auto sales OR EV OR NSE',
    "TATAMOTORS.NS": '"Tata Motors" OR JLR share price OR earnings OR auto sales OR EV OR NSE',
    "ONGC.NS": 'ONGC OR "Oil Natural Gas" share price OR earnings OR crude OR gas OR NSE',
    "NTPC.NS": "NTPC share price OR earnings OR results OR power OR renewable OR NSE",
    "LT.NS": '"Larsen Toubro" OR "L and T" share price OR earnings OR order wins OR NSE',
    "HAL.NS": 'HAL OR "Hindustan Aeronautics" share price OR earnings OR defence OR NSE',
    "BEL.NS": 'BEL OR "Bharat Electronics" share price OR earnings OR defence OR NSE',
    "IRCTC.NS": "IRCTC share price OR earnings OR results OR railway OR bookings OR NSE",
}

CATEGORY_QUERIES: dict[str, str] = {
    "all": 'NSE OR BSE OR Nifty OR Sensex OR "stock market" OR "share price" OR "Indian market" OR "Dalal Street"',
    "market": 'Nifty OR Sensex OR NSE OR BSE OR "stock market" OR "market rally" OR "market crash" OR FII OR DII OR "Dalal Street"',
    "banking": '"HDFC Bank" OR "ICICI Bank" OR SBI OR "Axis Bank" OR "Kotak Bank" OR RBI OR "repo rate" OR "bank nifty" OR NBFC',
    "it": 'Infosys OR TCS OR Wipro OR "HCL Tech" OR "Tech Mahindra" OR "IT sector" OR "Nifty IT" OR "deal wins"',
    "pharma": '"Sun Pharma" OR "Dr Reddy" OR Cipla OR Divis OR Lupin OR "pharma sector" OR "Nifty Pharma" OR USFDA',
    "auto": 'Maruti OR "Tata Motors" OR Mahindra OR "Hero MotoCorp" OR "Bajaj Auto" OR "auto sector" OR "Nifty Auto"',
    "energy": 'ONGC OR Reliance OR NTPC OR "Power Grid" OR "Coal India" OR "Adani Power" OR "energy sector" OR "crude oil"',
    "finance": '"Bajaj Finance" OR "Bajaj Finserv" OR HDFC OR "Muthoot Finance" OR "Shriram Finance" OR AUM OR "wealth management"',
    "mf": '"mutual fund" OR SIP OR NAV OR AMFI OR "fund house" OR "equity fund" OR ELSS OR NFO',
    "ipo": 'IPO OR "initial public offering" OR "IPO listing" OR "IPO allotment" OR "NSE listing" OR "mainboard IPO"',
    "economy": '"India GDP" OR inflation OR CPI OR "repo rate" OR "RBI policy" OR "fiscal deficit" OR "India economy"',
    "sebi": 'SEBI OR "Securities Exchange Board" OR "market regulator" OR "SEBI circular" OR "F&O ban"',
    "policy": '"Union Budget" OR "finance ministry" OR FDI OR "Make in India" OR "PLI scheme" OR GST OR "corporate tax"',
    "rupee": '"Indian rupee" OR "USD INR" OR "forex reserves" OR "RBI intervention" OR "exchange rate"',
}

CATEGORY_NEWSDATA_KEYWORDS: dict[str, str] = {
    "all": "NSE Nifty Sensex Indian stock market",
    "market": "Nifty Sensex FII DII Indian stock market",
    "banking": "RBI banking HDFC SBI ICICI bank nifty",
    "it": "Infosys TCS Wipro HCLTech IT sector India",
    "pharma": "Sun Pharma Cipla Dr Reddy pharma India",
    "auto": "Maruti Tata Motors Mahindra auto sales India",
    "energy": "Reliance ONGC NTPC power oil India",
    "finance": "Bajaj Finance NBFC Indian financial services",
    "mf": "mutual fund SIP AMFI India",
    "ipo": "India IPO NSE listing",
    "economy": "India GDP inflation CPI RBI monetary policy",
    "sebi": "SEBI stock market regulation India",
    "policy": "Union Budget finance ministry GST PLI India",
    "rupee": "Indian rupee USD INR forex reserves",
}


def _truncate_text(text: str, max_chars: int) -> str:
    """Truncate text cleanly at a word boundary without cutting mid-word when possible."""
    cleaned = str(text or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    truncated = cleaned[:max_chars].rsplit(" ", 1)[0]
    return truncated or cleaned[:max_chars]


def _format_pub_date(raw_pub: str | None) -> tuple[str, str | None]:
    """Parse an upstream timestamp into both display 'DD Mon YYYY' and ISO-8601 UTC."""
    text = str(raw_pub or "").strip()
    if not text:
        return "", None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.strftime("%d %b %Y"), parsed.astimezone(timezone.utc).isoformat()
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return parsed.strftime("%d %b %Y"), parsed.isoformat()
        except Exception:
            continue
    try:
        parsed = _email_utils.parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.strftime("%d %b %Y"), parsed.astimezone(timezone.utc).isoformat()
    except Exception:
        return text[:10], None


def _ticker_query_and_company(ticker: str) -> tuple[str, str]:
    """Build a search query and readable company name for an NSE ticker."""
    normalized = str(ticker or "").strip().upper()
    company_raw = COMPANY_SEARCH_NAMES.get(
        normalized,
        normalized.replace(".NS", "").replace(".BO", ""),
    )
    company_name = company_raw.split(" stock", 1)[0].strip()
    query = SENTIMENT_QUERIES.get(
        normalized,
        f"{company_name} share price OR earnings OR results OR NSE",
    )
    return query, company_name


class NewsDataAdapter:
    """Async adapter for NewsData.io Indian financial news via SafeHTTPClient."""

    provider_name = "newsdata.io"

    def __init__(
        self,
        *,
        settings: NewsSettings | None = None,
        http_client: SafeHTTPClient | None = None,
    ) -> None:
        """Initialize the NewsData.io adapter with typed settings and SafeHTTPClient."""
        self._settings = settings or get_settings().news
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        """Return whether NEWSDATA_API_KEY is available."""
        return bool(self._settings.newsdata_api_key)

    async def search(
        self,
        *,
        query: str,
        category: str | None = None,
        max_items: int = 10,
    ) -> list[dict[str, Any]]:
        """Fetch latest English Indian business/market news from NewsData.io."""
        api_key = self._settings.newsdata_api_key
        if not api_key:
            return []

        params: dict[str, Any] = {
            "apikey": api_key,
            "q": query,
            "country": "in",
            "language": "en",
        }
        if category and category in {"market", "business", "finance", "economy"}:
            params["category"] = "business"

        client = self._http_client or get_safe_http_client(timeout_seconds=10.0)
        try:
            resp = await client.get(self._settings.newsdata_base_url, params=params)
            if resp.status_code in (401, 403, 429):
                return []
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            logger.debug("NewsData.io request failed: %s", type(exc).__name__)
            return []

        articles: list[dict[str, Any]] = []
        for item in (payload.get("results") or [])[:max_items]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            description = str(item.get("description") or "").strip()
            url = str(item.get("link") or item.get("url") or "").strip()
            image = str(item.get("image_url") or "").strip()
            source_name = str(item.get("source_name") or item.get("source_id") or "").strip()
            pub_display, pub_iso = _format_pub_date(item.get("pubDate"))
            articles.append(
                {
                    "title": title,
                    "description": description,
                    "summary": description,
                    "url": url,
                    "articleUrl": url,
                    "image": image,
                    "pubDate": pub_display or str(item.get("pubDate") or ""),
                    "published_at": pub_iso,
                    "source": source_name,
                    "sourceName": source_name,
                    "sourceUrl": str(item.get("source_url") or "").strip(),
                }
            )
        return articles


class GNewsAdapter:
    """Async adapter for GNews Indian stock and market search via SafeHTTPClient."""

    provider_name = "gnews"

    def __init__(
        self,
        *,
        settings: NewsSettings | None = None,
        http_client: SafeHTTPClient | None = None,
    ) -> None:
        """Initialize the GNews adapter with configured keys and SafeHTTPClient."""
        self._settings = settings or get_settings().news
        self._http_client = http_client
        self._semaphore = asyncio.Semaphore(3)

    @property
    def is_configured(self) -> bool:
        """Return whether at least one GNews API key is configured."""
        return bool(self._settings.gnews_keys)

    async def search(
        self,
        *,
        query: str,
        days_back: int = 7,
        max_items: int = 10,
    ) -> list[dict[str, Any]]:
        """Query GNews API across configured keys and normalize matching articles."""
        if not self._settings.gnews_keys:
            return []

        from_date = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        client = self._http_client or get_safe_http_client(timeout_seconds=10.0)

        async with self._semaphore:
            for api_key in self._settings.gnews_keys:
                if not api_key:
                    continue
                url = (
                    "https://gnews.io/api/v4/search"
                    f"?q={urllib.parse.quote(query)}"
                    f"&lang=en&country=in&max={max(1, min(max_items, 10))}"
                    f"&from={from_date}"
                    "&sortby=publishedAt"
                    f"&apikey={api_key}"
                )
                try:
                    resp = await client.get(url)
                    if resp.status_code in (401, 403):
                        continue
                    if resp.status_code == 429:
                        await asyncio.sleep(1)
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                except Exception:
                    continue

                articles: list[dict[str, Any]] = []
                for item in data.get("articles") or []:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title") or "").strip()
                    if not title:
                        continue
                    description = str(item.get("description") or "").strip()
                    article_url = str(item.get("url") or "").strip()
                    src_obj = item.get("source") if isinstance(item.get("source"), dict) else {}
                    source_name = str(src_obj.get("name") or "").strip()
                    pub_display, pub_iso = _format_pub_date(item.get("publishedAt"))
                    articles.append(
                        {
                            "title": title,
                            "description": description,
                            "summary": description,
                            "url": article_url,
                            "articleUrl": article_url,
                            "image": str(item.get("image") or "").strip(),
                            "pubDate": pub_display or str(item.get("publishedAt") or ""),
                            "published_at": pub_iso,
                            "source": source_name,
                            "sourceName": source_name,
                            "sourceUrl": str(src_obj.get("url") or "").strip(),
                        }
                    )
                if articles:
                    return articles
        return []


class GoogleNewsRSSAdapter:
    """Async adapter for Google News India RSS feeds via SafeHTTPClient."""

    provider_name = "google_news_rss"

    def __init__(self, *, http_client: SafeHTTPClient | None = None) -> None:
        """Initialize the Google News RSS fallback adapter."""
        self._http_client = http_client

    async def search(
        self,
        *,
        query: str,
        max_age_days: int = 14,
        max_items: int = 12,
        when: str = "w",
    ) -> list[dict[str, Any]]:
        """Fetch and parse recent Google News RSS items via SafeHTTPClient."""
        rss_url = (
            "https://news.google.com/rss/search"
            f"?q={urllib.parse.quote(query)}"
            f"&hl=en-IN&gl=IN&ceid=IN:en&tbs=qdr:{when}"
        )
        client = self._http_client or get_safe_http_client(timeout_seconds=10.0)
        try:
            resp = await client.get(rss_url)
            resp.raise_for_status()
        except Exception as exc:
            logger.debug("Google News RSS failed: %s", type(exc).__name__)
            return []

        cutoff = time.time() - (max_age_days * 24 * 3600)
        articles: list[dict[str, Any]] = []

        # Parse with feedparser first for robust RSS entity handling; fallback to ElementTree.
        feed = feedparser.parse(resp.content)
        entries = getattr(feed, "entries", None) or []
        if entries:
            for entry in entries[: max_items * 2]:
                title = str(entry.get("title") or "").strip().replace("\ufffd", "'")
                title = html.unescape(title)
                if "\xa0\xa0" in title:
                    title = title.split("\xa0\xa0")[0].strip()
                title = re.sub(r"\s*-\s*[^-]+$", "", title).strip()
                if not title:
                    continue

                raw_pub = entry.get("published") or entry.get("updated") or ""
                pub_ts = 0.0
                if raw_pub:
                    try:
                        pub_ts = _email_utils.parsedate_to_datetime(raw_pub).timestamp()
                    except Exception:
                        pub_ts = 0.0
                if pub_ts > 0 and pub_ts < cutoff:
                    continue

                pub_display, pub_iso = _format_pub_date(raw_pub)
                summary = re.sub(r"<[^>]+>", "", str(entry.get("summary") or "")).strip()
                summary = html.unescape(summary)
                if "\xa0\xa0" in summary:
                    summary = summary.split("\xa0\xa0")[0].strip()

                link = str(entry.get("link") or "").strip()
                src_info = entry.get("source")
                source_name = (
                    str(src_info.get("title") or "").strip()
                    if isinstance(src_info, dict)
                    else ""
                )
                articles.append(
                    {
                        "title": title,
                        "description": summary,
                        "summary": summary,
                        "url": link,
                        "articleUrl": link,
                        "image": "",
                        "pubDate": pub_display,
                        "published_at": pub_iso,
                        "source": source_name,
                        "sourceName": source_name,
                        "sourceUrl": "",
                    }
                )
                if len(articles) >= max_items:
                    break
            return articles

        try:
            root = ET.fromstring(resp.text)
            for item in root.findall("./channel/item")[:max_items]:
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                link = (item.findtext("link") or "").strip()
                raw_pub = (item.findtext("pubDate") or "").strip()
                pub_display, pub_iso = _format_pub_date(raw_pub)
                source_el = item.find("source")
                source_name = (source_el.text or "").strip() if source_el is not None else ""
                articles.append(
                    {
                        "title": title,
                        "description": "",
                        "summary": "",
                        "url": link,
                        "articleUrl": link,
                        "image": "",
                        "pubDate": pub_display,
                        "published_at": pub_iso,
                        "source": source_name,
                        "sourceName": source_name,
                        "sourceUrl": "",
                    }
                )
        except Exception:
            return []
        return articles
