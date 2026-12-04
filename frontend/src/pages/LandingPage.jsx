import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  FileSearch,
  Landmark,
  Layers,
  Newspaper,
  PieChart,
  Receipt,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Zap,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import TopNav from "../components/TopNav";
import api from "../axios/api";

const STATS = [
  { value: "Multi-Agent", label: "LangGraph + Hybrid RAG" },
  { value: "3 Assets", label: "Stocks · MF · FD" },
  { value: "8+", label: "Analytics Workspaces" },
  { value: "Live", label: "NSE Data & Citations" },
];

const SUITE_FEATURES = [
  {
    icon: Sparkles,
    accent: "#fb923c",
    tag: "Star Feature",
    title: "PortSense AI Centre",
    description:
      "Multi-Agent LangGraph workstation powered by Groq & Gemini with smooth SSE streaming, direct-run workflows, Evidence Inspector, and Document Vault.",
  },
  {
    icon: BarChart3,
    accent: "#38bdf8",
    tag: "Overview",
    title: "Live Multi-Asset Dashboard",
    description:
      "Real-time P&L, day change tracking, and 30-day sparklines across NSE stocks, mutual funds, and fixed deposits in one unified view.",
  },
  {
    icon: PieChart,
    accent: "#a78bfa",
    tag: "Analytics",
    title: "Sector Risk & AI Rebalancing",
    description:
      "Portfolio beta, diversification score, sector concentration alerts, and Gemini-powered rebalancing guidance with concrete rupee amounts.",
  },
  {
    icon: Activity,
    accent: "#f472b6",
    tag: "Stress & Matrix",
    title: "Correlation & Stress Testing",
    description:
      "Pairwise stock correlation heatmap plus 6 market crash presets and custom shock simulations showing exact rupee impact.",
  },
  {
    icon: Receipt,
    accent: "#4ade80",
    tag: "Tax & Real Return",
    title: "LTCG / STCG & Real Returns",
    description:
      "Horizontal tax KPIs, ₹1.25L LTCG exemption tracking, FD slab rate estimation, and inflation-adjusted real returns per holding.",
  },
  {
    icon: TrendingUp,
    accent: "#fbbf24",
    tag: "Benchmark",
    title: "Nifty 50 XIRR Comparison",
    description:
      "True XIRR-based portfolio curve vs Nifty 50 across your holding period—including Mutual Funds and Fixed Deposits.",
  },
  {
    icon: Newspaper,
    accent: "#38bdf8",
    tag: "Sentiment",
    title: "Market News & AI Sentiment",
    description:
      "Multi-category Indian market feed with AI-classified stock sentiment, confidence scoring, and noise filtering.",
  },
  {
    icon: FileSearch,
    accent: "#4ade80",
    tag: "Hybrid RAG",
    title: "Document Vault & PDF Preview",
    description:
      "Upload & rename annual reports or transcripts (.pdf, .txt), preview PDFs inline, scope chats by ticker, and inspect page-level citations.",
  },
  {
    icon: ShieldCheck,
    accent: "#94a3b8",
    tag: "Security",
    title: "Encrypted Auth & Data Vault",
    description:
      "Secure encryption at rest & in transit, HttpOnly cookie sessions, Google OAuth, and CSRF protection without ever needing broker credentials.",
  },
];

const ASSET_CLASSES = [
  {
    icon: TrendingUp,
    title: "NSE Stocks",
    color: "#fb923c",
    points: [
      "Live prices & day change via yfinance",
      "Beta contribution & pairwise correlation",
      "AI headline sentiment per ticker",
      "LTCG / STCG tax classification",
    ],
  },
  {
    icon: Layers,
    title: "Mutual Funds",
    color: "#a78bfa",
    points: [
      "Daily NAV tracking via MFAPI.in",
      "30-day NAV sparkline history",
      "1W / 1M / 3M / 1Y return windows",
      "Included in Nifty benchmark & XIRR",
    ],
  },
  {
    icon: Landmark,
    title: "Fixed Deposits",
    color: "#4ade80",
    points: [
      "Quarterly compound interest engine",
      "Multiple FDs across banks",
      "Slab-rate tax & real return math",
      "Included in portfolio What-If views",
    ],
  },
];

