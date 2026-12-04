import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Bookmark,
  CheckCircle2,
  Eye,
  FileSearch,
  FileText,
  MessageSquarePlus,
  PanelLeft,
  PanelRight,
  PieChart,
  Send,
  Sparkles,
  Trash2,
  TrendingUp,
  Upload,
  Wrench,
  X,
  ExternalLink,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import api from "../axios/api";
import AiRichResponse from "../components/AiRichResponse";
import Modal from "../components/Modal";
import {
  buildUploadPayload,
  createSessionChatManager,
  extractSelectableTickers,
  resolveEffectiveAskTicker,
  validateUploadForm,
} from "../utils/aiCentreSessions";

const companyDocumentTypes = [
  { label: "Annual Report", value: "annual_report" },
  { label: "Quarterly Report", value: "quarterly_report" },
  { label: "Earnings Call", value: "earnings_call" },
  { label: "Presentation", value: "presentation" },
  { label: "FAQ", value: "faq" },
  { label: "Policy", value: "policy" },
];

const personalDocumentTypes = [
  { label: "FAQ", value: "faq" },
  { label: "Policy", value: "policy" },
  { label: "Presentation", value: "presentation" },
  { label: "Earnings Call", value: "earnings_call" },
  { label: "Quarterly Report", value: "quarterly_report" },
  { label: "Annual Report", value: "annual_report" },
];

const STARTER_PROMPTS = [
  "Explain my portfolio's sector concentration",
  "Summarize key risks in my uploaded documents",
  "Which holdings contribute most to my portfolio beta?",
];

const ANALYST_WORKFLOWS = [
  {
    id: "portfolio",
    title: "Portfolio Analyst",
    subtitle: "Allocation, attribution & top holdings performance",
    icon: "PieChart",
    accent: "#fb923c",
    defaultHorizon: "1Y",
    buildPrompt: ({ ticker, horizon }) =>
      `Analyze my portfolio performance, sector allocation, and key return drivers over ${horizon}${ticker ? `, with a focus on ${ticker}` : ""}. Present a structured summary table of top holdings and concentration.`,
  },
  {
    id: "risk",
    title: "Risk Intelligence",
    subtitle: "Beta contribution, volatility & drawdown drivers",
    icon: "Activity",
    accent: "#38bdf8",
    defaultHorizon: "6M",
    buildPrompt: ({ ticker, horizon }) =>
      `Run a risk intelligence check on my portfolio over ${horizon}${ticker ? ` focusing on ${ticker}` : ""}: identify which holdings contribute most to portfolio beta, sector concentration risks, and volatility.`,
  },
  {
    id: "documents",
    title: "Document Research",
    subtitle: "Cited Hybrid RAG across uploaded PDFs & filings",
    icon: "FileSearch",
    accent: "#4ade80",
    defaultHorizon: "Latest",
    buildPrompt: ({ ticker }) =>
      `Search my uploaded research documents${ticker ? ` for ${ticker}` : ""} and summarize key financial highlights, management guidance, and risk factors with exact page citations.`,
  },
  {
    id: "market",
    title: "Market & Tax",
    subtitle: "XIRR, capital gains tax & market intelligence",
    icon: "TrendingUp",
    accent: "#a78bfa",
    defaultHorizon: "FY",
    buildPrompt: ({ ticker, horizon }) =>
      `Evaluate my portfolio XIRR, LTCG/STCG tax exposure (${horizon}), and current market sentiment${ticker ? ` for ${ticker}` : ""}. Include actionable recommendations.`,
  },
];

const SAVED_RESEARCH_KEY = "portsense_saved_research_v1";

