import { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import api from "../axios/api";

const SLICE_COLORS = [
  "#f97316",
  "#3b82f6",
  "#10b981",
  "#8b5cf6",
  "#ef4444",
  "#f59e0b",
  "#06b6d4",
];

const shellStyle = {
  minHeight: "100vh",
  background: "transparent",
  color: "#e2e8f0",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
  padding: "1.25rem 1rem 2rem",
};

const containerStyle = {
  width: "100%",
  maxWidth: "80rem",
  margin: "0 auto",
  display: "grid",
  gap: "1rem",
};

const cardStyle = {
  borderRadius: "1rem",
  border: "1px solid rgba(255, 255, 255, 0.1)",
  backgroundColor: "rgba(255, 255, 255, 0.03)",
  backdropFilter: "blur(14px)",
  WebkitBackdropFilter: "blur(14px)",
  padding: "1.25rem",
};

const sectionTitleStyle = {
  margin: "0 0 0.75rem",
  fontSize: "1.05rem",
  fontWeight: 600,
  color: "#f8fafc",
  letterSpacing: "-0.01em",
};

const labelStyle = {
  margin: 0,
  fontSize: "0.78rem",
  color: "#94a3b8",
  marginBottom: "0.25rem",
};

const numberStyle = {
  fontFamily: "'JetBrains Mono', monospace",
  fontVariantNumeric: "tabular-nums",
  letterSpacing: "-0.02em",
};

const bigNumberStyle = {
  ...numberStyle,
  fontSize: "2rem",
  fontWeight: 600,
  margin: "0 0 0.15rem",
  color: "#fb923c",
};

const tableStyle = {
  width: "100%",
  borderCollapse: "collapse",
  fontSize: "0.82rem",
};

const thStyle = {
  textAlign: "left",
  padding: "0.5rem 0.4rem",
  color: "#94a3b8",
  fontWeight: 600,
  borderBottom: "1px solid rgba(255,255,255,0.08)",
};

const tdStyle = {
  padding: "0.6rem 0.4rem",
  color: "#e2e8f0",
  borderBottom: "1px solid rgba(255,255,255,0.05)",
};

const formatCurrency = (value) =>
  new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value) || 0);

const formatPercent = (value) => {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "0.00%";
  return `${numeric.toFixed(2)}%`;
};

