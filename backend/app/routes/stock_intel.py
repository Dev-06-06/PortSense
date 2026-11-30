"""Authenticated stock intelligence route combining market snapshots, fundamentals, technicals, and Gemini news sentiment."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
import json
import logging
import re
import threading
from typing import Any

from cachetools import TTLCache
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorCollection

from app.auth.verify_token import get_current_user
from app.business_logic.technical_indicators import get_technical_indicators
from app.database.dependencies import get_holdings_collection
from app.fundamentals import get_fundamentals_service
from app.gemini.gemini_services import get_gemini_response
from app.infrastructure.mongodb.cache_repository import utc_now
from app.market_data import get_market_data_service, normalize_nse_ticker
from app.market_data.yfinance_adapter import YFinanceAdapter
from app.news import get_news_service
from app.news.providers import _truncate_text
from app.rag.news_embedder import embed_and_store_articles


router = APIRouter()
logger = logging.getLogger(__name__)

_stock_intel_gemini_cache: TTLCache = TTLCache(maxsize=50, ttl=600)
_gemini_cache_lock = threading.Lock()

NEWS_REASONING_FALLBACK = (
    "Recent news coverage is mixed and does not show a strong directional sentiment."
)
RIPPLE_EFFECT_FALLBACK = (
    "Current developments do not yet show a clear second-order spillover across the market. "
    "Watch sector peers, key suppliers/customers, and benchmark indices for confirmation."
)


def _parse_published_at(value: Any) -> datetime | None:
    """Parse common news publication date strings into timezone-aware UTC datetimes."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    text = str(value).strip()
    if not text:
        return None

    for format_string in ("%d %b %Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            parsed = datetime.strptime(text, format_string)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except Exception:
            continue

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _to_float(value: Any, digits: int | None = None) -> float | None:
    """Safely convert a scalar value into float with optional rounding."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, digits) if digits is not None else number


def _rsi_zone(rsi_value: Any) -> str:
    """Describe the RSI zone label for prompt context."""
    rsi = _to_float(rsi_value)
    if rsi is None:
        return "Neutral zone"
    if rsi > 70:
        return "Overbought (>70) — watch for reversal"
    if rsi < 30:
        return "Oversold (<30) — watch for bounce"
    return "Neutral zone"


def _format_date(value: Any) -> str | None:
    """Convert date/datetime/Timestamp values into ISO date strings."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return value.to_pydatetime().date().isoformat()
    except Exception:
        pass
    text = str(value).strip()
    return text or None


def _default_fast_data(ticker: str) -> dict[str, Any]:
    """Return a safe fallback stock data dictionary when upstream fetches fail."""
    return {
        "company_name": ticker,
        "sector": "Unknown",
        "industry": "Unknown",
        "price": None,
        "change_pct": None,
        "change_rs": None,
        "volume": None,
        "average_volume": None,
        "volume_ratio": None,
        "unusual_volume": False,
        "week52_high": None,
        "week52_low": None,
        "market_cap": None,
        "pe_ratio": 0.0,
        "debt_equity": "N/A",
        "revenue_growth": "N/A",
        "profit_margins": "N/A",
        "recommendation": "N/A",
        "next_dividend_date": None,
        "next_dividend_amount": None,
        "next_earnings": None,
        "source": "unavailable",
        "as_of": None,
        "fetched_at": utc_now().isoformat(),
        "freshness": "unavailable",
        "delay_label": "Market data unavailable",
    }


def _collect_fast_data(ticker: str) -> dict[str, Any]:
    """Synchronously collect snapshot and supplemental fundamentals for legacy tool callers."""
    try:
        adapter = YFinanceAdapter()
        snap = adapter.fetch_snapshot(ticker, include_extended=True)
        supp = adapter.fetch_supplemental_info(ticker)
        info = supp.get("info") if isinstance(supp.get("info"), dict) else {}
        calendar = supp.get("calendar")

        raw_de = _to_float(info.get("debtToEquity"))
        debt_equity: float | str = round(raw_de / 100.0, 2) if raw_de is not None else "N/A"
        rev = _to_float(info.get("revenueGrowth"))
        revenue_growth = f"{round(rev * 100, 1)}%" if rev is not None else "N/A"
        pm = _to_float(info.get("profitMargins"))
        profit_margins = f"{round(pm * 100, 1)}%" if pm is not None else "N/A"
        analyst = info.get("recommendationKey") or info.get("averageAnalystRating")
        recommendation = str(analyst).replace("-", " ").title() if analyst else "N/A"

        next_dividend_date = None
        next_dividend_amount = _to_float(info.get("dividendRate"), digits=2)
        next_earnings = None
        if isinstance(calendar, dict):
            next_dividend_date = _format_date(
                calendar.get("Dividend Date") or calendar.get("Ex-Dividend Date")
            )
            earnings = calendar.get("Earnings Date")
            if isinstance(earnings, list):
                earnings = earnings[0] if earnings else None
            next_earnings = _format_date(earnings)

        return {
            "company_name": snap.get("company_name") or ticker,
            "sector": snap.get("sector") or "Unknown",
            "industry": snap.get("industry") or "Unknown",
            "price": snap.get("current_price"),
            "change_pct": snap.get("change_pct"),
            "change_rs": snap.get("change_rs"),
            "volume": snap.get("volume"),
            "average_volume": snap.get("average_volume"),
            "volume_ratio": snap.get("volume_ratio"),
            "unusual_volume": bool(snap.get("unusual_volume")),
            "week52_high": snap.get("week52_high"),
            "week52_low": snap.get("week52_low"),
            "market_cap": snap.get("market_cap"),
            "pe_ratio": round(_to_float(info.get("trailingPE")) or 0.0, 2),
            "debt_equity": debt_equity,
            "revenue_growth": revenue_growth,
            "profit_margins": profit_margins,
            "recommendation": recommendation,
            "next_dividend_date": next_dividend_date,
            "next_dividend_amount": next_dividend_amount,
            "next_earnings": next_earnings,
            "source": "yfinance",
            "as_of": snap.get("as_of"),
            "fetched_at": utc_now().isoformat(),
            "freshness": "delayed",
            "delay_label": "NSE delayed (~15m) / EOD via yfinance",
        }
    except Exception as exc:
        logger.warning("stock-intel fast data fetch failed for %s: %s", ticker, exc)
        return _default_fast_data(ticker)


def _build_prompt(
    ticker: str,
    fast_data: dict[str, Any],
    technicals: dict[str, Any],
    sentiment_badge: str,
    news_context_str: str,
    top_headlines: list[str],
    portfolio_context: dict[str, Any] | None,
) -> str:
    """Build the Gemini analysis prompt grounded in cached market, fundamental, and news signals."""
    company_name = fast_data.get("company_name") or ticker
    sector = fast_data.get("sector") or "Unknown"
    industry = fast_data.get("industry") or "Unknown"
    price = fast_data.get("price", "N/A")
    change_pct = fast_data.get("change_pct", "N/A")
    change_rs = fast_data.get("change_rs", "N/A")
    rsi_value = _to_float(technicals.get("rsi"), digits=1)
    rsi_signal = technicals.get("rsi_signal", "N/A")
    macd_signal = technicals.get("macd_signal", "N/A")
    w52_high = fast_data.get("week52_high", "N/A")
    w52_low = fast_data.get("week52_low", "N/A")

    try:
        pct_from_high = round((float(price) / float(w52_high) - 1) * 100, 1)
        w52_context = f"{pct_from_high}% from 52W high"
    except Exception:
        w52_context = "N/A"

    headline_lines = []
    for index in range(3):
        if index < len(top_headlines):
            headline_lines.append(f"{index + 1}. {top_headlines[index]}")
        else:
            headline_lines.append(f"{index + 1}. No additional headline available")
    top_headlines_block = "\n".join(headline_lines)

    portfolio_line = ""
    if portfolio_context is not None:
        holding_pct = float(portfolio_context.get("holding_pct", 0.0) or 0.0)
        pnl_pct = float(portfolio_context.get("pnl_pct", 0.0) or 0.0)
        days_held = int(portfolio_context.get("days_held", 0) or 0)
        portfolio_line = (
            f"\nPortfolio Context:\n"
            f"- This stock is {holding_pct:.1f}% of the user's portfolio\n"
            f"- Current P&L on this holding: {pnl_pct:+.1f}%\n"
            f"- Days held: {days_held} "
            f"({'LTCG eligible' if days_held >= 365 else 'STCG applies'})\n"
        )

    return f"""
You are a financial analyst briefing an Indian retail investor on {ticker}.

Company: {company_name}
Sector: {sector}
Industry: {industry}

Price Context:
- Price: ₹{price} ({change_pct}% today)
- 52W Range: ₹{w52_low} – ₹{w52_high} ({w52_context})
- Volume: {fast_data.get("volume_ratio", "N/A")}x average {"⚠ UNUSUAL" if fast_data.get("unusual_volume") else ""}

Technical Signals:
    - RSI: {rsi_value if rsi_value is not None else 'N/A'} ({technicals.get("rsi_signal", "N/A")})
- MACD: {technicals.get("macd_signal", "N/A")}
- Moving Averages: {technicals.get("ma_signal", "N/A")}
- Pattern: {technicals.get("pattern", "N/A")}
    - RSI Zone: {_rsi_zone(technicals.get('rsi'))}

News & Sentiment (Gemini News Sentiment: {sentiment_badge}):
{news_context_str}

Top 3 News Headlines:
{top_headlines_block}

Mandatory Context For Reasoning:
- Price change: {change_rs} ({change_pct}%)
- RSI signal: {rsi_signal}
- MACD signal: {macd_signal}
- Analyst rating: {fast_data.get("recommendation", "N/A")}
- Diversification impact: this stock is {portfolio_line if portfolio_line else "not in user portfolio"}
- Top headlines and summaries are listed above (use headlines even if summary is unavailable)

Second-Order Effects Task (for ripple_effect):
- Explain possible second-order market effects of the current news + technical setup.
- Specifically consider: sector peer impact, supplier/customer impact, and broader index movement.
- Write a short paragraph in exactly 2 or 3 concise sentences.

Fundamentals:
- P/E: {fast_data.get("pe_ratio", "N/A")}
- Debt/Equity: {fast_data.get("debt_equity", "N/A")}
- Revenue Growth: {fast_data.get("revenue_growth", "N/A")}
- Profit Margin: {fast_data.get("profit_margins", "N/A")}
- Analyst Rating: {fast_data.get("recommendation", "N/A")}
- 52W Position: {'Near 52W High (top 10%)' if (w52_high and price and isinstance(w52_high, (int, float)) and isinstance(price, (int, float)) and price > 0.9 * w52_high) else 'Near 52W Low (bottom 10%)' if (w52_low and price and isinstance(w52_low, (int, float)) and isinstance(price, (int, float)) and price < 1.1 * w52_low) else 'Mid-range'}
{portfolio_line}

Base action_signal on confluence: if 2+ of (RSI signal, MACD signal, News sentiment, analyst rating) agree → signal that direction. If conflicting → HOLD.

Respond ONLY in this exact JSON format with no markdown:
{{
  "news_reasoning": "2 sentences explaining why this stock moved today based on the news and price action",
  "ripple_effect": "2-3 concise sentences on second-order effects covering sector peers, supply chain links, and index movement",
  "contradiction": "1 sentence if news sentiment contradicts price direction, empty string if they agree",
  "fundamental_verdict": "1 sentence on fundamental health based on P/E, margins, debt, analyst view",
  "volume_reasoning": "1 sentence explaining unusual volume if present, empty string if normal volume",
  "action_signal": "exactly one of: BUY / HOLD / SELL — based on technical + fundamental + sentiment confluence. Must be a single word."
}}
""".strip()


def _ensure_two_to_three_sentences(text: str, fallback: str) -> str:
    """Validate that generated commentary contains 2-3 sentences or substitute fallback."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return fallback
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+", cleaned) if part.strip()]
    if len(parts) < 2:
        return fallback
    return " ".join(parts[:3])


def _parse_gemini_json(raw_text: str) -> dict[str, str]:
    """Parse Gemini's structured JSON intelligence response with safe defaults."""
    fallback = {
        "news_reasoning": NEWS_REASONING_FALLBACK,
        "ripple_effect": RIPPLE_EFFECT_FALLBACK,
        "contradiction": "",
        "fundamental_verdict": "",
        "volume_reasoning": "",
        "action_signal": "HOLD",
    }
    try:
        cleaned = (raw_text or "").strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            return fallback

        news_reasoning = str(parsed.get("news_reasoning", "") or "").strip()
        ripple_effect = _ensure_two_to_three_sentences(
            str(parsed.get("ripple_effect", "") or "").strip(),
            RIPPLE_EFFECT_FALLBACK,
        )
        return {
            "news_reasoning": news_reasoning or NEWS_REASONING_FALLBACK,
            "ripple_effect": ripple_effect,
            "contradiction": str(parsed.get("contradiction", "") or ""),
            "fundamental_verdict": str(parsed.get("fundamental_verdict", "") or ""),
            "volume_reasoning": str(parsed.get("volume_reasoning", "") or ""),
            "action_signal": str(parsed.get("action_signal", "HOLD") or "HOLD"),
        }
    except Exception:
        return fallback


@router.get("/{ticker}")
async def get_stock_intel(
    ticker: str,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user),
    holdings_collection: AsyncIOMotorCollection = Depends(get_holdings_collection),
):
    """Assemble full stock intelligence using MarketDataService, FundamentalsService, and NewsService."""
    try:
        normalized_ticker = normalize_nse_ticker(ticker, allow_index=False, strict_nse=True)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    market_service = get_market_data_service()
    fundamentals_service = get_fundamentals_service()
    news_service = get_news_service()

    snapshot, tech_result, bundle, sentiment_res, news_feed = await asyncio.gather(
        market_service.get_snapshot(normalized_ticker, include_extended=True, strict_nse=True),
        market_service.get_technical_indicators(normalized_ticker, strict_nse=True),
        fundamentals_service.get_bundle(normalized_ticker, strict_nse=True),
        news_service.get_stock_sentiment(normalized_ticker, strict_nse=True),
        news_service.get_ticker_news(normalized_ticker, strict_nse=True),
        return_exceptions=True,
    )

    if isinstance(snapshot, Exception):
        logger.warning("stock-intel snapshot failed for %s: %s", normalized_ticker, snapshot)
        snapshot_data: dict[str, Any] = _default_fast_data(normalized_ticker)
    else:
        snapshot_data = snapshot.model_dump(mode="json")

    if isinstance(tech_result, Exception):
        logger.warning("stock-intel technicals failed for %s: %s", normalized_ticker, tech_result)
        technicals = await asyncio.to_thread(get_technical_indicators, normalized_ticker)
    else:
        technicals = tech_result.model_dump(mode="json")

    if isinstance(bundle, Exception):
        logger.warning("stock-intel fundamentals failed for %s: %s", normalized_ticker, bundle)
        bundle_dict: dict[str, Any] = {}
        fin_dict: dict[str, Any] = {}
        prof_dict: dict[str, Any] = {}
        sh_dict: dict[str, Any] = {}
        ca_dict: dict[str, Any] = {}
    else:
        bundle_dict = bundle.model_dump(mode="json")
        fin_dict = bundle_dict.get("financials", {})
        prof_dict = bundle_dict.get("profile", {})
        sh_dict = bundle_dict.get("shareholding", {})
        ca_dict = bundle_dict.get("corporate_actions", {})

    if isinstance(sentiment_res, Exception):
        sentiment_dict = {
            "badge": "Neutral",
            "confidence": 0.0,
            "headlines": [],
            "source": "unavailable",
            "as_of": None,
            "fetched_at": utc_now().isoformat(),
            "freshness": "unavailable",
        }
    else:
        sentiment_dict = sentiment_res.model_dump(mode="json")

    if isinstance(news_feed, Exception):
        articles: list[dict[str, Any]] = []
    else:
        articles = [item.model_dump(mode="json") for item in news_feed.articles]

    fast_data = {
        "company_name": prof_dict.get("company_name") or snapshot_data.get("company_name") or normalized_ticker,
        "sector": prof_dict.get("sector") or "Unknown",
        "industry": prof_dict.get("industry") or "Unknown",
        "price": snapshot_data.get("current_price"),
        "change_pct": snapshot_data.get("change_pct"),
        "change_rs": snapshot_data.get("change_rs"),
        "volume": snapshot_data.get("volume"),
        "average_volume": snapshot_data.get("average_volume"),
        "volume_ratio": snapshot_data.get("volume_ratio"),
        "unusual_volume": bool(snapshot_data.get("unusual_volume")),
        "week52_high": snapshot_data.get("week52_high"),
        "week52_low": snapshot_data.get("week52_low"),
        "market_cap": fin_dict.get("market_cap") or prof_dict.get("market_cap") or snapshot_data.get("market_cap"),
        "pe_ratio": fin_dict.get("pe_ratio") if fin_dict.get("pe_ratio") is not None else 0.0,
        "pb_ratio": fin_dict.get("pb_ratio"),
        "roe": fin_dict.get("roe"),
        "debt_equity": fin_dict.get("debt_equity") if fin_dict.get("debt_equity") is not None else "N/A",
        "revenue_growth": fin_dict.get("revenue_growth") or "N/A",
        "profit_margins": fin_dict.get("profit_margins") or "N/A",
        "recommendation": fin_dict.get("recommendation") or "N/A",
        "next_dividend_date": ca_dict.get("next_dividend_date"),
        "next_dividend_amount": ca_dict.get("next_dividend_amount"),
        "next_earnings": ca_dict.get("next_earnings"),
    }

    user_holdings = await holdings_collection.find(
        {"userId": current_user.get("_id")}
    ).to_list(length=None)

    portfolio_context = None
    if user_holdings:
        unique_tickers = list({
            str(h.get("ticker", "")).strip().upper()
            for h in user_holdings
            if str(h.get("assetType", "stock")).strip().lower() == "stock"
        })
        snapshots_map = (
            await market_service.get_snapshots_batch(unique_tickers, include_extended=False)
            if unique_tickers
            else {}
        )
        price_by_ticker = {
            t: float(snap.current_price or 0.0)
            for t, snap in snapshots_map.items()
        }

        total_portfolio_value = 0.0
        matched_holding = None
        matched_current_price = 0.0

        for holding in user_holdings:
            holding_ticker = str(holding.get("ticker", "")).strip().upper()
            quantity = _to_float(holding.get("quantity")) or 0.0
            current_price = price_by_ticker.get(holding_ticker, 0.0)
            total_portfolio_value += current_price * quantity
            if matched_holding is None and holding_ticker == normalized_ticker:
                matched_holding = holding
                matched_current_price = current_price

        if matched_holding is not None and total_portfolio_value > 0:
            quantity = _to_float(matched_holding.get("quantity")) or 0.0
            buy_price = _to_float(matched_holding.get("buyPrice"))
            holding_value = matched_current_price * quantity
            holding_pct = (holding_value / total_portfolio_value) * 100.0
            pnl_pct = (
                ((matched_current_price - buy_price) / buy_price) * 100.0
                if buy_price not in (None, 0)
                else 0.0
            )
            buy_date_value = matched_holding.get("buyDate")
            buy_date = None
            if isinstance(buy_date_value, datetime):
                buy_date = buy_date_value.date()
            elif isinstance(buy_date_value, date):
                buy_date = buy_date_value
            elif isinstance(buy_date_value, str):
                try:
                    buy_date = datetime.fromisoformat(buy_date_value.replace("Z", "+00:00")).date()
                except Exception:
                    buy_date = None
            days_held = (date.today() - buy_date).days if buy_date else 0
            portfolio_context = {
                "holding_pct": holding_pct,
                "pnl_pct": pnl_pct,
                "days_held": days_held,
            }

    top_articles = articles[:3]
    news_context_lines = []
    for index, art in enumerate(top_articles, start=1):
        title = _truncate_text(art.get("title", ""), 120).strip() or "No headline provided"
        summary = _truncate_text(art.get("summary") or art.get("description") or "", 220).strip()
        if summary:
            news_context_lines.append(f"{index}. Headline: {title} | Summary: {summary}")
        else:
            news_context_lines.append(f"{index}. Headline: {title} | Summary: Not available")
    if len(top_articles) < 3:
        for index in range(len(top_articles) + 1, 4):
            news_context_lines.append(
                f"{index}. Headline: No additional headline available | Summary: Not available"
            )
    news_context_str = "\n".join(news_context_lines) if news_context_lines else "No major headlines"

    sentiment_headlines = sentiment_dict.get("headlines") or []
    top_headlines = [
        _truncate_text(str(item.get("headline", "")), 120).strip()
        for item in sentiment_headlines[:3]
        if str(item.get("headline", "")).strip()
    ]
    if not top_headlines:
        top_headlines = [
            _truncate_text(art.get("title", ""), 120).strip()
            for art in top_articles
            if _truncate_text(art.get("title", ""), 120).strip()
        ]

    sentiment_badge = str(sentiment_dict.get("badge", "Neutral") or "Neutral")
    prompt = _build_prompt(
        normalized_ticker,
        fast_data=fast_data,
        technicals=technicals,
        sentiment_badge=sentiment_badge,
        news_context_str=news_context_str,
        top_headlines=top_headlines,
        portfolio_context=portfolio_context,
    )

    cache_key_gemini = f"{normalized_ticker}:{date.today().isoformat()}"
    with _gemini_cache_lock:
        gemini_raw = _stock_intel_gemini_cache.get(cache_key_gemini)
    if gemini_raw is None:
        gemini_raw = await asyncio.to_thread(get_gemini_response, prompt)
        with _gemini_cache_lock:
            _stock_intel_gemini_cache[cache_key_gemini] = gemini_raw

    gemini_data = _parse_gemini_json(gemini_raw)

    # Background RAG ingestion for ticker news with Gemini sentiment labels.
    score_by_title = {
        str(item.get("headline", "")).strip(): item
        for item in sentiment_headlines
        if item.get("headline")
    }
    enriched_articles = []
    for article in articles:
        title = str(article.get("title", "")).strip()
        score_item = score_by_title.get(title, {})
        enriched_articles.append(
            {
                "ticker": normalized_ticker,
                "company": normalized_ticker.replace(".NS", "").replace(".BO", ""),
                "title": title,
                "description": str(article.get("summary") or article.get("description") or "").strip() or None,
                "content": None,
                "url": str(article.get("articleUrl") or article.get("url") or "").strip(),
                "publisher": str(article.get("sourceName") or article.get("source") or "").strip(),
                "published_at": _parse_published_at(article.get("published_at") or article.get("pubDate")),
                "sentiment": str(score_item.get("label", "neutral") or "neutral"),
                "sentiment_score": float(score_item.get("score", 0.0) or 0.0),
            }
        )
    background_tasks.add_task(embed_and_store_articles, enriched_articles)

    has_sh = any(
        sh_dict.get(k) is not None
        for k in ("promoter_pct", "fii_pct", "dii_pct", "public_pct")
    )
    institutional_flow = (
        {
            "available": True,
            "promoter_pct": sh_dict.get("promoter_pct"),
            "fii_pct": sh_dict.get("fii_pct"),
            "dii_pct": sh_dict.get("dii_pct"),
            "mutual_fund_pct": sh_dict.get("mutual_fund_pct"),
            "public_pct": sh_dict.get("public_pct"),
            "source": sh_dict.get("source"),
            "as_of": sh_dict.get("as_of"),
        }
        if has_sh
        else {
            "available": False,
            "message": "FII/DII shareholding requires BharatStock or IndianAPI key",
        }
    )

    return {
        "ticker": normalized_ticker,
        "isin": bundle_dict.get("isin") or snapshot_data.get("isin"),
        "price_snapshot": {
            "price": fast_data.get("price"),
            "change_pct": fast_data.get("change_pct"),
            "change_rs": fast_data.get("change_rs"),
            "week52_high": fast_data.get("week52_high"),
            "week52_low": fast_data.get("week52_low"),
            "market_cap": fast_data.get("market_cap"),
            "source": snapshot_data.get("source"),
            "as_of": snapshot_data.get("as_of"),
            "freshness": snapshot_data.get("freshness"),
            "delay_label": snapshot_data.get("delay_label"),
        },
        "volume": {
            "today": fast_data.get("volume"),
            "average": fast_data.get("average_volume"),
            "ratio": fast_data.get("volume_ratio"),
            "unusual": fast_data.get("unusual_volume"),
            "reasoning": gemini_data.get("volume_reasoning", ""),
        },
        "technicals": {
            "rsi": technicals.get("rsi"),
            "rsi_signal": technicals.get("rsi_signal"),
            "macd_signal": technicals.get("macd_signal"),
            "ma_signal": technicals.get("ma_signal"),
            "pattern": technicals.get("pattern"),
            "pattern_explanation": technicals.get("pattern_explanation"),
            "source": technicals.get("source"),
            "as_of": technicals.get("as_of"),
            "freshness": technicals.get("freshness"),
        },
        "sentiment": {
            "badge": sentiment_badge,
            "confidence": float(sentiment_dict.get("confidence", 0.0) or 0.0),
            "source": sentiment_dict.get("source"),
            "as_of": sentiment_dict.get("as_of"),
            "freshness": sentiment_dict.get("freshness"),
            "headlines": [
                {
                    "headline": item.get("headline", ""),
                    "summary": item.get("summary")
                    or next(
                        (
                            a.get("summary") or a.get("description") or ""
                            for a in articles
                            if a.get("title") == item.get("headline")
                        ),
                        "",
                    ),
                    "label": item.get("label", "neutral"),
                    "score": item.get("score", 0.0),
                }
                for item in sentiment_headlines
            ],
        },
        "events": {
            "next_dividend_date": fast_data.get("next_dividend_date"),
            "next_dividend_amount": fast_data.get("next_dividend_amount"),
            "next_earnings": fast_data.get("next_earnings"),
            "actions": ca_dict.get("actions", []),
            "source": ca_dict.get("source"),
            "as_of": ca_dict.get("as_of"),
            "freshness": ca_dict.get("freshness"),
        },
        "fundamentals": {
            "pe_ratio": fast_data.get("pe_ratio"),
            "pb_ratio": fast_data.get("pb_ratio"),
            "roe": fast_data.get("roe"),
            "debt_equity": fast_data.get("debt_equity"),
            "revenue_growth": fast_data.get("revenue_growth"),
            "profit_margins": fast_data.get("profit_margins"),
            "recommendation": fast_data.get("recommendation"),
            "verdict": gemini_data.get("fundamental_verdict", ""),
            "source": fin_dict.get("source"),
            "as_of": fin_dict.get("as_of"),
            "freshness": fin_dict.get("freshness"),
        },
        "gemini": {
            "news_reasoning": gemini_data.get("news_reasoning", ""),
            "ripple_effect": gemini_data.get("ripple_effect", ""),
            "contradiction": gemini_data.get("contradiction", ""),
            "fundamental_verdict": gemini_data.get("fundamental_verdict", ""),
            "volume_reasoning": gemini_data.get("volume_reasoning", ""),
            "action_signal": gemini_data.get("action_signal", "HOLD"),
        },
        "institutional_flow": institutional_flow,
        "source": snapshot_data.get("source", "yfinance"),
        "as_of": snapshot_data.get("as_of") or fin_dict.get("as_of"),
        "fetched_at": utc_now().isoformat(),
        "freshness": snapshot_data.get("freshness", "delayed"),
        "delay_label": snapshot_data.get("delay_label", "NSE delayed (~15m) / EOD via yfinance"),
    }