const loadSavedResearch = () => {
  try {
    const raw = localStorage.getItem(SAVED_RESEARCH_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

const groupSessionsByTime = (sessions) => {
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const sevenDaysAgo = startOfToday - 7 * 24 * 60 * 60 * 1000;
  const groups = { Today: [], "Previous 7 Days": [], Older: [] };

  for (const s of sessions || []) {
    const ts = new Date(s?.updated_at || s?.created_at || Date.now()).getTime();
    if (ts >= startOfToday) {
      groups.Today.push(s);
    } else if (ts >= sevenDaysAgo) {
      groups["Previous 7 Days"].push(s);
    } else {
      groups.Older.push(s);
    }
  }
  return Object.entries(groups).filter(([, list]) => list.length > 0);
};

const shellStyle = {
  minHeight: "100vh",
  background: "transparent",
  color: "#e2e8f0",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
  padding: "0.75rem 0.9rem 4.25rem",
};

const cardStyle = {
  borderRadius: "1rem",
  border: "1px solid rgba(255, 255, 255, 0.1)",
  backgroundColor: "rgba(255, 255, 255, 0.03)",
  backdropFilter: "blur(14px)",
  WebkitBackdropFilter: "blur(14px)",
};

const inputStyle = {
  background: "rgba(10, 14, 24, 0.72)",
  border: "1px solid rgba(255, 255, 255, 0.14)",
  color: "#f8fafc",
  borderRadius: "10px",
  padding: "9px 12px",
  fontSize: "0.9rem",
  width: "100%",
  boxSizing: "border-box",
};

const emptyUploadResult = {
  ticker: "",
  company: "",
  document_type: "",
  chunks_stored: null,
};

const createUploadState = (defaultDocumentType) => ({
  ticker: "",
  company: "",
  documentType: defaultDocumentType,
  file: null,
  customName: "",
  uploading: false,
  error: "",
  success: "",
  result: emptyUploadResult,
});

const getDocumentTypeLabel = (documentTypes, value) =>
  documentTypes.find((type) => type.value === value)?.label || value || "Document";

const getUploadMessage = (error) =>
  error?.response?.data?.detail ||
  error?.response?.data?.message ||
  "Unable to upload document.";

const formatTimestamp = (value) => {
  try {
    return new Intl.DateTimeFormat("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value));
  } catch {
    return "Just now";
  }
};

const normalizeChunksStored = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : (value ?? null);
};

export default function AiCentrePage() {
  const { isAdmin } = useAuth();

  // Sidebar & modal state
  const [workspaceMode, setWorkspaceMode] = useState("workspace"); // "workspace" | "vault"
  const [leftSidebarOpen, setLeftSidebarOpen] = useState(true);
  const [sidebarTab, setSidebarTab] = useState("chats"); // "chats" | "docs"
  const [leftTab, setLeftTab] = useState("chats"); // "chats" | "saved"
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [rightTab, setRightTab] = useState("evidence"); // "evidence" | "tools" | "docs"
  const [inspectedMessage, setInspectedMessage] = useState(null);
  const [savedResearch, setSavedResearch] = useState(() => loadSavedResearch());
  const [activeWorkflowId, setActiveWorkflowId] = useState(null);
  const [workflowTicker, setWorkflowTicker] = useState("");
  const [workflowHorizon, setWorkflowHorizon] = useState("1Y");
  const [docPreview, setDocPreview] = useState(null); // { id, name, url, ticker, company }
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [uploadModalOpen, setUploadModalOpen] = useState(false);
  const [uploadMode, setUploadMode] = useState("personal"); // "personal" | "company"

  // Upload forms
  const [companyForm, setCompanyForm] = useState(() =>
    createUploadState(companyDocumentTypes[0].value),
  );
  const [personalForm, setPersonalForm] = useState(() =>
    createUploadState(personalDocumentTypes[0].value),
  );

  // Persisted + session uploaded docs
  const [persistedDocs, setPersistedDocs] = useState([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [docsError, setDocsError] = useState("");
  const [recentPersonalUploads, setRecentPersonalUploads] = useState([]);
  const [deletingDocId, setDeletingDocId] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(null); // { type: "session" | "doc", id, label }
  const [uploadJobs, setUploadJobs] = useState([]);

  // Chat state
  const [askQuestion, setAskQuestion] = useState("");
  const [askTicker, setAskTicker] = useState("");
  const [sessionState, setSessionState] = useState({
    sessions: [],
    activeSessionId: null,
    messages: [],
    sessionsLoading: false,
    sessionsError: "",
    messagesLoading: false,
    askLoading: false,
    askError: "",
    agentSteps: [],
    streamingText: "",
  });

  const sessionManagerRef = useRef(null);
  if (!sessionManagerRef.current) {
    sessionManagerRef.current = createSessionChatManager({
      apiClient: api,
      onStateChange: setSessionState,
    });
  }

  const {
    sessions,
    activeSessionId,
    messages: chatMessages,
    sessionsLoading,
    sessionsError,
    messagesLoading,
    askLoading,
    askError,
    agentSteps = [],
    streamingText = "",
  } = sessionState;

  const messagesEndRef = useRef(null);
  const streamTargetRef = useRef("");
  const prevAskLoadingRef = useRef(false);
  const [displayedStreamText, setDisplayedStreamText] = useState("");
  const [revealingMsgIndex, setRevealingMsgIndex] = useState(null);

  useEffect(() => {
    setDisplayedStreamText("");
    setRevealingMsgIndex(null);
    streamTargetRef.current = "";
  }, [activeSessionId]);

  useEffect(() => {
    if (askLoading) {
      streamTargetRef.current = streamingText;
      setRevealingMsgIndex(null);
    } else if (prevAskLoadingRef.current && chatMessages.length > 0) {
      const lastIdx = chatMessages.length - 1;
      const lastMsg = chatMessages[lastIdx];
      if (lastMsg?.role === "assistant" && lastMsg.text) {
        if (displayedStreamText.length < lastMsg.text.length) {
          streamTargetRef.current = lastMsg.text;
          setRevealingMsgIndex(lastIdx);
        } else {
          setDisplayedStreamText("");
          setRevealingMsgIndex(null);
        }
      }
    }
    prevAskLoadingRef.current = askLoading;
  }, [askLoading, streamingText, chatMessages, displayedStreamText.length]);

  useEffect(() => {
    if (!askLoading && revealingMsgIndex === null) return undefined;
    let rafId = 0;
    const step = () => {
      const target = streamTargetRef.current || "";
      setDisplayedStreamText((prev) => {
        if (prev.length >= target.length) {
          if (!askLoading && revealingMsgIndex !== null) {
            setRevealingMsgIndex(null);
            return "";
          }
          return prev;
        }
        const remaining = target.length - prev.length;
        const chunkLen = Math.max(3, Math.ceil(remaining / 14));
        return target.slice(0, prev.length + chunkLen);
      });
      rafId = window.requestAnimationFrame(step);
    };
    rafId = window.requestAnimationFrame(step);
    return () => window.cancelAnimationFrame(rafId);
  }, [askLoading, revealingMsgIndex]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: askLoading || revealingMsgIndex !== null ? "auto" : "smooth",
      block: "end",
    });
  }, [chatMessages.length, displayedStreamText, askLoading, revealingMsgIndex]);

  const loadUserDocs = useCallback(async () => {
    setDocsLoading(true);
    setDocsError("");
    try {
      const res = await api.get("/api/user/docs");
      const docs = Array.isArray(res?.data?.documents) ? res.data.documents : [];
      setPersistedDocs(docs);
    } catch {
      setDocsError("Unable to load uploaded documents.");
    } finally {
      setDocsLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "AI Center | PortSense";
  }, []);

  useEffect(() => {
    if (!mobileSidebarOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        setMobileSidebarOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileSidebarOpen]);

  useEffect(() => {
    sessionManagerRef.current?.loadSessions();
    loadUserDocs();
  }, [loadUserDocs]);

  // Merge recent session uploads (which have company/chunks) with persisted docs from /api/user/docs
  const allDocuments = useMemo(() => {
    const byId = new Map();
    for (const item of recentPersonalUploads) {
      if (item?.id) {
        byId.set(item.id, item);
      }
    }
    for (const doc of persistedDocs) {
      const id = doc?.document_id || doc?.doc_id;
      if (!id) continue;
      if (!byId.has(id)) {
        byId.set(id, {
          id,
          company: doc?.company || "",
          ticker: doc?.ticker || "",
          documentType: doc?.document_type || "faq",
          fileName: doc?.doc_name || "Document",
          uploadedAt: doc?.created_at || Date.now(),
          chunksStored: doc?.chunks_stored ?? null,
        });
      }
    }
    return Array.from(byId.values());
  }, [persistedDocs, recentPersonalUploads]);

  const uploadedTickerOptions = useMemo(
    () => extractSelectableTickers(allDocuments),
    [allDocuments],
  );

  const resolvedAskTicker = useMemo(
    () =>
      resolveEffectiveAskTicker({
        manualTicker: askTicker,
        selectableTickers: uploadedTickerOptions,
      }),
    [askTicker, uploadedTickerOptions],
  );

  useEffect(() => {
    if (askTicker && !uploadedTickerOptions.includes(askTicker)) {
      setAskTicker("");
    }
  }, [askTicker, uploadedTickerOptions]);

  const submitUpload = async ({
    event,
    endpoint,
    formState,
    setFormState,
    documentTypes,
    successLabel,
    trackRecentUpload,
    requireMetadata = false,
  }) => {
    event.preventDefault();
    const formElement = event.currentTarget;

    setFormState((previous) => ({
      ...previous,
      error: "",
      success: "",
    }));

    const validationError = validateUploadForm({ formState, requireMetadata });
    if (validationError) {
      setFormState((previous) => ({
        ...previous,
        error: validationError,
      }));
      return;
    }

    const origName = formState.file?.name || "Document.pdf";
    const extMatch = /\.([a-z0-9]+)$/i.exec(origName);
    const origExt = extMatch ? `.${extMatch[1]}` : ".pdf";
    const trimmedCustom = String(formState.customName || "").trim();
    const fileName = trimmedCustom
      ? /\.(pdf|txt)$/i.test(trimmedCustom)
        ? trimmedCustom
        : `${trimmedCustom}${origExt}`
      : origName;
    const uploadFile =
      trimmedCustom && fileName !== origName && typeof File !== "undefined"
        ? new File([formState.file], fileName, { type: formState.file.type })
        : formState.file;
    const jobId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `job-${Date.now()}-${Math.random().toString(16).slice(2)}`;

    setFormState((previous) => ({
      ...previous,
      uploading: true,
      error: "",
      success: "",
    }));

    // Close modal immediately and show live progress in Document Vault & mobile Docs tab
    setUploadModalOpen(false);
    setSidebarTab("docs");
    setWorkspaceMode("vault");
    setUploadJobs((prev) => [
      {
        jobId,
        fileName,
        stage: "validating",
        label: "Uploading document...",
        progress: 6,
        done: false,
        error: "",
      },
      ...prev,
    ]);

    let pollingActive = true;
    const pollTimer = setInterval(async () => {
      if (!pollingActive) return;
      try {
        const statusRes = await api.get(
          `/api/user/upload-status/${encodeURIComponent(jobId)}`,
        );
        const st = statusRes?.data;
        if (st && pollingActive) {
          setUploadJobs((prev) =>
            prev.map((job) =>
              job.jobId === jobId
                ? {
                    ...job,
                    stage: st.stage || job.stage,
                    label: st.label || job.label,
                    progress:
                      typeof st.progress === "number" ? st.progress : job.progress,
                    done: Boolean(st.done),
                    error: st.error || "",
                  }
                : job,
            ),
          );
        }
      } catch {
        // Ignore 404 before job registers on backend
      }
    }, 450);

    try {
      const formData = buildUploadPayload({
        file: uploadFile,
        ticker: formState.ticker,
        company: formState.company,
        documentType: formState.documentType,
      });
      formData.append("job_id", jobId);

      const response = await api.post(endpoint, formData);
      const payload = response?.data || {};
      pollingActive = false;
      clearInterval(pollTimer);

      const nextResult = {
        ticker: payload.ticker ?? (formState.ticker.trim().toUpperCase() || null),
        company: payload.company ?? (formState.company.trim() || null),
        document_type: String(payload.document_type || formState.documentType),
        chunks_stored: normalizeChunksStored(payload.chunks_stored),
      };

      setFormState(() => ({
        ...createUploadState(documentTypes[0].value),
        success: successLabel,
        result: nextResult,
      }));

      setUploadJobs((prev) =>
        prev.map((job) =>
          job.jobId === jobId
            ? {
                ...job,
                stage: "completed",
                label: "Indexed successfully",
                progress: 100,
                done: true,
                error: "",
              }
            : job,
        ),
      );
      setTimeout(() => {
        setUploadJobs((prev) => prev.filter((job) => job.jobId !== jobId));
      }, 1800);

      if (trackRecentUpload) {
        setRecentPersonalUploads((previous) => [
          {
            id:
              payload.doc_id ||
              `${Date.now()}-${Math.random().toString(16).slice(2)}`,
            ticker: nextResult.ticker,
            company: nextResult.company,
            documentType: nextResult.document_type,
            chunksStored: nextResult.chunks_stored,
            fileName,
            uploadedAt: Date.now(),
          },
          ...previous,
        ]);
        loadUserDocs();
        setSidebarTab("docs");
      }

      formElement?.reset?.();
    } catch (error) {
      pollingActive = false;
      clearInterval(pollTimer);
      const errMsg = getUploadMessage(error);
      setUploadJobs((prev) =>
        prev.map((job) =>
          job.jobId === jobId
            ? {
                ...job,
                stage: "failed",
                label: "Upload failed",
                progress: 100,
                done: true,
                error: errMsg,
              }
            : job,
        ),
      );
      setFormState((previous) => ({
        ...previous,
        uploading: false,
        error: errMsg,
        success: "",
      }));
      return;
    }

    setFormState((previous) => ({
      ...previous,
      uploading: false,
    }));
  };

  const handleDeleteDoc = async (docId) => {
    if (!docId || deletingDocId) return;
    setDeletingDocId(docId);
    setDocsError("");
    try {
      await api.delete(`/api/user/docs/${encodeURIComponent(docId)}`);
      setPersistedDocs((prev) =>
        prev.filter((d) => (d.document_id || d.doc_id) !== docId),
      );
      setRecentPersonalUploads((prev) => prev.filter((d) => d.id !== docId));
    } catch (error) {
      setDocsError(
        error?.response?.data?.detail || "Unable to delete document.",
      );
    } finally {
      setDeletingDocId(null);
    }
  };

  const handleOpenDoc = async (docId, meta = null) => {
    if (!docId) return;
    try {
      const res = await api.get(`/api/user/docs/${encodeURIComponent(docId)}/url`);
      if (res?.data?.url) {
        const matchedDoc =
          meta || allDocuments.find((d) => d.id === docId) || {};
        setDocPreview({
          id: docId,
          name: matchedDoc.fileName || matchedDoc.company || "Document Preview",
          company: matchedDoc.company || "",
          ticker: matchedDoc.ticker || "",
          url: res.data.url,
        });
      }
    } catch {
      setDocsError("Document preview unavailable.");
    }
  };

  const handleAskDocument = (doc) => {
    if (!doc) return;
    if (doc.ticker && uploadedTickerOptions.includes(doc.ticker)) {
      setAskTicker(doc.ticker);
    }
    const label = doc.company || doc.fileName || "this document";
    setAskQuestion(`Analyze ${label} and summarize key takeaways, metrics, and risks with page citations.`);
    setDocPreview(null);
    setWorkspaceMode("workspace");
    setMobileSidebarOpen(false);
  };

  const handleToggleSaveResearch = useCallback((message) => {
    if (!message?.text) return;
    const id = `${message.timestamp}-${message.text.slice(0, 32)}`;
    setSavedResearch((prev) => {
      const exists = prev.some((item) => item.id === id);
      const next = exists
        ? prev.filter((item) => item.id !== id)
        : [
            {
              id,
              title:
                message.text
                  .split("\n")
                  .find((l) => l.trim())
                  ?.replace(/^#+\s*/, "")
                  .slice(0, 72) || "Saved Analysis",
              text: message.text,
              timestamp: message.timestamp || Date.now(),
              sourcesCount: Array.isArray(message.response?.sources)
                ? message.response.sources.length
                : 0,
              toolsCount: Array.isArray(message.response?.tool_results)
                ? message.response.tool_results.length
                : 0,
              response: message.response || null,
            },
            ...prev,
          ].slice(0, 25);
      try {
        localStorage.setItem(SAVED_RESEARCH_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage quota errors
      }
      return next;
    });
  }, []);

  const handleExportReport = useCallback((message) => {
    if (!message?.text) return;
    const lines = [
      "# PortSense AI · Financial Intelligence Report",
      `Generated: ${formatTimestamp(message.timestamp || Date.now())}`,
      "",
      "## Analysis",
      message.text,
    ];
    const sources = Array.isArray(message.response?.sources)
      ? message.response.sources
      : [];
    if (sources.length > 0) {
      lines.push("", "## Evidence & Citations");
      sources.forEach((s, idx) => {
        const pageStr = typeof s?.page === "number" ? ` (p. ${s.page})` : "";
        lines.push(`${idx + 1}. ${s?.citation || "Source"}${pageStr} — ${s?.source || ""}`);
      });
    }
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `portsense-analysis-${new Date().toISOString().slice(0, 10)}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, []);

  const handleInspectEvidence = useCallback((tab, message) => {
    setInspectedMessage(message);
    setRightTab(tab);
    setInspectorOpen(true);
  }, []);

  const handleSendPromptDirect = useCallback(
    async (promptText, overrideTicker = null) => {
      const trimmed = String(promptText || "").trim();
      if (!trimmed || askLoading) return;
      const ticker = overrideTicker || resolvedAskTicker || undefined;
      setAskQuestion("");
      await sessionManagerRef.current?.sendQuestion({ question: trimmed, ticker });
    },
    [askLoading, resolvedAskTicker],
  );

  const handleRunWorkflow = async () => {
    const wf = ANALYST_WORKFLOWS.find((w) => w.id === activeWorkflowId);
    if (!wf || askLoading) return;
    const prompt = wf.buildPrompt({
      ticker: workflowTicker || resolvedAskTicker,
      horizon: workflowHorizon || wf.defaultHorizon,
    });
    if (workflowTicker && uploadedTickerOptions.includes(workflowTicker)) {
      setAskTicker(workflowTicker);
    }
    setActiveWorkflowId(null);
    await handleSendPromptDirect(prompt, workflowTicker || null);
  };

  useEffect(() => {
    const latestRich = [...chatMessages]
      .reverse()
      .find(
        (m) =>
          m.role === "assistant" &&
          ((Array.isArray(m.response?.sources) && m.response.sources.length > 0) ||
            (Array.isArray(m.response?.tool_results) && m.response.tool_results.length > 0)),
      );
    if (latestRich) {
      setInspectedMessage(latestRich);
    } else if (chatMessages.length === 0) {
      setInspectedMessage(null);
    }
  }, [chatMessages]);

  const submitAskAi = async (event) => {
    event.preventDefault();
    const question = askQuestion.trim();
    if (!question) {
      setSessionState((previous) => ({
        ...previous,
        askError: "Please enter a question first.",
      }));
      return;
    }
    if (askLoading) return;

    const ticker = resolvedAskTicker || undefined;
    setAskQuestion("");
    await sessionManagerRef.current?.sendQuestion({ question, ticker });
  };

  const renderToolResults = (results) => {
    if (!Array.isArray(results) || results.length === 0) return null;

    return (
      <details style={{ marginTop: "0.75rem" }}>
        <summary style={{ cursor: "pointer", color: "#cbd5e1", fontWeight: 700, fontSize: "0.82rem" }}>
          Tool execution ({results.length})
        </summary>
        <div style={{ display: "grid", gap: "0.5rem", marginTop: "0.5rem" }}>
          {results.map((tool, index) => {
            const name = String(tool?.name || "Unknown tool");
            const succeeded = tool?.success === true;
            return (
              <div
                key={`${name}-${index}`}
                style={{
                  border: "1px solid rgba(255,255,255,0.08)",
                  borderRadius: "0.6rem",
                  padding: "0.65rem",
                  background: "rgba(15, 23, 42, 0.6)",
                  fontSize: "0.8rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                  <strong>{name}</strong>
                  <span style={{ color: succeeded ? "#86efac" : "#fca5a5" }}>
                    {succeeded ? "Succeeded" : "Failed"}
                  </span>
                </div>
                {succeeded && tool?.output ? (
                  <pre
                    style={{
                      margin: "0.45rem 0 0",
                      whiteSpace: "pre-wrap",
                      overflowWrap: "anywhere",
                      color: "#cbd5e1",
                      fontSize: "0.78rem",
                    }}
                  >
                    {JSON.stringify(tool.output, null, 2)}
                  </pre>
                ) : !succeeded ? (
                  <div style={{ marginTop: "0.45rem", color: "#fecaca" }}>
                    {String(tool?.error || "Tool execution failed.")}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </details>
    );
  };

  const renderSources = (response) => {
    const rawSources = Array.isArray(response?.sources) ? response.sources : [];
    const availableSources = Array.isArray(response?.available_sources)
      ? response.available_sources
      : [];
    if (!rawSources.length && !availableSources.length) return null;

    // Deduplicate chunk-level sources into one entry per document with collected page numbers
    const groupedMap = new Map();
    for (const src of rawSources) {
      const key = src?.document_id || src?.citation || "retrieved";
      const existing = groupedMap.get(key) || {
        key,
        citation: src?.citation || "Retrieved source",
        source: src?.source || "-",
        ticker: src?.ticker || null,
        publication_date: src?.publication_date || null,
        pages: new Set(),
        chunkCount: 0,
      };
      if (typeof src?.page === "number" && src.page >= 1) {
        existing.pages.add(src.page);
      }
      existing.chunkCount += 1;
      groupedMap.set(key, existing);
    }
    const groupedSources = Array.from(groupedMap.values());
    const countLabel = groupedSources.length || availableSources.length;

    return (
      <details style={{ marginTop: "0.75rem" }}>
        <summary style={{ cursor: "pointer", color: "#cbd5e1", fontWeight: 700, fontSize: "0.82rem" }}>
          Sources ({countLabel})
        </summary>
        <div style={{ display: "grid", gap: "0.45rem", marginTop: "0.5rem" }}>
          {groupedSources.map((doc) => {
            const sortedPages = Array.from(doc.pages).sort((a, b) => a - b);
            const pageLabel =
              sortedPages.length === 1
                ? `Page ${sortedPages[0]}`
                : sortedPages.length > 1
                  ? `Pages ${sortedPages.join(", ")}`
                  : `${doc.chunkCount} section${doc.chunkCount > 1 ? "s" : ""}`;
            const sourceLabel =
              doc.source === "user_documents"
                ? "My Documents"
                : doc.source === "market_knowledge"
                  ? "Market Knowledge"
                  : doc.source;
            return (
              <div
                key={doc.key}
                style={{ color: "#cbd5e1", fontSize: "0.8rem", lineHeight: 1.45 }}
              >
                <strong>{doc.citation}</strong>
                <div style={{ color: "#94a3b8", fontSize: "0.76rem" }}>
                  {sourceLabel} · {pageLabel}
                  {doc.ticker ? ` · ${doc.ticker}` : ""}
                </div>
              </div>
            );
          })}
          {groupedSources.length === 0 && availableSources.length > 0 && (
            <div style={{ color: "#94a3b8", fontSize: "0.8rem" }}>
              {availableSources.join(", ")}
            </div>
          )}
        </div>
      </details>
    );
  };

  const renderChatsPanel = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem", flex: 1, minHeight: 0, height: "100%" }}>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: "0.25rem",
          padding: "0.2rem",
          borderRadius: "0.65rem",
          background: "rgba(2, 6, 23, 0.55)",
          border: "1px solid rgba(255,255,255,0.06)",
        }}
      >
        {[
          { id: "chats", label: `Chats (${sessions.length})` },
          { id: "saved", label: `Saved (${savedResearch.length})` },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setLeftTab(tab.id)}
            style={{
              border: "none",
              borderRadius: "0.48rem",
              padding: "0.34rem 0.4rem",
              fontSize: "0.73rem",
              fontWeight: 700,
              cursor: "pointer",
              background: leftTab === tab.id ? "rgba(251,146,60,0.18)" : "transparent",
              color: leftTab === tab.id ? "#fdba74" : "#94a3b8",
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {leftTab === "saved" ? (
        <div style={{ overflowY: "auto", display: "grid", gap: "0.45rem", paddingRight: "2px" }}>
          {savedResearch.length === 0 ? (
            <div style={{ color: "#64748b", fontSize: "0.8rem", padding: "0.5rem", lineHeight: 1.5 }}>
              Pin any PortSense AI analysis using the Save button on a response to revisit it here.
            </div>
          ) : (
            savedResearch.map((item) => (
              <div
                key={item.id}
                style={{
                  borderRadius: "0.75rem",
                  border: "1px solid rgba(255,255,255,0.08)",
                  backgroundColor: "rgba(30, 41, 59, 0.42)",
                  padding: "0.6rem 0.7rem",
                  display: "grid",
                  gap: "0.3rem",
                }}
              >
                <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "0.35rem" }}>
                  <button
                    type="button"
                    onClick={() => {
                      handleInspectEvidence("evidence", {
                        role: "assistant",
                        text: item.text,
                        timestamp: item.timestamp,
                        response: item.response,
                      });
                      setAskQuestion(item.text.slice(0, 140));
                    }}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "#f8fafc",
                      fontWeight: 600,
                      fontSize: "0.8rem",
                      textAlign: "left",
                      padding: 0,
                      cursor: "pointer",
                      lineHeight: 1.35,
                    }}
                  >
                    {item.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const next = savedResearch.filter((s) => s.id !== item.id);
                      setSavedResearch(next);
                      try {
                        localStorage.setItem(SAVED_RESEARCH_KEY, JSON.stringify(next));
                      } catch {
                        // Ignore storage errors
                      }
                    }}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "#94a3b8",
                      cursor: "pointer",
                      padding: "4px",
                      flexShrink: 0,
                    }}
                    aria-label={`Remove saved note ${item.title}`}
                    title="Remove saved note"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
                <div style={{ fontSize: "0.68rem", color: "#94a3b8", display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                  <span>{item.sourcesCount} sources</span>
                  <span>·</span>
                  <span>{item.toolsCount} tools</span>
                </div>
              </div>
            ))
          )}
        </div>
      ) : (
        <>
          <button
            type="button"
            onClick={() => {
              setAskQuestion("");
              sessionManagerRef.current?.startNewChat();
              setMobileSidebarOpen(false);
            }}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: "0.45rem",
              width: "100%",
              padding: "0.6rem 0.85rem",
              borderRadius: "0.75rem",
              border: "1px solid rgba(249, 115, 22, 0.45)",
              background: "rgba(249, 115, 22, 0.14)",
              color: "#fdba74",
              fontWeight: 700,
              fontSize: "0.84rem",
              cursor: "pointer",
            }}
          >
            <MessageSquarePlus size={16} />
            New Chat
          </button>

          {sessionsError && (
            <div style={{ color: "#fecaca", fontSize: "0.8rem" }}>{sessionsError}</div>
          )}

          <div style={{ overflowY: "auto", display: "grid", gap: "0.4rem", paddingRight: "2px" }}>
            {sessionsLoading ? (
              <div style={{ color: "#94a3b8", fontSize: "0.82rem", padding: "0.5rem" }}>
                Loading conversations…
              </div>
            ) : sessions.length === 0 ? (
              <div style={{ color: "#64748b", fontSize: "0.82rem", padding: "0.5rem", lineHeight: 1.5 }}>
                No saved conversations yet. Ask a question to start one.
              </div>
            ) : (
              groupSessionsByTime(sessions).map(([groupLabel, groupItems]) => (
                <div key={groupLabel} style={{ display: "grid", gap: "0.2rem", marginBottom: "0.35rem" }}>
                  <div
                    style={{
                      fontSize: "0.66rem",
                      fontWeight: 700,
                      textTransform: "uppercase",
                      letterSpacing: "0.06em",
                      color: "#64748b",
                      padding: "0.25rem 0.5rem 0.1rem",
                    }}
                  >
                    {groupLabel}
                  </div>
                  {groupItems.map((session) => {
                    const isActive = session.session_id === activeSessionId;
                    return (
                      <div
                        key={session.session_id}
                        className={`kb-chat-row${isActive ? " active" : ""}`}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.35rem",
                          borderRadius: "0.55rem",
                          backgroundColor: isActive
                            ? "rgba(249, 115, 22, 0.14)"
                            : "transparent",
                          padding: "0.42rem 0.55rem",
                          transition: "background-color 0.12s ease",
                        }}
                      >
                        <button
                          type="button"
                          onClick={() => {
                            setAskQuestion("");
                            setWorkspaceMode("workspace");
                            sessionManagerRef.current?.selectSession(session.session_id);
                            setMobileSidebarOpen(false);
                          }}
                          style={{
                            background: "transparent",
                            border: "none",
                            color: isActive ? "#fdba74" : "#cbd5e1",
                            cursor: "pointer",
                            fontSize: "0.8rem",
                            fontWeight: isActive ? 600 : 400,
                            padding: 0,
                            textAlign: "left",
                            flex: 1,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                          title={session.title}
                        >
                          {session.title}
                        </button>
                        <button
                          type="button"
                          className="kb-chat-delete"
                          aria-label={`Delete conversation ${session.title}`}
                          onClick={() =>
                            setConfirmDelete({
                              type: "session",
                              id: session.session_id,
                              label: session.title || "this conversation",
                            })
                          }
                          style={{
                            background: "transparent",
                            border: "none",
                            color: "#94a3b8",
                            cursor: "pointer",
                            padding: "4px",
                            display: "flex",
                            alignItems: "center",
                            flexShrink: 0,
                          }}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );

  const renderDocsPanel = () => (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem", flex: 1, minHeight: 0, height: "100%" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingBottom: "0.25rem" }}>
            <span style={{ fontSize: "0.78rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>
              My Documents ({allDocuments.length})
            </span>
          </div>

          {docsError && (
            <div style={{ color: "#fecaca", fontSize: "0.8rem" }}>{docsError}</div>
          )}

          {uploadJobs.length > 0 && (
            <div style={{ display: "grid", gap: "0.45rem" }}>
              {uploadJobs.map((job) => {
                const isFailed = job.stage === "failed";
                const isDone = job.stage === "completed" || job.done;
                const barColor = isFailed
                  ? "#ef4444"
                  : isDone
                    ? "#22c55e"
                    : "#f97316";
                return (
                  <div
                    key={job.jobId}
                    style={{
                      borderRadius: "0.75rem",
                      border: `1px solid ${
                        isFailed
                          ? "rgba(239,68,68,0.35)"
                          : isDone
                            ? "rgba(34,197,94,0.35)"
                            : "rgba(249,115,22,0.35)"
                      }`,
                      backgroundColor: isDone
                        ? "rgba(20, 83, 45, 0.24)"
                        : "rgba(15, 23, 42, 0.8)",
                      padding: "0.6rem 0.7rem",
                      display: "grid",
                      gap: "0.35rem",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "0.4rem",
                      }}
                    >
                      <span
                        style={{
                          fontSize: "0.8rem",
                          fontWeight: 700,
                          color: "#f8fafc",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                        title={job.fileName}
                      >
                        {job.fileName}
                      </span>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.35rem", flexShrink: 0 }}>
                        {isDone ? (
                          <span
                            style={{
                              fontSize: "0.7rem",
                              fontWeight: 700,
                              color: "#4ade80",
                              backgroundColor: "rgba(34,197,94,0.16)",
                              border: "1px solid rgba(34,197,94,0.35)",
                              borderRadius: "999px",
                              padding: "0.1rem 0.45rem",
                            }}
                          >
                            ✓ Indexed
                          </span>
                        ) : (
                          <span
                            style={{
                              fontSize: "0.72rem",
                              fontWeight: 700,
                              color: barColor,
                              fontFamily: "'JetBrains Mono', monospace",
                            }}
                          >
                            {job.progress}%
                          </span>
                        )}
                        {(isFailed || isDone) && (
                          <button
                            type="button"
                            onClick={() =>
                              setUploadJobs((prev) =>
                                prev.filter((item) => item.jobId !== job.jobId),
                              )
                            }
                            style={{
                              background: "transparent",
                              border: "none",
                              color: "#94a3b8",
                              cursor: "pointer",
                              padding: 0,
                              display: "flex",
                            }}
                            aria-label="Dismiss upload status"
                          >
                            <X size={13} />
                          </button>
                        )}
                      </div>
                    </div>
                    {!isDone && (
                      <div
                        style={{
                          width: "100%",
                          height: "6px",
                          borderRadius: "999px",
                          backgroundColor: "rgba(255,255,255,0.08)",
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${job.progress}%`,
                            height: "100%",
                            backgroundColor: barColor,
                            borderRadius: "999px",
                            transition: "width 0.3s ease",
                          }}
                        />
                      </div>
                    )}
                    <div
                      style={{
                        fontSize: "0.72rem",
                        color: isFailed ? "#fca5a5" : isDone ? "#86efac" : "#cbd5e1",
                        lineHeight: 1.35,
                      }}
                    >
                      {isFailed
                        ? job.error || job.label
                        : isDone
                          ? "Ready to query in PortSense AI"
                          : job.label}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <div style={{ overflowY: "auto", display: "grid", gap: "0.5rem", paddingRight: "2px" }}>
            {docsLoading ? (
              <div style={{ color: "#94a3b8", fontSize: "0.82rem", padding: "0.5rem" }}>
                Loading documents…
              </div>
            ) : allDocuments.length === 0 ? (
              <div style={{ color: "#64748b", fontSize: "0.82rem", padding: "0.5rem", lineHeight: 1.5 }}>
                No uploaded documents yet. Upload PDF or TXT research files to ask AI about them.
              </div>
            ) : (
              allDocuments.map((doc) => (
                <div
                  key={doc.id}
                  style={{
                    borderRadius: "0.75rem",
                    border: "1px solid rgba(255, 255, 255, 0.08)",
                    backgroundColor: "rgba(30, 41, 59, 0.45)",
                    padding: "0.65rem 0.75rem",
                    display: "grid",
                    gap: "0.35rem",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "flex-start",
                      justifyContent: "space-between",
                      gap: "0.4rem",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "0.4rem",
                        minWidth: 0,
                      }}
                    >
                      <FileText size={14} style={{ color: "#f97316", flexShrink: 0 }} />
                      <span
                        style={{
                          fontWeight: 700,
                          fontSize: "0.84rem",
                          color: "#f8fafc",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                        title={doc.company || doc.fileName}
                      >
                        {doc.company || doc.fileName || "General Document"}
                      </span>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.25rem", flexShrink: 0 }}>
                      <button
                        type="button"
                        onClick={() => handleOpenDoc(doc.id, doc)}
                        aria-label={`Preview ${doc.company || doc.fileName || "document"}`}
                        title="Preview document"
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#38bdf8",
                          cursor: "pointer",
                          padding: "4px",
                          display: "flex",
                        }}
                      >
                        <Eye size={13} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        disabled={deletingDocId === doc.id}
                        onClick={() =>
                          setConfirmDelete({
                            type: "doc",
                            id: doc.id,
                            label: doc.company || doc.fileName || "this document",
                          })
                        }
                        aria-label={`Delete ${doc.company || doc.fileName || "document"}`}
                        title="Delete document"
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#94a3b8",
                          cursor: "pointer",
                          padding: "4px",
                          display: "flex",
                        }}
                      >
                        <Trash2 size={13} aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                  <div
                    style={{
                      fontSize: "0.75rem",
                      color: "#94a3b8",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                    title={doc.fileName}
                  >
                    {doc.fileName}
                  </div>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "0.35rem",
                      fontSize: "0.7rem",
                      color: "#64748b",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: "0.35rem", flexWrap: "wrap" }}>
                      <span
                        style={{
                          background: "rgba(249,115,22,0.12)",
                          color: "#fdba74",
                          padding: "1px 6px",
                          borderRadius: "999px",
                          fontWeight: 600,
                        }}
                      >
                        {getDocumentTypeLabel(personalDocumentTypes, doc.documentType)}
                      </span>
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "0.2rem",
                          color: "#4ade80",
                          fontWeight: 600,
                        }}
                      >
                        <CheckCircle2 size={10} />
                        Indexed
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleAskDocument(doc)}
                      style={{
                        border: "1px solid rgba(251,146,60,0.35)",
                        backgroundColor: "rgba(251,146,60,0.1)",
                        color: "#fdba74",
                        borderRadius: "999px",
                        padding: "1px 7px",
                        fontSize: "0.68rem",
                        fontWeight: 600,
                        cursor: "pointer",
                      }}
                    >
                      Ask Doc
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
  );

  const renderRightInspector = () => {
    const activeSources = Array.isArray(inspectedMessage?.response?.sources)
      ? inspectedMessage.response.sources
      : [];
    const activeTools = Array.isArray(inspectedMessage?.response?.tool_results)
      ? inspectedMessage.response.tool_results
      : [];

    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem", height: "100%", minHeight: 0 }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(3, 1fr)",
            gap: "0.25rem",
            padding: "0.2rem",
            borderRadius: "0.65rem",
            background: "rgba(2, 6, 23, 0.55)",
            border: "1px solid rgba(255,255,255,0.06)",
          }}
        >
          {[
            { id: "docs", label: `Docs (${allDocuments.length})` },
            { id: "evidence", label: `Evidence (${activeSources.length})` },
            { id: "tools", label: `Tools (${activeTools.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setRightTab(tab.id)}
              style={{
                border: "none",
                borderRadius: "0.48rem",
                padding: "0.35rem 0.3rem",
                fontSize: "0.71rem",
                fontWeight: 700,
                cursor: "pointer",
                background: rightTab === tab.id ? "rgba(251,146,60,0.18)" : "transparent",
                color: rightTab === tab.id ? "#fdba74" : "#94a3b8",
                whiteSpace: "nowrap",
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {rightTab === "docs" ? (
          renderDocsPanel()
        ) : rightTab === "evidence" ? (
          <div style={{ overflowY: "auto", display: "grid", gap: "0.5rem", paddingRight: "2px" }}>
            {activeSources.length === 0 ? (
              <div style={{ color: "#64748b", fontSize: "0.8rem", padding: "0.5rem", lineHeight: 1.5 }}>
                Ask a question or click a Sources badge on an answer to inspect retrieved document excerpts, page numbers, and relevance context.
              </div>
            ) : (
              activeSources.map((src, idx) => (
                <div
                  key={`${src?.document_id || src?.citation || "src"}-${idx}`}
                  style={{
                    borderRadius: "0.75rem",
                    border: "1px solid rgba(56,189,248,0.22)",
                    backgroundColor: "rgba(15, 23, 42, 0.65)",
                    padding: "0.65rem 0.75rem",
                    display: "grid",
                    gap: "0.3rem",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "0.4rem" }}>
                    <strong style={{ fontSize: "0.8rem", color: "#f8fafc", lineHeight: 1.35 }}>
                      {src?.citation || `Source ${idx + 1}`}
                    </strong>
                    {typeof src?.page === "number" && src.page >= 1 && (
                      <span
                        style={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: "0.68rem",
                          color: "#7dd3fc",
                          backgroundColor: "rgba(56,189,248,0.14)",
                          borderRadius: "999px",
                          padding: "1px 6px",
                          flexShrink: 0,
                        }}
                      >
                        p. {src.page}
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: "0.7rem", color: "#94a3b8", display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                    <span>
                      {src?.source === "user_documents"
                        ? "Uploaded PDF"
                        : src?.source === "market_knowledge"
                          ? "Market Knowledge"
                          : src?.source || "Retrieved"}
                    </span>
                    {src?.ticker ? <span>· {src.ticker}</span> : null}
                    {src?.publication_date ? <span>· {src.publication_date}</span> : null}
                  </div>
                  {src?.excerpt && (
                    <div
                      style={{
                        fontSize: "0.75rem",
                        color: "#cbd5e1",
                        lineHeight: 1.45,
                        backgroundColor: "rgba(0,0,0,0.25)",
                        borderRadius: "0.5rem",
                        padding: "0.45rem 0.55rem",
                      }}
                    >
                      {String(src.excerpt).slice(0, 220)}
                    </div>
                  )}
                  {src?.document_id && (
                    <button
                      type="button"
                      onClick={() => handleOpenDoc(src.document_id)}
                      style={{
                        justifySelf: "start",
                        border: "none",
                        background: "transparent",
                        color: "#38bdf8",
                        fontSize: "0.72rem",
                        fontWeight: 600,
                        padding: 0,
                        cursor: "pointer",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "0.25rem",
                      }}
                    >
                      <Eye size={11} />
                      Preview Document
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        ) : (
          <div style={{ overflowY: "auto", display: "grid", gap: "0.55rem", paddingRight: "2px" }}>
            {activeTools.length === 0 ? (
              <div style={{ color: "#64748b", fontSize: "0.8rem", padding: "0.5rem", lineHeight: 1.5 }}>
                Deterministic portfolio calculations and LangGraph tool outputs will appear here when an analysis runs.
              </div>
            ) : (
              activeTools.map((tool, idx) => {
                const succeeded = tool?.success === true;
                const outputEntries =
                  succeeded && tool?.output && typeof tool.output === "object" && !Array.isArray(tool.output)
                    ? Object.entries(tool.output).slice(0, 10)
                    : [];
                return (
                  <div
                    key={`${tool?.name || "tool"}-${idx}`}
                    style={{
                      borderRadius: "0.75rem",
                      border: `1px solid ${succeeded ? "rgba(74,222,128,0.22)" : "rgba(248,113,113,0.3)"}`,
                      backgroundColor: "rgba(15, 23, 42, 0.65)",
                      padding: "0.65rem 0.75rem",
                      display: "grid",
                      gap: "0.35rem",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                      <strong style={{ fontSize: "0.79rem", color: "#f8fafc" }}>
                        {String(tool?.name || "Financial Tool")}
                      </strong>
                      <span
                        style={{
                          fontSize: "0.68rem",
                          fontWeight: 700,
                          color: succeeded ? "#4ade80" : "#fca5a5",
                        }}
                      >
                        {succeeded ? "✓ Verified" : "Failed"}
                      </span>
                    </div>
                    {outputEntries.length > 0 ? (
                      <div style={{ display: "grid", gap: "0.22rem", fontSize: "0.73rem" }}>
                        {outputEntries.map(([k, v]) => (
                          <div
                            key={k}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              gap: "0.5rem",
                              borderBottom: "1px solid rgba(255,255,255,0.05)",
                              paddingBottom: "0.18rem",
                            }}
                          >
                            <span style={{ color: "#94a3b8" }}>{k.replace(/_/g, " ")}</span>
                            <span
                              style={{
                                fontFamily: "'JetBrains Mono', monospace",
                                color: "#e2e8f0",
                                textAlign: "right",
                                maxWidth: "58%",
                                overflow: "hidden",
                                textOverflow: "ellipsis",
                                whiteSpace: "nowrap",
                              }}
                              title={typeof v === "object" ? JSON.stringify(v) : String(v)}
                            >
                              {typeof v === "object" ? JSON.stringify(v) : String(v)}
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : succeeded && tool?.output ? (
                      <pre
                        style={{
                          margin: 0,
                          fontSize: "0.71rem",
                          color: "#cbd5e1",
                          whiteSpace: "pre-wrap",
                          overflowWrap: "anywhere",
                        }}
                      >
                        {JSON.stringify(tool.output, null, 2)}
                      </pre>
                    ) : (
                      <div style={{ fontSize: "0.74rem", color: "#fca5a5" }}>
                        {String(tool?.error || "Tool execution failed.")}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>
    );
  };

  const renderDocumentVault = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", height: "100%", minHeight: 0 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.75rem",
          paddingBottom: "0.5rem",
          borderBottom: "1px solid rgba(255,255,255,0.08)",
        }}
      >
        <div>
          <div style={{ fontSize: "0.95rem", fontWeight: 700, color: "#f8fafc" }}>
            Document Vault · {allDocuments.length} {allDocuments.length === 1 ? "Document" : "Documents"}
          </div>
          <div style={{ fontSize: "0.76rem", color: "#94a3b8" }}>
            Preview indexed PDFs, scope a chat to a specific report, or manage your knowledge base.
          </div>
        </div>
      </div>

      {docsError && (
        <div style={{ color: "#fecaca", fontSize: "0.82rem" }}>{docsError}</div>
      )}

      {/* Live Upload Jobs */}
      {uploadJobs.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "0.6rem" }}>
          {uploadJobs.map((job) => {
            const isFailed = job.stage === "failed";
            const isDone = job.stage === "completed" || job.done;
            const barColor = isFailed ? "#ef4444" : isDone ? "#22c55e" : "#f97316";
            return (
              <div
                key={job.jobId}
                style={{
                  borderRadius: "0.8rem",
                  border: `1px solid ${isFailed ? "rgba(239,68,68,0.35)" : isDone ? "rgba(34,197,94,0.35)" : "rgba(249,115,22,0.35)"}`,
                  backgroundColor: isDone ? "rgba(20, 83, 45, 0.24)" : "rgba(15, 23, 42, 0.78)",
                  padding: "0.7rem 0.85rem",
                  display: "grid",
                  gap: "0.35rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                  <span style={{ fontSize: "0.82rem", fontWeight: 700, color: "#f8fafc", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {job.fileName}
                  </span>
                  <span style={{ fontSize: "0.72rem", fontWeight: 700, color: isDone ? "#4ade80" : barColor }}>
                    {isDone ? "✓ Indexed" : `${job.progress}%`}
                  </span>
                </div>
                {!isDone && (
                  <div style={{ width: "100%", height: "6px", borderRadius: "999px", backgroundColor: "rgba(255,255,255,0.08)", overflow: "hidden" }}>
                    <div style={{ width: `${job.progress}%`, height: "100%", backgroundColor: barColor, borderRadius: "999px", transition: "width 0.3s ease" }} />
                  </div>
                )}
                <div style={{ fontSize: "0.73rem", color: isFailed ? "#fca5a5" : isDone ? "#86efac" : "#cbd5e1" }}>
                  {isFailed ? job.error || job.label : isDone ? "Ready to query in PortSense AI" : job.label}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Spacious Document Grid */}
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", paddingRight: "0.2rem" }}>
        {docsLoading ? (
          <div style={{ color: "#94a3b8", fontSize: "0.86rem", padding: "2rem", textAlign: "center" }}>
            Loading Document Vault…
          </div>
        ) : allDocuments.length === 0 ? (
          <div style={{ color: "#64748b", fontSize: "0.86rem", padding: "2.5rem 1rem", textAlign: "center", lineHeight: 1.6 }}>
            Your Document Vault is empty. Upload a PDF or TXT research report above to index it for Hybrid RAG.
          </div>
        ) : (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
              gap: "0.75rem",
            }}
          >
            {allDocuments.map((doc) => (
              <div
                key={doc.id}
                style={{
                  borderRadius: "0.9rem",
                  border: "1px solid rgba(255,255,255,0.08)",
                  backgroundColor: "rgba(15, 23, 42, 0.55)",
                  padding: "0.85rem 0.95rem",
                  display: "grid",
                  gap: "0.55rem",
                  minWidth: 0,
                  overflow: "hidden",
                }}
              >
                <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "0.5rem", minWidth: 0 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", minWidth: 0, flex: 1 }}>
                    <span
                      style={{
                        width: 28,
                        height: 28,
                        borderRadius: "0.55rem",
                        backgroundColor: "rgba(249,115,22,0.12)",
                        color: "#fb923c",
                        display: "grid",
                        placeItems: "center",
                        flexShrink: 0,
                      }}
                    >
                      <FileText size={14} />
                    </span>
                    <div style={{ minWidth: 0, flex: 1, overflow: "hidden" }}>
                      <div
                        style={{
                          fontWeight: 700,
                          fontSize: "0.86rem",
                          color: "#f8fafc",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                        title={doc.company || doc.fileName}
                      >
                        {doc.company || doc.fileName || "General Document"}
                      </div>
                      <div
                        style={{
                          fontSize: "0.73rem",
                          color: "#94a3b8",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                        title={doc.fileName}
                      >
                        {doc.fileName}
                      </div>
                    </div>
                  </div>
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "0.2rem",
                      fontSize: "0.68rem",
                      fontWeight: 700,
                      color: "#4ade80",
                      backgroundColor: "rgba(34,197,94,0.12)",
                      border: "1px solid rgba(34,197,94,0.28)",
                      borderRadius: "999px",
                      padding: "2px 7px",
                      flexShrink: 0,
                    }}
                  >
                    <CheckCircle2 size={10} />
                    Indexed
                  </span>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap", fontSize: "0.7rem", color: "#94a3b8" }}>
                  <span
                    style={{
                      backgroundColor: "rgba(249,115,22,0.12)",
                      color: "#fdba74",
                      padding: "2px 7px",
                      borderRadius: "999px",
                      fontWeight: 600,
                    }}
                  >
                    {getDocumentTypeLabel(personalDocumentTypes, doc.documentType)}
                  </span>
                  {doc.ticker && (
                    <span
                      style={{
                        fontFamily: "'JetBrains Mono', monospace",
                        backgroundColor: "rgba(255,255,255,0.06)",
                        color: "#e2e8f0",
                        padding: "2px 7px",
                        borderRadius: "999px",
                      }}
                    >
                      {doc.ticker}
                    </span>
                  )}
                  <span style={{ marginLeft: "auto" }}>{formatTimestamp(doc.uploadedAt)}</span>
                </div>

                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "0.4rem",
                    paddingTop: "0.45rem",
                    borderTop: "1px solid rgba(255,255,255,0.06)",
                  }}
                >
                  <div style={{ display: "flex", gap: "0.4rem" }}>
                    <button
                      type="button"
                      onClick={() => handleOpenDoc(doc.id, doc)}
                      style={{
                        border: "1px solid rgba(56,189,248,0.3)",
                        backgroundColor: "rgba(56,189,248,0.08)",
                        color: "#7dd3fc",
                        borderRadius: "0.55rem",
                        padding: "0.3rem 0.65rem",
                        fontSize: "0.74rem",
                        fontWeight: 600,
                        cursor: "pointer",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "0.3rem",
                      }}
                    >
                      <Eye size={12} />
                      Preview
                    </button>
                    <button
                      type="button"
                      onClick={() => handleAskDocument(doc)}
                      style={{
                        border: "1px solid rgba(251,146,60,0.35)",
                        backgroundColor: "rgba(251,146,60,0.12)",
                        color: "#fdba74",
                        borderRadius: "0.55rem",
                        padding: "0.3rem 0.65rem",
                        fontSize: "0.74rem",
                        fontWeight: 600,
                        cursor: "pointer",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "0.3rem",
                      }}
                    >
                      <Sparkles size={12} />
                      Ask Doc
                    </button>
                  </div>
                  <button
                    type="button"
                    disabled={deletingDocId === doc.id}
                    onClick={() =>
                      setConfirmDelete({
                        type: "doc",
                        id: doc.id,
                        label: doc.company || doc.fileName || "this document",
                      })
                    }
                    aria-label={`Delete ${doc.company || doc.fileName || "document"}`}
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "#94a3b8",
                      cursor: "pointer",
                      padding: "0.35rem",
                      display: "inline-flex",
                      alignItems: "center",
                    }}
                    title="Delete document"
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  const renderSidebarContent = () => (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", gap: "0.75rem" }}>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: "0.35rem",
          padding: "0.25rem",
          borderRadius: "0.75rem",
          background: "rgba(2, 6, 23, 0.5)",
          border: "1px solid rgba(255,255,255,0.06)",
        }}
      >
        {[
          { id: "chats", label: `Chats (${sessions.length})` },
          { id: "docs", label: `Docs (${allDocuments.length})` },
        ].map((tab) => {
          const active = sidebarTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSidebarTab(tab.id)}
              style={{
                border: "none",
                borderRadius: "0.55rem",
                padding: "0.45rem 0.6rem",
                fontSize: "0.8rem",
                fontWeight: 700,
                cursor: "pointer",
                background: active ? "#f97316" : "transparent",
                color: active ? "#ffffff" : "#94a3b8",
                transition: "all 0.15s",
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      {sidebarTab === "chats" ? renderChatsPanel() : renderDocsPanel()}
    </div>
  );

  const activeUploadConfig =
    isAdmin && uploadMode === "company"
      ? {
          formState: companyForm,
          setFormState: setCompanyForm,
          endpoint: "/api/admin/upload-doc",
          documentTypes: companyDocumentTypes,
          successLabel: "Company document uploaded successfully.",
          trackRecentUpload: false,
          requireMetadata: true,
          fileInputId: "company-upload",
        }
      : {
          formState: personalForm,
          setFormState: setPersonalForm,
          endpoint: "/api/user/upload-doc",
          documentTypes: personalDocumentTypes,
          successLabel: "Document uploaded successfully.",
          trackRecentUpload: true,
          requireMetadata: false,
          fileInputId: "personal-upload",
        };

  return (
    <div className="kb-shell" style={shellStyle}>
      <style>{`
        .kb-spin { animation: kb-spin 0.8s linear infinite; }
        @keyframes kb-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        .kb-chat-row:hover {
          background-color: rgba(255, 255, 255, 0.05) !important;
        }
        .kb-chat-delete {
          opacity: 0;
          transition: opacity 0.15s ease;
        }
        .kb-chat-row:hover .kb-chat-delete,
        .kb-chat-row:focus-within .kb-chat-delete,
        .kb-chat-row.active .kb-chat-delete {
          opacity: 1;
        }
        @media (hover: none) {
          .kb-chat-delete {
            opacity: 1;
          }
        }
        .ai-workspace-grid {
          display: grid;
          grid-template-columns: 240px minmax(0, 1fr);
          gap: 0.9rem;
          align-items: stretch;
          height: calc(100dvh - 10.25rem);
          min-height: 480px;
        }
        .ai-workspace-grid.both-open {
          grid-template-columns: 240px minmax(0, 1fr) 310px;
        }
        .ai-workspace-grid.left-collapsed {
          grid-template-columns: minmax(0, 1fr);
        }
        .ai-workspace-grid.left-collapsed.inspector-open {
          grid-template-columns: minmax(0, 1fr) 310px;
        }
        .ai-workspace-grid.vault-mode {
          grid-template-columns: minmax(0, 1fr);
        }
        @media (min-width: 1025px) {
          .kb-shell {
            min-height: auto !important;
            padding: 0.5rem 1.25rem 0.85rem !important;
          }
        }
        .ai-mobile-toggle { display: none !important; }
        .ai-desktop-only { display: inline-flex !important; }
        @media (max-width: 1024px) {
          .ai-workspace-grid,
          .ai-workspace-grid.both-open,
          .ai-workspace-grid.left-collapsed,
          .ai-workspace-grid.left-collapsed.inspector-open,
          .ai-workspace-grid.vault-mode {
            grid-template-columns: 1fr;
            height: auto;
            min-height: calc(100vh - 9.5rem);
          }
          .ai-desktop-sidebar,
          .ai-desktop-only {
            display: none !important;
          }
          .ai-mobile-toggle {
            display: inline-flex !important;
          }
        }
      `}</style>

      <div style={{ width: "100%", maxWidth: "1380px", margin: "0 auto", display: "grid", gap: "0.85rem" }}>
        {/* Top Command Bar */}
        <div
          style={{
            ...cardStyle,
            padding: "0.65rem 1.1rem",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.75rem",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
            <button
              type="button"
              className="ai-mobile-toggle"
              onClick={() => setMobileSidebarOpen(true)}
              style={{
                alignItems: "center",
                gap: "0.35rem",
                background: "rgba(255,255,255,0.06)",
                border: "1px solid rgba(255,255,255,0.12)",
                color: "#e2e8f0",
                borderRadius: "0.65rem",
                padding: "0.42rem 0.65rem",
                fontSize: "0.8rem",
                fontWeight: 500,
                cursor: "pointer",
              }}
            >
              <PanelLeft size={15} />
              History
            </button>
            {workspaceMode === "workspace" && (
              <button
                type="button"
                className="ai-desktop-only"
                onClick={() => setLeftSidebarOpen((prev) => !prev)}
                title={leftSidebarOpen ? "Collapse chat history" : "Show chat history"}
                style={{
                  alignItems: "center",
                  justifyContent: "center",
                  width: 32,
                  height: 32,
                  borderRadius: "0.6rem",
                  background: leftSidebarOpen ? "rgba(251,146,60,0.14)" : "rgba(255,255,255,0.05)",
                  border: leftSidebarOpen ? "1px solid rgba(251,146,60,0.35)" : "1px solid rgba(255,255,255,0.12)",
                  color: leftSidebarOpen ? "#fdba74" : "#cbd5e1",
                  cursor: "pointer",
                }}
              >
                <PanelLeft size={15} />
              </button>
            )}
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  width: 30,
                  height: 30,
                  borderRadius: "0.6rem",
                  background: "linear-gradient(135deg, rgba(251,146,60,0.25), rgba(245,158,11,0.12))",
                  border: "1px solid rgba(251,146,60,0.4)",
                  color: "#fdba74",
                }}
              >
                <Sparkles size={15} />
              </span>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <h1 style={{ margin: 0, fontSize: "1.1rem", fontWeight: 700, color: "#f8fafc", letterSpacing: "-0.015em" }}>
                    PortSense AI
                  </h1>
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "0.28rem",
                      fontSize: "0.68rem",
                      fontWeight: 600,
                      color: "#86efac",
                      backgroundColor: "rgba(34,197,94,0.1)",
                      border: "1px solid rgba(34,197,94,0.25)",
                      borderRadius: "999px",
                      padding: "1px 7px",
                    }}
                  >
                    <span style={{ width: 5, height: 5, borderRadius: "50%", backgroundColor: "#4ade80" }} />
                    Connected
                  </span>
                </div>
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.74rem" }}>
                  Multi-Agent LangGraph · Financial Intelligence Workstation
                </p>
              </div>
            </div>
          </div>

          {/* Center Mode Switcher */}
          <div
            style={{
              display: "inline-grid",
              gridTemplateColumns: "auto auto",
              gap: "0.25rem",
              padding: "0.22rem",
              borderRadius: "999px",
              backgroundColor: "rgba(2, 6, 23, 0.55)",
              border: "1px solid rgba(255,255,255,0.08)",
            }}
          >
            {[
              { id: "workspace", label: "Workspace" },
              { id: "vault", label: `Document Vault (${allDocuments.length})` },
            ].map((mode) => {
              const active = workspaceMode === mode.id;
              return (
                <button
                  key={mode.id}
                  type="button"
                  onClick={() => setWorkspaceMode(mode.id)}
                  style={{
                    border: "none",
                    borderRadius: "999px",
                    padding: "0.34rem 0.85rem",
                    fontSize: "0.78rem",
                    fontWeight: 700,
                    cursor: "pointer",
                    background: active ? "#f97316" : "transparent",
                    color: active ? "#ffffff" : "#94a3b8",
                    transition: "all 0.15s ease",
                  }}
                >
                  {mode.label}
                </button>
              );
            })}
          </div>

          {/* Right Quick Actions */}
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={() => setUploadModalOpen(true)}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "0.35rem",
                padding: "0.36rem 0.78rem",
                borderRadius: "999px",
                backgroundColor: "rgba(249,115,22,0.16)",
                border: "1px solid rgba(249,115,22,0.4)",
                color: "#fdba74",
                fontSize: "0.76rem",
                fontWeight: 700,
                cursor: "pointer",
              }}
            >
              <Upload size={13} />
              Upload Doc
            </button>
            {workspaceMode === "workspace" && (
              <button
                type="button"
                className="ai-desktop-sidebar"
                onClick={() => {
                  if (!inspectorOpen && rightTab === "docs") {
                    setRightTab("evidence");
                  }
                  setInspectorOpen((prev) => !prev);
                }}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.35rem",
                  padding: "0.36rem 0.78rem",
                  borderRadius: "999px",
                  backgroundColor: inspectorOpen ? "rgba(56,189,248,0.14)" : "rgba(255,255,255,0.05)",
                  border: inspectorOpen ? "1px solid rgba(56,189,248,0.4)" : "1px solid rgba(255,255,255,0.12)",
                  color: inspectorOpen ? "#7dd3fc" : "#cbd5e1",
                  fontSize: "0.76rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <PanelRight size={13} />
                Evidence
              </button>
            )}
          </div>
        </div>

        {/* Main Workspace / Document Vault */}
        {workspaceMode === "vault" ? (
          <div className="ai-workspace-grid vault-mode">
            <main
              style={{
                ...cardStyle,
                padding: "1rem 1.25rem",
                display: "flex",
                flexDirection: "column",
                minHeight: 0,
                overflow: "hidden",
              }}
            >
              {renderDocumentVault()}
            </main>
          </div>
        ) : (
        <div
          className={`ai-workspace-grid${
            !leftSidebarOpen
              ? ` left-collapsed${inspectorOpen ? " inspector-open" : ""}`
              : inspectorOpen
                ? " both-open"
                : ""
          }`}
        >
          {/* Left Pane: Collapsible Chats & Saved Research */}
          {leftSidebarOpen && (
            <aside
              className="ai-desktop-sidebar"
              style={{
                ...cardStyle,
                padding: "0.85rem",
                display: "flex",
                flexDirection: "column",
                minHeight: 0,
                overflow: "hidden",
              }}
            >
              {renderChatsPanel()}
            </aside>
          )}

          {/* Center Pane: Active Chat */}
          <main
            style={{
              ...cardStyle,
              padding: "0.9rem 1.15rem",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: "0.8rem",
              minHeight: 0,
              overflow: "hidden",
            }}
          >
            {/* Chat Thread */}
            <div
              aria-live="polite"
              style={{
                flex: 1,
                minHeight: 0,
                overflowY: "auto",
                display: "flex",
                flexDirection: "column",
                gap: "0.85rem",
                paddingRight: "0.25rem",
              }}
            >
              {messagesLoading ? (
                <div style={{ color: "#94a3b8", padding: "1.5rem", textAlign: "center" }}>
                  Loading conversation messages…
                </div>
              ) : chatMessages.length === 0 ? (
                <div
                  style={{
                    margin: "auto",
                    width: "100%",
                    maxWidth: "44rem",
                    padding: "1rem 0.5rem",
                    display: "grid",
                    gap: "1rem",
                  }}
                >
                  <div style={{ display: "grid", gap: "0.35rem", textAlign: "center", justifyItems: "center" }}>
                    <h2 style={{ margin: 0, fontSize: "1.3rem", fontWeight: 700, color: "#f8fafc", letterSpacing: "-0.02em" }}>
                      PortSense Financial Intelligence Workstation
                    </h2>
                    <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.84rem", lineHeight: 1.5, maxWidth: "34rem" }}>
                      Click any agent workflow below to run an instant analysis across your portfolio, PDFs, and live NSE data, or ask any question below.
                    </p>
                  </div>

                  {/* 4 Direct-Run Analyst Workflows */}
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
                      gap: "0.6rem",
                    }}
                  >
                    {ANALYST_WORKFLOWS.map((wf) => {
                      const IconComp =
                        wf.icon === "PieChart"
                          ? PieChart
                          : wf.icon === "Activity"
                            ? Activity
                            : wf.icon === "FileSearch"
                              ? FileSearch
                              : TrendingUp;
                      return (
                        <button
                          key={wf.id}
                          type="button"
                          disabled={askLoading}
                          onClick={() =>
                            handleSendPromptDirect(
                              wf.buildPrompt({ ticker: "", horizon: "Latest" }),
                            )
                          }
                          style={{
                            textAlign: "left",
                            padding: "0.8rem 0.9rem",
                            borderRadius: "0.85rem",
                            border: "1px solid rgba(255,255,255,0.09)",
                            background: "rgba(0,0,0,0.28)",
                            cursor: askLoading ? "not-allowed" : "pointer",
                            display: "grid",
                            gap: "0.45rem",
                            transition: "border-color 0.15s ease, background 0.15s ease",
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.borderColor = wf.accent;
                            e.currentTarget.style.background = "rgba(255,255,255,0.05)";
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.borderColor = "rgba(255,255,255,0.09)";
                            e.currentTarget.style.background = "rgba(0,0,0,0.28)";
                          }}
                        >
                          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.45rem" }}>
                            <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                              <span
                                style={{
                                  width: 24,
                                  height: 24,
                                  borderRadius: "0.45rem",
                                  backgroundColor: "rgba(255,255,255,0.06)",
                                  color: wf.accent,
                                  display: "grid",
                                  placeItems: "center",
                                  flexShrink: 0,
                                }}
                              >
                                <IconComp size={13} />
                              </span>
                              <span style={{ fontSize: "0.84rem", fontWeight: 700, color: "#f8fafc" }}>
                                {wf.title}
                              </span>
                            </div>
                            <span
                              style={{
                                fontSize: "0.68rem",
                                fontWeight: 700,
                                color: wf.accent,
                                backgroundColor: "rgba(255,255,255,0.05)",
                                borderRadius: "999px",
                                padding: "2px 8px",
                                whiteSpace: "nowrap",
                              }}
                            >
                              Run Analysis
                            </span>
                          </div>
                          <span style={{ fontSize: "0.74rem", color: "#94a3b8", lineHeight: 1.4 }}>
                            {wf.subtitle}
                          </span>
                        </button>
                      );
                    })}
                  </div>

                  {/* Quick-Start Prompts */}
                  <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: "0.45rem" }}>
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => handleSendPromptDirect(prompt)}
                        style={{
                          textAlign: "left",
                          padding: "0.45rem 0.8rem",
                          borderRadius: "999px",
                          border: "1px solid rgba(255,255,255,0.09)",
                          background: "rgba(0, 0, 0, 0.28)",
                          color: "#cbd5e1",
                          fontSize: "0.76rem",
                          cursor: "pointer",
                          transition: "border-color 0.15s ease, color 0.15s ease",
                        }}
                        onMouseEnter={(e) => {
                          e.currentTarget.style.borderColor = "rgba(251,146,60,0.45)";
                          e.currentTarget.style.color = "#fdba74";
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.borderColor = "rgba(255,255,255,0.09)";
                          e.currentTarget.style.color = "#cbd5e1";
                        }}
                      >
                        “{prompt}”
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <>
                  {chatMessages.map((message, index) => (
                    <div
                      key={`${message.timestamp}-${index}`}
                      style={{
                        alignSelf: message.role === "user" ? "flex-end" : "stretch",
                        maxWidth: message.role === "user" ? "82%" : "100%",
                        borderRadius: "0.95rem",
                        padding: "0.85rem 1.05rem",
                        background:
                          message.role === "user"
                            ? "rgba(251, 146, 60, 0.14)"
                            : "rgba(0, 0, 0, 0.32)",
                        border:
                          message.role === "user"
                            ? "1px solid rgba(251, 146, 60, 0.3)"
                            : "1px solid rgba(255,255,255,0.08)",
                        color: message.isFailure ? "#fecaca" : "#e2e8f0",
                        whiteSpace: "pre-wrap",
                        lineHeight: 1.6,
                        fontSize: "0.9rem",
                      }}
                    >
                      <div style={{ fontSize: "0.7rem", color: "#94a3b8", marginBottom: "0.3rem", display: "flex", alignItems: "center", gap: "0.4rem" }}>
                        <span style={{ fontWeight: 600, color: message.role === "user" ? "#fdba74" : "#cbd5e1" }}>
                          {message.role === "user"
                            ? "You"
                            : message.isClarification
                              ? "PortSense AI · Clarification"
                              : "PortSense AI"}
                        </span>
                        <span>·</span>
                        <span style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                          {formatTimestamp(message.timestamp)}
                        </span>
                      </div>
                      {message.role === "user" ? (
                        <div>{message.text}</div>
                      ) : (
                        <AiRichResponse
                          message={{
                            ...message,
                            text:
                              index === revealingMsgIndex && displayedStreamText
                                ? displayedStreamText
                                : message.text,
                          }}
                          isStreaming={index === revealingMsgIndex}
                          isSaved={savedResearch.some(
                            (s) => s.id === `${message.timestamp}-${String(message.text || "").slice(0, 32)}`,
                          )}
                          onInspectEvidence={handleInspectEvidence}
                          onToggleSave={handleToggleSaveResearch}
                          onExportReport={handleExportReport}
                          onSelectFollowUp={(prompt) => handleSendPromptDirect(prompt)}
                        />
                      )}
                      {message.role === "assistant" &&
                        Array.isArray(message.agentSteps) &&
                        message.agentSteps.length > 0 && (
                          <details
                            style={{
                              marginTop: "0.55rem",
                              borderTop: "1px solid rgba(255,255,255,0.08)",
                              paddingTop: "0.45rem",
                              fontSize: "0.75rem",
                              color: "#94a3b8",
                            }}
                          >
                            <summary style={{ cursor: "pointer", fontWeight: 600, color: "#cbd5e1" }}>
                              LangGraph Execution Timeline ({message.agentSteps.length} milestones)
                            </summary>
                            <div style={{ display: "grid", gap: "0.3rem", marginTop: "0.4rem", paddingLeft: "0.25rem" }}>
                              {message.agentSteps.map((step, idx) => (
                                <div key={`${step.node}-${idx}`} style={{ display: "flex", alignItems: "flex-start", gap: "0.4rem" }}>
                                  <CheckCircle2 size={12} style={{ color: "#4ade80", marginTop: "0.18rem", flexShrink: 0 }} />
                                  <div style={{ display: "flex", flexDirection: "column" }}>
                                    <span style={{ color: "#e2e8f0", fontWeight: 500 }}>{step.label}</span>
                                    {step.detail && (
                                      <span style={{ color: "#64748b", fontSize: "0.71rem" }}>
                                        {step.detail}
                                      </span>
                                    )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </details>
                        )}
                    </div>
                  ))}
                  {askLoading && (
                    <div
                      style={{
                        alignSelf: "flex-start",
                        width: "100%",
                        padding: "0.9rem 1.05rem",
                        borderRadius: "1rem",
                        backgroundColor: "rgba(30, 41, 59, 0.55)",
                        border: "1px solid rgba(249, 115, 22, 0.25)",
                        display: "grid",
                        gap: "0.55rem",
                      }}
                    >
                      <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "#fdba74", textTransform: "uppercase", letterSpacing: "0.06em" }}>
                        LangGraph Execution · In Progress
                      </div>
                      {agentSteps.length === 0 ? (
                        <div style={{ color: "#94a3b8", fontSize: "0.86rem" }}>
                          Query understanding &amp; agent routing…
                        </div>
                      ) : (
                        <div style={{ display: "grid", gap: "0.38rem" }}>
                          {agentSteps.map((step, idx) => {
                            const isRunning = step.state === "running";
                            return (
                              <div
                                key={`${step.node}-${idx}`}
                                style={{
                                  display: "flex",
                                  alignItems: "flex-start",
                                  gap: "0.45rem",
                                  fontSize: "0.82rem",
                                  color: isRunning ? "#f8fafc" : "#94a3b8",
                                }}
                              >
                                <span
                                  style={{
                                    width: "8px",
                                    height: "8px",
                                    borderRadius: "50%",
                                    marginTop: "0.35rem",
                                    flexShrink: 0,
                                    backgroundColor: isRunning ? "#f97316" : "#22c55e",
                                    boxShadow: isRunning ? "0 0 8px #f97316" : "none",
                                  }}
                                />
                                <div style={{ display: "grid", gap: "0.1rem" }}>
                                  <span style={{ fontWeight: isRunning ? 600 : 500 }}>
                                    {step.label}
                                  </span>
                                  {step.detail && (
                                    <span style={{ fontSize: "0.75rem", color: "#cbd5e1" }}>
                                      {step.detail}
                                    </span>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                      {(displayedStreamText || streamingText) && (
                        <div style={{ borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: "0.55rem" }}>
                          <AiRichResponse
                            message={{ text: displayedStreamText || streamingText, response: null }}
                            isStreaming
                          />
                        </div>
                      )}
                    </div>
                  )}
                  <div ref={messagesEndRef} />
                </>
              )}
            </div>

            {/* Bottom Composer */}
            <form
              onSubmit={submitAskAi}
              style={{
                borderTop: "1px solid rgba(255,255,255,0.08)",
                paddingTop: "0.85rem",
                display: "grid",
                gap: "0.6rem",
              }}
            >
              {uploadedTickerOptions.length > 0 && (
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                  <label htmlFor="ask-ai-ticker" style={{ fontSize: "0.75rem", color: "#94a3b8", fontWeight: 600 }}>
                    Filter Docs by Ticker:
                  </label>
                  <select
                    id="ask-ai-ticker"
                    value={resolvedAskTicker}
                    onChange={(event) => setAskTicker(event.target.value)}
                    style={{
                      ...inputStyle,
                      width: "auto",
                      padding: "3px 10px",
                      fontSize: "0.76rem",
                    }}
                  >
                    <option value="">All Documents ({allDocuments.length})</option>
                    {uploadedTickerOptions.map((ticker) => (
                      <option key={ticker} value={ticker}>
                        {ticker}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div style={{ display: "flex", gap: "0.6rem", alignItems: "flex-end" }}>
                <textarea
                  value={askQuestion}
                  onChange={(event) => {
                    setAskQuestion(event.target.value);
                    if (askError) {
                      setSessionState((previous) => ({ ...previous, askError: "" }));
                    }
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      event.currentTarget.form?.requestSubmit();
                    }
                  }}
                  placeholder="Ask a question about your portfolio or uploaded documents..."
                  rows={2}
                  style={{
                    ...inputStyle,
                    flex: 1,
                    resize: "none",
                    lineHeight: 1.5,
                  }}
                  aria-label="Ask the AI Centre a question"
                />
                <button
                  type="submit"
                  disabled={askLoading}
                  aria-label="Ask AI"
                  style={{
                    border: "none",
                    borderRadius: "0.75rem",
                    padding: "0.75rem 1.1rem",
                    backgroundColor: askLoading ? "#334155" : "#f97316",
                    color: "#ffffff",
                    fontWeight: 700,
                    fontSize: "0.9rem",
                    cursor: askLoading ? "not-allowed" : "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "0.4rem",
                    flexShrink: 0,
                  }}
                >
                  {askLoading ? (
                    <span
                      className="kb-spin"
                      style={{
                        width: "1rem",
                        height: "1rem",
                        borderRadius: "999px",
                        border: "2px solid rgba(255,255,255,0.3)",
                        borderTopColor: "#ffffff",
                      }}
                    />
                  ) : (
                    <Send size={16} />
                  )}
                  Send
                </button>
              </div>

              {askError && (
                <div style={{ color: "#fecaca", fontSize: "0.82rem" }}>{askError}</div>
              )}
            </form>
          </main>

          {/* Right Pane: On-Demand Evidence, Tools & Documents Inspector */}
          {inspectorOpen && (
            <aside
              className="ai-desktop-sidebar"
              style={{
                ...cardStyle,
                padding: "0.85rem",
                display: "flex",
                flexDirection: "column",
                minHeight: 0,
                overflow: "hidden",
              }}
            >
              {renderRightInspector()}
            </aside>
          )}
        </div>
        )}
      </div>

      {/* Mobile Sidebar Drawer */}
      {mobileSidebarOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Chat history and documents"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 60,
            display: "flex",
          }}
        >
          <div
            style={{ position: "absolute", inset: 0, background: "rgba(0,0,0,0.65)" }}
            onClick={() => setMobileSidebarOpen(false)}
          />
          <div
            style={{
              position: "relative",
              width: "min(85vw, 320px)",
              height: "100%",
              background: "#0f172a",
              borderRight: "1px solid rgba(255,255,255,0.1)",
              padding: "1rem",
              display: "flex",
              flexDirection: "column",
              gap: "0.75rem",
              zIndex: 1,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong style={{ color: "#f8fafc", fontSize: "1rem" }}>History &amp; Docs</strong>
              <button
                type="button"
                aria-label="Close history drawer"
                onClick={() => setMobileSidebarOpen(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  cursor: "pointer",
                  padding: "6px",
                }}
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <div style={{ flex: 1, minHeight: 0 }}>{renderSidebarContent()}</div>
          </div>
        </div>
      )}

      {/* Upload Document Modal */}
      <Modal
        isOpen={uploadModalOpen}
        onClose={() => setUploadModalOpen(false)}
        ariaLabel="Upload Document"
        zIndex={70}
      >
        <div
          style={{
            width: "100%",
            maxWidth: "30rem",
            ...cardStyle,
            backgroundColor: "#0f172a",
            padding: "1.35rem",
            display: "grid",
            gap: "1rem",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ margin: 0, fontSize: "1.2rem", fontWeight: 800, color: "#f8fafc" }}>
              Upload Document
            </h2>
            <button
              type="button"
              aria-label="Close upload modal"
              onClick={() => setUploadModalOpen(false)}
              style={{
                background: "transparent",
                border: "none",
                color: "#94a3b8",
                cursor: "pointer",
                padding: "6px",
              }}
            >
              <X size={18} aria-hidden="true" />
            </button>
          </div>

            {isAdmin && (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1fr",
                  gap: "0.35rem",
                  padding: "0.25rem",
                  borderRadius: "0.7rem",
                  background: "rgba(2, 6, 23, 0.55)",
                }}
              >
                {[
                  { id: "personal", label: "Personal Research" },
                  { id: "company", label: "Shared Company KB" },
                ].map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setUploadMode(m.id)}
                    style={{
                      border: "none",
                      borderRadius: "0.5rem",
                      padding: "0.45rem",
                      fontSize: "0.8rem",
                      fontWeight: 700,
                      cursor: "pointer",
                      background: uploadMode === m.id ? "#f97316" : "transparent",
                      color: uploadMode === m.id ? "#ffffff" : "#94a3b8",
                    }}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            )}

            <form
              onSubmit={(event) =>
                submitUpload({
                  event,
                  ...activeUploadConfig,
                })
              }
              style={{ display: "grid", gap: "0.85rem" }}
            >
              {/* For personal uploads, only Company Name is shown (compact, no separate Ticker box) */}
              <div style={{ display: "grid", gap: "0.35rem" }}>
                <label
                  htmlFor={`${activeUploadConfig.fileInputId}-company`}
                  style={{ fontWeight: 700, fontSize: "0.85rem", color: "#cbd5e1" }}
                >
                  {activeUploadConfig.requireMetadata
                    ? "Company Name"
                    : "Company Name (optional)"}
                </label>
                <input
                  id={`${activeUploadConfig.fileInputId}-company`}
                  value={activeUploadConfig.formState.company}
                  onChange={(event) =>
                    activeUploadConfig.setFormState((previous) => ({
                      ...previous,
                      company: event.target.value,
                    }))
                  }
                  placeholder={
                    activeUploadConfig.requireMetadata
                      ? "Reliance Industries Ltd"
                      : "e.g. Reliance Industries (leave blank for general docs)"
                  }
                  style={inputStyle}
                  autoComplete="organization"
                />
              </div>

              {activeUploadConfig.requireMetadata && (
                <div style={{ display: "grid", gap: "0.35rem" }}>
                  <label
                    htmlFor={`${activeUploadConfig.fileInputId}-ticker`}
                    style={{ fontWeight: 700, fontSize: "0.85rem", color: "#cbd5e1" }}
                  >
                    Ticker
                  </label>
                  <input
                    id={`${activeUploadConfig.fileInputId}-ticker`}
                    value={activeUploadConfig.formState.ticker}
                    onChange={(event) =>
                      activeUploadConfig.setFormState((previous) => ({
                        ...previous,
                        ticker: event.target.value.toUpperCase(),
                      }))
                    }
                    placeholder="RELIANCE.NS"
                    style={inputStyle}
                    autoComplete="off"
                  />
                </div>
              )}

              <div style={{ display: "grid", gap: "0.35rem" }}>
                <label
                  htmlFor={`${activeUploadConfig.fileInputId}-document-type`}
                  style={{ fontWeight: 700, fontSize: "0.85rem", color: "#cbd5e1" }}
                >
                  Document Type
                </label>
                <select
                  id={`${activeUploadConfig.fileInputId}-document-type`}
                  value={activeUploadConfig.formState.documentType}
                  onChange={(event) =>
                    activeUploadConfig.setFormState((previous) => ({
                      ...previous,
                      documentType: event.target.value,
                    }))
                  }
                  style={inputStyle}
                >
                  {activeUploadConfig.documentTypes.map((type) => (
                    <option key={type.value} value={type.value}>
                      {type.label}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ display: "grid", gap: "0.35rem" }}>
                <label
                  htmlFor={`${activeUploadConfig.fileInputId}-file`}
                  style={{ fontWeight: 700, fontSize: "0.85rem", color: "#cbd5e1" }}
                >
                  File (.pdf or .txt)
                </label>
                <input
                  id={`${activeUploadConfig.fileInputId}-file`}
                  type="file"
                  accept=".pdf,.txt"
                  onChange={(event) => {
                    const picked = event.target.files?.[0] || null;
                    activeUploadConfig.setFormState((previous) => ({
                      ...previous,
                      file: picked,
                      customName: picked?.name || "",
                    }));
                  }}
                  style={{
                    ...inputStyle,
                    padding: "0.5rem",
                    background: "#111827",
                  }}
                />
              </div>

              {activeUploadConfig.formState.file && (
                <div style={{ display: "grid", gap: "0.35rem" }}>
                  <label
                    htmlFor={`${activeUploadConfig.fileInputId}-rename`}
                    style={{ fontWeight: 700, fontSize: "0.85rem", color: "#cbd5e1" }}
                  >
                    Document Name (optional rename)
                  </label>
                  <input
                    id={`${activeUploadConfig.fileInputId}-rename`}
                    value={activeUploadConfig.formState.customName || ""}
                    onChange={(event) =>
                      activeUploadConfig.setFormState((previous) => ({
                        ...previous,
                        customName: event.target.value,
                      }))
                    }
                    placeholder="e.g. Reliance Q4 Earnings Summary.pdf"
                    style={inputStyle}
                  />
                </div>
              )}

              {activeUploadConfig.formState.error && (
                <div
                  style={{
                    borderRadius: "0.65rem",
                    border: "1px solid rgba(248, 113, 113, 0.35)",
                    backgroundColor: "rgba(127, 29, 29, 0.25)",
                    padding: "0.7rem",
                    color: "#fecaca",
                    fontSize: "0.84rem",
                  }}
                >
                  {activeUploadConfig.formState.error}
                </div>
              )}

              {activeUploadConfig.formState.success && (
                <div
                  style={{
                    borderRadius: "0.65rem",
                    border: "1px solid rgba(74, 222, 128, 0.35)",
                    backgroundColor: "rgba(20, 83, 45, 0.28)",
                    padding: "0.7rem",
                    color: "#bbf7d0",
                    fontSize: "0.84rem",
                  }}
                >
                  <strong>{activeUploadConfig.formState.success}</strong>
                  {activeUploadConfig.formState.result?.chunks_stored != null && (
                    <span style={{ marginLeft: "0.4rem" }}>
                      ({activeUploadConfig.formState.result.chunks_stored} chunks indexed)
                    </span>
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={activeUploadConfig.formState.uploading}
                style={{
                  border: "none",
                  borderRadius: "0.75rem",
                  padding: "0.75rem 1rem",
                  fontSize: "0.9rem",
                  fontWeight: 700,
                  cursor: activeUploadConfig.formState.uploading ? "not-allowed" : "pointer",
                  backgroundColor: activeUploadConfig.formState.uploading ? "#334155" : "#f97316",
                  color: "#ffffff",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: "0.5rem",
                }}
              >
                {activeUploadConfig.formState.uploading ? "Uploading..." : "Upload Document"}
              </button>
            </form>
          </div>
      </Modal>

      {/* In-Workspace Document Preview Modal */}
      <Modal
        isOpen={Boolean(docPreview)}
        onClose={() => setDocPreview(null)}
        ariaLabel={docPreview ? `Preview ${docPreview.name}` : "Document Preview"}
        zIndex={80}
      >
        {docPreview && (
          <div
            style={{
              width: "min(96vw, 960px)",
              height: "min(88vh, 820px)",
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1rem",
              display: "flex",
              flexDirection: "column",
              gap: "0.75rem",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: "1rem", fontWeight: 700, color: "#f8fafc", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {docPreview.company || docPreview.name}
                </div>
                <div style={{ fontSize: "0.74rem", color: "#94a3b8" }}>
                  {docPreview.name}{docPreview.ticker ? ` · ${docPreview.ticker}` : ""}
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <button
                  type="button"
                  onClick={() => handleAskDocument(docPreview)}
                  style={{
                    border: "1px solid rgba(251,146,60,0.4)",
                    backgroundColor: "rgba(251,146,60,0.16)",
                    color: "#fdba74",
                    borderRadius: "0.6rem",
                    padding: "0.38rem 0.75rem",
                    fontSize: "0.78rem",
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  Ask This Document
                </button>
                <a
                  href={docPreview.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{
                    border: "1px solid rgba(255,255,255,0.14)",
                    backgroundColor: "rgba(255,255,255,0.05)",
                    color: "#e2e8f0",
                    borderRadius: "0.6rem",
                    padding: "0.38rem 0.75rem",
                    fontSize: "0.78rem",
                    fontWeight: 600,
                    textDecoration: "none",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "0.3rem",
                  }}
                >
                  <ExternalLink size={13} />
                  Open Tab
                </a>
                <button
                  type="button"
                  onClick={() => setDocPreview(null)}
                  style={{
                    background: "transparent",
                    border: "none",
                    color: "#94a3b8",
                    cursor: "pointer",
                    padding: "4px",
                  }}
                  aria-label="Close preview"
                >
                  <X size={18} />
                </button>
              </div>
            </div>
            <iframe
              src={docPreview.url}
              title={docPreview.name}
              style={{
                flex: 1,
                width: "100%",
                border: "1px solid rgba(255,255,255,0.1)",
                borderRadius: "0.75rem",
                backgroundColor: "#020617",
              }}
            />
          </div>
        )}
      </Modal>

      {/* Destructive Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        ariaLabel="Confirm deletion"
        zIndex={90}
      >
        {confirmDelete && (
          <div
            style={{
              width: "100%",
              maxWidth: "24rem",
              ...cardStyle,
              backgroundColor: "#0f172a",
              border: "1px solid rgba(244, 63, 94, 0.35)",
              padding: "1.35rem",
              display: "grid",
              gap: "0.85rem",
            }}
          >
            <h2 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 700, color: "#f8fafc" }}>
              {confirmDelete.type === "doc" ? "Delete document?" : "Delete conversation?"}
            </h2>
            <p style={{ margin: 0, fontSize: "0.86rem", color: "#cbd5e1", lineHeight: 1.5 }}>
              Are you sure you want to permanently delete{" "}
              <strong style={{ color: "#f8fafc" }}>{confirmDelete.label}</strong>? This action cannot be undone.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.55rem", marginTop: "0.25rem" }}>
              <button
                type="button"
                onClick={() => setConfirmDelete(null)}
                style={{
                  border: "1px solid rgba(255,255,255,0.14)",
                  backgroundColor: "transparent",
                  color: "#e2e8f0",
                  borderRadius: "0.65rem",
                  padding: "0.45rem 0.9rem",
                  fontSize: "0.82rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  const target = confirmDelete;
                  setConfirmDelete(null);
                  if (target.type === "doc") {
                    handleDeleteDoc(target.id);
                  } else {
                    sessionManagerRef.current?.removeSession(target.id);
                  }
                }}
                style={{
                  border: "none",
                  backgroundColor: "#e11d48",
                  color: "#ffffff",
                  borderRadius: "0.65rem",
                  padding: "0.45rem 0.9rem",
                  fontSize: "0.82rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Delete
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
