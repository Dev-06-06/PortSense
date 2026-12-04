import { useEffect, useMemo, useState } from "react";
import api from "../axios/api";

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
};

const numberStyle = {
  fontFamily: "'JetBrains Mono', monospace",
  fontVariantNumeric: "tabular-nums",
  letterSpacing: "-0.02em",
};

const spinnerStyle = {
  width: "2rem",
  height: "2rem",
  borderRadius: "999px",
  border: "3px solid rgba(148, 163, 184, 0.35)",
  borderTopColor: "#16a34a",
};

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
        if (rowIndex === columnIndex) {
          return 1;
        }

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
      if (rowIndex === columnIndex) {
        return 1;
      }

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

const getCellVisual = (value, isDiagonal) => {
  if (isDiagonal) {
    return { background: "#f97316", color: "#111827" };
  }

  if (value > 0.7) {
    return { background: "#16a34a", color: "#f8fafc" };
  }

  if (value >= 0.3 && value <= 0.7) {
    return { background: "#4ade80", color: "#111827" };
  }

  if (value >= -0.3 && value <= 0.3) {
    return { background: "#334155", color: "#e2e8f0" };
  }

  if (value >= -0.7 && value < -0.3) {
    return { background: "#f87171", color: "#111827" };
  }

  return { background: "#dc2626", color: "#f8fafc" };
};

const getStrengthLabel = (value) => {
  const absValue = Math.abs(value);

  if (absValue < 0.3) {
    return "Weak";
  }

  if (absValue < 0.7) {
    return value >= 0 ? "Moderate Positive" : "Moderate Negative";
  }

  return value >= 0 ? "Strong Positive" : "Strong Negative";
};

const getPairBorderColor = (value) => {
  const absValue = Math.abs(value);

  if (absValue < 0.3) {
    return "#64748b";
  }

  return value >= 0 ? "#16a34a" : "#dc2626";
};

