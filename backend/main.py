"""FastAPI application entrypoint configuring middleware, observability, and API routers."""

from contextlib import asynccontextmanager
import asyncio
from datetime import datetime, timezone
import logging

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.auth.auth_endpoints import router as auth_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.middleware import (
    RateLimitMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
    SelectiveGZipMiddleware,
)
from app.core.security import CSRFAndOriginMiddleware
from app.database.db import close_mongo_connection, connect_to_mongo, ensure_indexes
from app.infrastructure.observability import init_sentry
from app.market_data import get_market_data_service
from app.rag.access.admin import router as admin_rag_router
from app.rag.access.user import router as user_rag_router
from app.routes.ai_centre import router as ai_centre_router
from app.routes.analytics import router as analytics_router
from app.routes.comparison import router as comparison_router
from app.routes.fundamentals import router as fundamentals_router
from app.routes.genai import router as genai_router
from app.routes.holdings import router as holdings_router
from app.routes.news import router as news_router
from app.routes.sentiment import router as sentiment_router
from app.routes.stock import router as market_router
from app.routes.stock_intel import router as stock_intel_router
from app.routes.tax_returns import router as tax_router
from app.routes.watchlist import router as watchlist_router


settings = get_settings()
configure_logging(
    level=settings.log_level,
    json_logs=settings.observability.json_logs,
)
logging.getLogger("app.business_logic.analytics").setLevel(logging.DEBUG)
logging.getLogger("httpx").setLevel(logging.WARNING)
init_sentry(settings.observability)
logger = logging.getLogger(__name__)


async def warmup_yfinance_pool():
    """Warm up the NSE benchmark snapshot and company master cache asynchronously during startup."""
    try:
        await get_market_data_service().warmup()
    except Exception:
        logger.warning("Market data warmup failed during startup", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connect to MongoDB, ensure indexes, and warm up market data pools."""
    _ = app
    try:
        mongo_client = await connect_to_mongo()
        await ensure_indexes(mongo_client)
    except Exception:
        logger.warning(
            "Starting without MongoDB; database-backed routes will return 500 until the connection is restored.",
            exc_info=True,
        )
    asyncio.create_task(warmup_yfinance_pool())
    yield
    close_mongo_connection()


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)


@app.get("/health")
@app.get("/api/health")
async def health():
    """Return service liveness metadata for startup and proxy health probes."""
    return {
        "status": "ok",
        "service": "portsense",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.head("/health")
@app.head("/api/health")
async def health_head():
    """Return an empty HTTP 200 response for lightweight HEAD health probes."""
    return Response(status_code=200)


origins = list(settings.security.allowed_origins)

app.add_middleware(SelectiveGZipMiddleware, minimum_size=1000)
app.add_middleware(CSRFAndOriginMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Authorization", "Accept"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)

app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(holdings_router, prefix="/api/holdings", tags=["holdings"])
app.include_router(analytics_router, prefix="/api/analytics", tags=["analytics"])
app.include_router(ai_centre_router, prefix="/api/ai-centre", tags=["ai-centre"])
app.include_router(comparison_router, prefix="/api/comparison")
app.include_router(sentiment_router, prefix="/api/sentiment", tags=["sentiment"])
app.include_router(genai_router, prefix="/api/genai", tags=["genai"])
app.include_router(admin_rag_router, prefix="/api", tags=["admin-rag"])
app.include_router(user_rag_router, prefix="/api", tags=["user-rag"])
app.include_router(admin_rag_router, prefix="", tags=["admin-rag"], include_in_schema=False)
app.include_router(user_rag_router, prefix="", tags=["user-rag"], include_in_schema=False)
app.include_router(stock_intel_router, prefix="/api/stock-intel", tags=["stock-intel"])
app.include_router(watchlist_router, prefix="/api/watchlist", tags=["watchlist"])
app.include_router(market_router, prefix="/api/market")
app.include_router(fundamentals_router, prefix="/api/fundamentals", tags=["fundamentals"])
app.include_router(news_router, prefix="/api/news")
app.include_router(tax_router, prefix="/api/tax")


@app.get("/ping")
async def ping():
    """Return a minimal timestamp payload for uptime checks."""
    return {"ok": True, "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/")
async def read_root():
    """Return the root API status banner."""
    return {"status": "PortSense API running"}
