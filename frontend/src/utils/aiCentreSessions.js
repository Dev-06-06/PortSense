import { CSRF_COOKIE_NAME, CSRF_HEADER_NAME, readCookieValue } from "../axios/api";

export const NON_FINANCIAL_UPLOAD_LABELS = new Set([
  "NIFTY",
  "NIFTY50",
  "NIFTY 50",
  "SENSEX",
  "BANKNIFTY",
  "NSE",
  "BSE",
  "INDIA",
  "GENERAL",
  "GENRAL",
  "MARKET",
  "MACRO",
  "RBI",
  "SEBI",
  "FAQ",
  "POLICY",
  "DOCUMENT",
  "DOC",
  "UNKNOWN",
  "NONE",
  "ALL",
  "AUTO",
  "NA",
  "N/A",
]);

export const isValidDocumentFileName = (file) => {
  const fileName = String(file?.name || "").toLowerCase();
  return fileName.endsWith(".pdf") || fileName.endsWith(".txt");
};

export const validateUploadForm = ({ formState, requireMetadata = false }) => {
  if (requireMetadata && !String(formState?.ticker || "").trim()) {
    return "Ticker is required.";
  }
  if (requireMetadata && !String(formState?.company || "").trim()) {
    return "Company is required.";
  }
  if (!formState?.file) {
    return "Please choose a document to upload.";
  }
  if (!isValidDocumentFileName(formState.file)) {
    return "Only .pdf and .txt files are allowed.";
  }
  return "";
};

export const buildUploadPayload = ({ file, ticker, company, documentType }) => {
  const formData = new FormData();
  formData.append("file", file);
  const normalizedTicker = String(ticker || "").trim().toUpperCase();
  const normalizedCompany = String(company || "").trim();
  if (normalizedTicker) {
    formData.append("ticker", normalizedTicker);
  }
  if (normalizedCompany) {
    formData.append("company", normalizedCompany);
  }
  formData.append("document_type", documentType);
  return formData;
};

export const extractSelectableTickers = (uploads) => {
  if (!Array.isArray(uploads)) return [];
  const tickers = [];
  const seen = new Set();

  for (const upload of uploads) {
    const ticker = String(upload?.ticker || "").trim().toUpperCase();
    if (!ticker || NON_FINANCIAL_UPLOAD_LABELS.has(ticker) || seen.has(ticker)) {
      continue;
    }
    seen.add(ticker);
    tickers.push(ticker);
  }

  return tickers;
};

export const resolveEffectiveAskTicker = ({ manualTicker, selectableTickers }) => {
  const normalized = String(manualTicker || "").trim().toUpperCase();
  if (!normalized) return "";
  if (Array.isArray(selectableTickers) && selectableTickers.includes(normalized)) {
    return normalized;
  }
  return "";
};

export const mapStoredMessagesToChat = (messages) => {
  if (!Array.isArray(messages)) return [];
  return messages.map((message) => ({
    role: message?.role === "user" ? "user" : "assistant",
    text: String(message?.content || ""),
    timestamp: message?.created_at || Date.now(),
    response: null,
    isClarification: false,
    isFailure: false,
  }));
};

export const upsertSessionSummary = (sessions, updatedSession) => {
  if (!updatedSession?.session_id) return Array.isArray(sessions) ? sessions : [];
  const existing = Array.isArray(sessions) ? sessions : [];
  const filtered = existing.filter(
    (item) => item?.session_id !== updatedSession.session_id,
  );
  return [updatedSession, ...filtered];
};