const CorrelationPage = () => {
  const [matrixData, setMatrixData] = useState({ tickers: [], matrix: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedPair, setSelectedPair] = useState(null);
  const [explanations, setExplanations] = useState({});
  const [loadingPair, setLoadingPair] = useState(null);
  const [matrixLimit, setMatrixLimit] = useState(6);
  const [hoveredCell, setHoveredCell] = useState({ row: null, col: null });

  useEffect(() => {
    document.title = "Correlation | PortSense";
  }, []);

  useEffect(() => {
    let isMounted = true;

    const fetchCorrelation = async () => {
      setLoading(true);
      setError("");

      try {
        const response = await api.get("/api/analytics/correlation");

        if (!isMounted) {
          return;
        }

        const normalized = normalizeCorrelationPayload(response?.data);
        setMatrixData(normalized);
      } catch {
        if (isMounted) {
          setError("Unable to load correlation analytics right now.");
          setMatrixData({ tickers: [], matrix: [] });
        }
      } finally {
        if (isMounted) {
          setLoading(false);
        }
      }
    };

    fetchCorrelation();

    return () => {
      isMounted = false;
    };
  }, []);

  const { spotlightPairs } = useMemo(() => {
    const pairs = [];
    const { tickers, matrix } = matrixData;

    for (let rowIndex = 0; rowIndex < tickers.length; rowIndex += 1) {
      for (
        let columnIndex = rowIndex + 1;
        columnIndex < tickers.length;
        columnIndex += 1
      ) {
        const value = toNumber(matrix?.[rowIndex]?.[columnIndex]);

        pairs.push({
          ticker1: tickers[rowIndex],
          ticker2: tickers[columnIndex],
          correlation: Number(value.toFixed(2)),
        });
      }
    }

    const byHighest = [...pairs].sort((a, b) => b.correlation - a.correlation);
    return {
      spotlightPairs: {
        highest: byHighest[0] || null,
        lowest: byHighest[byHighest.length - 1] || null,
      },
    };
  }, [matrixData]);

  const handleExplain = async (pair) => {
    const key = `${pair.ticker1}-${pair.ticker2}`;
    setSelectedPair(pair);

    if (explanations[key]) {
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
    } catch {
      setExplanations((prev) => ({
        ...prev,
        [key]: "Unable to load explanation.",
      }));
    } finally {
      setLoadingPair(null);
    }
  };

  const hasMatrix =
    matrixData.tickers.length > 0 && matrixData.matrix.length > 0;

  return (
    <div style={shellStyle}>
      <style>{`
        .top-pairs-grid {
          display: grid;
          gap: 0.5rem;
          grid-template-columns: 1fr;
        }

        .top-pair-card {
          width: 100%;
        }

        .correlation-section {
          padding: 1.25rem;
        }

        .correlation-title {
          font-size: 1.25rem;
        }

        .correlation-spin {
          animation: correlation-spin 0.9s linear infinite;
        }

        @keyframes correlation-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }

        @media (max-width: 360px) {
          .correlation-section {
            padding: 0.9rem !important;
          }

          .correlation-title {
            font-size: 1.12rem;
          }

          .top-pair-card {
            padding: 0.7rem 0.75rem !important;
            gap: 0.55rem !important;
          }
        }
      `}</style>

      <div style={containerStyle}>
        <section className="correlation-section" style={cardStyle}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "0.75rem",
              marginBottom: "0.65rem",
            }}
          >
            <h1
              className="correlation-title"
              style={{ margin: 0, color: "#f8fafc" }}
            >
              Correlation Heatmap
            </h1>

            {hasMatrix && (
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
                {[
                  { label: "Top 6", value: 6 },
                  { label: "Top 10", value: 10 },
                  { label: `All (${matrixData.tickers.length})`, value: 0 },
                ].map((opt) => {
                  const active = matrixLimit === opt.value;
                  return (
                    <button
                      key={opt.label}
                      type="button"
                      onClick={() => setMatrixLimit(opt.value)}
                      style={{
                        border: "none",
                        borderRadius: "6px",
                        padding: "4px 10px",
                        fontSize: "11.5px",
                        fontWeight: 500,
                        cursor: "pointer",
                        fontFamily: "inherit",
                        backgroundColor: active
                          ? "rgba(251,146,60,0.18)"
                          : "transparent",
                        color: active ? "#fdba74" : "#94a3b8",
                      }}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
          <p style={{ marginTop: 0, marginBottom: "0.85rem", color: "#94a3b8", fontSize: "0.9rem", lineHeight: 1.55 }}>
            Correlation measures how two stocks move relative to each other from{" "}
            <span style={{ ...numberStyle, color: "#f8fafc", fontWeight: 600 }}>-1.00</span> to{" "}
            <span style={{ ...numberStyle, color: "#f8fafc", fontWeight: 600 }}>+1.00</span> based on daily returns.
          </p>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
              gap: "0.65rem",
              marginBottom: "1.1rem",
            }}
          >
            <div
              style={{
                borderRadius: "0.75rem",
                border: "1px solid rgba(251, 113, 133, 0.25)",
                backgroundColor: "rgba(251, 113, 133, 0.06)",
                padding: "0.65rem 0.85rem",
              }}
            >
              <div style={{ ...numberStyle, fontSize: "0.8rem", fontWeight: 600, color: "#fda4af" }}>
                +0.70 to +1.00 · Strong Positive
              </div>
              <div style={{ fontSize: "0.76rem", color: "#cbd5e1", marginTop: "2px" }}>
                Stocks rise &amp; fall together — holding both adds concentration risk.
              </div>
            </div>
            <div
              style={{
                borderRadius: "0.75rem",
                border: "1px solid rgba(148, 163, 184, 0.22)",
                backgroundColor: "rgba(255, 255, 255, 0.03)",
                padding: "0.65rem 0.85rem",
              }}
            >
              <div style={{ ...numberStyle, fontSize: "0.8rem", fontWeight: 600, color: "#e2e8f0" }}>
                -0.30 to +0.30 · Low / Independent
              </div>
              <div style={{ fontSize: "0.76rem", color: "#cbd5e1", marginTop: "2px" }}>
                Stocks move independently — ideal for healthy diversification.
              </div>
            </div>
            <div
              style={{
                borderRadius: "0.75rem",
                border: "1px solid rgba(110, 231, 183, 0.25)",
                backgroundColor: "rgba(110, 231, 183, 0.06)",
                padding: "0.65rem 0.85rem",
              }}
            >
              <div style={{ ...numberStyle, fontSize: "0.8rem", fontWeight: 600, color: "#6ee7b7" }}>
                -1.00 to -0.30 · Negative / Hedge
              </div>
              <div style={{ fontSize: "0.76rem", color: "#cbd5e1", marginTop: "2px" }}>
                Move in opposite directions — helps cushion market drawdowns.
              </div>
            </div>
          </div>

          {loading ? (
            <div
              style={{
                minHeight: "260px",
                display: "grid",
                placeItems: "center",
              }}
            >
              <div
                className="correlation-spin"
                style={spinnerStyle}
                aria-label="Loading correlation analytics"
              />
            </div>
          ) : error ? (
            <p style={{ margin: 0, color: "#fca5a5" }}>{error}</p>
          ) : !hasMatrix ? (
            <p style={{ margin: 0, color: "#94a3b8" }}>
              No correlation matrix data available yet.
            </p>
          ) : (
            (() => {
              const visibleTickers =
                matrixLimit > 0
                  ? matrixData.tickers.slice(0, matrixLimit)
                  : matrixData.tickers;

              return (
                <>
                  {/* Spotlight Summary Cards */}
                  {(spotlightPairs.highest || spotlightPairs.lowest) && (
                    <div
                      className="grid grid-cols-1 gap-3 sm:grid-cols-2"
                      style={{ marginBottom: "1rem" }}
                    >
                      {spotlightPairs.highest && (
                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => handleExplain(spotlightPairs.highest)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              handleExplain(spotlightPairs.highest);
                            }
                          }}
                          title="Click for AI explanation"
                          style={{
                            borderRadius: "0.75rem",
                            border: "1px solid rgba(251,113,133,0.25)",
                            backgroundColor: "rgba(0,0,0,0.28)",
                            padding: "0.75rem 1rem",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: "0.75rem",
                            cursor: "pointer",
                          }}
                        >
                          <div>
                            <div style={{ fontSize: "10.5px", textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>
                              Highest Correlation (Concentration) · Click to Explain
                            </div>
                            <div style={{ ...numberStyle, fontSize: "0.95rem", fontWeight: 600, color: "#f8fafc", marginTop: "3px" }}>
                              {spotlightPairs.highest.ticker1} ↔ {spotlightPairs.highest.ticker2}
                            </div>
                          </div>
                          <span style={{ ...numberStyle, fontSize: "1.1rem", fontWeight: 600, color: "#fda4af" }}>
                            {spotlightPairs.highest.correlation.toFixed(2)}
                          </span>
                        </div>
                      )}

                      {spotlightPairs.lowest && (
                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => handleExplain(spotlightPairs.lowest)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              handleExplain(spotlightPairs.lowest);
                            }
                          }}
                          title="Click for AI explanation"
                          style={{
                            borderRadius: "0.75rem",
                            border: "1px solid rgba(110,231,183,0.25)",
                            backgroundColor: "rgba(0,0,0,0.28)",
                            padding: "0.75rem 1rem",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: "0.75rem",
                            cursor: "pointer",
                          }}
                        >
                          <div>
                            <div style={{ fontSize: "10.5px", textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>
                              Best Diversifier (Lowest Pair) · Click to Explain
                            </div>
                            <div style={{ ...numberStyle, fontSize: "0.95rem", fontWeight: 600, color: "#f8fafc", marginTop: "3px" }}>
                              {spotlightPairs.lowest.ticker1} ↔ {spotlightPairs.lowest.ticker2}
                            </div>
                          </div>
                          <span style={{ ...numberStyle, fontSize: "1.1rem", fontWeight: 600, color: "#6ee7b7" }}>
                            {spotlightPairs.lowest.correlation.toFixed(2)}
                          </span>
                        </div>
                      )}
                    </div>
                  )}

                  <div
                    style={{ overflowX: "auto", paddingBottom: "0.25rem" }}
                    onMouseLeave={() => setHoveredCell({ row: null, col: null })}
                  >
                    <table
                      style={{
                        borderCollapse: "separate",
                        borderSpacing: "4px",
                        width: "max-content",
                      }}
                    >
                      <thead>
                        <tr>
                          <th
                            style={{
                              position: "sticky",
                              left: 0,
                              zIndex: 2,
                              backgroundColor: "#0a0e1a",
                              minWidth: "90px",
                              padding: "0.4rem 0.5rem",
                              color: "#94a3b8",
                              textAlign: "left",
                              fontSize: "11px",
                              textTransform: "uppercase",
                              letterSpacing: "0.06em",
                              fontWeight: 600,
                            }}
                          >
                            Ticker
                          </th>
                          {visibleTickers.map((ticker, colIdx) => (
                            <th
                              key={`header-${ticker}`}
                              style={{
                                minWidth: "48px",
                                width: "48px",
                                padding: "0.35rem 0.2rem",
                                color:
                                  hoveredCell.col === colIdx
                                    ? "#fdba74"
                                    : "#cbd5e1",
                                textAlign: "center",
                                fontSize: "11px",
                                fontWeight: 600,
                                ...numberStyle,
                              }}
                            >
                              {ticker}
                            </th>
                          ))}
                        </tr>
                      </thead>

                      <tbody>
                        {visibleTickers.map((rowTicker, rowIndex) => (
                          <tr key={`row-${rowTicker}`}>
                            <th
                              style={{
                                position: "sticky",
                                left: 0,
                                zIndex: 1,
                                backgroundColor: "#0a0e1a",
                                minWidth: "90px",
                                padding: "0.4rem 0.5rem",
                                color:
                                  hoveredCell.row === rowIndex
                                    ? "#fdba74"
                                    : "#cbd5e1",
                                textAlign: "left",
                                fontSize: "12px",
                                fontWeight: 600,
                                ...numberStyle,
                              }}
                            >
                              {rowTicker}
                            </th>

                            {visibleTickers.map((columnTicker, columnIndex) => {
                              const isDiagonal = rowIndex === columnIndex;
                              const value = isDiagonal
                                ? 1
                                : toNumber(
                                    matrixData.matrix?.[rowIndex]?.[columnIndex],
                                  );
                              const visual = getCellVisual(value, isDiagonal);
                              const isHighlighted =
                                hoveredCell.row === rowIndex ||
                                hoveredCell.col === columnIndex;

                              return (
                                <td
                                  key={`cell-${rowTicker}-${columnTicker}`}
                                  role={!isDiagonal ? "button" : undefined}
                                  tabIndex={!isDiagonal ? 0 : undefined}
                                  aria-label={
                                    isDiagonal
                                      ? undefined
                                      : `Explain correlation between ${rowTicker} and ${columnTicker}: ${value.toFixed(2)}`
                                  }
                                  onClick={() => {
                                    if (!isDiagonal) {
                                      handleExplain({
                                        ticker1: rowTicker,
                                        ticker2: columnTicker,
                                        correlation: Number(value.toFixed(2)),
                                      });
                                    }
                                  }}
                                  onKeyDown={(e) => {
                                    if (!isDiagonal && (e.key === "Enter" || e.key === " ")) {
                                      e.preventDefault();
                                      handleExplain({
                                        ticker1: rowTicker,
                                        ticker2: columnTicker,
                                        correlation: Number(value.toFixed(2)),
                                      });
                                    }
                                  }}
                                  onMouseEnter={() =>
                                    setHoveredCell({
                                      row: rowIndex,
                                      col: columnIndex,
                                    })
                                  }
                                  title={
                                    isDiagonal
                                      ? rowTicker
                                      : `Click to explain ${rowTicker} ↔ ${columnTicker} (${value.toFixed(2)})`
                                  }
                                  style={{
                                    minWidth: "48px",
                                    width: "48px",
                                    height: "44px",
                                    padding: "0.2rem",
                                    textAlign: "center",
                                    verticalAlign: "middle",
                                    borderRadius: "0.45rem",
                                    backgroundColor: visual.background,
                                    color: visual.color,
                                    fontSize: "0.84rem",
                                    fontWeight: 600,
                                    cursor: isDiagonal ? "default" : "pointer",
                                    outline: isHighlighted
                                      ? "1px solid rgba(251,146,60,0.45)"
                                      : "none",
                                    transition: "outline 0.1s ease",
                                    ...numberStyle,
                                  }}
                                >
                                  {value.toFixed(2)}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Inline AI Pair Explainer */}
                  {selectedPair ? (
                    (() => {
                      const key = `${selectedPair.ticker1}-${selectedPair.ticker2}`;
                      const isLoading = loadingPair === key;
                      const explanation = explanations[key];
                      return (
                        <div
                          style={{
                            marginTop: "1rem",
                            borderRadius: "0.85rem",
                            border: "1px solid rgba(251,146,60,0.3)",
                            backgroundColor: "rgba(0,0,0,0.35)",
                            padding: "0.95rem 1.1rem",
                          }}
                        >
                          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.75rem", marginBottom: "0.45rem" }}>
                            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
                              <span style={{ ...numberStyle, fontSize: "0.95rem", fontWeight: 600, color: "#f8fafc" }}>
                                {selectedPair.ticker1} ↔ {selectedPair.ticker2}
                              </span>
                              <span style={{ ...numberStyle, fontSize: "0.85rem", fontWeight: 600, color: "#fdba74" }}>
                                {selectedPair.correlation.toFixed(2)}
                              </span>
                              <span style={{ fontSize: "0.76rem", color: "#94a3b8" }}>
                                · {getStrengthLabel(selectedPair.correlation)}
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => setSelectedPair(null)}
                              style={{
                                background: "transparent",
                                border: "none",
                                color: "#94a3b8",
                                cursor: "pointer",
                                fontSize: "0.85rem",
                                padding: "2px 6px",
                              }}
                              aria-label="Close explanation"
                            >
                              ✕
                            </button>
                          </div>
                          <p style={{ margin: 0, color: "#cbd5e1", fontSize: "0.86rem", lineHeight: 1.6 }}>
                            {isLoading
                              ? "Analyzing pair correlation with PortSense AI..."
                              : explanation}
                          </p>
                        </div>
                      );
                    })()
                  ) : (
                    <p style={{ margin: "0.85rem 0 0", fontSize: "0.78rem", color: "#94a3b8" }}>
                      Tip: Click any cell in the heatmap or a spotlight card above to get an AI explanation for that stock pair.
                    </p>
                  )}
                </>
              );
            })()
          )}
        </section>
      </div>
    </div>
  );
};

export default CorrelationPage;
