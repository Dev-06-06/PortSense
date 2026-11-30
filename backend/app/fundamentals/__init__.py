"""Fundamentals package providing BharatStock primary, IndianAPI backup, and benchmark tools."""

from app.fundamentals.benchmark import (
    DEFAULT_BENCHMARK_STOCKS,
    REQUIRED_NSE_FIELDS,
    run_provider_benchmark,
)
from app.fundamentals.bharatstock_adapter import (
    BharatStockAdapter,
    BharatStockAuthError,
    BharatStockError,
    BharatStockNotConfiguredError,
    BharatStockRateLimitError,
    BharatStockUpstreamError,
)
from app.fundamentals.indianapi_adapter import (
    IndianAPIAdapter,
    IndianAPIError,
    IndianAPINotConfiguredError,
    IndianAPIRateLimitError,
    IndianAPIUpstreamError,
)
from app.fundamentals.schemas import (
    BenchmarkStockResult,
    CompanyProfileData,
    CorporateActionItem,
    CorporateActionsData,
    FinancialRatiosAndStatements,
    ProviderBenchmarkReport,
    ShareholdingPatternData,
    StockFundamentalsBundle,
    StockMFHoldingsData,
)
from app.fundamentals.service import FundamentalsService, get_fundamentals_service

__all__ = [
    "BenchmarkStockResult",
    "BharatStockAdapter",
    "BharatStockAuthError",
    "BharatStockError",
    "BharatStockNotConfiguredError",
    "BharatStockRateLimitError",
    "BharatStockUpstreamError",
    "CompanyProfileData",
    "CorporateActionItem",
    "CorporateActionsData",
    "DEFAULT_BENCHMARK_STOCKS",
    "FinancialRatiosAndStatements",
    "FundamentalsService",
    "IndianAPIAdapter",
    "IndianAPIError",
    "IndianAPINotConfiguredError",
    "IndianAPIRateLimitError",
    "IndianAPIUpstreamError",
    "ProviderBenchmarkReport",
    "REQUIRED_NSE_FIELDS",
    "ShareholdingPatternData",
    "StockFundamentalsBundle",
    "StockMFHoldingsData",
    "get_fundamentals_service",
    "run_provider_benchmark",
]