export const createAiCentreSessionApi = (apiClient) => ({
  async listSessions() {
    const response = await apiClient.get("/api/ai-centre/sessions");
    return Array.isArray(response?.data?.sessions) ? response.data.sessions : [];
  },

  async createSession(title = null) {
    const body = title ? { title } : {};
    const response = await apiClient.post("/api/ai-centre/sessions", body);
    return response?.data;
  },

  async getSessionMessages(sessionId) {
    const response = await apiClient.get(
      `/api/ai-centre/sessions/${encodeURIComponent(sessionId)}/messages`,
    );
    return {
      session: response?.data?.session || null,
      messages: Array.isArray(response?.data?.messages)
        ? response.data.messages
        : [],
    };
  },

  async deleteSession(sessionId) {
    const response = await apiClient.delete(
      `/api/ai-centre/sessions/${encodeURIComponent(sessionId)}`,
    );
    return response?.data;
  },

  async query({ question, ticker, sessionId }) {
    const body = { question };
    if (ticker) body.ticker = ticker;
    if (sessionId) body.session_id = sessionId;
    const response = await apiClient.post("/api/ai-centre/query", body);
    return response?.data;
  },

  async streamQuery({ question, ticker, sessionId, onStatus, onToken }) {
    if (typeof fetch !== "function") {
      return this.query({ question, ticker, sessionId });
    }
    const body = { question };
    if (ticker) body.ticker = ticker;
    if (sessionId) body.session_id = sessionId;
    const headers = { "Content-Type": "application/json", Accept: "text/event-stream" };
    const csrfToken = readCookieValue(CSRF_COOKIE_NAME);
    if (csrfToken) {
      headers[CSRF_HEADER_NAME] = csrfToken;
    }

    const response = await fetch("/api/ai-centre/query/stream", {
      method: "POST",
      credentials: "include",
      headers,
      body: JSON.stringify(body),
    });

    if (!response.ok || !response.body || typeof response.body.getReader !== "function") {
      if (response.status === 404 || response.status === 405) {
        return this.query({ question, ticker, sessionId });
      }
      let detail = "Unable to stream AI Centre response.";
      try {
        const errJson = await response.json();
        detail = errJson?.detail || errJson?.message || detail;
      } catch {
        // ignore JSON parse error
      }
      const err = new Error(detail);
      err.response = { status: response.status, data: { detail } };
      throw err;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let finalPayload = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() || "";

      for (const block of parts) {
        const lines = block.split(/\r?\n/);
        for (const line of lines) {
          if (!line.startsWith("data:")) continue;
          const rawJson = line.slice(5).trim();
          if (!rawJson) continue;
          let evt;
          try {
            evt = JSON.parse(rawJson);
          } catch {
            continue;
          }
          if (evt.type === "status") {
            onStatus?.(evt);
          } else if (evt.type === "token" && evt.text) {
            onToken?.(evt.text);
          } else if (evt.type === "done" || evt.type === "interrupt") {
            finalPayload = evt.data;
          } else if (evt.type === "error") {
            throw new Error(evt.error || "AI Centre streaming failed");
          }
        }
      }
    }

    return finalPayload;
  },
});

