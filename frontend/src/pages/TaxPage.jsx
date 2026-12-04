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

const FILTERS = ["All", "LTCG", "STCG", "FD Interest"];
const LTCG_EXEMPTION = 125000;

const HOLDING_TYPE_VARIANTS = {
  LTCG: "LTCG",
  STCG: "STCG",
  MF_LTCG: "MF LTCG",
  MF_STCG: "MF STCG",
  FD_INTEREST: "FD Interest",
};

const FILTER_HOLDING_TYPE_MAP = {
  All: [
    HOLDING_TYPE_VARIANTS.LTCG,
    HOLDING_TYPE_VARIANTS.STCG,
    HOLDING_TYPE_VARIANTS.MF_LTCG,
    HOLDING_TYPE_VARIANTS.MF_STCG,
    HOLDING_TYPE_VARIANTS.FD_INTEREST,
  ],
  LTCG: [HOLDING_TYPE_VARIANTS.LTCG, HOLDING_TYPE_VARIANTS.MF_LTCG],
  STCG: [HOLDING_TYPE_VARIANTS.STCG, HOLDING_TYPE_VARIANTS.MF_STCG],
  "FD Interest": [HOLDING_TYPE_VARIANTS.FD_INTEREST],
};

const HOLDING_TYPE_BADGE_MAP = {
  [HOLDING_TYPE_VARIANTS.LTCG]: {
    label: HOLDING_TYPE_VARIANTS.LTCG,
    color: "#22c55e",
    background: "rgba(34,197,94,0.12)",
  },
  [HOLDING_TYPE_VARIANTS.MF_LTCG]: {
    label: HOLDING_TYPE_VARIANTS.MF_LTCG,
    color: "#22c55e",
    background: "rgba(34,197,94,0.12)",
  },
  [HOLDING_TYPE_VARIANTS.STCG]: {
    label: HOLDING_TYPE_VARIANTS.STCG,
    color: "#f59e0b",
    background: "rgba(245,158,11,0.12)",
  },
  [HOLDING_TYPE_VARIANTS.MF_STCG]: {
    label: HOLDING_TYPE_VARIANTS.MF_STCG,
    color: "#f59e0b",
    background: "rgba(245,158,11,0.12)",
  },
  [HOLDING_TYPE_VARIANTS.FD_INTEREST]: {
    label: HOLDING_TYPE_VARIANTS.FD_INTEREST,
    color: "#38bdf8",
    background: "rgba(56,189,248,0.12)",
  },
};

const formatCurrency = (value, digits = 2) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(value) || 0);

