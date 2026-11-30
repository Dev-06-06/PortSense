import * as Sentry from "@sentry/react";

export const REDACTED = "[REDACTED]";
const MAX_SCRUB_DEPTH = 12;

const SENSITIVE_HEADER_NAMES = new Set([
  "authorization",
  "proxy-authorization",
  "cookie",
  "set-cookie",
  "x-csrf-token",
  "x-xsrf-token",
  "x-api-key",
  "x-auth-token",
]);

const SENSITIVE_QUERY_KEYS = new Set([
  "token",
  "id_token",
  "access_token",
  "refresh_token",
  "apikey",
  "api_key",
  "key",
  "secret",
  "password",
  "otp",
  "code",
  "authorization",
  "csrf",
  "csrf_token",
  "x-csrf-token",
]);

const SENSITIVE_PAYLOAD_KEYS = new Set([
  "authorization",
  "proxy-authorization",
  "cookie",
  "cookies",
  "set-cookie",
  "x-csrf-token",
  "x-xsrf-token",
  "csrf_token",
  "csrftoken",
  "api_key",
  "apikey",
  "x-api-key",
  "token",
  "access_token",
  "refresh_token",
  "id_token",
  "idtoken",
  "jwt",
  "secret",
  "password",
  "current_password",
  "new_password",
  "newpassword",
  "otp",
  "sentry_dsn",
  // Private chat text
  "question",
  "answer",
  "user_query",
  "assistant_response",
  "prompt",
  "message",
  "messages",
  "chat_history",
  "recent_session_turns",
  "clarification_question",
  "rewritten_query",
  // Raw document contents
  "text",
  "chunks",
  "chunk_text",
  "raw_text",
  "document_text",
  "file_bytes",
  "file_content",
  "retrieved_context",
  "retrieved_documents",
  "doc_content",
  "page_text",
  "content",
  "file",
]);

const PRIVATE_BODY_PATH_PREFIXES = [
  "/api/ai-centre",
  "/api/user/ask-ai",
  "/user/ask-ai",
  "/api/user/upload-doc",
  "/user/upload-doc",
  "/api/admin/upload-doc",
  "/admin/upload-doc",
  "/api/genai",
  "/api/auth",
];

const SENSITIVE_USER_KEYS = new Set([
  "email",
  "username",
  "name",
  "ip_address",
  "phone",
  "photourl",
]);