const HOW_IT_WORKS = [
  {
    step: "01",
    title: "Add holdings & upload research",
    desc: "Enter NSE stocks, mutual funds, or FDs with typeahead search—and optionally upload company PDFs to your Document Vault.",
  },
  {
    step: "02",
    title: "Deterministic math runs automatically",
    desc: "Live P&L, XIRR vs Nifty 50, correlation matrix, stress tests, and LTCG/STCG taxes compute instantly across every page.",
  },
  {
    step: "03",
    title: "Interrogate with Multi-Agent PortSense AI",
    desc: "Launch a workflow or ask any question. PortSense routes LangGraph agents, runs tools, validates evidence, and cites exact pages.",
  },
];

const TECH_STACK = [
  { name: "FastAPI", role: "Backend API", color: "#4ade80" },
  { name: "React + Vite", role: "Frontend", color: "#38bdf8" },
  { name: "LangGraph", role: "Multi-Agent Orchestration", color: "#fb923c" },
  { name: "Groq + Gemini", role: "Ultra-Fast LLM & Sentiment", color: "#a78bfa" },
  { name: "MongoDB Atlas", role: "DB & Vector Search", color: "#22c55e" },
  { name: "Cloudflare R2", role: "Encrypted Doc Vault", color: "#f59e0b" },
  { name: "Secure Encryption", role: "AES / TLS & Cookie Auth", color: "#38bdf8" },
  { name: "yfinance + MFAPI", role: "NSE & MF Data", color: "#fb923c" },
  { name: "Vercel + Render", role: "Edge & API Hosting", color: "#94a3b8" },
];