const formatPercent = (value) => {
  const num = Number(value) || 0;
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(2)}%`;
};

const toneForSignedValue = (value) =>
  (Number(value) || 0) >= 0 ? "#22c55e" : "#ef4444";

const TaxPage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeFilter, setActiveFilter] = useState("All");
  const [showAllTax, setShowAllTax] = useState(false);

  useEffect(() => {
    document.title = "Tax & Inflation-Adjusted Returns | PortSense";
  }, []);

  useEffect(() => {
    let mounted = true;

    const fetchTaxSummary = async () => {
      setLoading(true);
      setError("");

      try {
        const response = await api.get("/api/tax/summary");
        if (mounted) {
          setData(response?.data || null);
        }
      } catch {
        if (mounted) {
          setError("Unable to load tax summary right now. Please try again.");
          setData(null);
        }
      } finally {
        if (mounted) {
          setLoading(false);
        }
      }
    };

    fetchTaxSummary();

    return () => {
      mounted = false;
    };
  }, []);

  const summary = data?.summary || {
    totalAbsoluteGain: 0,
    totalEstimatedTax: 0,
    totalLTCGGain: 0,
    totalSTCGGain: 0,
    ltcgExemptionUsed: 0,
    netAfterTax: 0,
    inflationRate: 5.5,
  };

  const holdings = Array.isArray(data?.holdings) ? data.holdings : [];

  const filteredHoldings = useMemo(() => {
    if (activeFilter === "All") {
      return holdings;
    }
    const allowedTypes = FILTER_HOLDING_TYPE_MAP[activeFilter] || [];
    return holdings.filter((item) =>
      allowedTypes.includes(String(item?.holdingType || "").trim()),
    );
  }, [activeFilter, holdings]);

  const ltcgTax = useMemo(
    () =>
      holdings
        .filter(
          (item) =>
            item?.holdingType === HOLDING_TYPE_VARIANTS.LTCG ||
            item?.holdingType === HOLDING_TYPE_VARIANTS.MF_LTCG,
        )
        .reduce((acc, item) => acc + (Number(item?.estimatedTax) || 0), 0),
    [holdings],
  );

  const stcgTax = useMemo(
    () =>
      holdings
        .filter(
          (item) =>
            item?.holdingType === HOLDING_TYPE_VARIANTS.STCG ||
            item?.holdingType === HOLDING_TYPE_VARIANTS.MF_STCG,
        )
        .reduce((acc, item) => acc + (Number(item?.estimatedTax) || 0), 0),
    [holdings],
  );

  const inflationRate = Number(summary.inflationRate) || 5.5;
  const presentValue = 100000;
  const futureRealValue = presentValue / (1 + inflationRate / 100) ** 10;
  const purchasingPowerLoss = presentValue - futureRealValue;

  const exemptionUsed = Number(summary.ltcgExemptionUsed) || 0;
  const totalEstimatedTax = Number(summary.totalEstimatedTax) || 0;
  const totalLTCGGain = Number(summary.totalLTCGGain) || 0;
  const showLTCGExemptionBanner =
    totalEstimatedTax === 0 &&
    totalLTCGGain > 0 &&
    exemptionUsed >= totalLTCGGain;
  const exemptionProgress = Math.max(
    0,
    Math.min(100, (exemptionUsed / LTCG_EXEMPTION) * 100),
  );

  return (
    <div style={shellStyle}>
      <style>{`
        .tax-summary-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 0.75rem;
        }

        .tax-breakdown-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 0.75rem;
        }

        .tax-table-wrap {
          overflow-x: auto;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 0.9rem;
        }

        .tax-table {
          width: 100%;
          min-width: 860px;
          border-collapse: collapse;
        }

        .tax-table thead th {
          font-size: 0.73rem;
          color: #94a3b8;
          font-weight: 700;
          text-align: left;
          padding: 0.7rem 0.75rem;
          background: rgba(30, 41, 59, 0.65);
          border-bottom: 1px solid rgba(255, 255, 255, 0.08);
          letter-spacing: 0.03em;
          text-transform: uppercase;
        }

        .tax-table tbody td {
          padding: 0.7rem 0.75rem;
          border-bottom: 1px solid rgba(255, 255, 255, 0.06);
          font-size: 0.82rem;
          color: #e2e8f0;
          vertical-align: top;
        }

        .tax-table tbody tr:last-child td {
          border-bottom: none;
        }

        .tax-table tbody tr:hover {
          background: rgba(148, 163, 184, 0.08);
        }

        @media (max-width: 760px) {
          .tax-summary-grid,
          .tax-breakdown-grid {
            grid-template-columns: 1fr;
          }
        }

        @media (max-width: 390px) {
          .tax-table thead { display: none; }
          .tax-table tbody tr {
            display: block;
            padding: 0.85rem 0.75rem;
            border-bottom: 1px solid rgba(255,255,255,0.06);
            background: transparent;
          }
          .tax-table tbody tr:hover {
            background: rgba(148,163,184,0.05);
          }
          .tax-table tbody td {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            padding: 0.2rem 0;
            border: none;
            font-size: 0.82rem;
          }
          .tax-table tbody td::before {
            content: attr(data-label);
            color: #64748b;
            font-size: 0.7rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            min-width: 90px;
            flex-shrink: 0;
          }
          .tax-table-wrap {
            border-radius: 0.75rem;
          }
        }

        @media (max-width: 390px) {
          .tax-summary-grid { grid-template-columns: 1fr !important; }
          .tax-breakdown-grid { grid-template-columns: 1fr !important; }
        }
      `}</style>

      <div style={containerStyle}>
        <header
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: "0.75rem",
          }}
        >
          <div style={{ display: "grid", gap: "0.45rem" }}>
            <h1
              style={{
                margin: 0,
                fontSize: "1.45rem",
                fontWeight: 600,
                color: "#f8fafc",
                letterSpacing: "-0.02em",
              }}
            >
              Tax &amp; Inflation-Adjusted Returns
            </h1>
            <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem" }}>
              Estimated FY tax liability, ₹1.25L LTCG exemption tracking, and real inflation-adjusted returns.
            </p>
            <div
              style={{
                width: "fit-content",
                background: "rgba(251,191,36,0.1)",
                border: "1px solid rgba(251,191,36,0.22)",
                color: "#fcd34d",
                borderRadius: 999,
                padding: "3px 11px",
                fontSize: 11,
                fontWeight: 500,
              }}
            >
              ⚠ Indicative only — consult a tax advisor
            </div>
          </div>
        </header>

        {loading ? (
          <section style={{ ...cardStyle, padding: "1rem" }}>
            <p style={{ margin: 0, color: "#94a3b8" }}>
              Loading tax summary...
            </p>
          </section>
        ) : error ? (
          <section
            role="alert"
            style={{
              ...cardStyle,
              padding: "1rem",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "0.75rem",
              flexWrap: "wrap",
            }}
          >
            <p style={{ margin: 0, color: "#fca5a5" }}>{error}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="ps-btn-primary"
              style={{ padding: "0.4rem 0.9rem", fontSize: "0.8rem" }}
            >
              Retry
            </button>
          </section>
        ) : (
          <>
            <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <article style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: "11px", textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Total Gain
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "8px 0 0",
                    fontSize: "22px",
                    fontWeight: 600,
                    color: (Number(summary.totalAbsoluteGain) || 0) >= 0 ? "#6ee7b7" : "#fb7185",
                  }}
                >
                  {formatCurrency(summary.totalAbsoluteGain)}
                </p>
                <p style={{ margin: "6px 0 0", fontSize: "12px", color: "#94a3b8" }}>
                  Across all holdings
                </p>
              </article>

              <article style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: "11px", textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Estimated Tax
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "8px 0 0",
                    fontSize: "22px",
                    fontWeight: 600,
                    color: totalEstimatedTax > 0 ? "#fdba74" : "#6ee7b7",
                  }}
                >
                  {formatCurrency(summary.totalEstimatedTax)}
                </p>
                <p style={{ margin: "6px 0 0", fontSize: "12px", color: "#94a3b8" }}>
                  {showLTCGExemptionBanner
                    ? "Within ₹1.25L LTCG limit"
                    : "Indicative FY liability"}
                </p>
              </article>

              <article style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: "11px", textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  Net After Tax
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "8px 0 0",
                    fontSize: "22px",
                    fontWeight: 600,
                    color: (Number(summary.netAfterTax) || 0) >= 0 ? "#6ee7b7" : "#fb7185",
                  }}
                >
                  {formatCurrency(summary.netAfterTax)}
                </p>
                <p style={{ margin: "6px 0 0", fontSize: "12px", color: "#94a3b8" }}>
                  Post-tax net gain
                </p>
              </article>

              <article style={{ ...cardStyle, padding: "1rem 1.1rem" }}>
                <p style={{ margin: 0, fontSize: "11px", textTransform: "uppercase", letterSpacing: "0.08em", color: "#94a3b8", fontWeight: 500 }}>
                  LTCG Exemption Used
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "8px 0 0",
                    color: "#f8fafc",
                    fontWeight: 600,
                    fontSize: "15px",
                  }}
                >
                  {formatCurrency(exemptionUsed, 0)}{" "}
                  <span style={{ color: "#94a3b8", fontSize: "12px", fontWeight: 400 }}>
                    / ₹1,25,000
                  </span>
                </p>
                <div
                  style={{
                    marginTop: "10px",
                    width: "100%",
                    height: "7px",
                    borderRadius: "999px",
                    background: "rgba(255, 255, 255, 0.06)",
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${exemptionProgress}%`,
                      height: "100%",
                      borderRadius: "999px",
                      background: "linear-gradient(90deg, #f59e0b, #fb923c)",
                    }}
                  />
                </div>
              </article>
            </section>

            <section className="tax-breakdown-grid">
              <article
                style={{
                  ...cardStyle,
                  padding: "0.95rem",
                  borderLeft: "4px solid #22c55e",
                }}
              >
                <p style={{ margin: 0, color: "#cbd5e1", fontSize: "0.8rem" }}>
                  Long Term (&gt;1yr) @ 12.5%
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.35rem 0 0",
                    fontSize: "1.3rem",
                    color: "#22c55e",
                    fontWeight: 700,
                  }}
                >
                  {formatCurrency(summary.totalLTCGGain)}
                </p>
                <p
                  style={{
                    margin: "0.2rem 0 0",
                    color: "#94a3b8",
                    fontSize: "0.82rem",
                  }}
                >
                  Tax:{" "}
                  <span style={{ color: "#f8fafc", fontWeight: 700 }}>
                    {formatCurrency(ltcgTax)}
                  </span>
                </p>
              </article>

              <article
                style={{
                  ...cardStyle,
                  padding: "0.95rem",
                  borderLeft: "4px solid #f59e0b",
                }}
              >
                <p style={{ margin: 0, color: "#cbd5e1", fontSize: "0.8rem" }}>
                  Short Term (&lt;1yr) @ 20%
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.35rem 0 0",
                    fontSize: "1.3rem",
                    color: "#f59e0b",
                    fontWeight: 700,
                  }}
                >
                  {formatCurrency(summary.totalSTCGGain)}
                </p>
                <p
                  style={{
                    margin: "0.2rem 0 0",
                    color: "#94a3b8",
                    fontSize: "0.82rem",
                  }}
                >
                  Tax:{" "}
                  <span style={{ color: "#f8fafc", fontWeight: 700 }}>
                    {formatCurrency(stcgTax)}
                  </span>
                </p>
              </article>
            </section>

            <section
              style={{
                ...cardStyle,
                padding: "0.9rem 1rem",
                display: "grid",
                gap: "0.45rem",
              }}
            >
              <p
                style={{
                  margin: 0,
                  color: "#f8fafc",
                  fontSize: "0.86rem",
                  fontWeight: 700,
                }}
              >
                Why you pay (or don&apos;t pay) tax
              </p>
              <p
                style={{
                  margin: 0,
                  color: "#94a3b8",
                  fontSize: "0.8rem",
                  lineHeight: 1.55,
                }}
              >
                <strong style={{ color: "#22c55e" }}>Long-Term (&gt;1 yr):</strong>{" "}
                First ₹1.25L of total LTCG gains in a year is tax-free; gains above ₹1.25L are taxed at 12.5%.{" "}
                <strong style={{ color: "#f59e0b" }}>Short-Term (&lt;1 yr):</strong>{" "}
                Taxed at 20% only on profitable holdings — holdings at a loss or zero gain owe ₹0 tax.{" "}
                <strong style={{ color: "#38bdf8" }}>FD Interest:</strong>{" "}
                Taxed at your income slab rate.
              </p>
            </section>

            <section
              style={{
                ...cardStyle,
                padding: "0.95rem",
                display: "grid",
                gap: "0.8rem",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.75rem",
                  flexWrap: "wrap",
                }}
              >
                <h2
                  style={{ margin: 0, color: "#f8fafc", fontSize: "1.05rem" }}
                >
                  Holdings Tax View
                </h2>
                <div
                  style={{
                    display: "inline-flex",
                    gap: "2px",
                    padding: "3px",
                    borderRadius: "10px",
                    border: "1px solid rgba(255, 255, 255, 0.1)",
                    background: "rgba(0, 0, 0, 0.3)",
                  }}
                >
                  {FILTERS.map((filter) => {
                    const active = activeFilter === filter;
                    return (
                      <button
                        key={filter}
                        type="button"
                        onClick={() => {
                          setActiveFilter(filter);
                          setShowAllTax(false);
                        }}
                        style={{
                          border: active
                            ? "1px solid rgba(251, 146, 60, 0.4)"
                            : "1px solid transparent",
                          borderRadius: "7px",
                          padding: "0.35rem 0.75rem",
                          fontSize: "0.75rem",
                          cursor: "pointer",
                          fontWeight: 500,
                          fontFamily: "inherit",
                          color: active ? "#fdba74" : "#94a3b8",
                          background: active
                            ? "rgba(251, 146, 60, 0.16)"
                            : "transparent",
                        }}
                      >
                        {filter}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="tax-table-wrap">
                <table className="tax-table">
                  <thead>
                    <tr>
                      <th>Ticker</th>
                      <th>Held</th>
                      <th>Type</th>
                      <th>Nominal Return</th>
                      <th>Inflation-Adjusted Return</th>
                      <th>Est. Tax</th>
                      <th>Days to LTCG</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredHoldings.length === 0 ? (
                      <tr>
                        <td
                          data-label="Ticker"
                          colSpan={7}
                          style={{ color: "#94a3b8", textAlign: "center" }}
                        >
                          No holdings for this filter.
                        </td>
                      </tr>
                    ) : (
                      (showAllTax
                        ? filteredHoldings
                        : filteredHoldings.slice(0, 6)
                      ).map((item) => {
                        const nominalReturn =
                          Number(item?.nominalReturnPct) || 0;
                        const realReturn = Number(item?.realReturnPct) || 0;
                        const estimatedTax = Number(item?.estimatedTax) || 0;
                        const holdingType = String(
                          item?.holdingType || "",
                        ).trim();
                        const showLTCGExemptionLabel =
                          estimatedTax === 0 && item?.isLTCG === true;
                        const badge = HOLDING_TYPE_BADGE_MAP[holdingType] || {
                          label: holdingType || "Unknown",
                          color: "#94a3b8",
                          background: "rgba(148,163,184,0.16)",
                        };
                        const daysToLTCG = Number(item?.daysToLTCG) || 0;

                        let ltcgLabel = (
                          <span style={{ color: "#94a3b8", fontWeight: 700 }}>
                            {daysToLTCG} days
                          </span>
                        );

                        if (
                          holdingType === HOLDING_TYPE_VARIANTS.LTCG ||
                          holdingType === HOLDING_TYPE_VARIANTS.MF_LTCG
                        ) {
                          ltcgLabel = (
                            <span style={{ color: "#22c55e", fontWeight: 700 }}>
                              ✓ LTCG
                            </span>
                          );
                        } else if (
                          holdingType === HOLDING_TYPE_VARIANTS.STCG ||
                          holdingType === HOLDING_TYPE_VARIANTS.MF_STCG
                        ) {
                          if (daysToLTCG < 30) {
                            ltcgLabel = (
                              <span
                                style={{ color: "#f59e0b", fontWeight: 700 }}
                              >
                                {daysToLTCG} days
                              </span>
                            );
                          }
                        } else if (
                          holdingType === HOLDING_TYPE_VARIANTS.FD_INTEREST
                        ) {
                          ltcgLabel = (
                            <span style={{ color: "#38bdf8", fontWeight: 700 }}>
                              Not applicable
                            </span>
                          );
                        }

                        return (
                          <tr key={`${item.ticker}-${item.buyDate || "na"}`}>
                            <td data-label="Ticker">
                              <div
                                style={{
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "6px",
                                }}
                              >
                                {item?.assetType === "mutual_fund" && (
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
                                )}
                                {item?.assetType === "fd" && (
                                  <span
                                    style={{
                                      fontSize: "9px",
                                      fontWeight: 700,
                                      background: "rgba(16,185,129,0.2)",
                                      color: "#34d399",
                                      borderRadius: "10px",
                                      padding: "1px 6px",
                                    }}
                                  >
                                    FD
                                  </span>
                                )}
                                <span
                                  style={{ ...numberStyle, color: "#f8fafc", fontWeight: 600 }}
                                >
                                  {(() => {
                                    const label = String(
                                      item?.displayName || item?.ticker || "-",
                                    ).replace(/\.NS$/i, "");
                                    return label.length > 30
                                      ? label.substring(0, 30) + "..."
                                      : label;
                                  })()}
                                </span>
                              </div>
                            </td>
                            <td data-label="Held">
                              {Number(item?.holdingDays) || 0} days
                            </td>
                            <td data-label="Type">
                              <span
                                style={{
                                  display: "inline-block",
                                  padding: "3px 9px",
                                  borderRadius: "999px",
                                  fontSize: "0.72rem",
                                  fontWeight: 700,
                                  color: badge.color,
                                  background: badge.background,
                                }}
                              >
                                {badge.label}
                              </span>
                            </td>
                            <td
                              data-label="Nominal"
                              style={{
                                color: toneForSignedValue(nominalReturn),
                                fontWeight: 700,
                              }}
                            >
                              {formatPercent(nominalReturn)}
                            </td>
                            <td data-label="Inflation-Adj">
                              <span style={{ color: "#94a3b8" }}>
                                Nominal:{" "}
                                <span
                                  style={{
                                    color: toneForSignedValue(nominalReturn),
                                  }}
                                >
                                  {formatPercent(nominalReturn)}
                                </span>
                              </span>
                              <br />
                              <span
                                style={{
                                  color: toneForSignedValue(realReturn),
                                  fontWeight: 700,
                                }}
                              >
                                Inflation-Adj: {formatPercent(realReturn)}
                              </span>
                            </td>
                            <td
                              data-label="Tax"
                              style={{ color: "#fb7185", fontWeight: 700 }}
                            >
                              {showLTCGExemptionLabel ? (
                                <div>
                                  <div style={{ color: "#22c55e" }}>₹0.00</div>
                                  <div
                                    style={{
                                      color: "#94a3b8",
                                      fontSize: "0.72rem",
                                      fontWeight: 500,
                                    }}
                                  >
                                    Within ₹1.25L LTCG exemption
                                  </div>
                                </div>
                              ) : item?.taxNote ? (
                                <span
                                  style={{
                                    color: "#f59e0b",
                                    fontSize: "0.75rem",
                                  }}
                                >
                                  {item.taxNote}
                                </span>
                              ) : estimatedTax === 0 ? (
                                <div>
                                  <div style={{ color: "#94a3b8" }}>
                                    {formatCurrency(0)}
                                  </div>
                                  <div
                                    style={{
                                      color: "#64748b",
                                      fontSize: "0.72rem",
                                      fontWeight: 500,
                                    }}
                                  >
                                    {nominalReturn <= 0
                                      ? "No tax — capital loss / no gain"
                                      : "No taxable gain"}
                                  </div>
                                </div>
                              ) : (
                                <div>
                                  <div>{formatCurrency(estimatedTax)}</div>
                                  <div
                                    style={{
                                      color: "#94a3b8",
                                      fontSize: "0.72rem",
                                      fontWeight: 500,
                                    }}
                                  >
                                    {item?.isLTCG
                                      ? "12.5% LTCG above ₹1.25L"
                                      : "20% STCG on short-term gain"}
                                  </div>
                                </div>
                              )}
                            </td>
                            <td data-label="To LTCG">{ltcgLabel}</td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
                {filteredHoldings.length > 6 && (
                  <div style={{ display: "flex", justifyContent: "center", paddingTop: "0.85rem" }}>
                    <button
                      type="button"
                      onClick={() => setShowAllTax((v) => !v)}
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
                      {showAllTax
                        ? "Show less ↑"
                        : `Show all ${filteredHoldings.length} holdings ↓`}
                    </button>
                  </div>
                )}
              </div>
            </section>

            <section
              style={{
                ...cardStyle,
                padding: "1rem",
                display: "grid",
                gap: "0.45rem",
              }}
            >
              <h2 style={{ margin: 0, color: "#f8fafc", fontSize: "1.02rem" }}>
                Inflation Impact
              </h2>
              <p
                style={{
                  margin: 0,
                  color: "#cbd5e1",
                  fontSize: "0.9rem",
                  lineHeight: 1.6,
                }}
              >
                At {inflationRate.toFixed(1)}% annual CPI inflation, ₹1 lakh
                today will be worth {formatCurrency(futureRealValue, 0)} in 10
                years in real terms.
              </p>
              <p
                style={{
                  margin: 0,
                  color: "#f59e0b",
                  fontSize: "0.88rem",
                  fontWeight: 700,
                }}
              >
                {formatCurrency(purchasingPowerLoss, 0)} of purchasing power
                lost to inflation
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  );
};

export default TaxPage;