const SECRET_PATTERNS = [
  [/AIza[0-9A-Za-z_-]{10,}/g, REDACTED],
  [/\bsk-[A-Za-z0-9_-]{10,}\b/g, REDACTED],
  [/\bhf_[A-Za-z0-9]{10,}\b/g, REDACTED],
  [/\bgsk_[A-Za-z0-9_-]{10,}\b/g, REDACTED],
  [/(bearer\s+)[A-Za-z0-9._~+/=-]+/gi, `$1${REDACTED}`],
  [/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, REDACTED],
  [
    /((?:authorization|x-csrf-token|cookie|set-cookie|api[_-]?key|apikey|token|secret|password|otp)\s*[:=]\s*)[^\s,;'"&]+/gi,
    `$1${REDACTED}`,
  ],
];

// Redact API keys, Bearer tokens, JWTs, and credential pairs from plain strings.
export function scrubText(value) {
  let sanitized = String(value ?? "");
  for (const [pattern, replacement] of SECRET_PATTERNS) {
    sanitized = sanitized.replace(pattern, replacement);
  }
  return sanitized;
}

// Redact embedded credentials and sensitive query parameters from URLs.
export function scrubUrl(rawUrl) {
  const value = String(rawUrl || "").trim();
  if (!value) {
    return value;
  }
  try {
    const parsed = new URL(value, "https://portsense.local");
    if (parsed.username || parsed.password) {
      parsed.username = REDACTED;
      parsed.password = "";
    }
    for (const key of Array.from(parsed.searchParams.keys())) {
      if (SENSITIVE_QUERY_KEYS.has(key.toLowerCase())) {
        parsed.searchParams.set(key, REDACTED);
      } else {
        parsed.searchParams.set(key, scrubText(parsed.searchParams.get(key) || ""));
      }
    }
    const isRelative = !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(value);
    if (isRelative) {
      return `${parsed.pathname}${parsed.search}`;
    }
    parsed.hash = "";
    return parsed.toString();
  } catch {
    return scrubText(value);
  }
}

// Return true when a key name matches a sensitive secret, chat, or document field.
function isSensitiveKey(key) {
  const normalized = String(key || "").trim().toLowerCase();
  return SENSITIVE_HEADER_NAMES.has(normalized) || SENSITIVE_PAYLOAD_KEYS.has(normalized);
}

// Recursively redact sensitive keys and secret patterns in objects and arrays.
export function scrubMapping(value, keyName = null, depth = 0, seen = new WeakSet()) {
  if (keyName && isSensitiveKey(keyName)) {
    return REDACTED;
  }
  if (depth >= MAX_SCRUB_DEPTH) {
    return "[TRUNCATED]";
  }
  if (value === null || value === undefined || typeof value === "boolean" || typeof value === "number") {
    return value;
  }
  if (typeof value === "string") {
    if (keyName && keyName.toLowerCase() === "url") {
      return scrubUrl(value);
    }
    return scrubText(value);
  }
  if (typeof value !== "object") {
    return scrubText(String(value));
  }
  if (seen.has(value)) {
    return "[CYCLE]";
  }
  seen.add(value);
  try {
    if (Array.isArray(value)) {
      return value.map((item) => scrubMapping(item, null, depth + 1, seen));
    }
    const out = {};
    for (const [k, v] of Object.entries(value)) {
      if (isSensitiveKey(k)) {
        out[k] = REDACTED;
      } else {
        out[k] = scrubMapping(v, k, depth + 1, seen);
      }
    }
    return out;
  } finally {
    seen.delete(value);
  }
}

// Redact sensitive HTTP header values while scrubbing patterns in other headers.
function scrubHeaders(headers) {
  if (!headers || typeof headers !== "object") {
    return headers;
  }
  const out = {};
  for (const [k, v] of Object.entries(headers)) {
    if (SENSITIVE_HEADER_NAMES.has(k.toLowerCase())) {
      out[k] = REDACTED;
    } else {
      out[k] = scrubMapping(v, k);
    }
  }
  return out;
}

// Scrub URLs, headers, cookies, query strings, and private payloads from Sentry request data.
function scrubRequestSection(requestData) {
  const cleaned = { ...requestData };
  let pathname = "";
  if (typeof cleaned.url === "string" && cleaned.url) {
    cleaned.url = scrubUrl(cleaned.url);
    try {
      pathname = new URL(cleaned.url, "https://portsense.local").pathname;
    } catch {
      pathname = "";
    }
  }
  if (cleaned.headers && typeof cleaned.headers === "object") {
    cleaned.headers = scrubHeaders(cleaned.headers);
  }
  if ("cookies" in cleaned) {
    cleaned.cookies = REDACTED;
  }
  if (typeof cleaned.query_string === "string") {
    const params = new URLSearchParams(cleaned.query_string);
    for (const key of Array.from(params.keys())) {
      if (SENSITIVE_QUERY_KEYS.has(key.toLowerCase())) {
        params.set(key, REDACTED);
      } else {
        params.set(key, scrubText(params.get(key) || ""));
      }
    }
    cleaned.query_string = params.toString();
  }
  if ("data" in cleaned && cleaned.data !== undefined && cleaned.data !== null) {
    if (PRIVATE_BODY_PATH_PREFIXES.some((prefix) => pathname.startsWith(prefix))) {
      cleaned.data = REDACTED;
    } else if (typeof cleaned.data === "string") {
      const trimmed = cleaned.data.trim();
      if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
        try {
          cleaned.data = scrubMapping(JSON.parse(trimmed));
        } catch {
          cleaned.data = scrubText(cleaned.data);
        }
      } else {
        cleaned.data = scrubText(cleaned.data);
      }
    } else {
      cleaned.data = scrubMapping(cleaned.data);
    }
  }
  return cleaned;
}

// Scrub PII fields from Sentry user context while retaining opaque user IDs.
function scrubUserSection(userData) {
  const cleaned = {};
  for (const [k, v] of Object.entries(userData)) {
    const lowered = k.toLowerCase();
    if (SENSITIVE_USER_KEYS.has(lowered) || isSensitiveKey(lowered)) {
      cleaned[k] = REDACTED;
    } else {
      cleaned[k] = scrubMapping(v, k);
    }
  }
  return cleaned;
}