export const createSessionChatManager = ({ apiClient, onStateChange }) => {
  const sessionApi = createAiCentreSessionApi(apiClient);
  const state = {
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
  };

  let activeRequestToken = 0;
  let activeLoadToken = 0;

  const notify = () => {
    onStateChange?.({
      ...state,
      sessions: [...state.sessions],
      messages: [...state.messages],
    });
  };

  const resetToEmptyChat = () => {
    activeLoadToken += 1;
    activeRequestToken += 1;
    state.activeSessionId = null;
    state.messages = [];
    state.askLoading = false;
    state.askError = "";
    state.agentSteps = [];
    state.streamingText = "";
    state.messagesLoading = false;
    notify();
  };

  const loadSessions = async () => {
    state.sessionsLoading = true;
    state.sessionsError = "";
    notify();
    try {
      state.sessions = await sessionApi.listSessions();
      return state.sessions;
    } catch (error) {
      state.sessionsError =
        error?.response?.data?.detail || "Unable to load chat history.";
      return [];
    } finally {
      state.sessionsLoading = false;
      notify();
    }
  };

  const _createAndActivateSession = async () => {
    const created = await sessionApi.createSession();
    if (!created?.session_id) {
      throw new Error("Invalid session response");
    }
    state.activeSessionId = created.session_id;
    state.messages = [];
    state.sessions = upsertSessionSummary(state.sessions, created);
    return created;
  };

  const startNewChat = async () => {
    activeLoadToken += 1;
    activeRequestToken += 1;
    state.sessionsError = "";
    state.askLoading = false;
    state.askError = "";
    state.messagesLoading = false;
    try {
      const created = await _createAndActivateSession();
      notify();
      return created;
    } catch (error) {
      state.sessionsError =
        error?.response?.data?.detail || "Unable to create a new chat.";
      notify();
      return null;
    }
  };

  const selectSession = async (sessionId) => {
    if (!sessionId) return null;
    const loadToken = ++activeLoadToken;
    activeRequestToken += 1;
    state.activeSessionId = sessionId;
    state.messages = [];
    state.messagesLoading = true;
    state.askLoading = false;
    state.askError = "";
    state.sessionsError = "";
    notify();

    try {
      const { session, messages } = await sessionApi.getSessionMessages(sessionId);
      if (loadToken !== activeLoadToken || state.activeSessionId !== sessionId) {
        return null;
      }
      if (session) {
        state.sessions = upsertSessionSummary(state.sessions, session);
      }
      state.messages = mapStoredMessagesToChat(messages);
      return state.messages;
    } catch (error) {
      if (loadToken === activeLoadToken && state.activeSessionId === sessionId) {
        state.sessionsError =
          error?.response?.data?.detail || "Unable to load conversation.";
      }
      return null;
    } finally {
      if (loadToken === activeLoadToken) {
        state.messagesLoading = false;
        notify();
      }
    }
  };

  const removeSession = async (sessionId) => {
    if (!sessionId) return false;
    state.sessionsError = "";
    try {
      await sessionApi.deleteSession(sessionId);
      state.sessions = state.sessions.filter(
        (item) => item?.session_id !== sessionId,
      );
      if (state.activeSessionId === sessionId) {
        resetToEmptyChat();
      } else {
        notify();
      }
      return true;
    } catch (error) {
      state.sessionsError =
        error?.response?.data?.detail || "Unable to delete conversation.";
      notify();
      return false;
    }
  };

  const sendQuestion = async ({ question, ticker }) => {
    const trimmed = String(question || "").trim();
    if (!trimmed || state.askLoading) return null;

    state.askLoading = true;
    state.askError = "";
    state.agentSteps = [];
    state.streamingText = "";
    const requestToken = ++activeRequestToken;

    let targetSessionId = state.activeSessionId;
    if (!targetSessionId) {
      try {
        const created = await _createAndActivateSession();
        targetSessionId = created.session_id;
      } catch (error) {
        state.sessionsError =
          error?.response?.data?.detail || "Unable to create a new chat.";
        state.askLoading = false;
        notify();
        return null;
      }
    }

    state.messages = [
      ...state.messages,
      { role: "user", text: trimmed, timestamp: Date.now() },
    ];
    notify();

    try {
      const payload = await sessionApi.streamQuery({
        question: trimmed,
        ticker: ticker || undefined,
        sessionId: targetSessionId,
        onStatus: (evt) => {
          if (
            requestToken !== activeRequestToken ||
            state.activeSessionId !== targetSessionId
          ) {
            return;
          }
          const node = evt?.node || "agent";
          const label = evt?.label || node;
          const stepState = evt?.state || "done";
          const detail = evt?.detail || null;
          const existingIdx = state.agentSteps.findIndex((s) => s.node === node);
          if (existingIdx >= 0) {
            const updated = [...state.agentSteps];
            updated[existingIdx] = {
              ...updated[existingIdx],
              label,
              state: stepState,
              detail: detail || updated[existingIdx].detail,
            };
            state.agentSteps = updated;
          } else {
            state.agentSteps = [
              ...state.agentSteps,
              { node, label, state: stepState, detail },
            ];
          }
          notify();
        },
        onToken: (textChunk) => {
          if (
            requestToken !== activeRequestToken ||
            state.activeSessionId !== targetSessionId
          ) {
            return;
          }
          state.streamingText += textChunk;
          notify();
        },
      });

      if (!payload || typeof payload !== "object") {
        throw new Error("Malformed AI Centre response");
      }

      if (
        requestToken !== activeRequestToken ||
        state.activeSessionId !== targetSessionId
      ) {
        return payload;
      }

      const isClarification = payload.needs_clarification === true;
      const answer = isClarification
        ? payload.clarification_question
        : payload.success
          ? payload.answer
          : null;
      const text = String(
        answer ||
          payload.error ||
          "The AI Centre returned an empty response. Please try again.",
      ).trim();

      state.messages = [
        ...state.messages,
        {
          role: "assistant",
          text,
          timestamp: Date.now(),
          response: payload,
          isClarification,
          isFailure: payload.success === false,
          agentSteps: [...state.agentSteps],
        },
      ];

      // Refresh session list metadata (title / updated_at) in background.
      loadSessions();
      return payload;
    } catch (error) {
      if (
        requestToken === activeRequestToken &&
        state.activeSessionId === targetSessionId
      ) {
        state.askError =
          error?.response?.data?.detail ||
          error?.response?.data?.message ||
          "Unable to get an answer right now.";
      }
      return null;
    } finally {
      if (requestToken === activeRequestToken) {
        state.askLoading = false;
        state.streamingText = "";
        notify();
      }
    }
  };

  return {
    getState: () => ({
      ...state,
      sessions: [...state.sessions],
      messages: [...state.messages],
    }),
    loadSessions,
    startNewChat,
    selectSession,
    removeSession,
    sendQuestion,
  };
};
