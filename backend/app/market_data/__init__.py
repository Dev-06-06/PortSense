"""Market data package providing NSE-only MarketDataService, YFinanceAdapter, and NSE master lookups."""

from app.market_data.nse_master import (
    NSEMasterService,
    extract_nse_symbol,
    get_nse_master_service,
    is_index_or_benchmark_symbol,
    is_supported_market_ticker,
    normalize_nse_ticker,
    parse_nse_equity_csv,
)
from app.market_data.schemas import (
    MarketSnapshot,
    NSECompanyRecord,
    PriceBar,
    PriceHistoryResponse,
    TechnicalIndicatorsResult,
)
from app.market_data.service import (
    MarketDataService,
    compute_technicals_from_bars,
    get_market_data_service,
)
from app.market_data.yfinance_adapter import YFinanceAdapter, normalize_yfinance_period

__all__ = [
    "MarketDataService",
    "MarketSnapshot",
    "NSECompanyRecord",
    "NSEMasterService",
    "PriceBar",
    "PriceHistoryResponse",
    "TechnicalIndicatorsResult",
    "YFinanceAdapter",
    "compute_technicals_from_bars",
    "extract_nse_symbol",
    "get_market_data_service",
    "get_nse_master_service",
    "is_index_or_benchmark_symbol",
    "is_supported_market_ticker",
    "normalize_nse_ticker",
    "normalize_yfinance_period",
    "parse_nse_equity_csv",
]
