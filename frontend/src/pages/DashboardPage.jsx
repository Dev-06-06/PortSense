import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Bookmark, Newspaper, TrendingUp, X } from "lucide-react";
import api from "../axios/api";
import { useAuth } from "../hooks/useAuth";

// ─── Styles ──────────────────────────────────────────────────────────────────

const shellStyle = {
  minHeight: "100vh",
  background: "transparent",
  color: "#e2e8f0",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
  padding: "1rem 1rem 5rem",
};

const containerStyle = {
  width: "100%",
  maxWidth: "1280px",
  margin: "0 auto",
  display: "grid",
  gap: "1.25rem",
};

const cardStyle = {
  borderRadius: "1rem",
  border: "1px solid rgba(255,255,255,0.1)",
  backgroundColor: "rgba(255,255,255,0.03)",
  backdropFilter: "blur(14px)",
  WebkitBackdropFilter: "blur(14px)",
};

const numberStyle = {
  fontFamily: "'JetBrains Mono', monospace",
  fontVariantNumeric: "tabular-nums",
  letterSpacing: "-0.02em",
};

const buttonBaseStyle = {
  border: "none",
  cursor: "pointer",
  borderRadius: "20px",
  padding: "6px 18px",
  fontSize: "13px",
  fontWeight: 600,
  transition: "opacity 0.15s",
  display: "inline-flex",
  alignItems: "center",
  gap: "5px",
};

const inputStyle = {
  backgroundColor: "var(--bg-elevated)",
  border: "1px solid var(--border-default)",
  borderRadius: "var(--radius-control)",
  color: "var(--text-primary)",
  padding: "0.55rem 0.85rem",
  fontSize: "13px",
  width: "100%",
  boxSizing: "border-box",
};

// ─── Formatters ───────────────────────────────────────────────────────────────

const formatCurrency = (v) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(v ?? 0);

const formatNumber = (v) =>
  new Intl.NumberFormat("en-IN", { maximumFractionDigits: 4 }).format(v ?? 0);

// ─── Constants ────────────────────────────────────────────────────────────────

const EMPTY_SUMMARY = {
  totalInvested: 0,
  totalCurrentValue: 0,
  totalPnl: 0,
  totalPnlPercent: 0,
};

const NSE_TICKERS = [
  { symbol: "RELIANCE", full: "Reliance Industries" },
  { symbol: "INFY", full: "Infosys" },
  { symbol: "TCS", full: "Tata Consultancy Services" },
  { symbol: "HDFCBANK", full: "HDFC Bank" },
  { symbol: "ICICIBANK", full: "ICICI Bank" },
  { symbol: "SBIN", full: "State Bank of India" },
  { symbol: "AXISBANK", full: "Axis Bank" },
  { symbol: "KOTAKBANK", full: "Kotak Mahindra Bank" },
  { symbol: "WIPRO", full: "Wipro" },
  { symbol: "HCLTECH", full: "HCL Technologies" },
  { symbol: "TECHM", full: "Tech Mahindra" },
  { symbol: "TATASTEEL", full: "Tata Steel" },
  { symbol: "JSWSTEEL", full: "JSW Steel" },
  { symbol: "HINDALCO", full: "Hindalco Industries" },
  { symbol: "ADANIPOWER", full: "Adani Power" },
  { symbol: "ADANIENT", full: "Adani Enterprises" },
  { symbol: "ADANIPORTS", full: "Adani Ports" },
  { symbol: "SUNPHARMA", full: "Sun Pharmaceutical" },
  { symbol: "DRREDDY", full: "Dr. Reddy's Laboratories" },
  { symbol: "CIPLA", full: "Cipla" },
  { symbol: "DIVISLAB", full: "Divi's Laboratories" },
  { symbol: "HINDUNILVR", full: "Hindustan Unilever" },
  { symbol: "ITC", full: "ITC" },
  { symbol: "NESTLEIND", full: "Nestle India" },
  { symbol: "BAJFINANCE", full: "Bajaj Finance" },
  { symbol: "BAJAJFINSV", full: "Bajaj Finserv" },
  { symbol: "MARUTI", full: "Maruti Suzuki" },
  { symbol: "M&M", full: "Mahindra & Mahindra" },
  { symbol: "HEROMOTOCO", full: "Hero MotoCorp" },
  { symbol: "BAJAJ-AUTO", full: "Bajaj Auto" },
  { symbol: "ONGC", full: "Oil and Natural Gas Corporation" },
  { symbol: "NTPC", full: "NTPC" },
  { symbol: "POWERGRID", full: "Power Grid Corporation" },
  { symbol: "COALINDIA", full: "Coal India" },
  { symbol: "LT", full: "Larsen & Toubro" },
  { symbol: "ULTRACEMCO", full: "UltraTech Cement" },
  { symbol: "GRASIM", full: "Grasim Industries" },
  { symbol: "TITAN", full: "Titan Company" },
  { symbol: "ASIANPAINT", full: "Asian Paints" },
  { symbol: "HDFCLIFE", full: "HDFC Life Insurance" },
  { symbol: "SBILIFE", full: "SBI Life Insurance" },
  { symbol: "BHARTIARTL", full: "Bharti Airtel" },
  { symbol: "ZOMATO", full: "Zomato" },
  { symbol: "NYKAA", full: "FSN E-Commerce (Nykaa)" },
  { symbol: "PAYTM", full: "One97 Communications (Paytm)" },
  { symbol: "DMART", full: "Avenue Supermarts (DMart)" },
  { symbol: "TATACONSUM", full: "Tata Consumer Products" },
  { symbol: "HAL", full: "Hindustan Aeronautics" },
  { symbol: "BEL", full: "Bharat Electronics" },
  { symbol: "IRCTC", full: "Indian Railway Catering & Tourism" },
];

const TICKER_FULL_NAME = Object.fromEntries(
  NSE_TICKERS.map((t) => [t.symbol, t.full]),
);