const AnalyticsPage = () => {
  const ANALYTICS_TABS = [
    "Overview",
    "Beta / Diversification",
    "Benchmark",
    "Risk",
  ];

  // STATE
  const [sectors, setSectors] = useState([]);
  const [beta, setBeta] = useState(null);
  const [diversification, setDiversification] = useState(null);
  const [benchmark, setBenchmark] = useState(null);
  const [loadingSectors, setLoadingSectors] = useState(true);
  const [loadingBeta, setLoadingBeta] = useState(true);
  const [loadingDiv, setLoadingDiv] = useState(true);
  const [loadingBench, setLoadingBench] = useState(true);
  const [stressData, setStressData] = useState(null);
  const [loadingStress, setLoadingStress] = useState(false);
  const [stressAnalysed, setStressAnalysed] = useState(false);
  const [activeScenarios, setActiveScenarios] = useState([]);
  const [customShock, setCustomShock] = useState("");
  const [customShockInput, setCustomShockInput] = useState("");
  const [runningCustom, setRunningCustom] = useState(false);
  const [customResult, setCustomResult] = useState(null);
  const [riskData, setRiskData] = useState(null);
  const [loadingRisk, setLoadingRisk] = useState(true);
  const [error, setError] = useState(null);
  const [activeTab, setActiveTab] = useState("Overview");
  const [showAllBeta, setShowAllBeta] = useState(false);
  const [corrMatrixData, setCorrMatrixData] = useState({
    tickers: [],
    matrix: [],
  });
  const [corrLoading, setCorrLoading] = useState(false);
  const [corrError, setCorrError] = useState("");
  const [corrFetched, setCorrFetched] = useState(false);
  const [expandedPair, setExpandedPair] = useState(null);
  const [explanations, setExplanations] = useState({});
  const [loadingPair, setLoadingPair] = useState(null);

  const onAnalyseStress = async () => {
    setLoadingStress(true);
    setStressAnalysed(false);
    setCustomResult(null);
    try {
      const res = await api.get("/api/analytics/stress-test");
      setStressData(res.data);
      setStressAnalysed(true);
      const ids = (res.data?.scenarios || [])
        .filter((s) => s.id !== "custom")
        .map((s) => s.id);
      setActiveScenarios(ids);
      setCustomResult(null);
      setCustomShockInput("");
      setCustomShock("");
    } catch {
      setStressData(null);
    } finally {
      setLoadingStress(false);
    }
  };

  const toggleScenario = (id) => {
    setActiveScenarios((prev) => {
      if (prev.includes(id)) {
        if (prev.length === 1) return prev;
        return prev.filter((s) => s !== id);
      }
      return [...prev, id];
    });
  };

  const onRunCustomStress = async () => {
    const raw = parseFloat(customShockInput);
    if (!raw || raw >= 0 || raw < -99) return;
    setRunningCustom(true);
    setCustomResult(null);
    try {
      const res = await api.get(
        `/api/analytics/stress-test?custom_shock=${raw / 100}`,
      );
      const customScenario = (res.data?.scenarios || []).find(
        (s) => s.id === "custom",
      );
      if (customScenario) {
        setCustomResult(customScenario);
        setCustomShock(String(raw));
        setActiveScenarios((prev) =>
          prev.includes("custom") ? prev : [...prev, "custom"],
        );
      }
    } catch {
      // silent fail
    } finally {
      setRunningCustom(false);
    }
  };

  // CORRELATION HELPER FUNCTIONS
  const sanitizeTicker = (ticker) =>
    String(ticker || "")
      .replace(/\.NS$/i, "")
      .trim();

  const toNumber = (value) => {
    const numeric = Number(value);
    return Number.isFinite(numeric) ? numeric : 0;
  };

  const normalizeCorrelationPayload = (payload) => {
    const matrixSource =
      payload?.matrix ||
      payload?.correlationMatrix ||
      payload?.correlations ||
      payload ||
      {};
    const payloadTickers = Array.isArray(payload?.tickers)
      ? payload.tickers
      : Array.isArray(payload?.symbols)
        ? payload.symbols
        : [];
    if (Array.isArray(matrixSource)) {
      const tickers = payloadTickers.map(sanitizeTicker);
      const matrix = matrixSource.map((row, rowIndex) =>
        (Array.isArray(row) ? row : []).map((value, columnIndex) => {
          if (rowIndex === columnIndex) return 1;
          return toNumber(value);
        }),
      );
      return { tickers, matrix };
    }
    const objectMatrix =
      typeof matrixSource === "object" && matrixSource !== null
        ? matrixSource
        : {};
    const rawTickers =
      payloadTickers.length > 0 ? payloadTickers : Object.keys(objectMatrix);
    const tickers = rawTickers.map(sanitizeTicker);
    const matrix = tickers.map((rowTicker, rowIndex) =>
      tickers.map((columnTicker, columnIndex) => {
        if (rowIndex === columnIndex) return 1;
        const rowKey = rawTickers[rowIndex];
        const columnKey = rawTickers[columnIndex];
        const fromExact = objectMatrix?.[rowKey]?.[columnKey];
        const fromSanitized = objectMatrix?.[rowTicker]?.[columnTicker];
        const reverseExact = objectMatrix?.[columnKey]?.[rowKey];
        const reverseSanitized = objectMatrix?.[columnTicker]?.[rowTicker];
        return toNumber(
          fromExact ?? fromSanitized ?? reverseExact ?? reverseSanitized,
        );
      }),
    );
    return { tickers, matrix };
  };

  const getStrengthLabel = (value) => {
    const absValue = Math.abs(value);
    if (absValue < 0.3) return "Weak";
    if (absValue < 0.7)
      return value >= 0 ? "Moderate Positive" : "Moderate Negative";
    return value >= 0 ? "Strong Positive" : "Strong Negative";
  };

  const getPairBorderColor = (value) => {
    const absValue = Math.abs(value);
    if (absValue < 0.3) return "#64748b";
    return value >= 0 ? "#16a34a" : "#dc2626";
  };

  const corrTopPairs = useMemo(() => {
    const pairs = [];
    const { tickers, matrix } = corrMatrixData;
    for (let r = 0; r < tickers.length; r++) {
      for (let c = r + 1; c < tickers.length; c++) {
        const value = toNumber(matrix?.[r]?.[c]);
        pairs.push({
          ticker1: tickers[r],
          ticker2: tickers[c],
          correlation: Number(value.toFixed(2)),
          absCorrelation: Math.abs(value),
        });
      }
    }

    const positive = pairs
      .filter((p) => p.correlation > 0)
      .sort((a, b) => b.correlation - a.correlation)
      .slice(0, 3);

    const negative = pairs
      .filter((p) => p.correlation < 0)
      .sort((a, b) => a.correlation - b.correlation)
      .slice(0, 2);

    return [...positive, ...negative];
  }, [corrMatrixData]);

  const fetchCorrelation = async () => {
    setCorrLoading(true);
    setCorrError("");
    try {
      const res = await api.get("/api/analytics/correlation");
      setCorrMatrixData(normalizeCorrelationPayload(res?.data));
      setCorrFetched(true);
    } catch {
      setCorrError("Unable to load correlation data.");
    } finally {
      setCorrLoading(false);
    }
  };

  const handleCorrExplain = async (pair) => {
    const key = `${pair.ticker1}-${pair.ticker2}`;
    if (expandedPair === key) {
      setExpandedPair(null);
      return;
    }
    if (explanations[key]) {
      setExpandedPair(key);
      return;
    }
    setLoadingPair(key);
    try {
      const res = await api.post("/api/genai/explain-correlation", {
        ticker1: pair.ticker1,
        ticker2: pair.ticker2,
        correlation: pair.correlation,
        strength: getStrengthLabel(pair.correlation),
      });
      setExplanations((prev) => ({ ...prev, [key]: res.data.explanation }));
      setExpandedPair(key);
    } catch {
      setExplanations((prev) => ({
        ...prev,
        [key]: "Unable to load explanation.",
      }));
      setExpandedPair(key);
    } finally {
      setLoadingPair(null);
    }
  };

  // Initial fetch - all endpoints in parallel
  useEffect(() => {
    document.title = "Analytics | PortSense";
    const controller = new AbortController();

    const fetchAll = async () => {
      try {
        const [sectorsRes, betaRes, divRes, benchRes, riskRes] =
          await Promise.allSettled([
            api
              .get("/api/analytics/sectors", { signal: controller.signal })
              .finally(() => {
                if (!controller.signal.aborted) setLoadingSectors(false);
              }),
            api
              .get("/api/analytics/beta", { signal: controller.signal })
              .finally(() => {
                if (!controller.signal.aborted) setLoadingBeta(false);
              }),
            api
              .get("/api/analytics/diversification", {
                signal: controller.signal,
              })
              .finally(() => {
                if (!controller.signal.aborted) setLoadingDiv(false);
              }),
            api
              .get("/api/analytics/benchmark", { signal: controller.signal })
              .finally(() => {
                if (!controller.signal.aborted) setLoadingBench(false);
              }),
            api
              .get("/api/analytics/risk-decomposition", {
                signal: controller.signal,
              })
              .finally(() => {
                if (!controller.signal.aborted) setLoadingRisk(false);
              }),
          ]);

        if (controller.signal.aborted) return;

        if (sectorsRes.status === "fulfilled") {
          setSectors(sectorsRes.value.data.sectors || []);
        }
        if (betaRes.status === "fulfilled") {
          setBeta(betaRes.value.data);
        }
        if (divRes.status === "fulfilled") {
          setDiversification(divRes.value.data);
        }
        if (benchRes.status === "fulfilled") {
          setBenchmark(benchRes.value.data);
        }
        if (riskRes.status === "fulfilled") setRiskData(riskRes.value.data);
      } catch (err) {
        if (
          err?.name === "AbortError" ||
          err?.name === "CanceledError" ||
          err?.code === "ERR_CANCELED"
        )
          return;
        setError("Failed to load analytics");
      }
    };
    fetchAll();

    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (activeTab === "Risk" && !stressAnalysed && !loadingStress) {
      onAnalyseStress();
    }
    // Scroll content area to top when tab changes
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [activeTab]);

  return (
    <div style={shellStyle}>
      <style>{`
        .analytics-spin { animation: analytics-spin 0.9s linear infinite; }
        .correlation-spin { animation: analytics-spin 0.9s linear infinite; }
        .analytics-tab-bar::-webkit-scrollbar { display: none; }
        @media (max-width: 390px) {
          .analytics-container { padding: 0 0.5rem !important; }
        }
        @keyframes analytics-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>

      <div className="analytics-container" style={containerStyle}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: "0.75rem",
          }}
        >
          <div>
            <h1
              style={{
                margin: "0 0 0.3rem",
                fontSize: "1.55rem",
                fontWeight: 800,
                color: "#f8fafc",
              }}
            >
              Portfolio Analytics
            </h1>
            <p
              style={{
                margin: 0,
                color: "#94a3b8",
                fontSize: "0.9rem",
              }}
            >
              Track allocation, benchmark performance, and portfolio risk.
            </p>
          </div>
        </div>

        {/* 4-Card Analytics KPI Summary Strip */}
        {(() => {
          const portBeta = beta?.portfolioBeta != null ? Number(beta.portfolioBeta) : null;
          const divScore = diversification?.score != null ? Number(diversification.score) : null;
          let alphaPct = null;
          if (benchmark?.timeSeries?.length >= 2) {
            const firstPt = benchmark.timeSeries[0];
            const lastPt = benchmark.timeSeries[benchmark.timeSeries.length - 1];
            const p0 = Number(firstPt?.portfolio);
            const p1 = Number(lastPt?.portfolio);
            const n0 = Number(firstPt?.nifty);
            const n1 = Number(lastPt?.nifty);
            if (p0 > 0 && n0 > 0 && Number.isFinite(p1) && Number.isFinite(n1)) {
              alphaPct = ((p1 - p0) / p0) * 100 - ((n1 - n0) / n0) * 100;
            }
          }
          const topSector =
            Array.isArray(sectors) && sectors.length > 0
              ? [...sectors].sort((a, b) => Number(b.weight || b.percentage || 0) - Number(a.weight || a.percentage || 0))[0]
              : null;

          return (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Portfolio Beta
                </p>
                <div style={{ marginTop: 8, display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ ...numberStyle, fontSize: 22, fontWeight: 600, color: "#f8fafc" }}>
                    {portBeta != null ? portBeta.toFixed(2) : "—"}
                  </span>
                  {portBeta != null && (
                    <span
                      style={{
                        fontSize: 11,
                        padding: "2px 8px",
                        borderRadius: "999px",
                        backgroundColor: portBeta <= 1 ? "rgba(110,231,183,0.12)" : "rgba(251,146,60,0.14)",
                        color: portBeta <= 1 ? "#6ee7b7" : "#fdba74",
                        fontWeight: 500,
                      }}
                    >
                      {portBeta < 0.9 ? "Defensive" : portBeta <= 1.1 ? "Market-Neutral" : "Aggressive"}
                    </span>
                  )}
                </div>
                <p style={{ margin: "6px 0 0", fontSize: 12, color: "#94a3b8" }}>
                  vs Nifty 50 (1.00 baseline)
                </p>
              </div>

              <div style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Diversification
                </p>
                <div style={{ marginTop: 8, display: "flex", alignItems: "baseline", gap: 6 }}>
                  <span style={{ ...numberStyle, fontSize: 22, fontWeight: 600, color: "#f8fafc" }}>
                    {divScore != null ? divScore.toFixed(1) : "—"}
                  </span>
                  <span style={{ ...numberStyle, fontSize: 12, color: "#94a3b8" }}>/ 10</span>
                </div>
                <p style={{ margin: "6px 0 0", fontSize: 12, color: "#94a3b8" }}>
                  {divScore == null
                    ? "Spread across sectors"
                    : divScore >= 7
                      ? "Well-diversified mix"
                      : "Moderate concentration"}
                </p>
              </div>

              <div style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Nifty 50 Alpha
                </p>
                <div style={{ marginTop: 8, display: "flex", alignItems: "baseline", gap: 8 }}>
                  <span
                    style={{
                      ...numberStyle,
                      fontSize: 22,
                      fontWeight: 600,
                      color: alphaPct == null ? "#f8fafc" : alphaPct >= 0 ? "#6ee7b7" : "#fb7185",
                    }}
                  >
                    {alphaPct == null ? "—" : `${alphaPct >= 0 ? "+" : ""}${alphaPct.toFixed(1)}%`}
                  </span>
                </div>
                <p style={{ margin: "6px 0 0", fontSize: 12, color: "#94a3b8" }}>
                  Relative to Nifty 50 index
                </p>
              </div>

              <div style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Top Sector
                </p>
                <div style={{ marginTop: 8, display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ fontSize: 16, fontWeight: 600, color: "#f8fafc", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {topSector ? topSector.sector || topSector.name || "—" : "—"}
                  </span>
                  {topSector && (
                    <span style={{ ...numberStyle, fontSize: 13, fontWeight: 600, color: "#fdba74" }}>
                      {Number(topSector.weight ?? topSector.percentage ?? 0).toFixed(1)}%
                    </span>
                  )}
                </div>
                <p style={{ margin: "6px 0 0", fontSize: 12, color: "#94a3b8" }}>
                  Largest sector exposure
                </p>
              </div>
            </div>
          );
        })()}

        <div
          className="analytics-tab-bar"
          style={{
            borderRadius: "14px",
            border: "1px solid rgba(255,255,255,0.1)",
            background: "rgba(255,255,255,0.03)",
            backdropFilter: "blur(14px)",
            WebkitBackdropFilter: "blur(14px)",
            display: "flex",
            gap: "6px",
            padding: "6px",
            overflowX: "auto",
            WebkitOverflowScrolling: "touch",
            scrollbarWidth: "none",
            msOverflowStyle: "none",
          }}
        >
          {ANALYTICS_TABS.map((tab) => {
            const isActive = activeTab === tab;
            return (
              <button
                key={tab}
                type="button"
                onClick={() => setActiveTab(tab)}
                style={{
                  background: isActive ? "rgba(251,146,60,0.16)" : "transparent",
                  color: isActive ? "#fdba74" : "#94a3b8",
                  border: isActive
                    ? "1px solid rgba(251,146,60,0.4)"
                    : "1px solid transparent",
                  borderRadius: "10px",
                  padding: "7px 16px",
                  fontSize: "13px",
                  fontWeight: 500,
                  cursor: "pointer",
                  whiteSpace: "nowrap",
                  fontFamily: "inherit",
                  transition: "all 0.15s",
                }}
              >
                {tab}
              </button>
            );
          })}
        </div>

        <div style={{ paddingTop: "1rem" }}>
          {activeTab === "Overview" && (
            <>
              {/* ========== 1. SECTOR BREAKDOWN ========== */}
              {sectors && (
                <div style={cardStyle}>
                  <h2 style={sectionTitleStyle}>Sector Breakdown</h2>
                  <p
                    style={{
                      margin: "-0.35rem 0 0.85rem",
                      color: "#94a3b8",
                      fontSize: "0.84rem",
                      lineHeight: 1.5,
                    }}
                  >
                    Shows how your money is spread across industries. Keeping any single sector under 25–30% helps protect your portfolio if one industry slows down.
                  </p>

                  {loadingSectors ? (
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "0.5rem",
                        justifyContent: "center",
                        padding: "2rem 0",
                      }}
                    >
                      <div
                        className="analytics-spin"
                        style={{
                          width: "1.5rem",
                          height: "1.5rem",
                          borderRadius: "999px",
                          border: "3px solid #475569",
                          borderTopColor: "#f97316",
                        }}
                      />
                      <p
                        style={{
                          margin: 0,
                          color: "#94a3b8",
                          fontSize: "0.88rem",
                        }}
                      >
                        Loading sectors...
                      </p>
                    </div>
                  ) : error ? (
                    <div role="alert" style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
                      <p
                        style={{
                          margin: 0,
                          color: "#f87171",
                          fontSize: "0.88rem",
                        }}
                      >
                        {error}
                      </p>
                      <button
                        type="button"
                        onClick={() => window.location.reload()}
                        className="ps-btn-primary"
                        style={{ padding: "0.35rem 0.85rem", fontSize: "0.78rem" }}
                      >
                        Retry
                      </button>
                    </div>
                  ) : sectors.length === 0 ? (
                    <div style={{ textAlign: "center", padding: "2rem 0" }}>
                      <p
                        style={{
                          margin: 0,
                          color: "#94a3b8",
                          fontSize: "0.88rem",
                        }}
                      >
                        Add stocks from the Dashboard to see sector breakdown.
                      </p>
                    </div>
                  ) : (
                    <>
                      {/* Donut Chart + Sector Breakdown Bars */}
                      <div className="grid grid-cols-1 items-center gap-6 lg:grid-cols-12" style={{ marginBottom: "1rem" }}>
                        <div className="lg:col-span-5">
                          <ResponsiveContainer width="100%" height={250}>
                            <PieChart>
                              <Pie
                                data={sectors.map((s) => ({
                                  name: s.name || s.sector,
                                  value: Number(s.weight || s.percentage || 0),
                                }))}
                                dataKey="value"
                                nameKey="name"
                                cx="50%"
                                cy="50%"
                                innerRadius={62}
                                outerRadius={96}
                                paddingAngle={3}
                                stroke="rgba(6,8,17,0.8)"
                                strokeWidth={2}
                              >
                                {sectors.map((_, index) => (
                                  <Cell
                                    key={`cell-${index}`}
                                    fill={SLICE_COLORS[index % SLICE_COLORS.length]}
                                  />
                                ))}
                              </Pie>
                              <Tooltip
                                formatter={(value) => [`${Number(value).toFixed(2)}%`, "Weight"]}
                                contentStyle={{
                                  border: "1px solid rgba(255,255,255,0.12)",
                                  borderRadius: "0.65rem",
                                  backgroundColor: "rgba(10, 14, 24, 0.94)",
                                  color: "#f8fafc",
                                  fontSize: "12px",
                                }}
                              />
                            </PieChart>
                          </ResponsiveContainer>
                        </div>

                        <div className="space-y-3 lg:col-span-7">
                          {[...sectors]
                            .sort((a, b) => Number(b.weight || b.percentage || 0) - Number(a.weight || a.percentage || 0))
                            .map((s, idx) => {
                              const pct = Number(s.weight || s.percentage || 0);
                              const color = SLICE_COLORS[idx % SLICE_COLORS.length];
                              return (
                                <div key={s.name || s.sector || idx}>
                                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13, marginBottom: 4 }}>
                                    <span style={{ display: "inline-flex", alignItems: "center", gap: 8, color: "#e2e8f0", fontWeight: 500 }}>
                                      <span style={{ width: 8, height: 8, borderRadius: "50%", backgroundColor: color }} />
                                      {s.name || s.sector}
                                      {s.isOverweight && (
                                        <span style={{ fontSize: 10, padding: "1px 6px", borderRadius: 999, backgroundColor: "rgba(251,146,60,0.15)", color: "#fdba74" }}>
                                          High
                                        </span>
                                      )}
                                    </span>
                                    <span style={{ ...numberStyle, fontSize: 12.5, fontWeight: 600, color: "#f8fafc" }}>
                                      {pct.toFixed(1)}%
                                    </span>
                                  </div>
                                  <div style={{ height: 6, borderRadius: 999, backgroundColor: "rgba(255,255,255,0.06)", overflow: "hidden" }}>
                                    <div style={{ width: `${Math.min(100, pct)}%`, height: "100%", borderRadius: 999, backgroundColor: color }} />
                                  </div>
                                </div>
                              );
                            })}
                        </div>
                      </div>

                      {/* Concentration Warnings */}
                      {sectors.filter((s) => s.isOverweight).length > 0 && (
                        <div
                          style={{
                            marginTop: "1rem",
                            display: "grid",
                            gap: "0.5rem",
                          }}
                        >
                          <p
                            style={{
                              margin: 0,
                              fontSize: "0.75rem",
                              color: "#94a3b8",
                              fontWeight: 700,
                            }}
                          >
                            CONCENTRATION WARNING
                          </p>
                          {sectors
                            .filter((s) => s.isOverweight)
                            .map((s, idx) => (
                              <div
                                key={idx}
                                style={{
                                  borderRadius: "0.75rem",
                                  border: "1px solid rgba(249,115,22,0.4)",
                                  backgroundColor: "rgba(249,115,22,0.1)",
                                  padding: "0.75rem",
                                }}
                              >
                                <p
                                  style={{
                                    margin: 0,
                                    fontSize: "0.75rem",
                                    color: "#fdba74",
                                  }}
                                >
                                  ⚠️ {s.name || s.sector} is{" "}
                                  {Number(s.weight || s.percentage).toFixed(2)}%
                                  of portfolio
                                </p>
                              </div>
                            ))}
                        </div>
                      )}

                      {/* Sector Table */}
                      <div style={{ overflowX: "auto", marginTop: "1rem" }}>
                        <table style={tableStyle}>
                          <thead>
                            <tr>
                              <th style={thStyle}>Sector</th>
                              <th style={{ ...thStyle, textAlign: "right" }}>
                                Weight %
                              </th>
                              <th style={{ ...thStyle, textAlign: "right" }}>
                                Value ₹
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {sectors.map((s, idx) => (
                              <tr key={idx}>
                                <td style={{ ...tdStyle, color: "#f8fafc" }}>
                                  {s.name || s.sector}
                                </td>
                                <td style={{ ...tdStyle, textAlign: "right" }}>
                                  {Number(s.weight || s.percentage).toFixed(2)}
                                </td>
                                <td style={{ ...tdStyle, textAlign: "right" }}>
                                  {formatCurrency(s.value || 0)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {activeTab === "Beta / Diversification" && (
            <>
              {/* ========== 2. BETA ANALYSIS ========== */}
              {beta && (
                <div style={cardStyle}>
                  <h2 style={sectionTitleStyle}>Beta Analysis</h2>
                  <p
                    style={{
                      margin: "-0.35rem 0 0.85rem",
                      color: "#94a3b8",
                      fontSize: "0.84rem",
                      lineHeight: 1.5,
                    }}
                  >
                    Measures how much your portfolio moves compared to the overall market (Nifty 50 = 1.0). Above 1.0 means bigger swings; below 1.0 means steadier movement.
                  </p>

                  {loadingBeta ? (
                    <p
                      style={{
                        margin: 0,
                        color: "#94a3b8",
                        fontSize: "0.88rem",
                      }}
                    >
                      Loading beta...
                    </p>
                  ) : (
                    <>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "baseline",
                          gap: "0.5rem",
                          marginBottom: "1rem",
                        }}
                      >
                        <p style={{ ...bigNumberStyle, color: "#f8fafc" }}>
                          {Number(beta.portfolioBeta || 0).toFixed(2)}
                        </p>
                        <p
                          style={{
                            margin: 0,
                            fontSize: "0.88rem",
                            color: "#f97316",
                          }}
                        >
                          Portfolio Beta
                        </p>
                      </div>

                      <div style={{ overflowX: "auto" }}>
                        <table style={tableStyle}>
                          <thead>
                            <tr>
                              <th style={thStyle}>Ticker</th>
                              <th style={{ ...thStyle, textAlign: "right" }}>
                                Beta
                              </th>
                              <th style={{ ...thStyle, textAlign: "right" }}>
                                Weight %
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {(showAllBeta
                              ? beta.perStock || []
                              : (beta.perStock || []).slice(0, 6)
                            ).map((stock, idx) => (
                              <tr key={idx}>
                                <td style={{ ...tdStyle, ...numberStyle, fontWeight: 600, color: "#f8fafc" }}>
                                  {String(stock.ticker || "").replace(/\.NS$/i, "")}
                                </td>
                                <td style={{ ...tdStyle, ...numberStyle, textAlign: "right" }}>
                                  {Number(stock.beta || 0).toFixed(2)}
                                </td>
                                <td style={{ ...tdStyle, ...numberStyle, textAlign: "right" }}>
                                  {Number(stock.weight || 0).toFixed(2)}%
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        {(beta.perStock || []).length > 6 && (
                          <div style={{ display: "flex", justifyContent: "center", paddingTop: "0.85rem" }}>
                            <button
                              type="button"
                              onClick={() => setShowAllBeta((v) => !v)}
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
                              {showAllBeta
                                ? "Show less ↑"
                                : `Show all ${(beta.perStock || []).length} stocks ↓`}
                            </button>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>
              )}

              {/* ========== 3. DIVERSIFICATION SCORE ========== */}
              {diversification && (
                <div style={cardStyle}>
                  <h2 style={sectionTitleStyle}>Diversification Score</h2>
                  <p
                    style={{
                      margin: "-0.35rem 0 0.85rem",
                      color: "#94a3b8",
                      fontSize: "0.84rem",
                      lineHeight: 1.5,
                    }}
                  >
                    Rates how well your investments are spread across sectors, company sizes, and uncorrelated stocks out of 10. Higher scores mean your risk isn&apos;t tied to a single bet.
                  </p>

                  {loadingDiv ? (
                    <p
                      style={{
                        margin: 0,
                        color: "#94a3b8",
                        fontSize: "0.88rem",
                      }}
                    >
                      Loading diversification...
                    </p>
                  ) : (
                    <>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "baseline",
                          gap: "0.5rem",
                          marginBottom: "1rem",
                        }}
                      >
                        <p style={bigNumberStyle}>
                          {Number(diversification.score || 0).toFixed(1)}
                        </p>
                        <p
                          style={{
                            margin: 0,
                            fontSize: "0.88rem",
                            color: "#94a3b8",
                          }}
                        >
                          /10
                        </p>
                      </div>
                      <p
                        style={{
                          margin: "0 0 1rem",
                          fontSize: "0.88rem",
                          color: "#cbd5e1",
                        }}
                      >
                        {diversification.verdict || "Moderate"}
                      </p>

                      {/* Sub-score progress bars */}
                      <div style={{ display: "grid", gap: "0.75rem" }}>
                        {/* Sector Score */}
                        <div>
                          <p style={labelStyle}>
                            Sector Score:{" "}
                            {Number(diversification.sectorScore || 0).toFixed(
                              1,
                            )}
                            /10
                          </p>
                          <div
                            style={{
                              height: "6px",
                              backgroundColor: "#1e293b",
                              borderRadius: "999px",
                              overflow: "hidden",
                            }}
                          >
                            <div
                              style={{
                                height: "100%",
                                borderRadius: "999px",
                                width: `${Math.min(100, ((Number(diversification.sectorScore) || 0) / 10) * 100)}%`,
                                backgroundColor: "#f97316",
                              }}
                            />
                          </div>
                        </div>

                        {/* Size Score */}
                        <div>
                          <p style={labelStyle}>
                            Size Score:{" "}
                            {Number(diversification.sizeScore || 0).toFixed(1)}
                            /10
                          </p>
                          <div
                            style={{
                              height: "6px",
                              backgroundColor: "#1e293b",
                              borderRadius: "999px",
                              overflow: "hidden",
                            }}
                          >
                            <div
                              style={{
                                height: "100%",
                                borderRadius: "999px",
                                width: `${Math.min(100, ((Number(diversification.sizeScore) || 0) / 10) * 100)}%`,
                                backgroundColor: "#f97316",
                              }}
                            />
                          </div>
                        </div>

                        {/* Correlation Score */}
                        <div>
                          <p style={labelStyle}>
                            Correlation Score:{" "}
                            {Number(
                              diversification.correlationScore || 0,
                            ).toFixed(1)}
                            /10
                          </p>
                          <div
                            style={{
                              height: "6px",
                              backgroundColor: "#1e293b",
                              borderRadius: "999px",
                              overflow: "hidden",
                            }}
                          >
                            <div
                              style={{
                                height: "100%",
                                borderRadius: "999px",
                                width: `${Math.min(100, ((Number(diversification.correlationScore) || 0) / 10) * 100)}%`,
                                backgroundColor: "#f97316",
                              }}
                            />
                          </div>
                        </div>
                      </div>
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {/* ========== 4. BENCHMARK VS NIFTY 50 ========== */}
          {activeTab === "Benchmark" && (
            <div style={cardStyle}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: "0.75rem", marginBottom: "0.75rem" }}>
                <div>
                  <h2 style={{ ...sectionTitleStyle, margin: "0 0 0.25rem" }}>Benchmark vs Nifty 50</h2>
                  <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.84rem" }}>
                    Normalized growth (base = 100 on your earliest purchase date) comparing your portfolio against the Nifty 50 index.
                  </p>
                </div>
              </div>

              {loadingBench ? (
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem" }}>
                  Loading benchmark...
                </p>
              ) : benchmark?.timeSeries && benchmark.timeSeries.length > 0 ? (
                <div>
                  {(() => {
                    const firstPt = benchmark.timeSeries[0];
                    const lastPt =
                      benchmark.timeSeries[benchmark.timeSeries.length - 1];
                    const portStart = Number(firstPt?.portfolio);
                    const portEnd = Number(lastPt?.portfolio);
                    const niftyStart = Number(firstPt?.nifty);
                    const niftyEnd = Number(lastPt?.nifty);
                    const portRet =
                      Number.isFinite(portStart) &&
                      portStart > 0 &&
                      Number.isFinite(portEnd)
                        ? ((portEnd - portStart) / portStart) * 100
                        : null;
                    const niftyRet =
                      Number.isFinite(niftyStart) &&
                      niftyStart > 0 &&
                      Number.isFinite(niftyEnd)
                        ? ((niftyEnd - niftyStart) / niftyStart) * 100
                        : null;

                    if (portRet === null || niftyRet === null) return null;
                    const outperformed = portRet >= niftyRet;
                    const fmt = (v) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;

                    return (
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" style={{ marginBottom: "1rem" }}>
                        <div style={{ borderRadius: "0.75rem", border: "1px solid rgba(255,255,255,0.08)", backgroundColor: "rgba(0,0,0,0.28)", padding: "0.75rem 1rem" }}>
                          <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>Your Portfolio</p>
                          <p style={{ ...numberStyle, margin: "4px 0 0", fontSize: 20, fontWeight: 600, color: portRet >= 0 ? "#6ee7b7" : "#fb7185" }}>{fmt(portRet)}</p>
                        </div>
                        <div style={{ borderRadius: "0.75rem", border: "1px solid rgba(255,255,255,0.08)", backgroundColor: "rgba(0,0,0,0.28)", padding: "0.75rem 1rem" }}>
                          <p style={{ margin: 0, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>Nifty 50 Index</p>
                          <p style={{ ...numberStyle, margin: "4px 0 0", fontSize: 20, fontWeight: 600, color: "#60a5fa" }}>{fmt(niftyRet)}</p>
                        </div>
                        <div
                          style={{
                            borderRadius: "0.75rem",
                            border: outperformed ? "1px solid rgba(110,231,183,0.3)" : "1px solid rgba(251,146,60,0.3)",
                            backgroundColor: outperformed ? "rgba(110,231,183,0.08)" : "rgba(251,146,60,0.08)",
                            padding: "0.75rem 1rem",
                            display: "flex",
                            alignItems: "center",
                            fontSize: "0.82rem",
                            fontWeight: 500,
                            color: outperformed ? "#6ee7b7" : "#fdba74",
                          }}
                        >
                          {benchmark.verdict ||
                            (outperformed
                              ? `Outperformed Nifty 50 by ${fmt(portRet - niftyRet)}`
                              : `Trailed Nifty 50 by ${fmt(niftyRet - portRet)}`)}
                        </div>
                      </div>
                    );
                  })()}
                  <ResponsiveContainer width="100%" height={280}>
                    <AreaChart data={benchmark.timeSeries}>
                      <defs>
                        <linearGradient id="benchPortGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#fb923c" stopOpacity={0.32} />
                          <stop offset="95%" stopColor="#fb923c" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" vertical={false} />
                      <XAxis
                        dataKey="date"
                        tick={{ fontSize: 11, fill: "#94a3b8" }}
                        tickLine={false}
                        axisLine={false}
                      />
                      <YAxis
                        tick={{ fontSize: 11, fill: "#94a3b8" }}
                        tickLine={false}
                        axisLine={false}
                        domain={["auto", "auto"]}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "rgba(10, 14, 24, 0.94)",
                          border: "1px solid rgba(255,255,255,0.12)",
                          borderRadius: "0.65rem",
                          padding: "0.65rem 0.85rem",
                          fontSize: "12px",
                        }}
                        labelStyle={{ color: "#94a3b8", fontSize: "0.78rem", marginBottom: 4 }}
                        formatter={(v) => `${Number(v).toFixed(1)}`}
                        itemStyle={{ color: "#f8fafc", fontSize: "0.82rem" }}
                      />
                      <Legend
                        wrapperStyle={{ paddingTop: "0.85rem", fontSize: "0.82rem" }}
                        iconType="circle"
                      />
                      <Area
                        type="monotone"
                        dataKey="portfolio"
                        stroke="#fb923c"
                        strokeWidth={2.2}
                        fill="url(#benchPortGrad)"
                        name="Your Portfolio"
                        isAnimationActive={false}
                      />
                      <Area
                        type="monotone"
                        dataKey="nifty"
                        stroke="#60a5fa"
                        strokeWidth={2}
                        strokeDasharray="4 4"
                        fill="transparent"
                        name="Nifty 50"
                        isAnimationActive={false}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div style={{ padding: "1.5rem", borderRadius: "0.75rem", border: "1px solid rgba(255,255,255,0.08)", backgroundColor: "rgba(0,0,0,0.25)", color: "#94a3b8", fontSize: "0.86rem" }}>
                  Benchmark comparison unavailable — ensure your stock holdings have buy dates earlier than today so Nifty 50 history can be aligned.
                </div>
              )}
            </div>
          )}

          {/* ========== 5. STRESS TEST ========== */}
          {activeTab === "Risk" && (
            <>
              {/* ========== 6. RISK DECOMPOSITION ========== */}
              <div style={cardStyle}>
                <h2
                  style={{
                    margin: "0 0 0.25rem",
                    fontSize: "1.1rem",
                    fontWeight: 700,
                    color: "#f8fafc",
                  }}
                >
                  Portfolio Risk Decomposition
                </h2>
                <p
                  style={{
                    margin: "0 0 1rem",
                    color: "#94a3b8",
                    fontSize: "0.85rem",
                  }}
                >
                  What is driving your portfolio's volatility?
                </p>

                {loadingRisk ? (
                  <p
                    style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem" }}
                  >
                    Calculating risk components...
                  </p>
                ) : !riskData || riskData.systematic_pct === null ? (
                  <div
                    style={{
                      borderRadius: "0.75rem",
                      border: "1px solid rgba(248,113,113,0.35)",
                      backgroundColor: "rgba(127,29,29,0.2)",
                      padding: "0.85rem",
                    }}
                  >
                    <p
                      style={{
                        margin: 0,
                        color: "#fca5a5",
                        fontSize: "0.88rem",
                      }}
                    >
                      {riskData?.verdict ||
                        "Risk decomposition is unavailable right now."}
                    </p>
                  </div>
                ) : (
                  <>
                    <div
                      className="grid grid-cols-1 gap-3 sm:grid-cols-3"
                      style={{ marginBottom: "1rem" }}
                    >
                      <div
                        style={{
                          borderRadius: "0.75rem",
                          border: "1px solid rgba(255,255,255,0.08)",
                          backgroundColor: "rgba(0,0,0,0.28)",
                          padding: "0.85rem 1rem",
                        }}
                      >
                        <p style={labelStyle}>Annualized Volatility</p>
                        <p
                          style={{
                            ...numberStyle,
                            margin: 0,
                            fontSize: "1.45rem",
                            fontWeight: 600,
                            color: "#fb923c",
                          }}
                        >
                          {formatPercent(riskData.portfolio_vol_pct || 0)}
                        </p>
                        <p style={{ margin: "4px 0 0", fontSize: "0.72rem", color: "#94a3b8" }}>
                          Total portfolio swing
                        </p>
                      </div>
                      <div
                        style={{
                          borderRadius: "0.75rem",
                          border: "1px solid rgba(255,255,255,0.08)",
                          backgroundColor: "rgba(0,0,0,0.28)",
                          padding: "0.85rem 1rem",
                        }}
                      >
                        <p style={labelStyle}>Market-Driven (Systematic)</p>
                        <p
                          style={{
                            ...numberStyle,
                            margin: 0,
                            fontSize: "1.45rem",
                            fontWeight: 600,
                            color: "#60a5fa",
                          }}
                        >
                          {formatPercent(riskData.systematic_pct || 0)}
                        </p>
                        <p style={{ margin: "4px 0 0", fontSize: "0.72rem", color: "#94a3b8" }}>
                          Broad Nifty 50 exposure
                        </p>
                      </div>
                      <div
                        style={{
                          borderRadius: "0.75rem",
                          border: "1px solid rgba(255,255,255,0.08)",
                          backgroundColor: "rgba(0,0,0,0.28)",
                          padding: "0.85rem 1rem",
                        }}
                      >
                        <p style={labelStyle}>Stock-Specific (Idiosyncratic)</p>
                        <p
                          style={{
                            ...numberStyle,
                            margin: 0,
                            fontSize: "1.45rem",
                            fontWeight: 600,
                            color: "#6ee7b7",
                          }}
                        >
                          {formatPercent(riskData.idiosyncratic_pct || 0)}
                        </p>
                        <p style={{ margin: "4px 0 0", fontSize: "0.72rem", color: "#94a3b8" }}>
                          Reducible via diversification
                        </p>
                      </div>
                    </div>

                    <div style={{ display: "grid", gap: "0.75rem" }}>
                      <div>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                          <span style={{ ...labelStyle, margin: 0 }}>Systematic (Market)</span>
                          <span style={{ ...numberStyle, fontSize: 12, color: "#cbd5e1" }}>
                            {formatPercent(riskData.systematic_pct || 0)}
                          </span>
                        </div>
                        <div
                          style={{
                            height: "7px",
                            backgroundColor: "rgba(255,255,255,0.06)",
                            borderRadius: "999px",
                            overflow: "hidden",
                          }}
                        >
                          <div
                            style={{
                              height: "100%",
                              borderRadius: "999px",
                              width: `${Math.min(100, Number(riskData.systematic_pct) || 0)}%`,
                              backgroundColor: "#60a5fa",
                            }}
                          />
                        </div>
                      </div>

                      <div>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                          <span style={{ ...labelStyle, margin: 0 }}>Sector Concentration</span>
                          <span style={{ ...numberStyle, fontSize: 12, color: "#cbd5e1" }}>
                            {formatPercent(riskData.sector_concentration_pct || 0)}
                          </span>
                        </div>
                        <div
                          style={{
                            height: "7px",
                            backgroundColor: "rgba(255,255,255,0.06)",
                            borderRadius: "999px",
                            overflow: "hidden",
                          }}
                        >
                          <div
                            style={{
                              height: "100%",
                              borderRadius: "999px",
                              width: `${Math.min(100, Number(riskData.sector_concentration_pct) || 0)}%`,
                              backgroundColor: "#fbbf24",
                            }}
                          />
                        </div>
                      </div>

                      <div>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                          <span style={{ ...labelStyle, margin: 0 }}>Idiosyncratic (Stock-Specific)</span>
                          <span style={{ ...numberStyle, fontSize: 12, color: "#cbd5e1" }}>
                            {formatPercent(riskData.idiosyncratic_pct || 0)}
                          </span>
                        </div>
                        <div
                          style={{
                            height: "7px",
                            backgroundColor: "rgba(255,255,255,0.06)",
                            borderRadius: "999px",
                            overflow: "hidden",
                          }}
                        >
                          <div
                            style={{
                              height: "100%",
                              borderRadius: "999px",
                              width: `${Math.min(100, Number(riskData.idiosyncratic_pct) || 0)}%`,
                              backgroundColor: "#6ee7b7",
                            }}
                          />
                        </div>
                      </div>
                    </div>

                    <div
                      style={{
                        marginTop: "0.9rem",
                        borderRadius: "0.75rem",
                        border: "1px solid rgba(56,189,248,0.28)",
                        backgroundColor: "rgba(56,189,248,0.08)",
                        padding: "0.85rem 1rem",
                      }}
                    >
                      <p
                        style={{
                          margin: 0,
                          color: "#bae6fd",
                          fontSize: "0.85rem",
                          lineHeight: 1.5,
                        }}
                      >
                        {riskData.verdict ||
                          "Risk decomposition calculated successfully."}
                      </p>
                    </div>
                  </>
                )}
              </div>

              <div style={cardStyle}>
                {/* Header row */}
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    marginBottom: "0.25rem",
                  }}
                >
                  <div>
                    <h2
                      style={{
                        margin: "0 0 0.25rem",
                        fontSize: "1.1rem",
                        fontWeight: 700,
                        color: "#f8fafc",
                      }}
                    >
                      Stress Test
                    </h2>
                    <p
                      style={{
                        margin: 0,
                        color: "#94a3b8",
                        fontSize: "0.85rem",
                      }}
                    >
                      See your estimated portfolio impact under market crash
                      scenarios
                    </p>
                  </div>
                  {stressAnalysed && (
                    <button
                      type="button"
                      onClick={onAnalyseStress}
                      style={{
                        background: "#1e293b",
                        color: "#94a3b8",
                        borderRadius: "20px",
                        padding: "5px 14px",
                        fontSize: "12px",
                        fontWeight: 600,
                        border: "1px solid rgba(255,255,255,0.08)",
                        cursor: "pointer",
                        whiteSpace: "nowrap",
                        fontFamily: "inherit",
                        flexShrink: 0,
                        marginLeft: "0.75rem",
                      }}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.background = "#f97316";
                        e.currentTarget.style.color = "white";
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.background = "#1e293b";
                        e.currentTarget.style.color = "#94a3b8";
                      }}
                    >
                      ↻ Refresh
                    </button>
                  )}
                </div>

                {/* Retry button only if initial auto-load failed */}
                {!stressAnalysed && !loadingStress && !stressData && (
                  <button
                    type="button"
                    onClick={onAnalyseStress}
                    style={{
                      width: "100%",
                      border: "none",
                      borderRadius: "0.85rem",
                      backgroundColor: "#f97316",
                      color: "#ffffff",
                      padding: "0.85rem 1rem",
                      fontWeight: 900,
                      letterSpacing: "0.12em",
                      textTransform: "uppercase",
                      cursor: "pointer",
                      fontFamily: "'DM Sans', sans-serif",
                      fontSize: "0.9rem",
                      marginTop: "0.75rem",
                    }}
                  >
                    Retry Stress Test
                  </button>
                )}

                {loadingStress && (
                  <p
                    style={{
                      margin: "0.75rem 0 0",
                      color: "#94a3b8",
                      fontSize: "0.88rem",
                    }}
                  >
                    Running scenarios...
                  </p>
                )}

                {stressAnalysed &&
                  stressData &&
                  (() => {
                    const allScenarios = [
                      ...(stressData?.scenarios || []).filter(
                        (s) => s.id !== "custom",
                      ),
                      ...(customResult ? [customResult] : []),
                    ];

                    return (
                      <>
                        {/* Hint text */}
                        <p
                          style={{
                            margin: "0.85rem 0 0.6rem",
                            color: "#475569",
                            fontSize: "11px",
                            letterSpacing: "0.04em",
                          }}
                        >
                          Tap a scenario to include or exclude it from the chart
                        </p>

                        {/* Scenario cards grid */}
                        <div
                          style={{
                            display: "grid",
                            gridTemplateColumns: "repeat(3, 1fr)",
                            gap: "0.5rem",
                          }}
                        >
                          {allScenarios.map((scenario) => {
                            const isActive = activeScenarios.includes(
                              scenario.id,
                            );
                            const isLoss = scenario.total_portfolio_loss < 0;
                            const isCustom = scenario.id === "custom";

                            return (
                              <div
                                key={scenario.id}
                                onClick={() => toggleScenario(scenario.id)}
                                style={{
                                  borderRadius: "0.85rem",
                                  border: isCustom
                                    ? isActive
                                      ? "1px solid rgba(249,115,22,0.5)"
                                      : "1px solid rgba(255,255,255,0.1)"
                                    : isActive
                                      ? "1px solid rgba(249,115,22,0.5)"
                                      : "1px solid rgba(255,255,255,0.07)",
                                  backgroundColor: isCustom
                                    ? isActive
                                      ? "rgba(249,115,22,0.08)"
                                      : "rgba(15,23,42,0.4)"
                                    : isActive
                                      ? "rgba(249,115,22,0.08)"
                                      : "rgba(15,23,42,0.4)",
                                  padding: "0.75rem",
                                  cursor: "pointer",
                                  opacity: isActive ? 1 : 0.45,
                                  transition: "all 0.2s ease",
                                  display: "flex",
                                  flexDirection: "column",
                                  gap: "0.35rem",
                                  minHeight: "90px",
                                  justifyContent: "space-between",
                                }}
                              >
                                {/* Dot + name */}
                                <div
                                  style={{
                                    display: "flex",
                                    alignItems: "flex-start",
                                    gap: "6px",
                                  }}
                                >
                                  <div
                                    style={{
                                      width: "7px",
                                      height: "7px",
                                      borderRadius: "50%",
                                      flexShrink: 0,
                                      marginTop: "4px",
                                      backgroundColor: isActive
                                        ? "#f97316"
                                        : "#334155",
                                      transition: "background-color 0.2s ease",
                                    }}
                                  />
                                  <div
                                    style={{
                                      display: "flex",
                                      flexDirection: "column",
                                    }}
                                  >
                                    {isCustom && isActive && (
                                      <p
                                        style={{
                                          margin: "0 0 2px",
                                          fontSize: "9px",
                                          color: "#f97316",
                                          fontWeight: 700,
                                          letterSpacing: "0.08em",
                                        }}
                                      >
                                        CUSTOM
                                      </p>
                                    )}
                                    <p
                                      style={{
                                        margin: 0,
                                        fontSize: "0.75rem",
                                        fontWeight: 700,
                                        color: isActive ? "#f8fafc" : "#64748b",
                                        lineHeight: 1.3,
                                      }}
                                    >
                                      {scenario.name}
                                    </p>
                                  </div>
                                </div>

                                {/* Loss values */}
                                <div>
                                  <p
                                    style={{
                                      margin: 0,
                                      fontSize: "1rem",
                                      fontWeight: 800,
                                      color: isActive
                                        ? isLoss
                                          ? "#f87171"
                                          : "#4ade80"
                                        : "#475569",
                                      fontFamily:
                                        "'Barlow Condensed', sans-serif",
                                    }}
                                  >
                                    {scenario.total_portfolio_loss_pct > 0
                                      ? "+"
                                      : ""}
                                    {scenario.total_portfolio_loss_pct}%
                                  </p>
                                  <p
                                    style={{
                                      margin: 0,
                                      fontSize: "0.72rem",
                                      color: isActive ? "#94a3b8" : "#334155",
                                    }}
                                  >
                                    ₹
                                    {Math.abs(
                                      scenario.total_portfolio_loss,
                                    ).toLocaleString("en-IN", {
                                      maximumFractionDigits: 0,
                                    })}
                                  </p>
                                </div>
                              </div>
                            );
                          })}

                          {/* Custom card placeholder - always show as 7th */}
                          {!customResult && (
                            <div
                              style={{
                                borderRadius: "0.85rem",
                                border: "1px dashed rgba(255,255,255,0.12)",
                                backgroundColor: "rgba(15,23,42,0.3)",
                                padding: "0.75rem",
                                display: "flex",
                                flexDirection: "column",
                                alignItems: "center",
                                justifyContent: "center",
                                minHeight: "90px",
                                gap: "0.25rem",
                              }}
                            >
                              <p
                                style={{
                                  margin: 0,
                                  fontSize: "0.72rem",
                                  color: "#f97316",
                                  fontWeight: 600,
                                }}
                              >
                                Custom
                              </p>
                              <p
                                style={{
                                  margin: 0,
                                  fontSize: "0.68rem",
                                  color: "#475569",
                                  textAlign: "center",
                                }}
                              >
                                Set below
                              </p>
                            </div>
                          )}
                        </div>
                      </>
                    );
                  })()}

                {/* Custom shock input - FD rate style */}
                {stressAnalysed && (
                  <div
                    style={{
                      marginTop: "0.85rem",
                      display: "flex",
                      alignItems: "center",
                      gap: "10px",
                      flexWrap: "wrap",
                      background: "#111827",
                      borderRadius: "12px",
                      padding: "10px 14px",
                      border: "1px solid #1e293b",
                    }}
                  >
                    <span
                      style={{
                        color: "#94a3b8",
                        fontSize: "13px",
                        fontWeight: 600,
                        whiteSpace: "nowrap",
                      }}
                    >
                      Custom shock (%):
                    </span>
                    <input
                      type="number"
                      min="-99"
                      max="-0.1"
                      step="0.1"
                      placeholder="-25"
                      value={customShockInput}
                      onChange={(e) => setCustomShockInput(e.target.value)}
                      onKeyDown={(e) =>
                        e.key === "Enter" && onRunCustomStress()
                      }
                      style={{
                        width: "70px",
                        background: "#0f172a",
                        border: "1px solid #334155",
                        borderRadius: "8px",
                        color: "white",
                        padding: "6px 10px",
                        fontSize: "14px",
                        fontWeight: 700,
                        textAlign: "center",
                      }}
                    />
                    <button
                      type="button"
                      onClick={onRunCustomStress}
                      disabled={
                        runningCustom ||
                        !customShockInput ||
                        parseFloat(customShockInput) >= 0
                      }
                      style={{
                        background: "#f97316",
                        color: "white",
                        border: "none",
                        borderRadius: "20px",
                        padding: "6px 16px",
                        fontSize: "13px",
                        fontWeight: 600,
                        cursor:
                          runningCustom ||
                          !customShockInput ||
                          parseFloat(customShockInput) >= 0
                            ? "not-allowed"
                            : "pointer",
                        opacity:
                          runningCustom ||
                          !customShockInput ||
                          parseFloat(customShockInput) >= 0
                            ? 0.6
                            : 1,
                        fontFamily: "inherit",
                      }}
                    >
                      {runningCustom ? "Running..." : "Apply"}
                    </button>
                    <span style={{ color: "#475569", fontSize: "11px" }}>
                      e.g. -25 means market falls 25%
                    </span>
                  </div>
                )}

                {/* Horizontal bar chart */}
                {stressAnalysed &&
                  activeScenarios.length > 0 &&
                  (() => {
                    const allScenarios = [
                      ...(stressData?.scenarios || []).filter(
                        (s) => s.id !== "custom",
                      ),
                      ...(customResult ? [customResult] : []),
                    ];

                    const activeData = allScenarios
                      .filter((s) => activeScenarios.includes(s.id))
                      .map((s) => {
                        const currentValue = Math.round(
                          Math.abs(s.total_portfolio_loss) /
                            (Math.abs(s.total_portfolio_loss_pct) / 100),
                        );
                        const stressedValue = Math.round(
                          currentValue + s.total_portfolio_loss,
                        );
                        const stressedPct = Math.max(
                          2,
                          (stressedValue / currentValue) * 100,
                        );
                        return {
                          ...s,
                          currentValue,
                          stressedValue,
                          stressedPct,
                        };
                      });

                    return (
                      <div
                        style={{
                          marginTop: "0.85rem",
                          borderRadius: "0.85rem",
                          border: "1px solid rgba(255,255,255,0.08)",
                          backgroundColor: "rgba(15,23,42,0.5)",
                          padding: "1rem",
                        }}
                      >
                        {/* Chart header */}
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            marginBottom: "0.85rem",
                            flexWrap: "wrap",
                            gap: "0.5rem",
                          }}
                        >
                          <p
                            style={{
                              margin: 0,
                              fontSize: "0.85rem",
                              fontWeight: 700,
                              color: "#f8fafc",
                            }}
                          >
                            Portfolio Value Under Stress
                          </p>
                          <div
                            style={{
                              display: "flex",
                              gap: "12px",
                              alignItems: "center",
                              flexWrap: "wrap",
                            }}
                          >
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "5px",
                              }}
                            >
                              <div
                                style={{
                                  width: 10,
                                  height: 10,
                                  borderRadius: 2,
                                  backgroundColor: "#334155",
                                }}
                              />
                              <span
                                style={{ fontSize: "10px", color: "#94a3b8" }}
                              >
                                Current Portfolio
                              </span>
                            </div>
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "5px",
                              }}
                            >
                              <div
                                style={{
                                  width: 10,
                                  height: 10,
                                  borderRadius: 2,
                                  backgroundColor: "#22c55e",
                                }}
                              />
                              <span
                                style={{ fontSize: "10px", color: "#94a3b8" }}
                              >
                                Value Retained
                              </span>
                            </div>
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "5px",
                              }}
                            >
                              <div
                                style={{
                                  width: 10,
                                  height: 10,
                                  borderRadius: 2,
                                  backgroundColor: "#ef4444",
                                }}
                              />
                              <span
                                style={{ fontSize: "10px", color: "#94a3b8" }}
                              >
                                Estimated Loss
                              </span>
                            </div>
                          </div>
                        </div>

                        {/* Bars */}
                        <div style={{ display: "grid", gap: "0.75rem" }}>
                          {activeData.map((scenario) => {
                            const lossWidth = Math.max(
                              0,
                              100 - scenario.stressedPct,
                            );

                            return (
                              <div key={scenario.id}>
                                <div
                                  style={{
                                    display: "flex",
                                    justifyContent: "space-between",
                                    marginBottom: "4px",
                                  }}
                                >
                                  <span
                                    style={{
                                      fontSize: "0.72rem",
                                      fontWeight: 600,
                                      color: "#cbd5e1",
                                    }}
                                  >
                                    {scenario.name}
                                  </span>
                                  <span
                                    style={{
                                      fontSize: "0.72rem",
                                      fontWeight: 700,
                                      color: "#f87171",
                                    }}
                                  >
                                    {scenario.total_portfolio_loss_pct}
                                    %&nbsp;/&nbsp;₹
                                    {Math.abs(
                                      scenario.total_portfolio_loss,
                                    ).toLocaleString("en-IN", {
                                      maximumFractionDigits: 0,
                                    })}
                                  </span>
                                </div>

                                {/* Current bar */}
                                <div
                                  style={{
                                    height: "9px",
                                    borderRadius: "6px",
                                    backgroundColor: "#334155",
                                    marginBottom: "3px",
                                    width: "100%",
                                  }}
                                />

                                {/* Stressed bar */}
                                <div
                                  style={{
                                    height: "9px",
                                    borderRadius: "6px",
                                    backgroundColor: "rgba(15,23,42,0.4)",
                                    overflow: "hidden",
                                    position: "relative",
                                  }}
                                >
                                  <div
                                    style={{
                                      height: "100%",
                                      width: `${scenario.stressedPct}%`,
                                      borderRadius: "6px",
                                      backgroundColor: "#22c55e",
                                      transition: "width 0.4s ease",
                                    }}
                                  />
                                  <div
                                    style={{
                                      position: "absolute",
                                      right: 0,
                                      top: 0,
                                      height: "100%",
                                      width: `${lossWidth}%`,
                                      backgroundColor: "rgba(239,68,68,0.25)",
                                      borderLeft: "2px dashed #ef4444",
                                    }}
                                  />
                                  <div
                                    style={{
                                      position: "absolute",
                                      right: "4px",
                                      top: "50%",
                                      transform: "translateY(-50%)",
                                      fontSize: "9px",
                                      color: "#f87171",
                                      fontWeight: 700,
                                      whiteSpace: "nowrap",
                                    }}
                                  >
                                    -
                                    {Math.abs(
                                      scenario.total_portfolio_loss_pct,
                                    )}
                                    %
                                  </div>
                                </div>

                                {/* Value labels */}
                                <div
                                  style={{
                                    display: "flex",
                                    justifyContent: "space-between",
                                    marginTop: "3px",
                                  }}
                                >
                                  <span
                                    style={{
                                      fontSize: "0.65rem",
                                      color: "#22c55e",
                                    }}
                                  >
                                    ₹
                                    {scenario.stressedValue.toLocaleString(
                                      "en-IN",
                                      {
                                        maximumFractionDigits: 0,
                                      },
                                    )}
                                  </span>
                                  <span
                                    style={{
                                      fontSize: "0.65rem",
                                      color: "#94a3b8",
                                    }}
                                  >
                                    ₹
                                    {scenario.currentValue.toLocaleString(
                                      "en-IN",
                                      {
                                        maximumFractionDigits: 0,
                                      },
                                    )}
                                  </span>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })()}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default AnalyticsPage;
