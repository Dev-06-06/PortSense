import axios from "axios";

export const CSRF_COOKIE_NAME = "portsense_csrf_token";
export const CSRF_HEADER_NAME = "X-CSRF-Token";
const MUTATING_METHODS = new Set(["post", "put", "patch", "delete"]);

let unauthorizedHandler = null;

// Register a callback so AuthContext clears in-memory user state when a 401 happens.
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === "function" ? handler : null;
}

// Read a single cookie value by name from document.cookie for double-submit CSRF headers.
export function readCookieValue(name, cookieString = typeof document !== "undefined" ? document.cookie : "") {
  if (!cookieString || !name) {
    return "";
  }

  const prefix = `${name}=`;
  const parts = cookieString.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      try {
        return decodeURIComponent(trimmed.slice(prefix.length));
      } catch {
        return trimmed.slice(prefix.length);
      }
    }
  }
  return "";
}

// Shared same-origin Axios client sending HttpOnly session cookies automatically.
const api = axios.create({
  baseURL: "",
  withCredentials: true,
});

// Attach the double-submit X-CSRF-Token header on state-changing requests.
api.interceptors.request.use((config) => {
  const method = String(config?.method || "get").toLowerCase();
  if (MUTATING_METHODS.has(method)) {
    const csrfToken = readCookieValue(CSRF_COOKIE_NAME);
    if (csrfToken) {
      config.headers = config.headers || {};
      config.headers[CSRF_HEADER_NAME] = csrfToken;
    }
  }
  return config;
});

// Clear local session state and redirect to /login when an authenticated API call returns 401.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const config = error?.config || {};
    const url = String(config.url || "");
    const isAuthProbeOrEntry =
      config.skipAuthRedirect === true ||
      url.includes("/api/auth/me") ||
      url.includes("/api/auth/login") ||
      url.includes("/api/auth/register") ||
      url.includes("/api/auth/google") ||
      url.includes("/api/auth/verify-email");

    if (status === 401 && !isAuthProbeOrEntry) {
      try {
        sessionStorage.removeItem("portsense_account_cache");
      } catch {
        // Ignore storage errors in restricted environments.
      }
      if (unauthorizedHandler) {
        unauthorizedHandler();
      }
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.assign("/login");
      }
    }

    return Promise.reject(error);
  },
);

export default api;

// Exchange a Google Sign-In ID token for an HttpOnly backend session cookie.
export async function googleLogin(idToken) {
  const response = await api.post("/api/auth/google", { idToken });
  return response.data;
}