export default function LandingPage() {
  const navigate = useNavigate();
  const { user, login } = useAuth();
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoError, setDemoError] = useState("");
  const [previewTab, setPreviewTab] = useState("ai"); // "ai" | "risk" | "tax"

  useEffect(() => {
    document.title = "PortSense — AI Financial Intelligence Workstation";
  }, []);

  const handleDemoLogin = async () => {
    setDemoLoading(true);
    setDemoError("");
    try {
      const res = await api.post("/api/auth/login", {
        email: "demo@portsense.in",
        password: "Demo@1234",
      });
      await login(res.data?.user);
      navigate("/dashboard");
    } catch {
      setDemoError("Demo unavailable. Try again.");
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div style={s.page}>
      <TopNav />
      <style>{css}</style>

      {/* ── HERO ── */}
      <section style={s.hero}>
        <div className="lp-hero-grid">
          {/* Left Column */}
          <div style={{ display: "grid", gap: "1.35rem", alignContent: "center" }}>
            <div style={s.heroBadge}>
              <span style={s.heroBadgeDot} />
              LangGraph Multi-Agent AI · Hybrid RAG · Encrypted
            </div>

            <h1 style={s.heading}>
              <span>Your Portfolio’s</span>
              <span style={s.headingAccent}>Financial Intelligence Workstation.</span>
            </h1>

            <p style={s.subheading}>
              Go beyond broker P&amp;L screens. Combine deterministic portfolio math,
              XIRR benchmarking, stress testing, and LTCG/STCG tax analysis with a
              multi-agent LangGraph AI workspace that cites your own uploaded PDFs.
            </p>

            {/* CTAs */}
            <div style={s.ctaRow}>
              <button
                type="button"
                onClick={() => (user ? navigate("/dashboard") : navigate("/login"))}
                style={s.primaryBtn}
              >
                {user ? "Open Dashboard" : "Get Started Free"}
                <ArrowRight size={16} />
              </button>
              <button
                type="button"
                onClick={handleDemoLogin}
                disabled={demoLoading}
                style={{
                  ...s.secondaryBtn,
                  cursor: demoLoading ? "not-allowed" : "pointer",
                  opacity: demoLoading ? 0.7 : 1,
                }}
              >
                <Zap size={15} style={{ color: "#fb923c" }} />
                {demoLoading ? "Launching Demo..." : "Try Live Demo"}
              </button>
            </div>

            {demoError && <p style={s.demoError}>{demoError}</p>}

            <div style={s.demoBox}>
              <span style={s.demoBoxLabel}>Demo Account</span>
              <span style={s.demoBoxText}>demo@portsense.in · Demo@1234</span>
            </div>

            {/* Stats */}
            <div className="lp-stats-grid">
              {STATS.map((stat) => (
                <div key={stat.label} style={s.statItem}>
                  <span style={s.statValue}>{stat.value}</span>
                  <span style={s.statLabel}>{stat.label}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Right Column: Interactive Workstation Preview */}
          <div style={s.previewCard}>
            <div style={s.previewTopBar}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", backgroundColor: "#4ade80" }} />
                <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "#f8fafc" }}>
                  PortSense Workstation
                </span>
              </div>
              <div style={s.previewTabs}>
                {[
                  { id: "ai", label: "PortSense AI" },
                  { id: "risk", label: "Risk & Stress" },
                  { id: "tax", label: "Tax & XIRR" },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setPreviewTab(tab.id)}
                    style={{
                      ...s.previewTabBtn,
                      backgroundColor:
                        previewTab === tab.id ? "#f97316" : "transparent",
                      color: previewTab === tab.id ? "#ffffff" : "#94a3b8",
                    }}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {previewTab === "ai" && (
              <div style={{ display: "grid", gap: "0.85rem" }}>
                <div style={s.previewPrompt}>
                  “Which holdings contribute most to my portfolio beta, and what risks are flagged in my uploaded filings?”
                </div>
                <div style={s.previewTimeline}>
                  {[
                    "Query Understanding & Ticker Routing",
                    "Portfolio Beta & Sector Tool Execution",
                    "Hybrid RAG Retrieval · Annual_Report.pdf (p. 18)",
                  ].map((step) => (
                    <div key={step} style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "0.76rem", color: "#cbd5e1" }}>
                      <CheckCircle2 size={13} style={{ color: "#4ade80", flexShrink: 0 }} />
                      <span>{step}</span>
                    </div>
                  ))}
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.55rem" }}>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Portfolio Beta</span>
                    <span style={s.previewKpiVal}>1.18</span>
                  </div>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Top Driver</span>
                    <span style={{ ...s.previewKpiVal, color: "#fb923c" }}>34.2% IT</span>
                  </div>
                </div>
                <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                  <span style={s.previewPillBlue}>2 Cited Sources</span>
                  <span style={s.previewPillOrange}>2 Verified Tools</span>
                  <span style={s.previewPillNeutral}>Export .md</span>
                </div>
              </div>
            )}

            {previewTab === "risk" && (
              <div style={{ display: "grid", gap: "0.85rem" }}>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.55rem" }}>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Diversification</span>
                    <span style={{ ...s.previewKpiVal, color: "#4ade80" }}>78 / 100</span>
                  </div>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Max Pair Corr.</span>
                    <span style={{ ...s.previewKpiVal, color: "#38bdf8" }}>0.82</span>
                  </div>
                </div>
                <div style={{ display: "grid", gap: "0.5rem" }}>
                  {[
                    { label: "Nifty -20% Market Crash", impact: "-18.4%", width: "74%", color: "#ef4444" },
                    { label: "IT Sector -15% Shock", impact: "-6.9%", width: "42%", color: "#f97316" },
                    { label: "RBI Rate Hike +75 bps", impact: "-4.1%", width: "28%", color: "#eab308" },
                  ].map((row) => (
                    <div key={row.label} style={{ display: "grid", gap: "0.22rem" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.76rem", color: "#cbd5e1" }}>
                        <span>{row.label}</span>
                        <span style={{ fontFamily: "'JetBrains Mono', monospace", color: row.color, fontWeight: 700 }}>
                          {row.impact}
                        </span>
                      </div>
                      <div style={{ height: 6, borderRadius: "999px", backgroundColor: "rgba(255,255,255,0.07)", overflow: "hidden" }}>
                        <div style={{ width: row.width, height: "100%", backgroundColor: row.color, borderRadius: "999px" }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {previewTab === "tax" && (
              <div style={{ display: "grid", gap: "0.85rem" }}>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.55rem" }}>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Portfolio XIRR</span>
                    <span style={{ ...s.previewKpiVal, color: "#4ade80" }}>18.4%</span>
                  </div>
                  <div style={s.previewKpi}>
                    <span style={s.previewKpiLabel}>Nifty 50 XIRR</span>
                    <span style={s.previewKpiVal}>13.1%</span>
                  </div>
                </div>
                <div style={s.previewTimeline}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", color: "#cbd5e1" }}>
                    <span>LTCG Exemption Used</span>
                    <span style={{ fontFamily: "'JetBrains Mono', monospace", color: "#4ade80" }}>₹94,200 / ₹1.25L</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", color: "#cbd5e1" }}>
                    <span>Real Return (Post-CPI &amp; Tax)</span>
                    <span style={{ fontFamily: "'JetBrains Mono', monospace", color: "#fdba74" }}>+11.6%</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
        <div style={s.heroOrb} />
      </section>

      {/* ── STAR FEATURE SPOTLIGHT: PORTSENSE AI ── */}
      <section style={s.section}>
        <div style={s.sectionInner}>
          <div style={s.spotlightCard}>
            <div style={{ display: "grid", gap: "0.75rem" }}>
              <span style={s.spotlightBadge}>Flagship Workspace · /ai-centre</span>
              <h2 style={{ ...s.sectionHeading, marginBottom: 0 }}>
                Meet PortSense AI — built like a financial analyst workstation
              </h2>
              <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.95rem", lineHeight: 1.65, maxWidth: "46rem" }}>
                Not a generic chat box. Click any of four direct-run agent workflows—or ask a custom
                question—and watch LangGraph execute deterministic portfolio math, search your
                Document Vault via Hybrid RAG, and render structured tables, charts, and verifiable citations.
              </p>
            </div>
            <div className="lp-spotlight-grid">
              {[
                {
                  title: "4 Direct-Run Workflows",
                  desc: "Portfolio Analyst, Risk Intelligence, Document Research, and Market & Tax launch in one click.",
                },
                {
                  title: "Evidence & Tool Inspector",
                  desc: "On-demand right drawer separates clean analysis from raw source excerpts, page numbers, and tool math.",
                },
                {
                  title: "Document Vault & PDF Preview",
                  desc: "Upload & rename .pdf/.txt filings, monitor indexing stages, preview inline, and scope chats by ticker.",
                },
                {
                  title: "Saved Notes & .md Export",
                  desc: "Pin key AI research notes to your sidebar and export full cited reports with one click.",
                },
              ].map((item) => (
                <div key={item.title} style={s.spotlightItem}>
                  <div style={{ fontSize: "0.9rem", fontWeight: 700, color: "#f8fafc", marginBottom: "0.25rem" }}>
                    {item.title}
                  </div>
                  <div style={{ fontSize: "0.8rem", color: "#94a3b8", lineHeight: 1.5 }}>
                    {item.desc}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ── COMPLETE PLATFORM SUITE ── */}
      <section style={s.section}>
        <div style={s.sectionInner}>
          <p style={s.sectionLabel}>Complete Platform Suite</p>
          <h2 style={s.sectionHeading}>
            Everything your broker app doesn’t show you
          </h2>
          <div className="features-grid">
            {SUITE_FEATURES.map((feature) => {
              const Icon = feature.icon;
              return (
                <article key={feature.title} className="lp-glass-card" style={s.featureCard}>
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "0.85rem" }}>
                    <span
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: "0.65rem",
                        backgroundColor: "rgba(255,255,255,0.05)",
                        border: "1px solid rgba(255,255,255,0.1)",
                        color: feature.accent,
                        display: "grid",
                        placeItems: "center",
                      }}
                    >
                      <Icon size={18} />
                    </span>
                    <span
                      style={{
                        fontSize: "0.68rem",
                        fontWeight: 700,
                        textTransform: "uppercase",
                        letterSpacing: "0.06em",
                        color: feature.accent,
                        backgroundColor: "rgba(255,255,255,0.04)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        borderRadius: "999px",
                        padding: "2px 8px",
                      }}
                    >
                      {feature.tag}
                    </span>
                  </div>
                  <h3 style={s.featureTitle}>{feature.title}</h3>
                  <p style={s.featureDesc}>{feature.description}</p>
                </article>
              );
            })}
          </div>
        </div>
      </section>

      {/* ── ASSET CLASSES ── */}
      <section style={s.section}>
        <div style={s.sectionInner}>
          <p style={s.sectionLabel}>Multi-Asset Engine</p>
          <h2 style={s.sectionHeading}>One platform. Three asset classes.</h2>
          <div className="assets-grid">
            {ASSET_CLASSES.map((asset) => {
              const Icon = asset.icon;
              return (
                <div
                  key={asset.title}
                  className="lp-glass-card"
                  style={{ ...s.assetCard, borderTop: `2px solid ${asset.color}` }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "0.85rem" }}>
                    <span
                      style={{
                        width: 34,
                        height: 34,
                        borderRadius: "0.6rem",
                        backgroundColor: "rgba(255,255,255,0.05)",
                        color: asset.color,
                        display: "grid",
                        placeItems: "center",
                      }}
                    >
                      <Icon size={17} />
                    </span>
                    <h3 style={{ ...s.assetTitle, margin: 0, color: asset.color }}>
                      {asset.title}
                    </h3>
                  </div>
                  <ul style={s.assetList}>
                    {asset.points.map((point) => (
                      <li key={point} style={s.assetPoint}>
                        <CheckCircle2 size={13} style={{ color: asset.color, flexShrink: 0 }} />
                        <span>{point}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* ── HOW IT WORKS ── */}
      <section style={s.section}>
        <div style={s.sectionInner}>
          <p style={s.sectionLabel}>Workflow</p>
          <h2 style={s.sectionHeading}>From raw holdings to cited intelligence in 3 steps</h2>
          <div className="lp-steps-grid">
            {HOW_IT_WORKS.map((item) => (
              <div key={item.step} style={s.stepCard}>
                <div style={s.stepNumber}>{item.step}</div>
                <p style={s.stepTitle}>{item.title}</p>
                <p style={s.stepDesc}>{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── TECH STACK ── */}
      <section style={s.section}>
        <div style={s.sectionInner}>
          <p style={s.sectionLabel}>Architecture</p>
          <h2 style={s.sectionHeading}>Production-grade stack</h2>
          <div className="tech-grid">
            {TECH_STACK.map((tech) => (
              <div key={tech.name} style={s.techChip}>
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: "50%",
                    backgroundColor: tech.color,
                    flexShrink: 0,
                  }}
                />
                <div>
                  <p style={s.techName}>{tech.name}</p>
                  <p style={s.techRole}>{tech.role}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── FINAL CTA ── */}
      <section style={s.ctaSection}>
        <div style={s.sectionInner}>
          <div style={s.ctaCard}>
            <h2 style={s.ctaHeading}>Ready to upgrade how you analyze your portfolio?</h2>
            <p style={s.ctaSubtext}>
              Free to use. No credit card. No broker login required.
            </p>
            <div style={s.ctaButtons}>
              <button
                type="button"
                onClick={() => (user ? navigate("/dashboard") : navigate("/register"))}
                style={s.primaryBtn}
              >
                {user ? "Go to Dashboard" : "Create Free Account"}
                <ArrowRight size={16} />
              </button>
              <button
                type="button"
                onClick={handleDemoLogin}
                disabled={demoLoading}
                style={{
                  ...s.secondaryBtn,
                  cursor: demoLoading ? "not-allowed" : "pointer",
                }}
              >
                <Zap size={15} style={{ color: "#fb923c" }} />
                {demoLoading ? "Launching..." : "Try Demo First"}
              </button>
            </div>
            {demoError && <p style={s.demoError}>{demoError}</p>}
          </div>
        </div>
      </section>

      {/* ── FOOTER ── */}
      <footer style={s.footer}>
        <div style={s.footerInner}>
          <p style={s.footerLogo}>
            PORT<span style={{ color: "#f97316" }}>SENSE</span>
          </p>
          <p style={s.footerText}>
            Built for Indian retail investors · devprojects.notify@gmail.com
          </p>
          <p style={s.footerDisclaimer}>
            Not financial advice. Tax and risk estimates are indicative only.
          </p>
        </div>
      </footer>
    </div>
  );
}

const s = {
  page: {
    minHeight: "100vh",
    background: "transparent",
    color: "#f8fafc",
    fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
    display: "flex",
    flexDirection: "column",
  },
  hero: {
    position: "relative",
    minHeight: "calc(100vh - 2rem)",
    display: "flex",
    alignItems: "center",
    padding: "6.5rem 1.25rem 3.5rem",
    overflow: "hidden",
  },
  heroBadge: {
    display: "inline-flex",
    alignItems: "center",
    gap: "0.45rem",
    width: "fit-content",
    padding: "0.35rem 0.85rem",
    borderRadius: "999px",
    border: "1px solid rgba(251,146,60,0.35)",
    backgroundColor: "rgba(251,146,60,0.1)",
    color: "#fdba74",
    fontSize: "0.76rem",
    fontWeight: 600,
  },
  heroBadgeDot: {
    width: 7,
    height: 7,
    borderRadius: "50%",
    backgroundColor: "#4ade80",
    boxShadow: "0 0 8px #4ade80",
  },
  heading: {
    margin: 0,
    fontSize: "clamp(2.1rem, 4.3vw, 3.4rem)",
    fontWeight: 800,
    lineHeight: 1.08,
    letterSpacing: "-0.03em",
    display: "grid",
  },
  headingAccent: {
    background: "linear-gradient(90deg, #fb923c, #fdba74 55%, #38bdf8)",
    WebkitBackgroundClip: "text",
    WebkitTextFillColor: "transparent",
  },
  subheading: {
    margin: 0,
    color: "#94a3b8",
    fontSize: "1rem",
    lineHeight: 1.65,
    maxWidth: "36rem",
  },
  ctaRow: {
    display: "flex",
    flexWrap: "wrap",
    gap: "0.75rem",
    alignItems: "center",
  },
  primaryBtn: {
    display: "inline-flex",
    alignItems: "center",
    gap: "0.45rem",
    border: "none",
    borderRadius: "0.8rem",
    padding: "0.82rem 1.4rem",
    background: "linear-gradient(135deg, #f97316, #ea580c)",
    color: "#ffffff",
    fontSize: "0.92rem",
    fontWeight: 700,
    cursor: "pointer",
    boxShadow: "0 10px 28px rgba(249,115,22,0.28)",
  },
  secondaryBtn: {
    display: "inline-flex",
    alignItems: "center",
    gap: "0.45rem",
    border: "1px solid rgba(255,255,255,0.16)",
    borderRadius: "0.8rem",
    padding: "0.82rem 1.3rem",
    backgroundColor: "rgba(255,255,255,0.03)",
    color: "#f8fafc",
    fontSize: "0.92rem",
    fontWeight: 600,
  },
  demoError: { margin: 0, color: "#fca5a5", fontSize: "0.84rem" },
  demoBox: {
    display: "inline-flex",
    alignItems: "center",
    gap: "0.6rem",
    width: "fit-content",
    padding: "0.4rem 0.85rem",
    borderRadius: "0.65rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.03)",
    fontSize: "0.78rem",
  },
  demoBoxLabel: { color: "#94a3b8", fontWeight: 600 },
  demoBoxText: {
    color: "#e2e8f0",
    fontFamily: "'JetBrains Mono', monospace",
  },
  statItem: {
    display: "grid",
    gap: "0.15rem",
    padding: "0.65rem 0.75rem",
    borderRadius: "0.8rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.025)",
  },
  statValue: {
    fontSize: "1.15rem",
    fontWeight: 800,
    color: "#f8fafc",
    fontFamily: "'JetBrains Mono', monospace",
  },
  statLabel: { fontSize: "0.72rem", color: "#94a3b8" },
  previewCard: {
    borderRadius: "1.25rem",
    border: "1px solid rgba(255,255,255,0.12)",
    backgroundColor: "rgba(10, 14, 26, 0.72)",
    backdropFilter: "blur(18px)",
    WebkitBackdropFilter: "blur(18px)",
    padding: "1.15rem",
    display: "grid",
    gap: "1rem",
    boxShadow: "0 24px 60px rgba(0,0,0,0.45)",
  },
  previewTopBar: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    gap: "0.6rem",
    flexWrap: "wrap",
    paddingBottom: "0.75rem",
    borderBottom: "1px solid rgba(255,255,255,0.08)",
  },
  previewTabs: {
    display: "inline-flex",
    gap: "0.2rem",
    padding: "0.2rem",
    borderRadius: "999px",
    backgroundColor: "rgba(255,255,255,0.04)",
    border: "1px solid rgba(255,255,255,0.08)",
  },
  previewTabBtn: {
    border: "none",
    borderRadius: "999px",
    padding: "0.28rem 0.65rem",
    fontSize: "0.72rem",
    fontWeight: 700,
    cursor: "pointer",
  },
  previewPrompt: {
    borderRadius: "0.75rem",
    border: "1px solid rgba(251,146,60,0.28)",
    backgroundColor: "rgba(251,146,60,0.09)",
    padding: "0.65rem 0.85rem",
    fontSize: "0.8rem",
    color: "#fed7aa",
    lineHeight: 1.45,
  },
  previewTimeline: {
    display: "grid",
    gap: "0.42rem",
    padding: "0.7rem 0.85rem",
    borderRadius: "0.75rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.025)",
  },
  previewKpi: {
    borderRadius: "0.75rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.03)",
    padding: "0.6rem 0.75rem",
    display: "grid",
    gap: "0.18rem",
  },
  previewKpiLabel: {
    fontSize: "0.68rem",
    color: "#94a3b8",
    textTransform: "uppercase",
    letterSpacing: "0.05em",
  },
  previewKpiVal: {
    fontFamily: "'JetBrains Mono', monospace",
    fontSize: "1.1rem",
    fontWeight: 700,
    color: "#f8fafc",
  },
  previewPillBlue: {
    fontSize: "0.7rem",
    fontWeight: 600,
    color: "#7dd3fc",
    backgroundColor: "rgba(56,189,248,0.12)",
    border: "1px solid rgba(56,189,248,0.3)",
    borderRadius: "999px",
    padding: "2px 9px",
  },
  previewPillOrange: {
    fontSize: "0.7rem",
    fontWeight: 600,
    color: "#fdba74",
    backgroundColor: "rgba(251,146,60,0.12)",
    border: "1px solid rgba(251,146,60,0.3)",
    borderRadius: "999px",
    padding: "2px 9px",
  },
  previewPillNeutral: {
    fontSize: "0.7rem",
    fontWeight: 600,
    color: "#cbd5e1",
    backgroundColor: "rgba(255,255,255,0.05)",
    border: "1px solid rgba(255,255,255,0.1)",
    borderRadius: "999px",
    padding: "2px 9px",
  },
  heroOrb: {
    position: "absolute",
    top: "-15%",
    right: "-10%",
    width: "520px",
    height: "520px",
    borderRadius: "50%",
    background: "radial-gradient(circle, rgba(249,115,22,0.14), transparent 70%)",
    pointerEvents: "none",
    zIndex: 0,
  },
  section: { padding: "3.75rem 1.25rem" },
  sectionInner: { maxWidth: "1200px", margin: "0 auto" },
  sectionLabel: {
    margin: "0 0 0.45rem",
    fontSize: "0.74rem",
    fontWeight: 700,
    textTransform: "uppercase",
    letterSpacing: "0.1em",
    color: "#fb923c",
  },
  sectionHeading: {
    margin: "0 0 1.85rem",
    fontSize: "clamp(1.55rem, 2.8vw, 2.15rem)",
    fontWeight: 700,
    letterSpacing: "-0.02em",
    color: "#f8fafc",
  },
  spotlightCard: {
    borderRadius: "1.25rem",
    border: "1px solid rgba(251,146,60,0.28)",
    background: "linear-gradient(135deg, rgba(251,146,60,0.08), rgba(15,23,42,0.65))",
    backdropFilter: "blur(14px)",
    padding: "1.75rem",
    display: "grid",
    gap: "1.35rem",
  },
  spotlightBadge: {
    width: "fit-content",
    fontSize: "0.72rem",
    fontWeight: 700,
    color: "#fdba74",
    backgroundColor: "rgba(251,146,60,0.14)",
    border: "1px solid rgba(251,146,60,0.35)",
    borderRadius: "999px",
    padding: "0.25rem 0.75rem",
    fontFamily: "'JetBrains Mono', monospace",
  },
  spotlightItem: {
    borderRadius: "0.9rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(2, 6, 23, 0.45)",
    padding: "0.95rem 1rem",
  },
  featureCard: {
    borderRadius: "1rem",
    border: "1px solid rgba(255,255,255,0.09)",
    backgroundColor: "rgba(255,255,255,0.03)",
    backdropFilter: "blur(14px)",
    padding: "1.25rem",
    transition: "transform 0.18s ease, border-color 0.18s ease",
  },
  featureTitle: {
    margin: "0 0 0.4rem",
    fontSize: "1rem",
    fontWeight: 700,
    color: "#f8fafc",
  },
  featureDesc: {
    margin: 0,
    fontSize: "0.85rem",
    color: "#94a3b8",
    lineHeight: 1.58,
  },
  assetCard: {
    borderRadius: "1rem",
    border: "1px solid rgba(255,255,255,0.09)",
    backgroundColor: "rgba(255,255,255,0.03)",
    backdropFilter: "blur(14px)",
    padding: "1.25rem",
  },
  assetTitle: { fontSize: "1.05rem", fontWeight: 700 },
  assetList: {
    margin: 0,
    padding: 0,
    listStyle: "none",
    display: "grid",
    gap: "0.55rem",
  },
  assetPoint: {
    display: "flex",
    alignItems: "center",
    gap: "0.5rem",
    fontSize: "0.84rem",
    color: "#cbd5e1",
  },
  stepCard: {
    borderRadius: "1rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.025)",
    padding: "1.25rem",
    display: "grid",
    gap: "0.45rem",
  },
  stepNumber: {
    fontFamily: "'JetBrains Mono', monospace",
    fontSize: "0.82rem",
    fontWeight: 800,
    color: "#fb923c",
  },
  stepTitle: { margin: 0, fontSize: "1rem", fontWeight: 700, color: "#f8fafc" },
  stepDesc: { margin: 0, fontSize: "0.84rem", color: "#94a3b8", lineHeight: 1.55 },
  techChip: {
    display: "flex",
    alignItems: "center",
    gap: "0.65rem",
    padding: "0.75rem 0.95rem",
    borderRadius: "0.85rem",
    border: "1px solid rgba(255,255,255,0.08)",
    backgroundColor: "rgba(255,255,255,0.025)",
  },
  techName: { margin: 0, fontSize: "0.86rem", fontWeight: 700, color: "#f8fafc" },
  techRole: { margin: 0, fontSize: "0.73rem", color: "#94a3b8" },
  ctaSection: { padding: "3.5rem 1.25rem 4.5rem" },
  ctaCard: {
    borderRadius: "1.3rem",
    border: "1px solid rgba(251,146,60,0.3)",
    background: "linear-gradient(135deg, rgba(251,146,60,0.12), rgba(15,23,42,0.72))",
    padding: "2.5rem 1.5rem",
    textAlign: "center",
    display: "grid",
    gap: "1rem",
    justifyItems: "center",
  },
  ctaHeading: {
    margin: 0,
    fontSize: "clamp(1.5rem, 3vw, 2.2rem)",
    fontWeight: 800,
    color: "#f8fafc",
  },
  ctaSubtext: { margin: 0, color: "#cbd5e1", fontSize: "0.95rem" },
  ctaButtons: {
    display: "flex",
    flexWrap: "wrap",
    gap: "0.75rem",
    justifyContent: "center",
  },
  footer: {
    borderTop: "1px solid rgba(255,255,255,0.08)",
    padding: "2rem 1.25rem",
    marginTop: "auto",
  },
  footerInner: {
    maxWidth: "1200px",
    margin: "0 auto",
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "space-between",
    gap: "0.75rem",
  },
  footerLogo: { margin: 0, fontWeight: 800, letterSpacing: "0.08em", fontSize: "0.95rem" },
  footerText: { margin: 0, color: "#94a3b8", fontSize: "0.8rem" },
  footerDisclaimer: { margin: 0, color: "#64748b", fontSize: "0.75rem" },
};

const css = `
  .lp-hero-grid {
    position: relative;
    z-index: 1;
    max-width: 1200px;
    margin: 0 auto;
    width: 100%;
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
    gap: 2.5rem;
    align-items: center;
  }
  .lp-stats-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.65rem;
    margin-top: 0.25rem;
  }
  .lp-spotlight-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
  }
  .features-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
  }
  .assets-grid, .lp-steps-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
  }
  .tech-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
  }
  .lp-glass-card:hover {
    transform: translateY(-2px);
    border-color: rgba(251, 146, 60, 0.35) !important;
  }
  @media (max-width: 1024px) {
    .lp-hero-grid {
      grid-template-columns: 1fr;
    }
    .lp-spotlight-grid,
    .features-grid,
    .tech-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
  @media (max-width: 640px) {
    .lp-stats-grid,
    .lp-spotlight-grid,
    .features-grid,
    .assets-grid,
    .lp-steps-grid,
    .tech-grid {
      grid-template-columns: 1fr;
    }
  }
`;