// Scrub headers, URLs, chat text, and document payloads from Sentry breadcrumbs.
export function scrubSentryBreadcrumb(breadcrumb) {
  if (!breadcrumb || typeof breadcrumb !== "object") {
    return breadcrumb;
  }
  const cleaned = { ...breadcrumb };
  if (typeof cleaned.message === "string") {
    cleaned.message = scrubText(cleaned.message);
  }
  if (cleaned.data && typeof cleaned.data === "object") {
    const nextData = { ...cleaned.data };
    if (nextData.headers && typeof nextData.headers === "object") {
      nextData.headers = scrubHeaders(nextData.headers);
    }
    for (const urlKey of ["url", "from", "to"]) {
      if (typeof nextData[urlKey] === "string") {
        nextData[urlKey] = scrubUrl(nextData[urlKey]);
      }
    }
    cleaned.data = scrubMapping(nextData);
  }
  return cleaned;
}

// Scrub auth headers, cookies, API keys, PII, private chat, and doc text from Sentry events.
export function scrubSentryEvent(event) {
  if (!event || typeof event !== "object") {
    return event;
  }
  const cleaned = { ...event };
  if (typeof cleaned.message === "string") {
    cleaned.message = scrubText(cleaned.message);
  }
  if (cleaned.logentry && typeof cleaned.logentry === "object") {
    cleaned.logentry = {
      ...cleaned.logentry,
      ...(typeof cleaned.logentry.message === "string"
        ? { message: scrubText(cleaned.logentry.message) }
        : {}),
      ...(typeof cleaned.logentry.formatted === "string"
        ? { formatted: scrubText(cleaned.logentry.formatted) }
        : {}),
      ...(cleaned.logentry.params !== undefined
        ? { params: scrubMapping(cleaned.logentry.params) }
        : {}),
    };
  }
  if (cleaned.request && typeof cleaned.request === "object") {
    cleaned.request = scrubRequestSection(cleaned.request);
  }
  if (cleaned.user && typeof cleaned.user === "object") {
    cleaned.user = scrubUserSection(cleaned.user);
  }
  for (const section of ["extra", "contexts", "tags"]) {
    if (cleaned[section] && typeof cleaned[section] === "object") {
      cleaned[section] = scrubMapping(cleaned[section]);
    }
  }
  if (Array.isArray(cleaned.breadcrumbs)) {
    cleaned.breadcrumbs = cleaned.breadcrumbs.map((item) => scrubSentryBreadcrumb(item));
  } else if (cleaned.breadcrumbs && Array.isArray(cleaned.breadcrumbs.values)) {
    cleaned.breadcrumbs = {
      ...cleaned.breadcrumbs,
      values: cleaned.breadcrumbs.values.map((item) => scrubSentryBreadcrumb(item)),
    };
  }
  if (cleaned.exception && Array.isArray(cleaned.exception.values)) {
    cleaned.exception = {
      ...cleaned.exception,
      values: cleaned.exception.values.map((excVal) => ({
        ...excVal,
        ...(typeof excVal?.value === "string" ? { value: scrubText(excVal.value) } : {}),
      })),
    };
  }
  return cleaned;
}

// Initialize browser Sentry reporting with PII disabled and strict event scrubbing.
export function initFrontendSentry(options = {}) {
  const env = typeof import.meta !== "undefined" && import.meta.env ? import.meta.env : {};
  const dsn = String(options.dsn ?? env.VITE_SENTRY_DSN ?? "").trim();
  if (!dsn) {
    return false;
  }

  const parsedRate = Number(options.tracesSampleRate ?? env.VITE_SENTRY_TRACES_SAMPLE_RATE ?? 0.1);
  const tracesSampleRate = Number.isFinite(parsedRate) && parsedRate >= 0 && parsedRate <= 1 ? parsedRate : 0.1;

  Sentry.init({
    dsn,
    environment: String(options.environment ?? env.VITE_SENTRY_ENVIRONMENT ?? env.MODE ?? "production"),
    release: options.release ?? env.VITE_SENTRY_RELEASE ?? undefined,
    sendDefaultPii: false,
    tracesSampleRate,
    beforeSend: scrubSentryEvent,
    beforeBreadcrumb: scrubSentryBreadcrumb,
    integrations: [Sentry.browserTracingIntegration()],
  });
  return true;
}

// Attach only the non-PII opaque user identifier to Sentry scope when authenticated.
export function setSentryUser(user) {
  if (!Sentry.isInitialized()) {
    return;
  }
  if (user && user.id) {
    Sentry.setUser({ id: String(user.id) });
  } else {
    Sentry.setUser(null);
  }
}