// ─── Component ────────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const navigate = useNavigate();
  const { user, username } = useAuth();
  const displayName = username || "Investor";

  // Holdings
  const [holdings, setHoldings] = useState([]);
  const [summary, setSummary] = useState(EMPTY_SUMMARY);
  const [loading, setLoading] = useState(true);
  const [silentRefreshing, setSilentRefreshing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  // Add stock form
  const [showAddForm, setShowAddForm] = useState(false);
  const [stockSearch, setStockSearch] = useState("");
  const [tickerQuery, setTickerQuery] = useState("");
  const [showTickerDrop, setShowTickerDrop] = useState(false);
  const [formData, setFormData] = useState({
    ticker: "",
    buyDate: "",
    buyPrice: "",
    quantity: "",
  });
  const [livePriceFetching, setLivePriceFetching] = useState(false);
  const [livePrice, setLivePrice] = useState(null);

  // Edit / Delete
  const [editTarget, setEditTarget] = useState(null);
  const [editForm, setEditForm] = useState({
    buyPrice: "",
    qty: "",
    buyDate: "",
  });
  const [editSaving, setEditSaving] = useState(false);
  const [editError, setEditError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deletingHolding, setDeletingHolding] = useState(false);
  const [statusToast, setStatusToast] = useState("");

  // Drawers
  const [mfDrawerOpen, setMfDrawerOpen] = useState(false);
  const [mfDrawerData, setMfDrawerData] = useState(null);
  const [mfDrawerLoading, setMfDrawerLoading] = useState(false);

  // Dashboard tabs
  const [holdingsSubTab, setHoldingsSubTab] = useState("All");
  const [showAllHoldings, setShowAllHoldings] = useState(false);
  const [watchlistSubTab, setWatchlistSubTab] = useState("Stocks");
  const [kpiMetrics, setKpiMetrics] = useState({ xirr: null, beta: null });

  // MF form
  const [showMfForm, setShowMfForm] = useState(false);
  const [mfQuery, setMfQuery] = useState("");
  const [mfResults, setMfResults] = useState([]);
  const [mfSearching, setMfSearching] = useState(false);
  const [selectedMf, setSelectedMf] = useState(null);
  const [liveMfNav, setLiveMfNav] = useState(null);
  const [liveMfNavFetching, setLiveMfNavFetching] = useState(false);
  const [mfBuyNav, setMfBuyNav] = useState("");
  const [mfUnits, setMfUnits] = useState("");
  const [mfBuyDate, setMfBuyDate] = useState("");
  const [mfSubmitting, setMfSubmitting] = useState(false);
  const [mfError, setMfError] = useState("");

  // FD form
  const [showFdForm, setShowFdForm] = useState(false);
  const [fdBank, setFdBank] = useState("");
  const [fdPrincipal, setFdPrincipal] = useState("");
  const [fdRate, setFdRate] = useState("");
  const [fdStartDate, setFdStartDate] = useState("");
  const [fdMaturityDate, setFdMaturityDate] = useState("");
  const [fdSubmitting, setFdSubmitting] = useState(false);
  const [fdError, setFdError] = useState("");

  // Watchlist
  const [watchlist, setWatchlist] = useState([]);
  const [watchlistLoading, setWatchlistLoading] = useState(true);
  const [watchlistError, setWatchlistError] = useState("");
  const [showWatchlistInput, setShowWatchlistInput] = useState(false);
  const [watchInputTicker, setWatchInputTicker] = useState("");
  const [showWatchTickerDrop, setShowWatchTickerDrop] = useState(false);
  const [watchInputError, setWatchInputError] = useState("");
  const [watchInputLoading, setWatchInputLoading] = useState(false);
  const [watchMfQuery, setWatchMfQuery] = useState("");
  const [watchMfResults, setWatchMfResults] = useState([]);
  const [watchMfSearching, setWatchMfSearching] = useState(false);
  const [watchMfSelected, setWatchMfSelected] = useState(null);
  const [watchMfAdding, setWatchMfAdding] = useState(false);
  const [watchMfError, setWatchMfError] = useState("");
  const [showWatchMfModal, setShowWatchMfModal] = useState(false);
  const [mfNameCache, setMfNameCache] = useState({});

  // News
  const [newsArticles, setNewsArticles] = useState([]);
  const [newsLoading, setNewsLoading] = useState(false);
  const [newsError, setNewsError] = useState("");
  const [newsCategory, setNewsCategory] = useState("all");
  const [hoveredIndex, setHoveredIndex] = useState(null);

  // ── Computed ────────────────────────────────────────────────────────────────

  const tickerSuggestions =
    tickerQuery.length >= 1
      ? NSE_TICKERS.filter(
          (t) =>
            t.symbol.toLowerCase().includes(tickerQuery.toLowerCase()) ||
            t.full.toLowerCase().includes(tickerQuery.toLowerCase()),
        ).slice(0, 6)
      : [];

  const watchTickerSuggestions =
    watchInputTicker.length >= 1
      ? NSE_TICKERS.filter(
          (t) =>
            t.symbol.toLowerCase().includes(watchInputTicker.toLowerCase()) ||
            t.full.toLowerCase().includes(watchInputTicker.toLowerCase()),
        ).slice(0, 6)
      : [];

  const stockHoldings = holdings.filter((h) => {
    const t = h.assetType;
    if (t === "mutual_fund" || t === "fd") return false;
    if (
      !t &&
      h.ticker &&
      !h.ticker.endsWith(".NS") &&
      !h.ticker.endsWith(".BO")
    )
      return false;
    return true;
  });
  const mfHoldings = holdings.filter((h) => h.assetType === "mutual_fund");
  const fdHoldings = holdings.filter((h) => h.assetType === "fd");
  const totalDayChange = holdings.reduce((s, h) => s + (h.dayChange || 0), 0);
  const isDayPositive = totalDayChange >= 0;

  // ── Handlers ────────────────────────────────────────────────────────────────

  const fetchPortfolioData = async (silent = false) => {
    if (silent) setSilentRefreshing(true);
    else setLoading(true);
    try {
      const res = await api.get("/api/holdings/dashboard");
      setHoldings(Array.isArray(res.data?.holdings) ? res.data.holdings : []);
      setSummary(res.data?.summary || EMPTY_SUMMARY);
      setError("");
    } catch {
      if (!silent) setError("Failed to load portfolio.");
    } finally {
      if (silent) setSilentRefreshing(false);
      else setLoading(false);
    }
  };

  const fetchWatchlist = async () => {
    setWatchlistLoading(true);
    try {
      const res = await api.get("/api/watchlist");
      setWatchlist(Array.isArray(res.data) ? res.data : []);
      setWatchlistError("");
    } catch {
      setWatchlistError("Failed to load watchlist.");
    } finally {
      setWatchlistLoading(false);
    }
  };

  const searchWatchMf = async (query) => {
    if (query.length < 2) {
      setWatchMfResults([]);
      return;
    }
    setWatchMfSearching(true);
    try {
      const res = await api.get(
        `/api/holdings/mf-search?q=${encodeURIComponent(query)}`,
      );
      setWatchMfResults(Array.isArray(res.data) ? res.data : []);
    } catch {
      setWatchMfResults([]);
    } finally {
      setWatchMfSearching(false);
    }
  };

  const fetchNews = async (category = "all") => {
    setNewsLoading(true);
    setNewsError("");
    try {
      const res = await api.get(`/api/news/feed?category=${category}`);
      setNewsArticles(res.data.articles || res.data || []);
    } catch {
      setNewsError("Failed to load news.");
    } finally {
      setNewsLoading(false);
    }
  };

  const searchMf = async (query) => {
    if (query.length < 2) {
      setMfResults([]);
      return;
    }
    setMfSearching(true);
    try {
      const res = await api.get(
        `/api/holdings/mf-search?q=${encodeURIComponent(query)}`,
      );
      setMfResults(res.data || []);
    } catch {
      setMfResults([]);
    } finally {
      setMfSearching(false);
    }
  };

  const onChangeForm = (e) => {
    setFormData((prev) => ({ ...prev, [e.target.name]: e.target.value }));
  };

  const showStatusToast = (message) => {
    setStatusToast(message);
    window.setTimeout(() => {
      setStatusToast((prev) => (prev === message ? "" : prev));
    }, 3500);
  };

  const onSubmitHolding = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await api.post("/api/holdings", {
        ticker: formData.ticker.toUpperCase(),
        buyDate: formData.buyDate,
        buyPrice: Number(formData.buyPrice),
        quantity: Number(formData.quantity),
        assetType: "stock",
      });
      setFormData({ ticker: "", buyDate: "", buyPrice: "", quantity: "" });
      setTickerQuery("");
      setLivePrice(null);
      setShowAddForm(false);
      fetchPortfolioData();
      showStatusToast("Stock holding added.");
    } catch {
      setError("Failed to add holding.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (holdingId) => {
    if (deletingHolding) return;
    setDeletingHolding(true);
    try {
      await api.delete(`/api/holdings/${holdingId}`);
      setDeleteTarget(null);
      fetchPortfolioData();
      showStatusToast("Holding removed from portfolio.");
    } catch {
      setError("Failed to delete holding.");
    } finally {
      setDeletingHolding(false);
    }
  };

  const fetchLivePrice = async (ticker) => {
    if (!ticker) return;
    setLivePriceFetching(true);
    try {
      const res = await api.get(`/api/market/price/${ticker}.NS`);
      const fetchedPrice = res.data?.currentPrice ?? res.data?.price ?? null;
      const numericPrice = Number(fetchedPrice);
      const validPrice =
        fetchedPrice !== null && Number.isFinite(numericPrice) && numericPrice > 0
          ? Number(numericPrice.toFixed(2))
          : null;
      setLivePrice(validPrice);
      setFormData((prev) => ({
        ...prev,
        buyPrice: validPrice !== null ? validPrice.toFixed(2) : prev.buyPrice,
      }));
    } catch {
      setLivePrice(null);
    } finally {
      setLivePriceFetching(false);
    }
  };

  const fetchLiveMfNav = async (schemeCode) => {
    if (!schemeCode) {
      setLiveMfNav(null);
      return;
    }
    setLiveMfNavFetching(true);
    setLiveMfNav(null);
    try {
      const res = await api.get(`/api/holdings/mf-nav/${schemeCode}`);
      setLiveMfNav(res.data?.currentNav || null);
    } catch {
      setLiveMfNav(null);
    } finally {
      setLiveMfNavFetching(false);
    }
  };

  const handleWatchlistAdd = async () => {
    if (!watchInputTicker.trim()) return;
    setWatchInputLoading(true);
    setWatchInputError("");
    try {
      const ticker = watchInputTicker.trim().toUpperCase();
      const symbol = ticker.endsWith(".NS") ? ticker : `${ticker}.NS`;
      await api.post("/api/watchlist", { ticker: symbol });
      setWatchInputTicker("");
      setShowWatchlistInput(false);
      fetchWatchlist();
    } catch {
      setWatchInputError("Failed to add to watchlist.");
    } finally {
      setWatchInputLoading(false);
    }
  };

  const handleAddMfWatchlist = async () => {
    if (!watchMfSelected) return;
    setWatchMfAdding(true);
    setWatchMfError("");
    try {
      await api.post("/api/watchlist", { ticker: watchMfSelected.schemeCode });
      setWatchMfSelected(null);
      setWatchMfQuery("");
      setWatchMfResults([]);
      setShowWatchMfModal(false);
      await fetchWatchlist();
    } catch (err) {
      setWatchMfError(err?.response?.data?.detail || "Failed to add fund");
    } finally {
      setWatchMfAdding(false);
    }
  };

  const handleWatchlistRemove = async (ticker) => {
    try {
      await api.delete(`/api/watchlist/${ticker}`);
      fetchWatchlist();
    } catch {
      setWatchlistError("Failed to remove from watchlist.");
    }
  };

  const onSubmitMf = async () => {
    if (!selectedMf || !mfBuyNav || !mfUnits || !mfBuyDate) {
      setMfError("Please fill in all fields.");
      return;
    }
    setMfSubmitting(true);
    setMfError("");
    try {
      await api.post("/api/holdings", {
        ticker: selectedMf.schemeCode,
        buyDate: mfBuyDate,
        buyPrice: Number(mfBuyNav),
        quantity: Number(mfUnits),
        assetType: "mutual_fund",
        schemeName: selectedMf.schemeName,
      });
      setShowMfForm(false);
      setMfQuery("");
      setMfResults([]);
      setSelectedMf(null);
      setMfBuyNav("");
      setMfUnits("");
      setMfBuyDate("");
      fetchPortfolioData();
      showStatusToast("Mutual fund added.");
    } catch {
      setMfError("Failed to add mutual fund.");
    } finally {
      setMfSubmitting(false);
    }
  };

  const onSubmitFd = async () => {
    if (!fdBank || !fdPrincipal || !fdRate || !fdStartDate) {
      setFdError("Please fill in all required fields.");
      return;
    }
    if (Number(fdPrincipal) <= 0 || Number(fdRate) <= 0) {
      setFdError("Principal and interest rate must be greater than 0.");
      return;
    }
    if (fdMaturityDate && fdStartDate && fdMaturityDate < fdStartDate) {
      setFdError("Maturity date cannot be earlier than start date.");
      return;
    }
    setFdSubmitting(true);
    setFdError("");
    try {
      await api.post("/api/holdings", {
        ticker: fdBank.trim(),
        buyDate: fdStartDate,
        buyPrice: Number(fdPrincipal),
        quantity: 1,
        assetType: "fd",
        fdRate: Number(fdRate),
        ...(fdMaturityDate ? { fdMaturityDate } : {}),
      });
      setShowFdForm(false);
      setFdBank("");
      setFdPrincipal("");
      setFdRate("");
      setFdStartDate("");
      setFdMaturityDate("");
      fetchPortfolioData();
      showStatusToast("Fixed deposit added.");
    } catch {
      setFdError("Failed to add FD.");
    } finally {
      setFdSubmitting(false);
    }
  };

  const openMfDrawer = async (holding) => {
    setMfDrawerOpen(true);
    setMfDrawerData(null);
    setMfDrawerLoading(true);
    try {
      const res = await api.get(`/api/holdings/mf-nav/${holding.ticker}`);
      setMfDrawerData({ ...res.data, holding });
    } catch {
      setMfDrawerData({ error: true, holding });
    } finally {
      setMfDrawerLoading(false);
    }
  };

  const handleEditSave = async () => {
    if (!editTarget) return;
    setEditSaving(true);
    setEditError("");
    try {
      await api.put(`/api/holdings/${editTarget.id}`, {
        buyPrice: Number(editForm.buyPrice),
        quantity: Number(editForm.qty),
        buyDate: editForm.buyDate,
      });
      setEditTarget(null);
      fetchPortfolioData();
    } catch {
      setEditError("Failed to save changes.");
    } finally {
      setEditSaving(false);
    }
  };

  // ── Effects ─────────────────────────────────────────────────────────────────

  useEffect(() => {
    document.title = "Dashboard | PortSense";
  }, []);

  useEffect(() => {
    fetchPortfolioData();
  }, []);

  useEffect(() => {
    if (loading) return;

    // Prefetch analytics data silently after dashboard loads
    // Uses a 3-second delay so it doesn't compete with dashboard
    const analyticsTimer = setTimeout(() => {
      // Prefetch sectors
      api.get("/api/analytics/sectors").catch(() => {});
      // Prefetch beta
      api.get("/api/analytics/beta").catch(() => {});
      // Prefetch diversification
      api.get("/api/analytics/diversification").catch(() => {});
      // Prefetch benchmark
      api.get("/api/analytics/benchmark").catch(() => {});
      // Prefetch risk decomposition
      api.get("/api/analytics/risk-decomposition").catch(() => {});
    }, 3000);

    return () => {
      clearTimeout(analyticsTimer);
    };
  }, [loading]);

  useEffect(() => {
    fetchWatchlist();
  }, []);

  useEffect(() => {
    const mfItems = watchlist.filter(
      (item) => !item.ticker.endsWith(".NS") && !item.ticker.endsWith(".BO"),
    );
    mfItems.forEach(async (item) => {
      if (mfNameCache[item.ticker]) return;
      try {
        const res = await api.get(`/api/holdings/mf-nav/${item.ticker}`);
        setMfNameCache((prev) => ({
          ...prev,
          [item.ticker]: res.data.schemeName || item.ticker,
        }));
      } catch {
        setMfNameCache((prev) => ({ ...prev, [item.ticker]: item.ticker }));
      }
    });
  }, [watchlist]);

  useEffect(() => {
    if (newsArticles.length === 0) {
      fetchNews(newsCategory);
    }
    Promise.allSettled([
      api.get("/api/analytics/beta"),
      api.get("/api/analytics/benchmark"),
    ]).then(([betaRes, benchRes]) => {
      const betaVal =
        betaRes.status === "fulfilled"
          ? betaRes.value?.data?.portfolioBeta ?? null
          : null;
      let xirrVal = null;
      if (benchRes.status === "fulfilled") {
        const b = benchRes.value?.data;
        if (b?.portfolioXirr != null) xirrVal = b.portfolioXirr;
        else if (b?.xirr != null) xirrVal = b.xirr;
        else if (Array.isArray(b?.timeSeries) && b.timeSeries.length >= 2) {
          const first = Number(b.timeSeries[0]?.portfolio);
          const last = Number(b.timeSeries[b.timeSeries.length - 1]?.portfolio);
          if (Number.isFinite(first) && first > 0 && Number.isFinite(last)) {
            xirrVal = ((last - first) / first) * 100;
          }
        }
      }
      setKpiMetrics({
        beta: betaVal != null ? Number(betaVal) : null,
        xirr: xirrVal != null ? Number(xirrVal) : null,
      });
    });
  }, []);

  useEffect(() => {
    const id = setInterval(() => fetchPortfolioData(true), 60000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const anyModalOpen =
      Boolean(deleteTarget) ||
      showMfForm ||
      showFdForm ||
      showWatchlistInput ||
      showWatchMfModal ||
      showAddForm ||
      Boolean(editTarget) ||
      mfDrawerOpen;
    if (!anyModalOpen) return undefined;

    const handleKeyDown = (event) => {
      if (event.key !== "Escape") return;
      if (deleteTarget) setDeleteTarget(null);
      else if (editTarget) setEditTarget(null);
      else if (mfDrawerOpen) setMfDrawerOpen(false);
      else if (showAddForm) setShowAddForm(false);
      else if (showMfForm) setShowMfForm(false);
      else if (showFdForm) setShowFdForm(false);
      else if (showWatchlistInput) setShowWatchlistInput(false);
      else if (showWatchMfModal) setShowWatchMfModal(false);
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    deleteTarget,
    showMfForm,
    showFdForm,
    showWatchlistInput,
    showWatchMfModal,
    showAddForm,
    editTarget,
    mfDrawerOpen,
  ]);

  // ── Render helpers ───────────────────────────────────────────────────────────

  const skeletonRow = (key) => (
    <tr key={key} className="holding-row">
      {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
        <td key={i} style={{ padding: "0.75rem 0.6rem" }}>
          <div
            className="animate-pulse"
            style={{
              height: 14,
              borderRadius: 4,
              backgroundColor: "rgba(255,255,255,0.07)",
              width: i === 1 ? 60 : 50,
            }}
          />
        </td>
      ))}
    </tr>
  );

  const pnlColor = (v) => (v >= 0 ? "#22c55e" : "#ef4444");

  const handleHoldingsSwipeLeft = () => {
    const holdingsTabs = ["Stocks", "Mutual Funds", "FD"];
    setHoldingsSubTab((prev) => {
      const currentIndex = holdingsTabs.indexOf(prev);
      if (currentIndex === -1 || currentIndex >= holdingsTabs.length - 1) {
        return prev;
      }
      return holdingsTabs[currentIndex + 1];
    });
  };

  const handleHoldingsSwipeRight = () => {
    const holdingsTabs = ["Stocks", "Mutual Funds", "FD"];
    setHoldingsSubTab((prev) => {
      const currentIndex = holdingsTabs.indexOf(prev);
      if (currentIndex <= 0) {
        return prev;
      }
      return holdingsTabs[currentIndex - 1];
    });
  };

  const handleWatchlistSwipeLeft = () => {
    if (watchlistSubTab === "Stocks") {
      setWatchlistSubTab("Mutual Funds");
    }
  };

  const handleWatchlistSwipeRight = () => {
    if (watchlistSubTab === "Mutual Funds") {
      setWatchlistSubTab("Stocks");
    }
  };

  // Tab pill
  const tabPill = (label, active, onClick, accent = "#f97316") => (
    <button
      key={label}
      onClick={onClick}
      style={{
        ...buttonBaseStyle,
        backgroundColor: active ? accent : "#1e293b",
        color: active ? "#fff" : "#94a3b8",
        border: active ? "none" : "1px solid rgba(255,255,255,0.08)",
      }}
    >
      {label}
    </button>
  );

  // Section action buttons
  const holdingsActionBtn = () => {
    if (holdingsSubTab === "All" || holdingsSubTab === "Stocks")
      return (
        <button
          style={{
            ...buttonBaseStyle,
            backgroundColor: "rgba(255,255,255,0.06)",
            color: "#f8fafc",
            borderRadius: "8px",
            padding: "5px 12px",
            fontSize: "12px",
            fontWeight: 500,
            border: "1px solid rgba(255,255,255,0.14)",
            cursor: "pointer",
            fontFamily: "inherit",
          }}
          onClick={() => {
            if (holdingsSubTab === "All") setHoldingsSubTab("Stocks");
            setShowAddForm((v) => !v);
          }}
        >
          + Add Holding
        </button>
      );
    if (holdingsSubTab === "Mutual Funds")
      return (
        <button
          style={{
            ...buttonBaseStyle,
            backgroundColor: "#8b5cf6",
            color: "#fff",
            borderRadius: "20px",
            padding: "6px 18px",
            fontSize: "13px",
            fontWeight: 600,
            border: "none",
            cursor: "pointer",
            fontFamily: "inherit",
          }}
          onClick={() => setShowMfForm((v) => !v)}
        >
          + Add MF
        </button>
      );
    if (holdingsSubTab === "FD")
      return (
        <button
          style={{
            ...buttonBaseStyle,
            backgroundColor: "#10b981",
            color: "#0f172a",
            borderRadius: "20px",
            padding: "6px 18px",
            fontSize: "13px",
            fontWeight: 600,
            border: "none",
            cursor: "pointer",
            fontFamily: "inherit",
          }}
          onClick={() => setShowFdForm((v) => !v)}
        >
          + Add FD
        </button>
      );
    return null;
  };

  const watchlistActionBtn = () => (
    <>
      {watchlistSubTab === "Stocks" && (
        <button
          style={{
            ...buttonBaseStyle,
            backgroundColor: "rgba(255,255,255,0.06)",
            color: "#fb923c",
            border: "1px solid rgba(251,146,60,0.3)",
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.backgroundColor = "#f97316";
            e.currentTarget.style.color = "#0f172a";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.backgroundColor = "rgba(255,255,255,0.06)";
            e.currentTarget.style.color = "#fb923c";
          }}
          onClick={() => setShowWatchlistInput((v) => !v)}
        >
          + Add
        </button>
      )}
      {watchlistSubTab === "Mutual Funds" && (
        <button
          type="button"
          onClick={() => setShowWatchMfModal(true)}
          style={{
            background: "rgba(255,255,255,0.06)",
            color: "#a78bfa",
            borderRadius: "20px",
            padding: "6px 18px",
            fontSize: "13px",
            fontWeight: 600,
            border: "1px solid rgba(139,92,246,0.3)",
            cursor: "pointer",
            whiteSpace: "nowrap",
            fontFamily: "inherit",
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = "#8b5cf6";
            e.currentTarget.style.color = "white";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = "rgba(255,255,255,0.06)";
            e.currentTarget.style.color = "#a78bfa";
          }}
        >
          + Add MF
        </button>
      )}
    </>
  );

  const newsActionBtn = () => (
    <button
      style={{
        ...buttonBaseStyle,
        backgroundColor: "transparent",
        color: "#94a3b8",
        border: "1px solid rgba(255,255,255,0.14)",
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.color = "#f8fafc";
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.color = "#94a3b8";
      }}
      onClick={() => {
        setNewsArticles([]);
        fetchNews(newsCategory);
      }}
    >
      ↻ Refresh
    </button>
  );

  // ── JSX ──────────────────────────────────────────────────────────────────────

  return (
    <div style={shellStyle}>
      <style>{`
        .summary-grid {
          display: grid;
          grid-template-columns: repeat(4, 1fr);
          gap: 0.75rem;
        }
        @media (max-width: 640px) {
          .summary-grid { grid-template-columns: repeat(2, 1fr); }
          .mobile-hide-col { display: none !important; }
          .pnl-arrow { display: none; }
          .pnl-sign { display: inline; }
        }
        @media (max-width: 430px) {
          .holdings-table {
            min-width: 500px !important;
            font-size: 12px !important;
          }
          .holdings-table th,
          .holdings-table td {
            padding: 0.5rem 0.35rem !important;
          }
        }
        @media (max-width: 390px) {
          .holdings-table thead { display: none; }
          .holding-row {
            display: block !important;
            padding: 0.75rem;
            border-bottom: 1px solid rgba(255,255,255,0.06);
          }
          .holding-row td {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 0.25rem 0;
            border: none;
            white-space: normal;
          }
          .holding-row td:first-child {
            font-size: 1rem;
            font-weight: 800;
            padding-bottom: 0.4rem;
            border-bottom: 1px solid rgba(255,255,255,0.04);
            margin-bottom: 0.25rem;
          }
          .holding-row td:last-child {
            justify-content: flex-end;
            padding-top: 0.4rem;
          }
          .mobile-hide-col { display: none !important; }
        }
        @media (min-width: 641px) {
          .pnl-sign { display: none; }
        }
        .holdings-table {
          width: 100%;
          border-collapse: collapse;
          font-size: 15px;
        }
        .holdings-table th {
          text-align: left;
          padding: 0.75rem 0.75rem;
          color: #64748b;
          font-weight: 600;
          border-bottom: 1px solid rgba(255,255,255,0.07);
          white-space: nowrap;
        }
        .holding-row td {
          padding: 1rem 0.75rem;
          border-bottom: 1px solid rgba(255,255,255,0.04);
          white-space: nowrap;
        }
        @media (max-width: 390px) {
          .holding-row td[data-label]::before {
            content: attr(data-label);
            color: #64748b;
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
          }
        }
        .holding-row:hover { background: rgba(255,255,255,0.03); }
        .animate-pulse {
          animation: pulse 1.5s ease-in-out infinite;
        }
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.4; }
        }
        @keyframes spin {
          to { transform: rotate(360deg); }
        }
        .loader-spin {
          display: inline-block;
          width: 14px;
          height: 14px;
          border: 2px solid rgba(249,115,22,0.3);
          border-top-color: #f97316;
          border-radius: 50%;
          animation: spin 0.7s linear infinite;
        }
        @keyframes slideIn {
          from { transform: translateX(100%); opacity: 0; }
          to { transform: translateX(0); opacity: 1; }
        }
        .drawer-slide { animation: slideIn 0.25s ease-out forwards; }
        .pill-btn:hover { opacity: 0.85; }
      `}</style>

      <div style={containerStyle}>
        {statusToast && (
          <div
            role="status"
            aria-live="polite"
            style={{
              borderRadius: "0.75rem",
              border: "1px solid rgba(110, 231, 183, 0.35)",
              backgroundColor: "rgba(16, 185, 129, 0.14)",
              color: "#6ee7b7",
              padding: "0.65rem 1rem",
              fontSize: "0.85rem",
              fontWeight: 600,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "0.5rem",
            }}
          >
            <span>{statusToast}</span>
            <button
              type="button"
              onClick={() => setStatusToast("")}
              aria-label="Dismiss notification"
              style={{
                background: "transparent",
                border: "none",
                color: "#6ee7b7",
                cursor: "pointer",
                display: "inline-flex",
                padding: "2px",
              }}
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>
        )}
        {/* ── SUMMARY CARD ── */}
        <div style={{ width: "100%", overflow: "hidden" }}>
          <div style={{ ...cardStyle, padding: "1.25rem" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "1rem",
                marginBottom: "1.15rem",
                paddingBottom: "0.9rem",
                borderBottom: "1px solid rgba(255,255,255,0.07)",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
                <div
                  style={{
                    fontSize: 22,
                    fontWeight: 700,
                    color: "#f8fafc",
                    fontFamily: "Barlow Condensed",
                    letterSpacing: "0.02em",
                  }}
                >
                  {displayName}&apos;s Portfolio
                </div>
                <span
                  style={{
                    fontSize: 12,
                    color: "#94a3b8",
                    backgroundColor: "rgba(30,41,59,0.8)",
                    border: "1px solid rgba(255,255,255,0.08)",
                    borderRadius: "999px",
                    padding: "3px 10px",
                    fontWeight: 500,
                  }}
                >
                  {stockHoldings.length} Stocks · {mfHoldings.length} MF · {fdHoldings.length} FD
                </span>
                {kpiMetrics.xirr != null && (
                  <span
                    style={{
                      ...numberStyle,
                      fontSize: 12,
                      color: kpiMetrics.xirr >= 0 ? "#6ee7b7" : "#fb7185",
                      backgroundColor: "rgba(255,255,255,0.04)",
                      border: "1px solid rgba(255,255,255,0.1)",
                      borderRadius: "999px",
                      padding: "3px 10px",
                      fontWeight: 600,
                    }}
                  >
                    XIRR {kpiMetrics.xirr >= 0 ? "+" : ""}
                    {kpiMetrics.xirr.toFixed(1)}%
                  </span>
                )}
                {kpiMetrics.beta != null && (
                  <span
                    style={{
                      ...numberStyle,
                      fontSize: 12,
                      color: "#fdba74",
                      backgroundColor: "rgba(255,255,255,0.04)",
                      border: "1px solid rgba(255,255,255,0.1)",
                      borderRadius: "999px",
                      padding: "3px 10px",
                      fontWeight: 600,
                    }}
                  >
                    Beta {kpiMetrics.beta.toFixed(2)}
                  </span>
                )}
                {silentRefreshing && (
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11, color: "#94a3b8" }}>
                    <span className="loader-spin" /> Syncing prices
                  </span>
                )}
              </div>
            </div>
            <div className="summary-grid" style={{ gap: "0.85rem" }}>
              {/* 1. Net Portfolio Value */}
              <div
                style={{
                  padding: "1rem 1.1rem",
                  borderRadius: "0.9rem",
                  backgroundColor: "rgba(255, 255, 255, 0.03)",
                  border: "1px solid rgba(255,255,255,0.1)",
                }}
              >
                <div
                  style={{ fontSize: 11, color: "#94a3b8", marginBottom: 8, textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 500 }}
                >
                  Net Portfolio Value
                </div>
                <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8 }}>
                  <div
                    style={{
                      ...numberStyle,
                      fontSize: 22,
                      fontWeight: 600,
                      color: "#f8fafc",
                    }}
                  >
                    {loading ? "—" : formatCurrency(summary.totalCurrentValue)}
                  </div>
                  {!loading && (
                    <span
                      style={{
                        ...numberStyle,
                        fontSize: 12,
                        fontWeight: 500,
                        color: isDayPositive ? "#6ee7b7" : "#fb7185",
                      }}
                    >
                      {isDayPositive ? "↗ +" : "↘ −"}
                      {summary.totalCurrentValue > 0
                        ? Math.abs((totalDayChange / summary.totalCurrentValue) * 100).toFixed(2)
                        : "0.00"}
                      %
                    </span>
                  )}
                </div>
                <div style={{ marginTop: 6, fontSize: 12, color: "#94a3b8" }}>
                  Today{" "}
                  <span style={{ ...numberStyle, color: "#cbd5e1" }}>
                    {isDayPositive ? "+" : "−"}
                    {formatCurrency(Math.abs(totalDayChange))}
                  </span>
                </div>
              </div>

              {/* 2. Unrealized P&L */}
              <div
                style={{
                  padding: "1rem 1.1rem",
                  borderRadius: "0.9rem",
                  backgroundColor: "rgba(255, 255, 255, 0.03)",
                  border: "1px solid rgba(255,255,255,0.1)",
                }}
              >
                <div
                  style={{ fontSize: 11, color: "#94a3b8", marginBottom: 8, textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 500 }}
                >
                  Unrealized P&amp;L
                </div>
                <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8 }}>
                  <div
                    style={{
                      ...numberStyle,
                      fontSize: 22,
                      fontWeight: 600,
                      color: loading ? "#94a3b8" : (summary.totalPnl ?? 0) >= 0 ? "#6ee7b7" : "#fb7185",
                    }}
                  >
                    {loading
                      ? "—"
                      : `${(summary.totalPnl ?? 0) >= 0 ? "+" : ""}${formatCurrency(summary.totalPnl)}`}
                  </div>
                  {!loading && (
                    <span
                      style={{
                        ...numberStyle,
                        fontSize: 11,
                        fontWeight: 500,
                        padding: "2px 7px",
                        borderRadius: "6px",
                        backgroundColor:
                          (summary.totalPnl ?? 0) >= 0
                            ? "rgba(52,211,153,0.12)"
                            : "rgba(251,113,133,0.12)",
                        color: (summary.totalPnl ?? 0) >= 0 ? "#6ee7b7" : "#fb7185",
                      }}
                    >
                      {(summary.totalPnlPercent ?? 0) >= 0 ? "+" : ""}
                      {(summary.totalPnlPercent ?? 0).toFixed(2)}%
                    </span>
                  )}
                </div>
                <div style={{ marginTop: 6, fontSize: 12, color: "#94a3b8" }}>
                  Invested{" "}
                  <span style={{ ...numberStyle, color: "#cbd5e1" }}>
                    {formatCurrency(summary.totalInvested)}
                  </span>
                </div>
              </div>

              {/* 3. Today's Top Movers */}
              {(() => {
                const movers = holdings
                  .map((h) => {
                    const sym = String(
                      h.ticker || h.schemeName || h.bankName || "—",
                    ).replace(".NS", "");
                    const cur = Number(h.currentValue || 0);
                    const dc = Number(h.dayChange || 0);
                    const pct =
                      h.dayChangePercent != null
                        ? Number(h.dayChangePercent)
                        : cur > 0 && dc !== 0
                          ? (dc / (cur - dc || cur)) * 100
                          : Number(h.pnlPercent || 0);
                    return { sym, pct };
                  })
                  .filter((m) => Number.isFinite(m.pct));
                const sorted = [...movers].sort((a, b) => b.pct - a.pct);
                const topGainer = sorted[0];
                const topLoser = sorted[sorted.length - 1];
                return (
                  <div
                    style={{
                      padding: "1rem 1.1rem",
                      borderRadius: "0.9rem",
                      backgroundColor: "rgba(255, 255, 255, 0.03)",
                      border: "1px solid rgba(255,255,255,0.1)",
                    }}
                  >
                    <div
                      style={{
                        fontSize: 11,
                        color: "#94a3b8",
                        marginBottom: 8,
                        textTransform: "uppercase",
                        letterSpacing: "0.08em",
                        fontWeight: 500,
                      }}
                    >
                      Top Movers
                    </div>
                    {loading || sorted.length === 0 ? (
                      <div style={{ fontSize: 13, color: "#94a3b8" }}>—</div>
                    ) : (
                      <div style={{ display: "grid", gap: 6 }}>
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            fontSize: 13,
                          }}
                        >
                          <span style={{ ...numberStyle, fontWeight: 600, color: "#f8fafc" }}>
                            {topGainer.sym}
                          </span>
                          <span style={{ ...numberStyle, fontWeight: 600, color: "#6ee7b7" }}>
                            ▲ {topGainer.pct >= 0 ? "+" : ""}
                            {topGainer.pct.toFixed(2)}%
                          </span>
                        </div>
                        {topLoser && topLoser.sym !== topGainer.sym && (
                          <div
                            style={{
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "space-between",
                              fontSize: 12.5,
                            }}
                          >
                            <span style={{ ...numberStyle, fontWeight: 500, color: "#cbd5e1" }}>
                              {topLoser.sym}
                            </span>
                            <span
                              style={{
                                ...numberStyle,
                                fontWeight: 500,
                                color: topLoser.pct >= 0 ? "#6ee7b7" : "#fb7185",
                              }}
                            >
                              {topLoser.pct >= 0 ? "▲ +" : "▼ "}
                              {topLoser.pct.toFixed(2)}%
                            </span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })()}

              {/* 4. Asset Mix */}
              {(() => {
                const stocksVal = stockHoldings.reduce((acc, h) => acc + (Number(h.currentValue) || 0), 0);
                const mfVal = mfHoldings.reduce((acc, h) => acc + (Number(h.currentValue) || 0), 0);
                const fdVal = fdHoldings.reduce((acc, h) => acc + (Number(h.currentValue) || 0), 0);
                const totalVal = stocksVal + mfVal + fdVal || summary.totalCurrentValue || 1;
                const stocksPct = (stocksVal / totalVal) * 100;
                const mfPct = (mfVal / totalVal) * 100;
                const fdPct = (fdVal / totalVal) * 100;
                return (
                  <div
                    style={{
                      padding: "1rem 1.1rem",
                      borderRadius: "0.9rem",
                      backgroundColor: "rgba(255, 255, 255, 0.03)",
                      border: "1px solid rgba(255,255,255,0.1)",
                    }}
                  >
                    <div
                      style={{ fontSize: 11, color: "#94a3b8", marginBottom: 12, textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 500 }}
                    >
                      Asset Mix
                    </div>
                    <div style={{ display: "flex", height: 7, borderRadius: "999px", overflow: "hidden", backgroundColor: "rgba(255,255,255,0.06)", gap: "2px" }}>
                      {stocksPct > 0 && <div style={{ width: `${stocksPct}%`, backgroundColor: "#f97316" }} />}
                      {mfPct > 0 && <div style={{ width: `${mfPct}%`, backgroundColor: "#3b82f6" }} />}
                      {fdPct > 0 && <div style={{ width: `${fdPct}%`, backgroundColor: "#10b981" }} />}
                    </div>
                    <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", marginTop: 12, fontSize: 11, color: "#cbd5e1" }}>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                        <span style={{ width: 7, height: 7, borderRadius: "50%", backgroundColor: "#f97316" }} />
                        NSE <span style={{ ...numberStyle, color: "#94a3b8" }}>{stocksPct.toFixed(1)}%</span>
                      </span>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                        <span style={{ width: 7, height: 7, borderRadius: "50%", backgroundColor: "#3b82f6" }} />
                        MF <span style={{ ...numberStyle, color: "#94a3b8" }}>{mfPct.toFixed(1)}%</span>
                      </span>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                        <span style={{ width: 7, height: 7, borderRadius: "50%", backgroundColor: "#10b981" }} />
                        FD <span style={{ ...numberStyle, color: "#94a3b8" }}>{fdPct.toFixed(1)}%</span>
                      </span>
                    </div>
                  </div>
                );
              })()}
            </div>
          </div>
        </div>

        {/* ── HOLDINGS SECTION (FULL WIDTH) ── */}
        <div style={{ ...cardStyle, padding: 0, overflow: "hidden" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "0.75rem",
              padding: "0.9rem 1.25rem",
              borderBottom: "1px solid rgba(255,255,255,0.08)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <TrendingUp size={16} style={{ color: "#fdba74" }} />
              <span
                style={{
                  fontSize: "0.9rem",
                  fontWeight: 600,
                  color: "#f8fafc",
                  letterSpacing: "-0.01em",
                }}
              >
                Holdings ({holdings.length})
              </span>
              <span style={{ fontSize: "0.75rem", color: "#94a3b8" }}>
                · Stocks, Mutual Funds &amp; FDs
              </span>
            </div>

            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.5rem",
                flexWrap: "wrap",
              }}
            >
              {[
                { key: "All", label: "All" },
                { key: "Stocks", label: "NSE Stocks" },
                { key: "Mutual Funds", label: "Mutual Funds" },
                { key: "FD", label: "Fixed Deposits" },
              ].map(({ key, label }) => {
                const active = holdingsSubTab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => {
                      setHoldingsSubTab(key);
                      setShowAllHoldings(false);
                    }}
                    style={{
                      borderRadius: "8px",
                      padding: "5px 10px",
                      fontSize: "12px",
                      fontWeight: 500,
                      cursor: "pointer",
                      fontFamily: "inherit",
                      border: active
                        ? "1px solid rgba(251,146,60,0.4)"
                        : "1px solid transparent",
                      backgroundColor: active
                        ? "rgba(251,146,60,0.16)"
                        : "transparent",
                      color: active ? "#fdba74" : "#94a3b8",
                      transition: "all 0.15s",
                    }}
                  >
                    {label}
                  </button>
                );
              })}
              {holdingsActionBtn()}
            </div>
          </div>

          <div style={{ padding: 0 }}>
            {(() => {
              const filteredList =
                holdingsSubTab === "Stocks"
                  ? stockHoldings
                  : holdingsSubTab === "Mutual Funds"
                    ? mfHoldings
                    : holdingsSubTab === "FD"
                      ? fdHoldings
                      : holdings;
              return (
                <div style={{ overflowX: "auto" }}>
                  {error && !showAddForm && (
                    <div
                      style={{
                        color: "#fb7185",
                        fontSize: 13,
                        padding: "0.75rem 1.25rem 0",
                      }}
                    >
                      {error}
                    </div>
                  )}
                  {loading ? (
                    <div style={{ padding: "2rem 1.25rem", color: "#94a3b8", fontSize: 13 }}>
                      Loading holdings...
                    </div>
                  ) : filteredList.length === 0 ? (
                    <div style={{ padding: "2rem 1.25rem", color: "#94a3b8", fontSize: 13 }}>
                      No {holdingsSubTab === "All" ? "holdings" : holdingsSubTab.toLowerCase()} yet. Click the add button above to get started.
                    </div>
                  ) : (
                    <table
                      style={{
                        width: "100%",
                        tableLayout: "fixed",
                        borderCollapse: "collapse",
                        textAlign: "left",
                        fontSize: "13px",
                        minWidth: "780px",
                      }}
                    >
                      <thead>
                        <tr
                          style={{
                            borderBottom: "1px solid rgba(255,255,255,0.06)",
                            fontSize: "11px",
                            fontWeight: 500,
                            textTransform: "uppercase",
                            letterSpacing: "0.07em",
                            color: "#94a3b8",
                          }}
                        >
                          <th style={{ width: "22%", padding: "0.75rem 1.25rem" }}>Ticker</th>
                          <th style={{ width: "8%", padding: "0.75rem 0.75rem", textAlign: "right" }}>Qty</th>
                          <th style={{ width: "11%", padding: "0.75rem 0.75rem", textAlign: "right" }}>Buy Price</th>
                          <th style={{ width: "11%", padding: "0.75rem 0.75rem", textAlign: "right" }}>Cur. Price</th>
                          <th style={{ width: "12%", padding: "0.75rem 0.75rem", textAlign: "right" }}>Invested</th>
                          <th style={{ width: "12%", padding: "0.75rem 0.75rem", textAlign: "right" }}>Cur. Value</th>
                          <th style={{ width: "13%", padding: "0.75rem 0.75rem", textAlign: "right" }}>P&amp;L</th>
                          <th style={{ width: "11%", padding: "0.75rem 1.25rem", textAlign: "right" }}>P&amp;L%</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(showAllHoldings ? filteredList : filteredList.slice(0, 6)).map((h) => {
                          const symbol = String(
                            h.ticker || h.schemeName || h.bankName || "HOLDING",
                          ).replace(".NS", "");
                          const rawSub =
                            h.name ||
                            h.schemeName ||
                            h.bankName ||
                            TICKER_FULL_NAME[symbol.toUpperCase()] ||
                            "";
                          const showSub =
                            rawSub &&
                            rawSub.toUpperCase() !== symbol.toUpperCase() &&
                            rawSub !== "NSE Stocks" &&
                            rawSub !== "NSE";
                          const qtyVal =
                            h.assetType === "fd"
                              ? 1
                              : formatNumber(h.quantity ?? h.units ?? 0);
                          const buyVal =
                            h.assetType === "fd"
                              ? h.principal ?? h.invested ?? 0
                              : h.buyPrice ?? h.buyNav ?? 0;
                          const curPriceVal =
                            h.assetType === "fd"
                              ? h.currentValue ?? 0
                              : h.currentPrice ?? h.currentNav ?? h.buyPrice ?? 0;
                          const investedVal = h.invested ?? h.principal ?? 0;
                          const curVal = h.currentValue ?? 0;
                          const pnlAmt = Number(h.pnl ?? curVal - investedVal);
                          const pnlPct = Number(h.pnlPercent ?? 0);
                          const isGain = pnlPct >= 0;
                          return (
                            <tr
                              key={h.id}
                              tabIndex={0}
                              role="button"
                              aria-label={`Inspect or edit ${symbol}`}
                              onClick={() => {
                                if (h.assetType === "mutual_fund") {
                                  openMfDrawer(h);
                                } else {
                                  setEditTarget(h);
                                  setEditForm({
                                    buyPrice: String(buyVal),
                                    qty: String(h.quantity ?? h.units ?? 1),
                                    buyDate: h.buyDate || "",
                                  });
                                  setEditError("");
                                }
                              }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  e.currentTarget.click();
                                }
                              }}
                              title="Click to inspect, edit, or delete"
                              style={{
                                borderBottom: "1px solid rgba(255,255,255,0.05)",
                                cursor: "pointer",
                                transition: "background-color 0.15s",
                              }}
                              onMouseEnter={(e) => {
                                e.currentTarget.style.backgroundColor =
                                  "rgba(255,255,255,0.035)";
                              }}
                              onMouseLeave={(e) => {
                                e.currentTarget.style.backgroundColor =
                                  "transparent";
                              }}
                            >
                              <td style={{ padding: "0.85rem 1.25rem" }}>
                                <div
                                  style={{
                                    ...numberStyle,
                                    fontSize: "15px",
                                    fontWeight: 600,
                                    color: "#f8fafc",
                                    letterSpacing: "-0.01em",
                                  }}
                                >
                                  {symbol}
                                </div>
                                {showSub && (
                                  <div
                                    style={{
                                      fontSize: "11.5px",
                                      color: "#94a3b8",
                                      marginTop: "2px",
                                    }}
                                  >
                                    {rawSub}
                                  </div>
                                )}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  color: "#cbd5e1",
                                }}
                              >
                                {qtyVal}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  color: "#94a3b8",
                                }}
                              >
                                {formatCurrency(buyVal)}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  color: "#cbd5e1",
                                }}
                              >
                                {formatCurrency(curPriceVal)}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  color: "#94a3b8",
                                }}
                              >
                                {formatCurrency(investedVal)}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "13px",
                                  fontWeight: 600,
                                  color: "#f8fafc",
                                }}
                              >
                                {formatCurrency(curVal)}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 0.75rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  fontWeight: 500,
                                  color: isGain ? "#6ee7b7" : "#fb7185",
                                }}
                              >
                                {pnlAmt >= 0 ? "+" : ""}
                                {formatCurrency(pnlAmt)}
                              </td>
                              <td
                                style={{
                                  ...numberStyle,
                                  padding: "0.85rem 1.25rem",
                                  textAlign: "right",
                                  fontSize: "12.5px",
                                  fontWeight: 500,
                                  color: isGain ? "#6ee7b7" : "#fb7185",
                                }}
                              >
                                {isGain ? "+" : ""}
                                {pnlPct.toFixed(2)}%
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                  {!loading && filteredList.length > 6 && (
                    <div
                      style={{
                        borderTop: "1px solid rgba(255,255,255,0.06)",
                        padding: "0.75rem 1.25rem",
                        display: "flex",
                        justifyContent: "center",
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => setShowAllHoldings((v) => !v)}
                        style={{
                          background: "rgba(255,255,255,0.05)",
                          border: "1px solid rgba(255,255,255,0.12)",
                          color: "#e2e8f0",
                          borderRadius: "999px",
                          padding: "5px 16px",
                          fontSize: "12px",
                          fontWeight: 500,
                          cursor: "pointer",
                          fontFamily: "inherit",
                        }}
                      >
                        {showAllHoldings
                          ? "Show less ↑"
                          : `Show all ${filteredList.length} holdings ↓`}
                      </button>
                    </div>
                  )}
                </div>
              );
            })()}
          </div>
        </div>

        {/* ── WATCHLIST + TOP NEWS SIDE-BY-SIDE ── */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* ── WATCHLIST CARD ── */}
          <div
            className="lg:col-span-5"
            style={{ ...cardStyle, padding: "1.15rem" }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "0.5rem",
                marginBottom: "0.9rem",
                paddingBottom: "10px",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <Bookmark size={16} style={{ color: "#fdba74" }} />
                <span
                  style={{
                    fontSize: "0.95rem",
                    fontWeight: 600,
                    color: "#f8fafc",
                    letterSpacing: "-0.01em",
                  }}
                >
                  Watchlist
                </span>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <div
                  style={{
                    display: "flex",
                    gap: "2px",
                    borderRadius: "8px",
                    border: "1px solid rgba(255,255,255,0.1)",
                    backgroundColor: "rgba(0,0,0,0.3)",
                    padding: "2px",
                  }}
                >
                  {["Stocks", "Mutual Funds"].map((sub) => (
                    <button
                      key={sub}
                      type="button"
                      onClick={() => setWatchlistSubTab(sub)}
                      style={{
                        background:
                          watchlistSubTab === sub
                            ? "rgba(255,255,255,0.12)"
                            : "transparent",
                        color: watchlistSubTab === sub ? "#f8fafc" : "#94a3b8",
                        borderRadius: "6px",
                        padding: "3px 10px",
                        fontSize: "11px",
                        fontWeight: 500,
                        border: "none",
                        cursor: "pointer",
                        fontFamily: "inherit",
                      }}
                    >
                      {sub}
                    </button>
                  ))}
                </div>
                {watchlistActionBtn()}
              </div>
            </div>
            <>

              <div>
                {watchlistSubTab === "Stocks" && (
                  <>
                    {watchlistLoading ? (
                      <div style={{ display: "grid", gap: "0.5rem" }}>
                        {[1, 2, 3].map((i) => (
                          <div
                            key={i}
                            className="animate-pulse"
                            style={{
                              height: 56,
                              borderRadius: "0.75rem",
                              backgroundColor: "rgba(255,255,255,0.05)",
                            }}
                          />
                        ))}
                      </div>
                    ) : watchlistError ? (
                      <div style={{ color: "#ef4444", fontSize: 13 }}>
                        {watchlistError}
                      </div>
                    ) : watchlist.length === 0 ? (
                      <div
                        style={{
                          textAlign: "center",
                          padding: "3rem",
                          color: "#64748b",
                        }}
                      >
                        No watchlist items yet. Click &quot;+ Add&quot; to track
                        a stock.
                      </div>
                    ) : (
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
                          gap: "0.75rem",
                        }}
                      >
                        {watchlist.map((item) => (
                          <div
                            key={item.ticker}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "space-between",
                              padding: "0.7rem 0.85rem",
                              borderRadius: "0.75rem",
                              border: "1px solid rgba(255,255,255,0.07)",
                              backgroundColor: "rgba(15,23,42,0.5)",
                              gap: "0.5rem",
                              marginBottom: "6px",
                            }}
                            onMouseEnter={(e) =>
                              (e.currentTarget.style.borderColor =
                                "rgba(249,115,22,0.35)")
                            }
                            onMouseLeave={(e) =>
                              (e.currentTarget.style.borderColor =
                                "rgba(255,255,255,0.07)")
                            }
                          >
                            <div style={{ minWidth: "5rem" }}>
                              <p
                                style={{
                                  margin: 0,
                                  color: "#f8fafc",
                                  fontWeight: 700,
                                  fontSize: "0.9rem",
                                }}
                              >
                                {item.ticker.replace(/\.NS$/i, "")}
                              </p>
                            </div>
                            <div style={{ flex: 1, textAlign: "center" }}>
                              <p
                                style={{
                                  margin: 0,
                                  color: "#f8fafc",
                                  fontSize: "0.9rem",
                                  fontWeight: 600,
                                  ...numberStyle,
                                }}
                              >
                                {item.currentPrice
                                  ? formatCurrency(item.currentPrice)
                                  : "—"}
                              </p>
                              {item.changePct != null && (
                                <p
                                  style={{
                                    margin: 0,
                                    fontSize: "0.72rem",
                                    ...numberStyle,
                                    color:
                                      Number(item.changePct) >= 0
                                        ? "#6ee7b7"
                                        : "#fb7185",
                                  }}
                                >
                                  {Number(item.changePct) >= 0 ? "+" : ""}
                                  {Number(item.changePct).toFixed(2)}%
                                </p>
                              )}
                            </div>
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "0.5rem",
                              }}
                            >
                              <span
                                style={{
                                  fontSize: "0.7rem",
                                  fontWeight: 700,
                                  padding: "3px 8px",
                                  borderRadius: "20px",
                                  background:
                                    item.sentimentBadge === "Bullish"
                                      ? "rgba(34,197,94,0.15)"
                                      : item.sentimentBadge === "Bearish"
                                        ? "rgba(239,68,68,0.15)"
                                        : "rgba(100,116,139,0.2)",
                                  color:
                                    item.sentimentBadge === "Bullish"
                                      ? "#22c55e"
                                      : item.sentimentBadge === "Bearish"
                                        ? "#ef4444"
                                        : "#94a3b8",
                                  whiteSpace: "nowrap",
                                }}
                              >
                                {item.sentimentBadge || "Neutral"}
                              </span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleWatchlistRemove(item.ticker);
                                }}
                                style={{
                                  background: "transparent",
                                  border: "none",
                                  cursor: "pointer",
                                  color: "#475569",
                                  fontSize: "0.9rem",
                                  padding: "2px 4px",
                                  lineHeight: 1,
                                }}
                                onMouseEnter={(e) =>
                                  (e.currentTarget.style.color = "#ef4444")
                                }
                                onMouseLeave={(e) =>
                                  (e.currentTarget.style.color = "#475569")
                                }
                              >
                                🗑
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                )}

                {watchlistSubTab === "Mutual Funds" && (
                  <>
                    {watchlistLoading ? (
                      <div style={{ display: "grid", gap: "0.6rem" }}>
                        {[1, 2].map((i) => (
                          <div
                            key={i}
                            className="animate-pulse"
                            style={{
                              height: "3rem",
                              borderRadius: "0.75rem",
                              backgroundColor: "rgba(51,65,85,0.35)",
                            }}
                          />
                        ))}
                      </div>
                    ) : watchlist.filter((item) => {
                        const code = item.ticker;
                        return !code.endsWith(".NS") && !code.endsWith(".BO");
                      }).length === 0 ? (
                      <div
                        style={{ textAlign: "center", padding: "1.5rem 1rem" }}
                      >
                        <p style={{ margin: 0, fontSize: "1.5rem" }}>🏦</p>
                        <p
                          style={{
                            margin: "0.5rem 0 0",
                            color: "#94a3b8",
                            fontSize: "0.9rem",
                          }}
                        >
                          No funds in watchlist
                        </p>
                        <p
                          style={{
                            margin: "0.3rem 0 0",
                            color: "#475569",
                            fontSize: "0.8rem",
                          }}
                        >
                          Search and add mutual funds above
                        </p>
                      </div>
                    ) : (
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
                          gap: "0.75rem",
                        }}
                      >
                        {watchlist
                          .filter(
                            (item) =>
                              !item.ticker.endsWith(".NS") &&
                              !item.ticker.endsWith(".BO"),
                          )
                          .map((item) => (
                            <div
                              key={item.ticker}
                              onClick={() => {
                                setMfDrawerOpen(true);
                                setMfDrawerLoading(true);
                                setMfDrawerData(null);
                                api
                                  .get(`/api/holdings/mf-nav/${item.ticker}`)
                                  .then((res) =>
                                    setMfDrawerData({
                                      ...res.data,
                                      holding: {
                                        ticker: item.ticker,
                                        schemeName:
                                          res.data.schemeName || item.ticker,
                                        invested: null,
                                        currentValue: null,
                                        pnl: null,
                                        pnlPercent: null,
                                        quantity: null,
                                        currentPrice: res.data.currentNav,
                                        buyPrice: null,
                                        buyDate: null,
                                      },
                                    }),
                                  )
                                  .catch(() =>
                                    setMfDrawerData({
                                      error: true,
                                      holding: { ticker: item.ticker },
                                    }),
                                  )
                                  .finally(() => setMfDrawerLoading(false));
                              }}
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                padding: "0.7rem 0.85rem",
                                borderRadius: "0.75rem",
                                border: "1px solid rgba(139,92,246,0.15)",
                                backgroundColor: "rgba(15,23,42,0.5)",
                                cursor: "pointer",
                                gap: "0.5rem",
                              }}
                              onMouseEnter={(e) =>
                                (e.currentTarget.style.borderColor =
                                  "rgba(139,92,246,0.4)")
                              }
                              onMouseLeave={(e) =>
                                (e.currentTarget.style.borderColor =
                                  "rgba(139,92,246,0.15)")
                              }
                            >
                              <div style={{ flex: 1 }}>
                                <div
                                  style={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: "6px",
                                  }}
                                >
                                  <span
                                    style={{
                                      fontSize: "9px",
                                      fontWeight: 700,
                                      background: "rgba(139,92,246,0.2)",
                                      color: "#a78bfa",
                                      borderRadius: "10px",
                                      padding: "1px 6px",
                                    }}
                                  >
                                    MF
                                  </span>
                                  <p
                                    style={{
                                      margin: 0,
                                      color: "#f8fafc",
                                      fontWeight: 700,
                                      fontSize: "0.85rem",
                                    }}
                                  >
                                    {mfNameCache[item.ticker] || item.ticker}
                                  </p>
                                </div>
                              </div>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleWatchlistRemove(item.ticker);
                                }}
                                style={{
                                  background: "transparent",
                                  border: "none",
                                  cursor: "pointer",
                                  color: "#475569",
                                  fontSize: "0.9rem",
                                  padding: "2px 4px",
                                  lineHeight: 1,
                                }}
                                onMouseEnter={(e) =>
                                  (e.currentTarget.style.color = "#ef4444")
                                }
                                onMouseLeave={(e) =>
                                  (e.currentTarget.style.color = "#475569")
                                }
                              >
                                🗑
                              </button>
                            </div>
                          ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            </>
          </div>

          {/* ── TOP NEWS CARD ── */}
          <div
            className="lg:col-span-7"
            style={{ ...cardStyle, padding: "1.15rem" }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "0.5rem",
                marginBottom: "0.9rem",
                paddingBottom: "10px",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <Newspaper size={16} style={{ color: "#fdba74" }} />
                <span
                  style={{
                    fontSize: "0.95rem",
                    fontWeight: 600,
                    color: "#f8fafc",
                    letterSpacing: "-0.01em",
                  }}
                >
                  Portfolio &amp; Market News
                </span>
              </div>
              <div>{newsActionBtn()}</div>
            </div>
            <>
              {newsLoading ? (
                <div style={{ display: "grid", gap: "0.5rem" }}>
                  {[1, 2, 3, 4].map((i) => (
                    <div
                      key={i}
                      className="animate-pulse"
                      style={{
                        height: 70,
                        borderRadius: "0.75rem",
                        backgroundColor: "rgba(255,255,255,0.05)",
                      }}
                    />
                  ))}
                </div>
              ) : newsError ? (
                <div
                  style={{
                    textAlign: "center",
                    padding: "2rem",
                    color: "#64748b",
                  }}
                >
                  <div style={{ color: "#ef4444", marginBottom: 12 }}>
                    {newsError}
                  </div>
                  <button
                    onClick={() => fetchNews(newsCategory)}
                    style={{
                      ...buttonBaseStyle,
                      backgroundColor: "#1e293b",
                      color: "#94a3b8",
                    }}
                  >
                    Retry
                  </button>
                </div>
              ) : newsArticles.length === 0 ? (
                <div
                  style={{
                    textAlign: "center",
                    padding: "3rem",
                    color: "#64748b",
                  }}
                >
                  No news articles found.
                </div>
              ) : (
                <div style={{ display: "grid", gap: "0.6rem" }}>
                  {newsArticles.slice(0, 3).map((article, i) => (
                    <div
                      key={i}
                      onClick={() =>
                        article.url &&
                        window.open(article.url, "_blank", "noreferrer")
                      }
                      style={{
                        backgroundColor: "rgba(0, 0, 0, 0.28)",
                        border:
                          hoveredIndex === i
                            ? "1px solid rgba(251,146,60,0.35)"
                            : "1px solid rgba(255,255,255,0.07)",
                        borderRadius: "0.75rem",
                        padding: "0.85rem 1rem",
                        cursor: "pointer",
                        transition: "border-color 0.15s",
                      }}
                      onMouseEnter={() => setHoveredIndex(i)}
                      onMouseLeave={() => setHoveredIndex(null)}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: "0.5rem",
                          marginBottom: "0.35rem",
                        }}
                      >
                        <span style={{ color: "#94a3b8", fontSize: "0.72rem" }}>
                          <span style={{ color: "#fb923c", fontWeight: 600 }}>
                            {article.source || "News"}
                          </span>
                          {article.pubDate || article.publishedAt ? " · " : ""}
                          {article.pubDate || article.publishedAt
                            ? (() => {
                                try {
                                  const d = new Date(
                                    article.pubDate || article.publishedAt,
                                  );
                                  if (isNaN(d.getTime())) {
                                    return (
                                      article.pubDate || article.publishedAt
                                    );
                                  }
                                  return d.toLocaleDateString("en-IN", {
                                    day: "numeric",
                                    month: "short",
                                  });
                                } catch {
                                  return "";
                                }
                              })()
                            : ""}
                        </span>
                        <span
                          style={{
                            borderRadius: "999px",
                            backgroundColor: "rgba(255,255,255,0.07)",
                            color: "#cbd5e1",
                            padding: "2px 8px",
                            fontSize: "0.68rem",
                            fontWeight: 500,
                            textTransform: "capitalize",
                          }}
                        >
                          {article.category || newsCategory}
                        </span>
                      </div>

                      <div
                        style={{
                          fontWeight: 500,
                          color: "#e2e8f0",
                          fontSize: "0.84rem",
                          lineHeight: 1.45,
                        }}
                      >
                        {article.title}
                      </div>
                    </div>
                  ))}
                  <div style={{ textAlign: "right", paddingTop: "0.25rem" }}>
                    <button
                      type="button"
                      onClick={() => navigate("/news")}
                      style={{
                        background: "none",
                        border: "none",
                        color: "#fb923c",
                        fontSize: "0.75rem",
                        fontWeight: 600,
                        cursor: "pointer",
                        fontFamily: "inherit",
                      }}
                    >
                      View all news →
                    </button>
                  </div>
                </div>
              )}
            </>
          </div>
        </div>
      </div>

      {/* ── DELETE MODAL ── */}
      {deleteTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm delete holding"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.7)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
          onClick={() => setDeleteTarget(null)}
        >
          <div
            style={{
              ...cardStyle,
              padding: "1.5rem",
              maxWidth: 360,
              width: "90%",
              margin: "0 1rem",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                fontWeight: 700,
                fontSize: 16,
                marginBottom: "0.5rem",
                color: "#f8fafc",
              }}
            >
              Confirm Delete
            </div>
            <div
              style={{
                fontSize: 14,
                color: "#94a3b8",
                marginBottom: "1.25rem",
              }}
            >
              Remove{" "}
              <strong style={{ color: "#f97316" }}>
                {deleteTarget.assetType === "mutual_fund"
                  ? deleteTarget.schemeName || deleteTarget.ticker
                  : deleteTarget.ticker}
              </strong>{" "}
              from your portfolio?
            </div>
            <div
              style={{
                display: "flex",
                gap: "0.5rem",
                justifyContent: "flex-end",
              }}
            >
              <button
                onClick={() => setDeleteTarget(null)}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "#1e293b",
                  color: "#94a3b8",
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingHolding}
                onClick={() => handleDelete(deleteTarget.id)}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "#ef4444",
                  color: "#fff",
                  opacity: deletingHolding ? 0.65 : 1,
                }}
              >
                {deletingHolding ? "Deleting..." : "Delete"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD MUTUAL FUND MODAL ── */}
      {showMfForm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add Mutual Fund"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setShowMfForm(false)}
        >
          <div
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 460,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(139,92,246,0.28)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1.1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>
                  Add Mutual Fund
                </div>
                <div style={{ fontSize: 12, color: "#a78bfa", marginTop: 2 }}>
                  Search an AMFI scheme and enter your purchase details.
                </div>
              </div>
              <button
                type="button"
                aria-label="Close mutual fund modal"
                onClick={() => setShowMfForm(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  fontSize: 20,
                  cursor: "pointer",
                  lineHeight: 1,
                }}
              >
                ×
              </button>
            </div>

            <div style={{ display: "grid", gap: "0.85rem" }}>
              <div style={{ position: "relative" }}>
                <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                  Search Mutual Fund
                </label>
                <input
                  type="text"
                  placeholder="e.g. Mirae Asset, Axis Bluechip..."
                  value={mfQuery}
                  onChange={(e) => {
                    setMfQuery(e.target.value);
                    searchMf(e.target.value);
                  }}
                  style={inputStyle}
                />
                {mfSearching && (
                  <p style={{ margin: "4px 0 0", color: "#94a3b8", fontSize: "0.72rem" }}>
                    Searching...
                  </p>
                )}
                {mfResults.length > 0 && !selectedMf && (
                  <div
                    style={{
                      position: "absolute",
                      top: "calc(100% + 4px)",
                      left: 0,
                      right: 0,
                      backgroundColor: "#1e293b",
                      border: "1px solid rgba(255,255,255,0.15)",
                      borderRadius: "0.65rem",
                      overflow: "hidden",
                      zIndex: 500,
                      boxShadow: "0 8px 24px rgba(0,0,0,0.5)",
                      maxHeight: "190px",
                      overflowY: "auto",
                    }}
                  >
                    {mfResults.map((mf) => (
                      <div
                        key={mf.schemeCode}
                        onMouseDown={() => {
                          setSelectedMf(mf);
                          fetchLiveMfNav(mf.schemeCode);
                          setMfQuery(mf.schemeName);
                          setMfResults([]);
                        }}
                        style={{
                          padding: "0.6rem 0.9rem",
                          cursor: "pointer",
                          borderBottom: "1px solid rgba(255,255,255,0.06)",
                        }}
                      >
                        <p style={{ margin: 0, color: "#a78bfa", fontWeight: 700, fontSize: "0.78rem" }}>
                          {mf.schemeCode}
                        </p>
                        <p style={{ margin: "2px 0 0", color: "#cbd5e1", fontSize: "0.75rem" }}>
                          {mf.schemeName}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
                {selectedMf && (
                  <div
                    style={{
                      marginTop: "6px",
                      padding: "8px 12px",
                      borderRadius: "8px",
                      background: "rgba(139,92,246,0.1)",
                      border: "1px solid rgba(139,92,246,0.28)",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <div>
                      <p style={{ margin: 0, color: "#a78bfa", fontSize: "0.72rem", fontWeight: 700 }}>
                        {selectedMf.schemeCode}
                      </p>
                      <p style={{ margin: 0, color: "#e2e8f0", fontSize: "0.75rem" }}>
                        {selectedMf.schemeName}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedMf(null);
                        setMfQuery("");
                        setLiveMfNav(null);
                      }}
                      style={{ background: "transparent", border: "none", color: "#94a3b8", cursor: "pointer" }}
                    >
                      ✕
                    </button>
                  </div>
                )}
              </div>

              {selectedMf && (
                <>
                  {(liveMfNavFetching || liveMfNav !== null) && (
                    <div
                      style={{
                        padding: "0.65rem 0.85rem",
                        borderRadius: "0.75rem",
                        border: "1px solid rgba(139,92,246,0.22)",
                        backgroundColor: "rgba(139,92,246,0.08)",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                      }}
                    >
                      <span style={{ color: "#cbd5e1", fontSize: "0.8rem", fontWeight: 600 }}>Current NAV</span>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <span style={{ color: "#a78bfa", fontSize: "0.95rem", fontWeight: 700 }}>
                          {liveMfNavFetching ? "Fetching..." : `₹${liveMfNav?.toFixed(2)}`}
                        </span>
                        {!liveMfNavFetching && liveMfNav !== null && (
                          <button
                            type="button"
                            onClick={() => setMfBuyNav(liveMfNav.toFixed(2))}
                            style={{
                              background: "rgba(139,92,246,0.2)",
                              border: "1px solid rgba(139,92,246,0.35)",
                              color: "#c4b5fd",
                              borderRadius: "999px",
                              padding: "2px 8px",
                              fontSize: 10,
                              fontWeight: 600,
                              cursor: "pointer",
                            }}
                          >
                            Use NAV
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                    <div>
                      <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                        Purchase Date
                      </label>
                      <input
                        type="date"
                        value={mfBuyDate}
                        onChange={(e) => setMfBuyDate(e.target.value)}
                        style={inputStyle}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                        Purchase NAV (₹)
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        placeholder="e.g. 45.23"
                        value={mfBuyNav}
                        onChange={(e) => {
                          if (/^\d*\.?\d*$/.test(e.target.value)) setMfBuyNav(e.target.value);
                        }}
                        style={inputStyle}
                      />
                    </div>
                  </div>

                  <div>
                    <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                      Units Purchased
                    </label>
                    <input
                      type="text"
                      inputMode="decimal"
                      placeholder="e.g. 500.123"
                      value={mfUnits}
                      onChange={(e) => {
                        if (/^\d*\.?\d*$/.test(e.target.value)) setMfUnits(e.target.value);
                      }}
                      style={inputStyle}
                    />
                  </div>

                  {(Number(mfBuyNav) > 0 || Number(mfUnits) > 0) && (
                    <div
                      style={{
                        borderRadius: "0.75rem",
                        backgroundColor: "rgba(30,41,59,0.55)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        padding: "0.65rem 0.85rem",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        fontSize: 12.5,
                      }}
                    >
                      <span style={{ color: "#94a3b8" }}>Total Invested</span>
                      <span style={{ ...numberStyle, fontSize: 16, fontWeight: 700, color: "#f8fafc" }}>
                        {formatCurrency((Number(mfBuyNav) || 0) * (Number(mfUnits) || 0))}
                      </span>
                    </div>
                  )}
                </>
              )}

              {mfError && (
                <div style={{ color: "#f87171", fontSize: 12 }}>{mfError}</div>
              )}

              <div style={{ display: "flex", gap: "0.6rem", justifyContent: "flex-end", marginTop: "0.25rem" }}>
                <button
                  type="button"
                  onClick={() => {
                    setShowMfForm(false);
                    setMfError("");
                    setSelectedMf(null);
                    setMfQuery("");
                    setMfBuyNav("");
                    setMfUnits("");
                    setMfBuyDate("");
                  }}
                  style={{ ...buttonBaseStyle, backgroundColor: "#1e293b", color: "#cbd5e1" }}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={onSubmitMf}
                  disabled={mfSubmitting || !selectedMf}
                  style={{
                    ...buttonBaseStyle,
                    backgroundColor: "#8b5cf6",
                    color: "#fff",
                    opacity: mfSubmitting || !selectedMf ? 0.65 : 1,
                  }}
                >
                  {mfSubmitting ? "Adding..." : "Add Fund"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD FD MODAL ── */}
      {showFdForm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add Fixed Deposit"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setShowFdForm(false)}
        >
          <div
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 460,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(16,185,129,0.28)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1.1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>
                  Add Fixed Deposit
                </div>
                <div style={{ fontSize: 12, color: "#10b981", marginTop: 2 }}>
                  Enter your bank FD principal, interest rate, and dates.
                </div>
              </div>
              <button
                type="button"
                aria-label="Close fixed deposit modal"
                onClick={() => setShowFdForm(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  fontSize: 20,
                  cursor: "pointer",
                  lineHeight: 1,
                }}
              >
                ×
              </button>
            </div>

            <div style={{ display: "grid", gap: "0.85rem" }}>
              <div>
                <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                  Bank / Institution
                </label>
                <input
                  style={inputStyle}
                  placeholder="e.g. SBI, HDFC Bank"
                  value={fdBank}
                  onChange={(e) => setFdBank(e.target.value)}
                />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                    Principal (₹)
                  </label>
                  <input
                    type="number"
                    style={inputStyle}
                    placeholder="₹ 100000"
                    value={fdPrincipal}
                    onChange={(e) => setFdPrincipal(e.target.value)}
                    min="0"
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                    Interest Rate (% p.a.)
                  </label>
                  <input
                    type="number"
                    style={inputStyle}
                    placeholder="e.g. 7.25"
                    value={fdRate}
                    onChange={(e) => setFdRate(e.target.value)}
                    min="0"
                    step="0.01"
                  />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                    Start Date
                  </label>
                  <input
                    type="date"
                    style={inputStyle}
                    value={fdStartDate}
                    onChange={(e) => setFdStartDate(e.target.value)}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                    Maturity Date <span style={{ color: "#64748b" }}>(optional)</span>
                  </label>
                  <input
                    type="date"
                    style={inputStyle}
                    value={fdMaturityDate}
                    min={fdStartDate || undefined}
                    onChange={(e) => setFdMaturityDate(e.target.value)}
                  />
                </div>
              </div>

              {fdError && <div style={{ color: "#f87171", fontSize: 12 }}>{fdError}</div>}

              <div style={{ display: "flex", gap: "0.6rem", justifyContent: "flex-end", marginTop: "0.25rem" }}>
                <button
                  type="button"
                  onClick={() => setShowFdForm(false)}
                  style={{ ...buttonBaseStyle, backgroundColor: "#1e293b", color: "#cbd5e1" }}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={onSubmitFd}
                  disabled={fdSubmitting}
                  style={{ ...buttonBaseStyle, backgroundColor: "#10b981", color: "#fff" }}
                >
                  {fdSubmitting ? <span className="loader-spin" /> : "Add FD"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD WATCHLIST STOCK MODAL ── */}
      {showWatchlistInput && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add Stock to Watchlist"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setShowWatchlistInput(false)}
        >
          <div
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 420,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(249,115,22,0.28)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>Add Stock to Watchlist</div>
                <div style={{ fontSize: 12, color: "#94a3b8", marginTop: 2 }}>Track live price and sentiment for an NSE ticker.</div>
              </div>
              <button
                type="button"
                aria-label="Close watchlist stock modal"
                onClick={() => setShowWatchlistInput(false)}
                style={{ background: "transparent", border: "none", color: "#94a3b8", fontSize: 20, cursor: "pointer", lineHeight: 1 }}
              >
                ×
              </button>
            </div>
            <div style={{ position: "relative", marginBottom: "1rem" }}>
              <input
                style={inputStyle}
                placeholder="Search NSE ticker (e.g. RELIANCE, TCS)…"
                value={watchInputTicker}
                onChange={(e) => {
                  setWatchInputTicker(e.target.value);
                  setShowWatchTickerDrop(true);
                }}
                onFocus={() => setShowWatchTickerDrop(true)}
                onBlur={() => setTimeout(() => setShowWatchTickerDrop(false), 150)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleWatchlistAdd();
                  }
                }}
                autoFocus
              />
              {showWatchTickerDrop && watchTickerSuggestions.length > 0 && (
                <div
                  style={{
                    position: "absolute",
                    top: "100%",
                    left: 0,
                    right: 0,
                    zIndex: 50,
                    backgroundColor: "#1e293b",
                    border: "1px solid rgba(255,255,255,0.14)",
                    borderRadius: "0.65rem",
                    marginTop: 4,
                    maxHeight: "190px",
                    overflowY: "auto",
                  }}
                >
                  {watchTickerSuggestions.map((t) => (
                    <div
                      key={t.symbol}
                      onMouseDown={() => {
                        setWatchInputTicker(t.symbol);
                        setShowWatchTickerDrop(false);
                      }}
                      style={{
                        padding: "0.55rem 0.85rem",
                        cursor: "pointer",
                        fontSize: 13,
                        borderBottom: "1px solid rgba(255,255,255,0.05)",
                        display: "flex",
                        justifyContent: "space-between",
                      }}
                    >
                      <span style={{ color: "#f97316", fontWeight: 700 }}>{t.symbol}</span>
                      <span style={{ color: "#94a3b8", fontSize: 11 }}>{t.full}</span>
                    </div>
                  ))}
                </div>
              )}
              {watchInputError && (
                <div style={{ color: "#f87171", fontSize: 12, marginTop: 6 }}>{watchInputError}</div>
              )}
            </div>
            <div style={{ display: "flex", gap: "0.6rem", justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={() => {
                  setShowWatchlistInput(false);
                  setWatchInputTicker("");
                  setWatchInputError("");
                }}
                style={{ ...buttonBaseStyle, backgroundColor: "#1e293b", color: "#cbd5e1" }}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleWatchlistAdd}
                disabled={watchInputLoading}
                style={{ ...buttonBaseStyle, backgroundColor: "#f97316", color: "#fff" }}
              >
                {watchInputLoading ? <span className="loader-spin" /> : "Add to Watchlist"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD WATCHLIST MF MODAL ── */}
      {showWatchMfModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add Mutual Fund to Watchlist"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setShowWatchMfModal(false)}
        >
          <div
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 440,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(139,92,246,0.28)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>Add Mutual Fund to Watchlist</div>
                <div style={{ fontSize: 12, color: "#a78bfa", marginTop: 2 }}>Search an AMFI scheme to track its NAV.</div>
              </div>
              <button
                type="button"
                aria-label="Close watchlist mutual fund modal"
                onClick={() => setShowWatchMfModal(false)}
                style={{ background: "transparent", border: "none", color: "#94a3b8", fontSize: 20, cursor: "pointer", lineHeight: 1 }}
              >
                ×
              </button>
            </div>
            <div style={{ position: "relative", marginBottom: "1rem" }}>
              <input
                type="text"
                placeholder="Search fund e.g. Mirae Asset, Axis..."
                value={watchMfQuery}
                onChange={(e) => {
                  setWatchMfQuery(e.target.value);
                  searchWatchMf(e.target.value);
                }}
                style={inputStyle}
                autoFocus
              />
              {watchMfSearching && (
                <p style={{ margin: "4px 0 0", color: "#94a3b8", fontSize: "0.72rem" }}>Searching...</p>
              )}
              {watchMfResults.length > 0 && !watchMfSelected && (
                <div
                  style={{
                    position: "absolute",
                    top: "calc(100% + 4px)",
                    left: 0,
                    right: 0,
                    backgroundColor: "#1e293b",
                    border: "1px solid rgba(255,255,255,0.15)",
                    borderRadius: "0.65rem",
                    overflow: "hidden",
                    zIndex: 200,
                    maxHeight: "190px",
                    overflowY: "auto",
                  }}
                >
                  {watchMfResults.map((mf) => (
                    <div
                      key={mf.schemeCode}
                      onMouseDown={() => {
                        setWatchMfSelected(mf);
                        setWatchMfQuery(mf.schemeName);
                        setWatchMfResults([]);
                      }}
                      style={{
                        padding: "0.6rem 0.9rem",
                        cursor: "pointer",
                        borderBottom: "1px solid rgba(255,255,255,0.06)",
                      }}
                    >
                      <p style={{ margin: 0, color: "#a78bfa", fontWeight: 700, fontSize: "0.78rem" }}>{mf.schemeCode}</p>
                      <p style={{ margin: "2px 0 0", color: "#cbd5e1", fontSize: "0.75rem" }}>{mf.schemeName}</p>
                    </div>
                  ))}
                </div>
              )}
              {watchMfSelected && (
                <div
                  style={{
                    marginTop: "8px",
                    padding: "8px 12px",
                    borderRadius: "8px",
                    background: "rgba(139,92,246,0.1)",
                    border: "1px solid rgba(139,92,246,0.28)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                  }}
                >
                  <div>
                    <p style={{ margin: 0, color: "#a78bfa", fontSize: "0.72rem", fontWeight: 700 }}>{watchMfSelected.schemeCode}</p>
                    <p style={{ margin: 0, color: "#e2e8f0", fontSize: "0.75rem" }}>{watchMfSelected.schemeName}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setWatchMfSelected(null);
                      setWatchMfQuery("");
                    }}
                    style={{ background: "transparent", border: "none", color: "#94a3b8", cursor: "pointer" }}
                  >
                    ✕
                  </button>
                </div>
              )}
              {watchMfError && (
                <p style={{ margin: "6px 0 0", color: "#f87171", fontSize: "0.75rem" }}>{watchMfError}</p>
              )}
            </div>
            <div style={{ display: "flex", gap: "0.6rem", justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={() => {
                  setShowWatchMfModal(false);
                  setWatchMfSelected(null);
                  setWatchMfQuery("");
                  setWatchMfError("");
                }}
                style={{ ...buttonBaseStyle, backgroundColor: "#1e293b", color: "#cbd5e1" }}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleAddMfWatchlist}
                disabled={watchMfAdding || !watchMfSelected}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "#8b5cf6",
                  color: "#fff",
                  opacity: watchMfAdding || !watchMfSelected ? 0.65 : 1,
                }}
              >
                {watchMfAdding ? "Adding..." : "Add to Watchlist"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD STOCK MODAL ── */}
      {showAddForm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add Stock Holding"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setShowAddForm(false)}
        >
          <form
            onSubmit={onSubmitHolding}
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 460,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(255,255,255,0.12)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1.1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>
                  Add Stock Holding
                </div>
                <div style={{ fontSize: 12, color: "#94a3b8", marginTop: 2 }}>
                  Search an NSE ticker and enter your purchase details.
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowAddForm(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  fontSize: 20,
                  cursor: "pointer",
                  lineHeight: 1,
                }}
                aria-label="Close add stock modal"
              >
                ×
              </button>
            </div>

            <div style={{ display: "grid", gap: "0.9rem", marginBottom: "1.1rem" }}>
              {/* Ticker */}
              <div style={{ position: "relative" }}>
                <label
                  style={{
                    fontSize: 11,
                    color: "#94a3b8",
                    fontWeight: 600,
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    marginBottom: 5,
                  }}
                >
                  <span>NSE Ticker</span>
                  {livePriceFetching && (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 4, color: "#94a3b8" }}>
                      <span className="loader-spin" /> Fetching LTP…
                    </span>
                  )}
                  {livePrice && (
                    <span style={{ color: "#22c55e", fontWeight: 700 }}>
                      LTP: ₹{livePrice}
                    </span>
                  )}
                </label>
                <input
                  style={inputStyle}
                  placeholder="e.g. RELIANCE, TCS, HDFCBANK"
                  value={tickerQuery}
                  onChange={(e) => {
                    setTickerQuery(e.target.value);
                    setFormData((p) => ({
                      ...p,
                      ticker: e.target.value.toUpperCase(),
                    }));
                    setShowTickerDrop(true);
                    setLivePrice(null);
                  }}
                  onFocus={() => setShowTickerDrop(true)}
                  onBlur={() => setTimeout(() => setShowTickerDrop(false), 150)}
                  autoComplete="off"
                  required
                />
                {showTickerDrop && tickerSuggestions.length > 0 && (
                  <div
                    style={{
                      position: "absolute",
                      top: "100%",
                      left: 0,
                      right: 0,
                      zIndex: 50,
                      backgroundColor: "#1e293b",
                      border: "1px solid rgba(255,255,255,0.14)",
                      borderRadius: "0.65rem",
                      marginTop: 4,
                      maxHeight: "200px",
                      overflowY: "auto",
                      boxShadow: "0 10px 25px rgba(0,0,0,0.45)",
                    }}
                  >
                    {tickerSuggestions.map((t) => (
                      <div
                        key={t.symbol}
                        onMouseDown={() => {
                          setTickerQuery(t.symbol);
                          setFormData((p) => ({ ...p, ticker: t.symbol }));
                          setShowTickerDrop(false);
                          fetchLivePrice(t.symbol);
                        }}
                        style={{
                          padding: "0.55rem 0.85rem",
                          cursor: "pointer",
                          fontSize: 13,
                          borderBottom: "1px solid rgba(255,255,255,0.05)",
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                        }}
                        onMouseEnter={(e) => {
                          e.currentTarget.style.backgroundColor = "rgba(255,255,255,0.07)";
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.backgroundColor = "transparent";
                        }}
                      >
                        <span style={{ color: "#f97316", fontWeight: 700 }}>{t.symbol}</span>
                        <span style={{ color: "#94a3b8", fontSize: 11 }}>{t.full}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                {/* Buy Date */}
                <div>
                  <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                    Buy Date
                  </label>
                  <input
                    type="date"
                    name="buyDate"
                    style={inputStyle}
                    value={formData.buyDate}
                    onChange={onChangeForm}
                    required
                  />
                </div>

                {/* Buy Price */}
                <div>
                  <label
                    style={{
                      fontSize: 11,
                      color: "#94a3b8",
                      fontWeight: 600,
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: 5,
                    }}
                  >
                    <span>Buy Price (₹)</span>
                    {livePrice && (
                      <button
                        type="button"
                        onClick={() =>
                          setFormData((p) => ({ ...p, buyPrice: String(livePrice) }))
                        }
                        style={{
                          background: "rgba(34,197,94,0.14)",
                          border: "1px solid rgba(34,197,94,0.3)",
                          color: "#4ade80",
                          borderRadius: "999px",
                          padding: "1px 7px",
                          fontSize: 10,
                          fontWeight: 600,
                          cursor: "pointer",
                        }}
                      >
                        Use LTP
                      </button>
                    )}
                  </label>
                  <input
                    type="number"
                    name="buyPrice"
                    style={inputStyle}
                    placeholder="₹ 0.00"
                    value={formData.buyPrice}
                    onChange={onChangeForm}
                    required
                    min="0"
                    step="0.01"
                  />
                </div>
              </div>

              {/* Quantity */}
              <div>
                <label style={{ fontSize: 11, color: "#94a3b8", fontWeight: 600, display: "block", marginBottom: 5 }}>
                  Quantity (Shares)
                </label>
                <div style={{ display: "flex", gap: 6 }}>
                  <button
                    type="button"
                    onClick={() =>
                      setFormData((p) => ({
                        ...p,
                        quantity: String(Math.max(1, Number(p.quantity || 1) - 1)),
                      }))
                    }
                    style={{
                      ...buttonBaseStyle,
                      padding: "6px 14px",
                      backgroundColor: "#1e293b",
                      color: "#cbd5e1",
                      borderRadius: "0.65rem",
                    }}
                  >
                    −
                  </button>
                  <input
                    type="number"
                    name="quantity"
                    style={{ ...inputStyle, textAlign: "center" }}
                    value={formData.quantity}
                    onChange={onChangeForm}
                    required
                    min="1"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setFormData((p) => ({
                        ...p,
                        quantity: String(Number(p.quantity || 0) + 1),
                      }))
                    }
                    style={{
                      ...buttonBaseStyle,
                      padding: "6px 14px",
                      backgroundColor: "#1e293b",
                      color: "#cbd5e1",
                      borderRadius: "0.65rem",
                    }}
                  >
                    +
                  </button>
                </div>
              </div>

              {/* Live Order Preview */}
              {(Number(formData.buyPrice) > 0 || Number(formData.quantity) > 0) && (
                <div
                  style={{
                    borderRadius: "0.75rem",
                    backgroundColor: "rgba(30,41,59,0.55)",
                    border: "1px solid rgba(255,255,255,0.08)",
                    padding: "0.7rem 0.9rem",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    fontSize: 12.5,
                  }}
                >
                  <span style={{ color: "#94a3b8" }}>Total Invested Value</span>
                  <span style={{ ...numberStyle, fontSize: 16, fontWeight: 700, color: "#f8fafc" }}>
                    {formatCurrency((Number(formData.buyPrice) || 0) * (Number(formData.quantity) || 0))}
                  </span>
                </div>
              )}
            </div>

            {error && (
              <div style={{ color: "#f87171", fontSize: 12, marginBottom: "0.75rem" }}>
                {error}
              </div>
            )}

            <div style={{ display: "flex", gap: "0.6rem", justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={() => setShowAddForm(false)}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "#1e293b",
                  color: "#cbd5e1",
                }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "#f97316",
                  color: "#fff",
                }}
              >
                {submitting ? <span className="loader-spin" /> : "Add Holding"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ── EDIT MODAL ── */}
      {editTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Edit Holding"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            backgroundColor: "rgba(0,0,0,0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
          }}
          onClick={() => setEditTarget(null)}
        >
          <div
            style={{
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.5rem",
              maxWidth: 420,
              width: "100%",
              boxShadow: "0 20px 50px rgba(0,0,0,0.6)",
              border: "1px solid rgba(255,255,255,0.12)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: "1rem",
                paddingBottom: "0.75rem",
                borderBottom: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: 17, color: "#f8fafc" }}>
                  Edit{" "}
                  {editTarget.assetType === "mutual_fund"
                    ? "Mutual Fund"
                    : editTarget.assetType === "fd"
                      ? "Fixed Deposit"
                      : "Stock Holding"}
                </div>
                <div style={{ fontSize: 12, color: "#f97316", fontWeight: 600, marginTop: 2 }}>
                  {editTarget.assetType === "mutual_fund"
                    ? editTarget.schemeName || editTarget.ticker
                    : String(editTarget.ticker || "").replace(".NS", "")}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setEditTarget(null)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  fontSize: 20,
                  cursor: "pointer",
                  lineHeight: 1,
                }}
                aria-label="Close edit modal"
              >
                ×
              </button>
            </div>

            <div
              style={{ display: "grid", gap: "0.75rem", marginBottom: "1rem" }}
            >
              <div>
                <label
                  style={{
                    fontSize: 11,
                    color: "#64748b",
                    display: "block",
                    marginBottom: 4,
                  }}
                >
                  {editTarget.assetType === "mutual_fund"
                    ? "Buy NAV (₹)"
                    : "Buy Price (₹)"}
                </label>
                <input
                  type="number"
                  style={inputStyle}
                  value={editForm.buyPrice}
                  onChange={(e) =>
                    setEditForm((p) => ({ ...p, buyPrice: e.target.value }))
                  }
                  min="0"
                  step="0.01"
                />
              </div>
              <div>
                <label
                  style={{
                    fontSize: 11,
                    color: "#64748b",
                    display: "block",
                    marginBottom: 4,
                  }}
                >
                  {editTarget.assetType === "mutual_fund"
                    ? "Units"
                    : "Quantity"}
                </label>
                <div style={{ display: "flex", gap: 4 }}>
                  <button
                    type="button"
                    onClick={() =>
                      setEditForm((p) => ({
                        ...p,
                        qty: String(Math.max(1, Number(p.qty) - 1)),
                      }))
                    }
                    style={{
                      ...buttonBaseStyle,
                      padding: "6px 12px",
                      backgroundColor: "#1e293b",
                      color: "#94a3b8",
                      borderRadius: "0.5rem",
                    }}
                  >
                    −
                  </button>
                  <input
                    type="number"
                    style={{ ...inputStyle, textAlign: "center" }}
                    value={editForm.qty}
                    onChange={(e) =>
                      setEditForm((p) => ({ ...p, qty: e.target.value }))
                    }
                    min="1"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setEditForm((p) => ({
                        ...p,
                        qty: String(Number(p.qty) + 1),
                      }))
                    }
                    style={{
                      ...buttonBaseStyle,
                      padding: "6px 12px",
                      backgroundColor: "#1e293b",
                      color: "#94a3b8",
                      borderRadius: "0.5rem",
                    }}
                  >
                    +
                  </button>
                </div>
              </div>
              <div>
                <label
                  style={{
                    fontSize: 11,
                    color: "#64748b",
                    display: "block",
                    marginBottom: 4,
                  }}
                >
                  Buy Date
                </label>
                <input
                  type="date"
                  style={inputStyle}
                  value={editForm.buyDate}
                  onChange={(e) =>
                    setEditForm((p) => ({ ...p, buyDate: e.target.value }))
                  }
                />
              </div>
            </div>

            {(Number(editForm.buyPrice) > 0 || Number(editForm.qty) > 0) && (
              <div
                style={{
                  borderRadius: "0.75rem",
                  backgroundColor: "rgba(30,41,59,0.55)",
                  border: "1px solid rgba(255,255,255,0.08)",
                  padding: "0.65rem 0.85rem",
                  marginBottom: "0.9rem",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  fontSize: 12.5,
                }}
              >
                <span style={{ color: "#94a3b8" }}>Updated Invested Value</span>
                <span style={{ ...numberStyle, fontSize: 16, fontWeight: 700, color: "#f8fafc" }}>
                  {formatCurrency((Number(editForm.buyPrice) || 0) * (Number(editForm.qty) || 0))}
                </span>
              </div>
            )}

            {editError && (
              <div style={{ color: "#ef4444", fontSize: 12, marginBottom: 8 }}>
                {editError}
              </div>
            )}

            <div
              style={{
                display: "flex",
                gap: "0.5rem",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <button
                type="button"
                onClick={() => {
                  setDeleteTarget(editTarget);
                  setEditTarget(null);
                }}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "rgba(244,63,94,0.12)",
                  color: "#fb7185",
                  border: "1px solid rgba(244,63,94,0.3)",
                }}
              >
                Delete Holding
              </button>
              <div style={{ display: "flex", gap: "0.5rem" }}>
                <button
                  onClick={() => setEditTarget(null)}
                  style={{
                    ...buttonBaseStyle,
                    backgroundColor: "#1e293b",
                    color: "#94a3b8",
                  }}
                >
                  Cancel
                </button>
                <button
                  onClick={handleEditSave}
                  disabled={editSaving}
                  style={{
                    ...buttonBaseStyle,
                    backgroundColor: "#f97316",
                    color: "#fff",
                  }}
                >
                  {editSaving ? <span className="loader-spin" /> : "Save"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── MF INFO DRAWER ── */}
      {mfDrawerOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mutual Fund Details"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 100,
            display: "flex",
            flexDirection: "column",
            justifyContent: "flex-end",
          }}
        >
          {/* Backdrop */}
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: "rgba(0,0,0,0.6)",
            }}
            onClick={() => setMfDrawerOpen(false)}
          />
          {/* Drawer panel */}
          <div
            className="drawer-slide"
            style={{
              position: "relative",
              width: "100%",
              maxHeight: "85vh",
              backgroundColor: "#0f172a",
              borderTop: "1px solid rgba(255,255,255,0.1)",
              borderRadius: "1.25rem 1.25rem 0 0",
              overflowY: "auto",
              zIndex: 101,
              padding: "1.25rem 1.25rem 5rem 1.25rem",
              display: "flex",
              flexDirection: "column",
              gap: "1rem",
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "center",
                marginBottom: "0.5rem",
              }}
            >
              <div
                style={{
                  width: "2.5rem",
                  height: "4px",
                  backgroundColor: "rgba(255,255,255,0.2)",
                  borderRadius: "2px",
                }}
              />
            </div>
            {/* Close button */}
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: "1.25rem",
              }}
            >
              <span
                style={{
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: "0.1em",
                  backgroundColor: "rgba(139,92,246,0.15)",
                  color: "#8b5cf6",
                  border: "1px solid rgba(139,92,246,0.3)",
                  padding: "3px 10px",
                  borderRadius: 20,
                }}
              >
                MUTUAL FUND
              </span>
              <button
                type="button"
                aria-label="Close mutual fund drawer"
                onClick={() => setMfDrawerOpen(false)}
                style={{
                  ...buttonBaseStyle,
                  backgroundColor: "rgba(255,255,255,0.07)",
                  color: "#94a3b8",
                  borderRadius: "50%",
                  padding: "5px 9px",
                  fontSize: 16,
                }}
              >
                ✕
              </button>
            </div>

            {!mfDrawerLoading && !mfDrawerData?.error && (
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "0.85rem 1rem",
                  background: "rgba(139,92,246,0.08)",
                  borderRadius: "0.85rem",
                  border: "1px solid rgba(139,92,246,0.2)",
                  marginBottom: "1rem",
                }}
              >
                <div>
                  <p
                    style={{ margin: 0, color: "#64748b", fontSize: "0.72rem" }}
                  >
                    Current NAV
                  </p>
                  <p
                    style={{
                      margin: "2px 0 0",
                      color: "#a78bfa",
                      fontWeight: 700,
                      fontSize: "1.4rem",
                      fontFamily: "'Barlow Condensed', sans-serif",
                    }}
                  >
                    ₹{(mfDrawerData?.currentNav || 0).toFixed(4)}
                  </p>
                </div>
                {mfDrawerData?.returns?.["1Y"] != null && (
                  <div style={{ textAlign: "right" }}>
                    <p
                      style={{
                        margin: 0,
                        color: "#64748b",
                        fontSize: "0.72rem",
                      }}
                    >
                      1Y Return
                    </p>
                    <p
                      style={{
                        margin: "2px 0 0",
                        fontWeight: 700,
                        fontSize: "1rem",
                        color:
                          mfDrawerData.returns["1Y"] >= 0
                            ? "#22c55e"
                            : "#ef4444",
                      }}
                    >
                      {mfDrawerData.returns["1Y"] >= 0 ? "+" : ""}
                      {mfDrawerData.returns["1Y"].toFixed(1)}%
                    </p>
                  </div>
                )}
              </div>
            )}

            {mfDrawerLoading ? (
              <div style={{ display: "grid", gap: "0.75rem" }}>
                {[1, 2, 3, 4, 5].map((i) => (
                  <div
                    key={i}
                    className="animate-pulse"
                    style={{
                      height: i === 1 ? 32 : 56,
                      borderRadius: "0.75rem",
                      backgroundColor: "rgba(255,255,255,0.06)",
                    }}
                  />
                ))}
              </div>
            ) : !mfDrawerData || mfDrawerData.error ? (
              <div
                style={{
                  textAlign: "center",
                  padding: "3rem",
                  color: "#64748b",
                }}
              >
                Failed to load fund details.
              </div>
            ) : (
              <>
                {/* Header info */}
                <div style={{ marginBottom: "1.25rem" }}>
                  <div
                    style={{
                      fontSize: 17,
                      fontWeight: 700,
                      lineHeight: 1.3,
                      marginBottom: 4,
                    }}
                  >
                    {mfDrawerData.schemeName}
                  </div>
                  {mfDrawerData.fundHouse && (
                    <div
                      style={{
                        fontSize: 13,
                        color: "#94a3b8",
                        marginBottom: 4,
                      }}
                    >
                      {mfDrawerData.fundHouse}
                    </div>
                  )}
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {mfDrawerData.holding?.ticker && (
                      <span
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          backgroundColor: "rgba(255,255,255,0.05)",
                          padding: "2px 8px",
                          borderRadius: 10,
                        }}
                      >
                        {mfDrawerData.holding.ticker}
                      </span>
                    )}
                    {mfDrawerData.schemeCategory && (
                      <span
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          backgroundColor: "rgba(255,255,255,0.05)",
                          padding: "2px 8px",
                          borderRadius: 10,
                        }}
                      >
                        {mfDrawerData.schemeCategory}
                      </span>
                    )}
                  </div>
                </div>

                {mfDrawerData?.holding?.invested != null && (
                  <div
                    style={{
                      backgroundColor: "rgba(139,92,246,0.08)",
                      border: "1px solid rgba(139,92,246,0.2)",
                      borderRadius: "0.75rem",
                      padding: "1rem",
                      marginBottom: "1rem",
                    }}
                  >
                    <div
                      style={{
                        display: "grid",
                        gridTemplateColumns: "1fr 1fr",
                        gap: "0.75rem",
                      }}
                    >
                      {[
                        {
                          label: "Invested",
                          value:
                            mfDrawerData?.holding?.invested != null
                              ? formatCurrency(mfDrawerData.holding.invested)
                              : "Not in portfolio",
                        },
                        {
                          label: "Current Value",
                          value:
                            mfDrawerData?.holding?.currentValue != null
                              ? formatCurrency(
                                  mfDrawerData.holding.currentValue,
                                )
                              : `₹— (NAV: ₹${mfDrawerData?.holding?.currentPrice?.toFixed(2)})`,
                        },
                        {
                          label: "Units",
                          value:
                            mfDrawerData?.holding?.quantity != null
                              ? mfDrawerData.holding.quantity
                              : "—",
                        },
                        {
                          label: "P&L",
                          value:
                            mfDrawerData?.holding?.pnl != null
                              ? `${mfDrawerData.holding.pnl >= 0 ? "+" : ""}${formatCurrency(mfDrawerData.holding.pnl)}`
                              : "—",
                          color:
                            mfDrawerData?.holding?.pnl != null
                              ? pnlColor(mfDrawerData.holding.pnl)
                              : "#f8fafc",
                        },
                      ].map(({ label, value, color }) => (
                        <div key={label}>
                          <div
                            style={{
                              fontSize: 11,
                              color: "#64748b",
                              marginBottom: 3,
                            }}
                          >
                            {label}
                          </div>
                          <div
                            style={{
                              ...numberStyle,
                              fontSize: 15,
                              fontWeight: 700,
                              color: color || "#f8fafc",
                            }}
                          >
                            {value}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* NAV details */}
                <div
                  style={{
                    backgroundColor: "#0f172a",
                    border: "1px solid rgba(255,255,255,0.08)",
                    borderRadius: "0.75rem",
                    padding: "1rem",
                    marginBottom: "1rem",
                  }}
                >
                  <div
                    style={{
                      fontSize: 12,
                      fontWeight: 600,
                      color: "#64748b",
                      marginBottom: "0.75rem",
                    }}
                  >
                    NAV DETAILS
                  </div>
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "1fr 1fr",
                      gap: "0.75rem",
                    }}
                  >
                    <div>
                      <div
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          marginBottom: 3,
                        }}
                      >
                        Current NAV
                      </div>
                      <div
                        style={{
                          ...numberStyle,
                          fontSize: 18,
                          fontWeight: 700,
                          color: "#f97316",
                        }}
                      >
                        ₹
                        {(
                          mfDrawerData?.currentNav ||
                          mfDrawerData?.holding?.currentPrice ||
                          0
                        ).toFixed(4)}
                      </div>
                    </div>
                    <div>
                      <div
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          marginBottom: 3,
                        }}
                      >
                        Buy NAV
                      </div>
                      <div
                        style={{
                          ...numberStyle,
                          fontSize: 16,
                          fontWeight: 600,
                          color: "#f8fafc",
                        }}
                      >
                        ₹{mfDrawerData.holding?.buyPrice ?? "—"}
                      </div>
                    </div>
                    <div>
                      <div
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          marginBottom: 3,
                        }}
                      >
                        NAV Growth
                      </div>
                      <div
                        style={{
                          fontSize: 14,
                          fontWeight: 600,
                          color: pnlColor(
                            mfDrawerData.holding?.pnlPercent ?? 0,
                          ),
                        }}
                      >
                        {(mfDrawerData.holding?.pnlPercent ?? 0).toFixed(2)}%
                      </div>
                    </div>
                    <div>
                      <div
                        style={{
                          fontSize: 11,
                          color: "#64748b",
                          marginBottom: 3,
                        }}
                      >
                        Since
                      </div>
                      <div style={{ fontSize: 13, color: "#94a3b8" }}>
                        {mfDrawerData.holding?.buyDate ?? "—"}
                      </div>
                    </div>
                  </div>
                </div>

                {/* NAV History sparkline */}
                {mfDrawerData?.navHistory && mfDrawerData.navHistory.length > 0
                  ? (() => {
                      const allZero = mfDrawerData.navHistory.every(
                        (p) => parseFloat(p.nav) === 0,
                      );
                      if (allZero || (mfDrawerData.currentNav || 0) === 0) {
                        return (
                          <div
                            style={{
                              padding: "1rem",
                              borderRadius: "0.85rem",
                              background: "rgba(239,68,68,0.06)",
                              border: "1px solid rgba(239,68,68,0.15)",
                              textAlign: "center",
                              marginBottom: "1rem",
                            }}
                          >
                            <AlertTriangle size={24} aria-hidden="true" style={{ color: "#f87171", margin: "0 auto" }} />
                            <p
                              style={{
                                margin: "0.5rem 0 0",
                                color: "#f87171",
                                fontSize: "0.85rem",
                                fontWeight: 600,
                              }}
                            >
                              Fund Inactive / Matured
                            </p>
                            <p
                              style={{
                                margin: "0.3rem 0 0",
                                color: "#64748b",
                                fontSize: "0.75rem",
                              }}
                            >
                              This fund has no active NAV data. It may be
                              closed, matured, or merged into another scheme.
                            </p>
                          </div>
                        );
                      }

                      const hist = mfDrawerData.navHistory.slice(-30);
                      const navs = hist.map((h) => h.nav);
                      const minNav = Math.min(...navs);
                      const maxNav = Math.max(...navs);
                      const range = maxNav - minNav || 1;
                      return (
                        <div
                          style={{
                            backgroundColor: "#0f172a",
                            border: "1px solid rgba(255,255,255,0.08)",
                            borderRadius: "0.75rem",
                            padding: "1rem",
                            marginBottom: "1rem",
                          }}
                        >
                          <div
                            style={{
                              fontSize: 12,
                              fontWeight: 600,
                              color: "#64748b",
                              marginBottom: "0.75rem",
                            }}
                          >
                            NAV HISTORY (30 days)
                          </div>
                          <div
                            style={{
                              display: "flex",
                              alignItems: "flex-end",
                              gap: 2,
                              height: 48,
                            }}
                          >
                            {hist.map((h, i) => {
                              const heightPct =
                                ((h.nav - minNav) / range) * 80 + 20;
                              const isLast = i === hist.length - 1;
                              return (
                                <div
                                  key={i}
                                  title={`${h.date}: ₹${h.nav}`}
                                  style={{
                                    flex: 1,
                                    height: `${heightPct}%`,
                                    backgroundColor: isLast
                                      ? "#f97316"
                                      : "rgba(139,92,246,0.5)",
                                    borderRadius: "2px 2px 0 0",
                                    transition: "height 0.2s",
                                  }}
                                />
                              );
                            })}
                          </div>
                        </div>
                      );
                    })()
                  : null}

                {/* Historical returns */}
                {mfDrawerData?.returns &&
                  Object.keys(mfDrawerData.returns).length > 0 &&
                  Object.values(mfDrawerData.returns).some((v) => v !== 0) && (
                    <div
                      style={{
                        backgroundColor: "#0f172a",
                        border: "1px solid rgba(255,255,255,0.08)",
                        borderRadius: "0.75rem",
                        padding: "1rem",
                      }}
                    >
                      <div
                        style={{
                          fontSize: 12,
                          fontWeight: 600,
                          color: "#64748b",
                          marginBottom: "0.75rem",
                        }}
                      >
                        HISTORICAL RETURNS
                      </div>
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(4,1fr)",
                          gap: "0.5rem",
                        }}
                      >
                        {["1W", "1M", "3M", "1Y"].map((period) => {
                          const val = mfDrawerData.returns[period] ?? null;
                          return (
                            <div
                              key={period}
                              style={{
                                backgroundColor: "rgba(255,255,255,0.04)",
                                borderRadius: "0.5rem",
                                padding: "0.6rem",
                                textAlign: "center",
                              }}
                            >
                              <div
                                style={{
                                  fontSize: 11,
                                  color: "#64748b",
                                  marginBottom: 4,
                                }}
                              >
                                {period}
                              </div>
                              <div
                                style={{
                                  fontSize: 14,
                                  fontWeight: 700,
                                  color:
                                    val == null ? "#475569" : pnlColor(val),
                                }}
                              >
                                {val == null
                                  ? "—"
                                  : `${val >= 0 ? "+" : ""}${val.toFixed(2)}%`}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
