# PortSense 📊

> Multi-agent portfolio intelligence and multimodal hybrid RAG platform for Indian retail investors

<div align="center">

**[Live Demo](https://port-sense-tau.vercel.app/)** &nbsp;·&nbsp; **[Backend API Docs](https://portsense.onrender.com/docs)** &nbsp;·&nbsp; **[GitHub](https://github.com/Dev-06-06/PortSense)**

![PortSense Dashboard](https://github.com/user-attachments/assets/4dff3281-c2be-4f46-83db-8c22766da8a6)

</div>

> 🎯 **Demo Login** — Email: `demo@portsense.in` · Password: `Demo@1234`  
> The demo portfolio resets automatically on each demo login across 18 NSE stocks, 3 mutual funds, and 2 fixed deposits — feel free to add, edit, upload documents, or run AI analyses.

---

## Why PortSense?

Most retail investors in India track holdings in spreadsheets or rely on broker apps that stop at basic P&L. PortSense pairs **deterministic financial analytics** with a **4-agent LangGraph AI Centre** and a **multimodal Hybrid RAG pipeline** across **NSE stocks**, **mutual funds**, and **fixed deposits** in one unified workspace.

### Product Guardrails
* **Decision-support, never autonomous trading:** PortSense does not place orders; any saved rebalancing plan requires explicit human-in-the-loop confirmation via LangGraph `interrupt()`.
* **Deterministic math in Python:** Beta, XIRR, correlation, tax liability, risk decomposition, and crash stress tests are always calculated by typed Python tools — never invented by an LLM.
* **Source & freshness provenance:** Market, fundamental, and news outputs surface `source`, `as_of`, and `freshness` metadata alongside retrieved document citations.

---

## Screenshots

<table>
  <tr>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/c6528a2b-d7fa-4582-ab94-7d5a92b078b4" alt="Correlation Heatmap"/>
      <br/><sub><b>Correlation Heatmap &amp; AI Explainer</b></sub>
    </td>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/0bceb477-4c0a-4e42-8f65-2124ad1cbc54" alt="What If Comparison"/>
      <br/><sub><b>What If? Opportunity Comparison</b></sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/85d4e837-39d0-4e10-a590-4cb2aca86615" alt="AI News Sentiment"/>
      <br/><sub><b>AI News Sentiment &amp; Stock Intel</b></sub>
    </td>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/9894c8a4-f8bd-4dcd-8ab0-be64781c0587" alt="Tax & Real Returns"/>
      <br/><sub><b>Tax &amp; Inflation-Adjusted Returns</b></sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/68afd490-7874-4532-a90b-b1cd89baddab" alt="AI Center Workspace"/>
      <br/><sub><b>AI Center (Multi-Agent Workspace)</b></sub>
    </td>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/0c672d26-ad9f-4d29-82e2-de279dbe6e8a" alt="Hybrid RAG Q&A"/>
      <br/><sub><b>Hybrid RAG &amp; Cited Sources</b></sub>
    </td>
  </tr>
</table>

---

## Core Capabilities

### Portfolio & Multi-Asset Tracking
* **Multi-Asset Holdings CRUD:** Manage NSE equities (`SYMBOL.NS`), AMFI mutual funds (`MFAPI.in`), and fixed deposits (quarterly compound interest) in one portfolio.
* **NSE Company & ISIN Master:** Searchable master equity directory (`EQUITY_L.csv` + `NSEMasterService`) with symbol, company name, and ISIN lookup.
* **Live P&L & Watchlist:** Real-time holding P&L, day change, stock & mutual fund watchlist with Gemini Flash news sentiment badges, and a 30-day MF NAV sparkline drawer (`1W / 1M / 3M / 1Y` returns).

### Deterministic Portfolio Analytics
* **Sector Concentration:** Interactive allocation breakdown flagging equity sectors above the `30%` overweight threshold, while keeping Mutual Funds and Fixed Deposits isolated in their own categories.
* **Beta & Composite Diversification:** Weighted portfolio beta vs Nifty 50 (`^NSEI`) and a `0–10` composite diversification score across sector, position-size, and correlation sub-scores.
* **XIRR Benchmark Comparison:** Full-period portfolio valuation vs Nifty 50 incorporating stock prices, MF NAVs, and FD compounding.
* **Stress Testing & Risk Decomposition:** 6 market-crash presets plus custom shock simulation, paired with systematic vs sector vs idiosyncratic volatility decomposition.
* **Correlation Heatmap + AI Explainer:** Pairwise stock return correlation matrix highlighting positive and negative clusters, with fundamental Gemini explanations on any pair.
* **What If? Opportunity Cost:** Replays identical cash flows and buy dates across Nifty 50, Gold, Silver, Fixed Deposit, and Nifty Index Fund.
* **Tax & Real Returns:** Indicative LTCG (`₹1.25L` exemption) and STCG classification, MF equity/debt rules, FD slab interest, and CPI-adjusted real returns (`5.5%` default).
* **Portfolio Health Score:** `0–100` composite health gauge on the Account page across Diversification (`40` pts), Beta Stability (`30` pts), and Sector Balance (`30` pts).

### Deep Stock Intelligence & Market News
* **5-Tab Stock Intel Drawer:** Progressive reveal across **Snapshot** (price, 52W range, unusual volume), **Technicals** (`pandas-ta` RSI, MACD, SMA signals, candlestick patterns), **Sentiment** (Gemini Flash structured classification), **Fundamentals** (ratios, quarterly/annual statements, SEBI promoter/FII/DII/public shareholding, corporate actions), and **AI Analysis** (technical/fundamental/sentiment confluence `BUY`/`HOLD`/`SELL` signal and second-order ripple-effect commentary).
* **14-Category Market News Feed:** `All`, `Market`, `Banking`, `IT`, `Pharma`, `Auto`, `Energy`, `Finance`, `Mutual Funds`, `IPO`, `Economy`, `SEBI`, `Govt Policy`, and `Rupee` powered by a **NewsData.io → GNews → Google News RSS** cascade.

### AI Center (Multi-Agent Workspace)
* **Persistent Multi-Turn Sessions:** Threaded chat workspace ([KnowledgeBase.jsx](frontend/src/pages/KnowledgeBase.jsx)) with conversation history, starter prompts, and optional ticker scoping.
* **Live SSE Agent Streaming:** Streams real-time LangGraph node status updates (`Supervisor`, `Portfolio & Risk`, `Market & Research`, `Rebalancing Advisory`), incremental tokens, expandable tool outputs, and grouped document/page citations.
* **Private & Shared Knowledge Base:** Upload `.pdf` or `.txt` research documents (`20 MB` / `100` pages max) with live stage-progress polling, private per-user isolation, and short-lived Cloudflare R2 presigned preview URLs.

---

## System Architecture

```mermaid
flowchart TB
    Browser["Browser Client (React 18 + Vite)"]
    Proxy["Vercel Edge Reverse Proxy (/api/* -> Backend)"]
    API["FastAPI Modular Monolith (Render)"]

    subgraph Core["Security, Caching & Observability"]
        Sec["HttpOnly JWT + CSRF + RBAC + Rate Limits"]
        HTTP["SafeHTTPClient (SSRF Guarded)"]
        Obs["Sentry (PII Scrubbed) + Structured Audit Logs"]
    end

    subgraph Agents["AI Centre (LangGraph StateGraph)"]
        Sup["SupervisorAgent (Route & Synthesize)"]
        PR["PortfolioRiskAgent (5 Portfolio Tools)"]
        MR["MarketResearchAgent (Hybrid RAG + 4 Tools)"]
        Reb["RebalancingAdvisoryAgent (HITL interrupt)"]
    end

    subgraph Data["Persistence & Object Storage"]
        Mongo["MongoDB Atlas (Users, Holdings, Caches, Checkpoints, User Memory)"]
        AtlasSearch["Atlas Vector + Search (portsense_rag.rag_documents)"]
        R2["Cloudflare R2 (Original PDFs & Page PNGs)"]
    end

    subgraph Providers["External LLM & Financial Providers"]
        LLM["Gemini Flash / Gemini Embedding 2 / Groq Fallback"]
        Mkt["yfinance + BharatStock + IndianAPI + MFAPI.in"]
        News["NewsData.io + GNews + RSS + Tavily / DuckDuckGo"]
    end

    Browser -->|"Same-Origin HTTPS + Cookies"| Proxy --> API
    API --> Core
    API --> Agents
    API --> Data
    Agents --> Data
    Core --> Providers
    Agents --> Providers
```

---

## Multi-Agent AI Centre

PortSense orchestrates AI queries through a compiled 4-agent **LangGraph `StateGraph`** ([graph.py](backend/app/ai_centre/orchestration/graph.py)) backed by **`MongoDBSaver`** (`langgraph_checkpoints` / `langgraph_checkpoint_writes`) with tenant-scoped thread IDs (`user_id:session_id`).

```mermaid
flowchart TD
    Start(["User Query + Session + User Memory"]) --> Route["route (SupervisorAgent)"]
    Route -->|"needs_clarification"| Clarify["clarify"]
    Route -->|"Portfolio / Risk Tools"| PR["portfolio_risk (PortfolioRiskAgent)"]
    Route -->|"Hybrid RAG / Market Tools"| MR["market_research (MarketResearchAgent)"]
    Route -->|"No Specialist Needed"| Eval["evaluate_evidence"]

    Clarify --> Final["finalize_response"]
    PR --> Eval
    MR --> Eval

    Eval -->|"Evidence Missing"| Final
    Eval -->|"Rebalancing / Approval Required"| Reb["rebalancing_advisory (RebalancingAdvisoryAgent)"]
    Eval -->|"Standard Grounded Answer"| Gen["generate (Supervisor Synthesis)"]

    Reb -->|"HITL interrupt -> /api/ai-centre/resume"| Gen
    Gen --> Cite["validate_citations"]
    Cite --> Final --> Done(["SSE Stream / OrchestrationResponse"])
```

### Registered Read-Only Agent Tools

Every tool in [registry.py](backend/app/ai_centre/tools/registry.py) is explicitly registered, strictly `read_only=True`, and scoped to the authenticated user inside [executor.py](backend/app/ai_centre/tools/executor.py):

| Specialist Agent | Registered Tools | Data & Guardrails |
|---|---|---|
| **Portfolio & Risk** | `portfolio_summary`, `sector_allocation`, `correlation_analysis`, `risk_decomposition`, `stress_test` | Queries only the authenticated user's holdings in MongoDB; rejects unowned ticker arguments and emits `ai_tool.denied` audit logs on mismatch |
| **Market & Research** | `stock_fundamentals`, `technical_indicators`, `market_news`, `web_search` | Combines Hybrid RAG with live NSE data (`BharatStock`/`IndianAPI`/`yfinance`), `pandas-ta` indicators, cascading news feeds, and Tavily / DuckDuckGo search |
| **Rebalancing Advisory** | *Synthesizes specialist reports + `UserMemoryStore`* | Produces deterministic concentration/risk observations and pauses via LangGraph `interrupt()` until the user approves or declines via `POST /api/ai-centre/resume` |

### Multi-Provider LLM Routing & Resilience
* **Task-level model selection:** [config.py](backend/app/core/config.py) resolves independent providers and models for `MODEL_SUPERVISOR`, `MODEL_GENERATION`, `MODEL_PORTFOLIO_RISK`, `MODEL_MARKET_RESEARCH`, and `MODEL_ADVISORY`.
* **Automatic quota & timeout fallback:** [model_factory.py](backend/app/llm/model_factory.py) wraps adapters in `FallbackChatModelAdapter` / `FallbackTextProvider`, pairing round-robin Gemini key rotation and structured 429 quota classification with **Groq** fallback chains.
* **Durable investor memory:** [UserMemoryStore](backend/app/ai_centre/memory/store.py) stores bounded user preferences (`risk_tolerance`, `investment_horizon`, `preferred_sectors`, `excluded_sectors`, `investment_goals`, and up to 20 notes) under `/api/ai-centre/memory`.

---

## Multimodal Hybrid RAG & Storage Pipeline

All three document sources — shared admin research (`admin_doc`), private user uploads (`user_doc`), and background-indexed news articles (`gnews`) — live in a single MongoDB Atlas collection (`portsense_rag.rag_documents`) with strict metadata isolation.

```mermaid
flowchart LR
    subgraph Ingestion["Multimodal Ingestion"]
        Upload["PDF / TXT Upload (max 20 MB, 100 Pages)"] --> PyMuPDF["PyMuPDF Page Parser (Text + Tables + 150 DPI PNGs)"]
        PyMuPDF --> R2Put["Cloudflare R2 (Original File + Page PNGs)"]
        PyMuPDF --> Chunk["LangChain Splitter (500 words, 50 overlap)"]
        Chunk --> Embed2["Gemini Embedding 2 (768-dim Multimodal)"]
        Embed2 --> AtlasStore["MongoDB Atlas (rag_documents)"]
        NewsBG["Stock Intel News Fetch"] -->|"BackgroundTasks (md5 url_hash)"| Embed2
    end

    subgraph Retrieval["Hybrid Retrieval & Isolation"]
        Query["Rewritten Query"] --> Vec["$vectorSearch (rag_vector_index)"]
        Query --> Kw["$search Keyword (rag_text_index)"]
        Vec -->|"Filter: source + user_id + ticker + 365d TTL"| RRF["Reciprocal Rank Fusion (k = 60)"]
        Kw -->|"Filter: source + user_id + ticker + 365d TTL"| RRF
        RRF --> Context["Validated Chunks + Page Citations"]
    end
```

### Retrieval & Isolation Controls
* **Vector Index (`rag_vector_index`):** 768-dim cosine similarity on `embedding` (`numCandidates >= 100`) with indexed filters on `source`, `user_id`, `ticker`, `published_at`, and `created_at`.
* **Keyword Index (`rag_text_index`):** Atlas Search explicit mappings across `text`, `title`, `doc_name`, `company`, `description`, and `content`, with `token` filters for `source`, `user_id`, and `ticker` and `date` filters for `created_at` and `published_at`.
* **Defense-in-Depth Enforcement:** [index_enforcement.py](backend/app/rag/index_enforcement.py) inspects every `$vectorSearch` pipeline AST before execution to verify `source` and `user_id` bindings, verifies Atlas index compliance, and [search.py](backend/app/ai_centre/retrieval/search.py) re-validates ownership on returned documents.
* **Personal Fallback Retrieval:** When market-knowledge queries return empty results and the user owns relevant uploaded files, orchestration automatically falls back to `user_doc` retrieval.

---

## Security, Resilience & Observability

| Layer | Implementation |
|---|---|
| **Auth & Session Transport** | Same-origin Vercel `/api/*` rewrite ([vercel.json](frontend/vercel.json)) + `HttpOnly; Secure; SameSite=Lax` JWT cookies; zero auth tokens stored in `localStorage` |
| **CSRF & Origin Guard** | `CSRFAndOriginMiddleware` enforces `Origin`/`Referer` allowlisting and double-submit `X-CSRF-Token` validation on state-changing requests |
| **Revocation & RBAC** | JWTs carry `jti` (revoked in MongoDB `revoked_tokens` on logout/password reset) and `tokenVersion`; admin routes require DB-backed `ADMIN` role (`require_admin`) |
| **Rate Limiting & Headers** | `RateLimitMiddleware` applies sliding-window thresholds (`200/min` general, `20/min` auth, `20/min` AI, `10/min` uploads) alongside `SecurityHeadersMiddleware` and `SelectiveGZipMiddleware` (skipping SSE streams) |
| **SSRF & Prompt Safety** | `SafeHTTPClient` enforces HTTPS, DNS/private-IP blocking, redirect limits, and `5 MB` response caps; prompts wrap retrieved chunks and user text in untrusted-data boundaries |
| **Observability & Cold Starts** | Sentry (React + FastAPI) with strict secret/PII/chat/document scrubbing ([sentry.js](frontend/src/observability/sentry.js)), structured JSON logs, security audit events, Vercel Analytics & Speed Insights, and `ServerWakeupGate` polling `/api/health` |

---

## Tech Stack

| Layer | Technology | Role |
|---|---|---|
| **Frontend** | React 18, Vite, React Router v7, Recharts, Axios | Same-origin SPA, charts, SSE streaming UI, lazy route prefetching |
| **Backend** | FastAPI, Python 3.11+, Motor, PyMongo, Pydantic v2 | Async REST/SSE APIs, typed validation, background tasks |
| **Agent Orchestration** | LangGraph (`StateGraph`, `MongoDBSaver`), LangChain Core | 4-agent routing, parallel specialist execution, HITL `interrupt()` |
| **LLMs & Sentiment** | Gemini Flash (key rotation), Groq (OpenAI-compatible), `langchain-google-genai` | Multi-provider chat, structured JSON news sentiment, correlation & stock intel |
| **Embeddings & Parsing** | `gemini-embedding-2` (768-dim), `PyMuPDF` (`fitz`), `langchain-text-splitters` | Page-by-page PDF text/table/PNG extraction and multimodal embeddings |
| **Database & Search** | MongoDB Atlas, Atlas Vector Search, Atlas Search (RRF) | Holdings, multi-TTL provider caches, hybrid vectors, checkpoints, memory |
| **Object Storage** | Cloudflare R2 (`boto3` S3v4) | Tenant-scoped original PDFs/TXTs and page PNGs via presigned URLs |
| **Market & Fundamentals** | `yfinance`, `pandas-ta`, `MFAPI.in`, BharatStock, IndianAPI | Live NSE quotes/OHLCV, technicals, MF NAVs, statements, FII/DII shareholding |
| **News & Web Search** | NewsData.io, GNews, Google News RSS, Tavily, DuckDuckGo | Categorized Indian market news and live web research via `SafeHTTPClient` |
| **Observability & Hosting** | Sentry, Vercel Analytics & Speed Insights, Vercel + Render | Scrubbed error/trace telemetry, cold-start wakeup gate, CI/CD deployment |

---

## Key Engineering Decisions

* **Deterministic Tools Separated from LLM Reasoning:** All portfolio math (beta, XIRR, diversification, correlation, risk decomposition, stress impacts, and tax estimates) executes in deterministic Python services wrapped as read-only LangChain tools. The LLM synthesizes explanations and cites provenance instead of guessing numbers.
* **Hybrid Vector + Keyword Search via RRF (`k=60`):** Pure vector search struggles with exact NSE ticker symbols, ISINs, and financial acronyms; pure keyword search misses conceptual queries. Fusing Atlas `$vectorSearch` and Atlas `$search` with Reciprocal Rank Fusion avoids calibrating incompatible raw similarity scales while surfacing both semantic and exact matches.
* **Structured Batch Gemini Sentiment with Noise Filtering:** Stock headlines are pre-filtered to strip generic index roundups and irrelevant IPO noise, deduplicated using `>80%` token-overlap matching, and scored in a single structured-JSON Gemini Flash call with untrusted-input boundaries and majority-vote aggregation (`Bullish` / `Bearish` / `Neutral`).
* **Memory-Safe Page-by-Page Multimodal PDF Ingestion:** Parsing PDFs page-by-page with `PyMuPDF` (capped at `20 MB`, `100` pages, and `150` DPI PNG renders) keeps memory bounded on serverless/container hosts without GPU dependencies while capturing tables and scanned pages for `gemini-embedding-2`.
* **Cloudflare R2 + Short-Lived Presigned URLs:** Storing original binaries and page PNGs in Cloudflare R2 under opaque tenant prefixes (`tenants/{tenant}/docs/{doc_id}/...`) keeps MongoDB documents lean and ensures preview links expire automatically (`300s` default, `900s` max) after ownership verification.
* **Multi-Provider LLM Factory with Per-Task Fallback:** Routing classification, risk synthesis, research, and generation through a provider-independent factory (`Gemini` + `Groq`) allows fast/lightweight routing models and resilient automatic failover on HTTP `429` quota exhaustion or transient timeouts.
* **Strict Asset-Type Routing Everywhere:** Analytics, benchmark, comparison, sentiment, and tax routes isolate holdings by `assetType` before calling upstream providers so MF scheme codes never hit `yfinance` and Fixed Deposits compound cleanly using their rate and buy date.
* **Heavy Multi-Tier Provider Caching:** Market snapshots (`5m`), price history (`1h`), news/sentiment (`15m`), and fundamentals/shareholding (`7d`) are cached in L1 memory + MongoDB (`MongoCacheRepository`) with per-key async locks and stale-while-error fallback to minimize upstream API quota pressure.

---

## Demo Portfolio Design

The demo account seeded by [seed_demo.py](backend/app/database/seeding_data/seed_demo.py) is structured to exercise every analytics module, tax rule, and correlation cluster out of the box:

| Group | Holdings | Analytical Purpose |
|---|---|---|
| **IT Cluster** | `TCS`, `INFY`, `HCLTECH` | Strong positive intra-sector correlation; triggers `>30%` sector concentration warning |
| **Banking & NBFC** | `HDFCBANK`, `ICICIBANK`, `BAJFINANCE` | Financial-sector exposure and high-beta tilt (`BAJFINANCE`) |
| **Energy** | `RELIANCE`, `ONGC` | Low/negative correlation against defensive IT & FMCG clusters |
| **Pharma** | `SUNPHARMA`, `DRREDDY` | Defensive healthcare buffer against cyclical metals |
| **FMCG** | `HINDUNILVR`, `ITC` | Low-beta defensive anchors |
| **Defence & Infra** | `HAL`, `BEL`, `IRCTC`, `LT` | PSU/capex cycle exposure uncorrelated with private IT |
| **Metals** | `TATASTEEL`, `JSWSTEEL` | High-beta cyclical exposure |
| **Mutual Funds (3)** | Axis Bluechip, Axis ELSS, HDFC Short Term Debt | Equity, ELSS, and debt MF treatment across NAV history, benchmark, and tax |
| **Fixed Deposits (2)** | SBI FD (`7.1%`), HDFC FD (`7.4%`) | Quarterly compound interest across benchmark, What If?, and FD slab tax |
| **Holding Periods** | Mix of 2022–2023, Aug 2025, and Jan 2026 buys | Exercises LTCG (`₹1.25L` exemption), STCG, and multi-horizon XIRR curves |

---

## Local Setup

### Prerequisites
* **Python 3.11+** and **Node.js 18+**
* **MongoDB Atlas** cluster (M0 free tier works) with Atlas Vector Search and Atlas Search enabled
* **Gemini API key(s)** (up to 3–4 keys supported for rotation)
* **Optional integrations:** Groq API key (fallback LLM), Cloudflare R2 bucket (PDF/page object storage), BharatStock / IndianAPI keys (fundamentals & shareholding), NewsData.io / GNews keys (news beyond Google RSS), Tavily API key (web search beyond DuckDuckGo), Gmail app password (email OTP), Google OAuth Client ID, and Sentry DSN

### 1. Backend Setup

```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate
source venv/bin/activate

pip install -r requirements.txt
```

Create `backend/.env` with your configuration (see the environment reference below), seed the demo portfolio, and start FastAPI:

```bash
# Seed demo user (demo@portsense.in / Demo@1234) and multi-asset holdings
python -m app.database.seeding_data.seed_demo

# Run API server on http://localhost:8000
uvicorn main:app --reload
```

Interactive OpenAPI docs will be available at `http://localhost:8000/docs`.

<details>
<summary><b>Backend Environment Variables Reference</b></summary>

| Variable | Required | Default / Notes |
|---|---|---|
| `MONGO_URI` | Yes | MongoDB Atlas connection string |
| `MONGO_DB_NAME` | Optional | Overrides DB name in `MONGO_URI` |
| `JWT_SECRET` | Yes | HS256 signing secret for session cookies |
| `GEMINI_API_KEY_1` (`_2`, `_3`, `_4`) / `GENERATION_API_KEY` | Yes | Gemini keys rotated round-robin for generation |
| `EMBEDDING_API_KEY` / `GEMINI_API_KEY` | Yes | Gemini key for `gemini-embedding-2` |
| `EMBEDDING_MODEL` / `EMBEDDING_DIMENSIONS` | Optional | Defaults: `gemini-embedding-2`, `768` |
| `MODEL_SUPERVISOR`, `MODEL_GENERATION`, `MODEL_ADVISORY`, `MODEL_PORTFOLIO_RISK`, `MODEL_MARKET_RESEARCH` | Optional | Task routing specs formatted as `provider:model` (e.g. `gemini:gemini-2.5-flash`, `groq:llama-3.3-70b-versatile`) |
| `MODEL_*_FALLBACK` / `GROQ_API_KEY` | Optional | Comma-separated `provider:model` fallback chain on 429/timeout |
| `RAG_DB` / `RAG_COLLECTION` / `RAG_KEYWORD_INDEX` | Optional | Defaults: `portsense_rag`, `rag_documents`, `rag_text_index` |
| `AI_CENTRE_USE_LANGGRAPH` | Optional | Default `true` (4-agent `StateGraph`) |
| `R2_ACCOUNT_ID` (or `R2_ENDPOINT_URL`), `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | Optional | Enables Cloudflare R2 PDF & page PNG storage + presigned URLs |
| `BHARATSTOCK_API_KEY` / `INDIANAPI_KEY` | Optional | Primary/backup NSE financials, shareholding, corporate actions |
| `NEWSDATA_API_KEY` / `GNEWS_STUDENT_KEY` / `GNEWS_PERSONAL_KEY` | Optional | Primary/secondary news APIs before Google News RSS fallback |
| `TAVILY_API_KEY` | Optional | Live web search for `MarketResearchAgent` (falls back to DuckDuckGo) |
| `GOOGLE_CLIENT_ID`, `MAIL_USER`, `MAIL_PASS` | Optional | Google OAuth Sign-In and Gmail SMTP OTP emails |
| `ALLOWED_ORIGINS`, `COOKIE_SECURE`, `RATE_LIMIT_*` | Optional | CORS allowlist (`http://localhost:5173`), cookie security, tiered limits |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE`, `LOG_JSON` | Optional | Scrubbed Sentry telemetry & structured JSON logging |

</details>

<details>
<summary><b>MongoDB Atlas Search &amp; Vector Index Definitions (portsense_rag.rag_documents)</b></summary>

Startup automatically creates standard MongoDB indexes and attempts to verify/create `rag_vector_index` on Atlas. Create/verify both Atlas Search indexes on `portsense_rag.rag_documents` if your cluster requires manual index provisioning:

**1. Vector Index (`rag_vector_index`)**
```json
{
  "name": "rag_vector_index",
  "type": "vectorSearch",
  "definition": {
    "fields": [
      {
        "type": "vector",
        "path": "embedding",
        "numDimensions": 768,
        "similarity": "cosine"
      },
      { "type": "filter", "path": "source" },
      { "type": "filter", "path": "user_id" },
      { "type": "filter", "path": "ticker" },
      { "type": "filter", "path": "published_at" },
      { "type": "filter", "path": "created_at" }
    ]
  }
}
```

**2. Keyword Index (`rag_text_index`)**
```json
{
  "name": "rag_text_index",
  "type": "search",
  "definition": {
    "mappings": {
      "dynamic": false,
      "fields": {
        "text": { "type": "string" },
        "title": { "type": "string" },
        "doc_name": { "type": "string" },
        "company": { "type": "string" },
        "description": { "type": "string" },
        "content": { "type": "string" },
        "source": { "type": "token" },
        "user_id": { "type": "token" },
        "ticker": { "type": "token" },
        "created_at": { "type": "date" },
        "published_at": { "type": "date" }
      }
    }
  }
}
```

</details>

### 2. Frontend Setup

The frontend calls `/api/*` on the same origin (`withCredentials: true`). In local development, [vite.config.js](frontend/vite.config.js) automatically proxies `/api` to `http://localhost:8000` (overridable via `VITE_DEV_API_TARGET`).

```bash
cd frontend
npm install

# Optional frontend/.env (only needed for Google Sign-In or Sentry)
# VITE_GOOGLE_CLIENT_ID=your-google-oauth-client-id
# VITE_SENTRY_DSN=your-frontend-sentry-dsn
# VITE_DEV_API_TARGET=http://localhost:8000

npm run dev
```

---

## Testing

The repository includes automated backend and frontend test suites covering security boundaries (IDOR, CSRF, SSRF, token revocation, Sentry scrubbing), multi-agent LangGraph routing/tools/checkpointer/HITL resume, hybrid retrieval fusion, multimodal PDF/R2 ingestion, and session chat UX:

```bash
# Backend unit & integration tests (from backend/)
pytest tests

# Frontend production build & lint (from frontend/)
npm run build
npm run lint

# Frontend Node tests (from frontend/)
node --test tests/phase1AuthProxy.test.mjs tests/phase2SentryScrubbing.test.mjs tests/startupHealth.test.mjs
```

---

## Project Structure

```text
PortSense/
├── backend/
│   ├── main.py                              # FastAPI app, middleware stack, /health, router registration
│   ├── requirements.txt
│   ├── app/
│   │   ├── ai_centre/
│   │   │   ├── agents/                      # Supervisor, PortfolioRisk, MarketResearch, RebalancingAdvisory
│   │   │   ├── generation/                  # Provider-independent answer synthesis + streaming
│   │   │   ├── memory/                      # UserMemoryStore (durable risk/sector preferences & notes)
│   │   │   ├── orchestration/               # 4-agent LangGraph StateGraph, MongoDBSaver, interrupt() HITL
│   │   │   ├── prompts/                     # Prompt templates with untrusted-data boundaries
│   │   │   ├── retrieval/                   # Atlas Vector + Keyword adapters & RRF (k=60) hybrid fusion
│   │   │   ├── routing/                     # Intent classification & query rewriting contracts
│   │   │   ├── session/                     # AICentreSessionStore (sessions & bounded turn history)
│   │   │   └── tools/                       # 9 read-only LangChain @tool wrappers & BusinessToolExecutor
│   │   ├── auth/                            # Cookie auth, OTP verify/reset, Google OAuth, RBAC, deletion
│   │   ├── business_logic/                  # Beta, XIRR benchmark, diversification, risk, stress test, MF/FD
│   │   ├── core/                            # Typed AppSettings, CSRF/cookies/RBAC/tokens, rate limit, headers
│   │   ├── database/                        # Motor lifecycle, index setup, seeding_data/seed_demo.py
│   │   ├── documents/                       # PyMuPDF page-by-page parser (text, tables, 150 DPI PNGs)
│   │   ├── external_services/mail/          # Async Gmail SMTP OTP mailer
│   │   ├── fundamentals/                    # BharatStock primary, IndianAPI backup, yfinance fallback
│   │   ├── gemini/                          # Portfolio rebalancing & user-doc Q&A prompt helpers
│   │   ├── infrastructure/                  # MongoCacheRepository, Cloudflare R2 client, Sentry, SafeHTTPClient
│   │   ├── llm/                             # Model factory + Gemini & Groq adapters with fallback chains
│   │   ├── market_data/                     # NSE EQUITY_L.csv master + MarketDataService
│   │   ├── news/                            # NewsData.io -> GNews -> RSS + Gemini Flash batch sentiment
│   │   ├── rag/                             # Multimodal chunker, Gemini Embedding 2, R2 upload, index guard
│   │   ├── routes/                          # FastAPI HTTP & SSE routers
│   │   └── schemas/                         # Pydantic request/response models
│   └── tests/                               # 15 pytest suites (security, AI Centre, providers, multimodal RAG)
└── frontend/
    ├── vercel.json                          # Same-origin /api/* reverse proxy to Render
    ├── vite.config.js                       # Dev /api proxy + Sentry hidden source map plugin
    ├── src/
    │   ├── axios/api.js                     # Same-origin Axios client with CSRF header injection
    │   ├── components/                      # StockIntelDrawer, ServerWakeupGate, TopNav, BottomNav, DemoBanner
    │   ├── context/AuthContext.jsx
    │   ├── hooks/                           # useAuth, useGoogleAuth
    │   ├── observability/sentry.js          # Frontend Sentry init + PII/chat/secret scrubbing
    │   ├── pages/                           # Dashboard, Analytics, Correlation, Tax, Comparison, News, AI Center, Account
    │   ├── performance/prefetchPages.js
    │   └── utils/                           # aiCentreSessions (SSE & session manager), startupHealth
    └── tests/                               # Node .mjs unit tests (sessions, auth proxy, Sentry scrubbing, health)
```

---

## Roadmap

* [ ] Bond support as a first-class asset type (coupon-based valuation rather than quarterly compounding)
* [ ] Historical mutual fund NAV per month in **What If?** timeline
* [ ] Portfolio analytics & tax summary export to PDF
* [ ] Email price & sentiment alerts for watchlist items
* [ ] Multi-currency support for NRI investors
* [ ] Admin document management UI (list and delete shared company knowledge base documents via `/api/admin/docs/{doc_id}`)
* [ ] Inline clickable chunk/page viewer inside AI Center citations

---

## Disclaimer

Tax estimates are indicative only. Sentiment classifications, stock intelligence verdicts, and AI rebalancing insights are generated for informational and educational purposes and do not constitute investment or financial advice. RAG-retrieved context is sourced from uploaded research documents and third-party news APIs — always verify figures against official NSE/SEBI filings and consult a SEBI-registered investment advisor before making investment decisions.

---

<div align="center">

Built with **FastAPI · React · LangGraph · Gemini · Groq · MongoDB Atlas · Cloudflare R2**  
Hosted on **Vercel + Render** · Market data via **NSE / yfinance / MFAPI.in / BharatStock / IndianAPI**

**[Launch PortSense Live Demo →](https://port-sense-tau.vercel.app/)**

</div>
