import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  FileText,
  MessageSquarePlus,
  PanelLeft,
  Send,
  Trash2,
  Upload,
  X,
  ExternalLink,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import api from "../axios/api";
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

const shellStyle = {
  minHeight: "100vh",
  background:
    "radial-gradient(circle at top left, rgba(249, 115, 22, 0.12), transparent 30%), #0d1117",
  color: "#e5e7eb",
  fontFamily: "'DM Sans', sans-serif",
  padding: "0.75rem 0.9rem 4.25rem",
};

const cardStyle = {
  borderRadius: "1rem",
  border: "1px solid rgba(255, 255, 255, 0.08)",
  backgroundColor: "rgba(15, 23, 42, 0.65)",
  backdropFilter: "blur(8px)",
};

const inputStyle = {
  background: "#1e293b",
  border: "1px solid #334155",
  color: "#ffffff",
  borderRadius: "8px",
  padding: "9px 12px",
  fontSize: "0.9rem",
  width: "100%",
  boxSizing: "border-box",
  outline: "none",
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

export default function KnowledgeBasePage() {
  const { isAdmin } = useAuth();

  // Sidebar & modal state
  const [sidebarTab, setSidebarTab] = useState("chats"); // "chats" | "docs"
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

    const fileName = formState.file?.name || "Document";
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

    // Close modal immediately and show live progress bar in the Docs sidebar section
    setUploadModalOpen(false);
    setSidebarTab("docs");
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
        file: formState.file,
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
      }, 2500);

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

  const handleOpenDoc = async (docId) => {
    if (!docId) return;
    try {
      const res = await api.get(`/api/user/docs/${encodeURIComponent(docId)}/url`);
      if (res?.data?.url) {
        window.open(res.data.url, "_blank", "noopener,noreferrer");
      }
    } catch {
      setDocsError("Document preview unavailable.");
    }
  };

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
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingBottom: "0.25rem" }}>
        <span style={{ fontSize: "0.78rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>
          Conversations ({sessions.length})
        </span>
      </div>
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
              sessions.map((session) => {
                const isActive = session.session_id === activeSessionId;
                return (
                  <div
                    key={session.session_id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "0.4rem",
                      borderRadius: "0.7rem",
                      border: isActive
                        ? "1px solid rgba(249, 115, 22, 0.6)"
                        : "1px solid rgba(255, 255, 255, 0.07)",
                      backgroundColor: isActive
                        ? "rgba(249, 115, 22, 0.14)"
                        : "rgba(30, 41, 59, 0.4)",
                      padding: "0.5rem 0.65rem",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setAskQuestion("");
                        sessionManagerRef.current?.selectSession(session.session_id);
                        setMobileSidebarOpen(false);
                      }}
                      style={{
                        background: "transparent",
                        border: "none",
                        color: isActive ? "#ffffff" : "#cbd5e1",
                        cursor: "pointer",
                        fontSize: "0.82rem",
                        fontWeight: isActive ? 700 : 500,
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
                      aria-label={`Delete conversation ${session.title}`}
                      onClick={() =>
                        sessionManagerRef.current?.removeSession(session.session_id)
                      }
                      style={{
                        background: "transparent",
                        border: "none",
                        color: "#64748b",
                        cursor: "pointer",
                        padding: "2px",
                        display: "flex",
                        alignItems: "center",
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </div>
  );

  const renderDocsPanel = () => (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem", flex: 1, minHeight: 0, height: "100%" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingBottom: "0.25rem" }}>
            <span style={{ fontSize: "0.78rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>
              My Documents ({allDocuments.length})
            </span>
          </div>
          <button
            type="button"
            onClick={() => setUploadModalOpen(true)}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: "0.45rem",
              width: "100%",
              padding: "0.6rem 0.85rem",
              borderRadius: "0.75rem",
              border: "none",
              background: "#f97316",
              color: "#ffffff",
              fontWeight: 700,
              fontSize: "0.84rem",
              cursor: "pointer",
            }}
          >
            <Upload size={16} />
            Upload Document
          </button>

          {docsError && (
            <div style={{ color: "#fecaca", fontSize: "0.8rem" }}>{docsError}</div>
          )}

          {uploadJobs.length > 0 && (
            <div style={{ display: "grid", gap: "0.45rem" }}>
              {uploadJobs.map((job) => {
                const isFailed = job.stage === "failed";
                const isDone = job.stage === "completed";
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
                      backgroundColor: "rgba(15, 23, 42, 0.8)",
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
                      <div style={{ display: "flex", alignItems: "center", gap: "0.35rem" }}>
                        <span
                          style={{
                            fontSize: "0.72rem",
                            fontWeight: 700,
                            color: barColor,
                          }}
                        >
                          {job.progress}%
                        </span>
                        {isFailed && (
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
                            aria-label="Dismiss failed upload"
                          >
                            <X size={13} />
                          </button>
                        )}
                      </div>
                    </div>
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
                    <div
                      style={{
                        fontSize: "0.72rem",
                        color: isFailed ? "#fca5a5" : "#cbd5e1",
                        lineHeight: 1.35,
                      }}
                    >
                      {isFailed ? job.error || job.label : job.label}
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
                        onClick={() => handleOpenDoc(doc.id)}
                        title="Open document"
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#94a3b8",
                          cursor: "pointer",
                          padding: "2px",
                          display: "flex",
                        }}
                      >
                        <ExternalLink size={13} />
                      </button>
                      <button
                        type="button"
                        disabled={deletingDocId === doc.id}
                        onClick={() => handleDeleteDoc(doc.id)}
                        title="Delete document"
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#64748b",
                          cursor: "pointer",
                          padding: "2px",
                          display: "flex",
                        }}
                      >
                        <Trash2 size={13} />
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
                      fontSize: "0.7rem",
                      color: "#64748b",
                    }}
                  >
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
                    <span>{formatTimestamp(doc.uploadedAt)}</span>
                  </div>
                </div>
              ))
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
    <div style={shellStyle}>
      <style>{`
        .kb-spin { animation: kb-spin 0.8s linear infinite; }
        @keyframes kb-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        .ai-workspace-grid {
          display: grid;
          grid-template-columns: 260px minmax(0, 1fr) 310px;
          gap: 0.85rem;
          align-items: stretch;
          height: calc(100vh - 8.75rem);
          min-height: 520px;
        }
        .ai-mobile-toggle { display: none !important; }
        @media (max-width: 1024px) {
          .ai-workspace-grid {
            grid-template-columns: 1fr;
            height: auto;
            min-height: calc(100vh - 9.5rem);
          }
          .ai-desktop-sidebar {
            display: none !important;
          }
          .ai-mobile-toggle {
            display: inline-flex !important;
          }
        }
      `}</style>

      <div style={{ width: "100%", display: "grid", gap: "0.75rem" }}>
        {/* Compact Header */}
        <div
          style={{
            ...cardStyle,
            padding: "0.7rem 1.1rem",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.75rem",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <button
              type="button"
              className="ai-mobile-toggle"
              onClick={() => setMobileSidebarOpen(true)}
              style={{
                alignItems: "center",
                gap: "0.35rem",
                background: "#1e293b",
                border: "1px solid rgba(255,255,255,0.1)",
                color: "#e2e8f0",
                borderRadius: "0.65rem",
                padding: "0.45rem 0.7rem",
                fontSize: "0.82rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              <PanelLeft size={16} />
              History &amp; Docs
            </button>
            <div style={{ display: "flex", alignItems: "baseline", gap: "0.75rem", flexWrap: "wrap" }}>
              <h1 style={{ margin: 0, fontSize: "1.2rem", fontWeight: 800, color: "#f8fafc" }}>
                AI Center
              </h1>
              <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.8rem" }}>
                Chat with your portfolio data &amp; uploaded research documents
              </p>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.76rem", color: "#94a3b8" }}>
            <span
              style={{
                padding: "0.25rem 0.65rem",
                borderRadius: "999px",
                backgroundColor: "rgba(30,41,59,0.7)",
                border: "1px solid rgba(255,255,255,0.08)",
              }}
            >
              {sessions.length} Chats · {allDocuments.length} Docs
            </span>
          </div>
        </div>

        {/* Main 3-column Full-Window Workspace */}
        <div className="ai-workspace-grid">
          {/* Left Pane: Chats */}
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

          {/* Center Pane: Active Chat */}
          <main
            style={{
              ...cardStyle,
              padding: "0.9rem 1.15rem",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: "0.8rem",
              minHeight: "520px",
              overflow: "hidden",
            }}
          >
            {/* Chat Thread */}
            <div
              aria-live="polite"
              style={{
                flex: 1,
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
                    maxWidth: "34rem",
                    textAlign: "center",
                    padding: "1.5rem 1rem",
                    display: "grid",
                    gap: "1rem",
                  }}
                >
                  <div>
                    <h2 style={{ margin: "0 0 0.4rem", fontSize: "1.25rem", fontWeight: 800, color: "#f8fafc" }}>
                      Ask PortSense AI
                    </h2>
                    <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem", lineHeight: 1.55 }}>
                      Ask about your holdings, sector exposure, or any PDF/TXT research you&apos;ve uploaded.
                    </p>
                  </div>

                  <div style={{ display: "grid", gap: "0.5rem" }}>
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => setAskQuestion(prompt)}
                        style={{
                          textAlign: "left",
                          padding: "0.65rem 0.9rem",
                          borderRadius: "0.75rem",
                          border: "1px solid rgba(255,255,255,0.08)",
                          background: "rgba(30, 41, 59, 0.5)",
                          color: "#cbd5e1",
                          fontSize: "0.84rem",
                          cursor: "pointer",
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
                        borderRadius: "0.9rem",
                        padding: "0.8rem 1rem",
                        background:
                          message.role === "user"
                            ? "rgba(249, 115, 22, 0.18)"
                            : "rgba(30, 41, 59, 0.55)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        color: message.isFailure ? "#fecaca" : "#e5e7eb",
                        whiteSpace: "pre-wrap",
                        lineHeight: 1.6,
                        fontSize: "0.92rem",
                      }}
                    >
                      <div style={{ fontSize: "0.7rem", color: "#94a3b8", marginBottom: "0.25rem" }}>
                        {message.role === "user"
                          ? "You"
                          : message.isClarification
                            ? "AI Centre · Clarification"
                            : "AI Centre"}
                        {" · "}
                        {formatTimestamp(message.timestamp)}
                      </div>
                      <div>{message.text}</div>
                      {message.role === "assistant" &&
                        Array.isArray(message.agentSteps) &&
                        message.agentSteps.length > 0 && (
                          <details
                            style={{
                              marginTop: "0.55rem",
                              borderTop: "1px solid rgba(255,255,255,0.08)",
                              paddingTop: "0.45rem",
                              fontSize: "0.76rem",
                              color: "#94a3b8",
                            }}
                          >
                            <summary style={{ cursor: "pointer", fontWeight: 600, color: "#cbd5e1" }}>
                              Agent Pipeline ({message.agentSteps.length} steps)
                            </summary>
                            <div style={{ display: "grid", gap: "0.25rem", marginTop: "0.35rem" }}>
                              {message.agentSteps.map((step, idx) => (
                                <div key={`${step.node}-${idx}`} style={{ display: "flex", flexDirection: "column" }}>
                                  <span>• {step.label}</span>
                                  {step.detail && (
                                    <span style={{ color: "#64748b", paddingLeft: "0.75rem", fontSize: "0.72rem" }}>
                                      {step.detail}
                                    </span>
                                  )}
                                </div>
                              ))}
                            </div>
                          </details>
                        )}
                      {message.role === "assistant" && !message.isFailure
                        ? renderSources(message.response)
                        : null}
                      {message.role === "assistant"
                        ? renderToolResults(message.response?.tool_results)
                        : null}
                    </div>
                  ))}
                  {askLoading && (
                    <div
                      style={{
                        alignSelf: "flex-start",
                        maxWidth: "min(85%, 700px)",
                        padding: "0.8rem 1rem",
                        borderRadius: "1rem",
                        backgroundColor: "rgba(30, 41, 59, 0.55)",
                        border: "1px solid rgba(249, 115, 22, 0.25)",
                        display: "grid",
                        gap: "0.5rem",
                      }}
                    >
                      <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "#fb923c", textTransform: "uppercase", letterSpacing: "0.05em" }}>
                        AI Centre · Live Agent Routing
                      </div>
                      {agentSteps.length === 0 ? (
                        <div style={{ color: "#94a3b8", fontSize: "0.86rem" }}>
                          Supervisor is analyzing your query…
                        </div>
                      ) : (
                        <div style={{ display: "grid", gap: "0.35rem" }}>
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
                      {streamingText && (
                        <div
                          style={{
                            borderTop: "1px solid rgba(255,255,255,0.08)",
                            paddingTop: "0.5rem",
                            color: "#e5e7eb",
                            whiteSpace: "pre-wrap",
                            lineHeight: 1.6,
                            fontSize: "0.92rem",
                          }}
                        >
                          {streamingText}
                        </div>
                      )}
                    </div>
                  )}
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
                  <label htmlFor="ask-ai-ticker" style={{ fontSize: "0.78rem", color: "#94a3b8", fontWeight: 600 }}>
                    Scope:
                  </label>
                  <select
                    id="ask-ai-ticker"
                    value={resolvedAskTicker}
                    onChange={(event) => setAskTicker(event.target.value)}
                    style={{
                      ...inputStyle,
                      width: "auto",
                      padding: "4px 10px",
                      fontSize: "0.8rem",
                    }}
                  >
                    <option value="">All Documents</option>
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

          {/* Right Pane: Documents & Upload Progress */}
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
            {renderDocsPanel()}
          </aside>
        </div>
      </div>

      {/* Mobile Sidebar Drawer */}
      {mobileSidebarOpen && (
        <div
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
                onClick={() => setMobileSidebarOpen(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  cursor: "pointer",
                  padding: "4px",
                }}
              >
                <X size={18} />
              </button>
            </div>
            <div style={{ flex: 1, minHeight: 0 }}>{renderSidebarContent()}</div>
          </div>
        </div>
      )}

      {/* Upload Document Modal */}
      {uploadModalOpen && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 70,
            display: "grid",
            placeItems: "center",
            padding: "1rem",
          }}
        >
          <div
            style={{ position: "absolute", inset: 0, background: "rgba(0,0,0,0.7)" }}
            onClick={() => setUploadModalOpen(false)}
          />
          <div
            style={{
              position: "relative",
              width: "100%",
              maxWidth: "30rem",
              ...cardStyle,
              backgroundColor: "#0f172a",
              padding: "1.35rem",
              zIndex: 1,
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
                onClick={() => setUploadModalOpen(false)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94a3b8",
                  cursor: "pointer",
                  padding: "4px",
                }}
              >
                <X size={18} />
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
                  onChange={(event) =>
                    activeUploadConfig.setFormState((previous) => ({
                      ...previous,
                      file: event.target.files?.[0] || null,
                    }))
                  }
                  style={{
                    ...inputStyle,
                    padding: "0.5rem",
                    background: "#111827",
                  }}
                />
              </div>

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
        </div>
      )}
    </div>
  );
}
