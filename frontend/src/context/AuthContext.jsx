/* eslint-disable react/prop-types, react-refresh/only-export-components */
import { createContext, useCallback, useEffect, useMemo, useState } from "react";

import api, { setUnauthorizedHandler } from "../axios/api";
import { setSentryUser } from "../observability/sentry";

export const AuthContext = createContext(null);

// Provide cookie-authenticated user state hydrated from /api/auth/me without browser token storage.
export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);

  // Fetch the active session user from the backend cookie endpoint.
  const refreshUser = useCallback(async () => {
    try {
      const res = await api.get("/api/auth/me", { skipAuthRedirect: true });
      const fetchedUser = res?.data || null;
      setUser(fetchedUser);
      return fetchedUser;
    } catch {
      setUser(null);
      return null;
    } finally {
      setAuthLoading(false);
    }
  }, []);

  // Store the authenticated user returned by login/OAuth/verify-email in React state.
  const login = useCallback(
    async (userData = null) => {
      try {
        sessionStorage.removeItem("portsense_account_cache");
      } catch {
        // Ignore storage errors in restricted environments.
      }
      if (userData && typeof userData === "object") {
        setUser(userData);
        setAuthLoading(false);
        return userData;
      }
      return refreshUser();
    },
    [refreshUser],
  );

  // Revoke the backend HttpOnly session cookie and clear local in-memory auth state.
  const logout = useCallback(async () => {
    try {
      await api.post("/api/auth/logout");
    } catch {
      // Clear client state even if the cookie was already expired or revoked.
    } finally {
      try {
        sessionStorage.removeItem("portsense_account_cache");
      } catch {
        // Ignore storage errors in restricted environments.
      }
      setUser(null);
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      setAuthLoading(false);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    setSentryUser(user);
  }, [user]);

  const username = useMemo(() => user?.username || "", [user]);
  const isAuthenticated = useMemo(() => Boolean(user?.id), [user]);
  const isDemo = useMemo(() => Boolean(user?.is_demo), [user]);
  const isAdmin = useMemo(
    () => String(user?.role || "").toUpperCase() === "ADMIN",
    [user],
  );

  const value = useMemo(
    () => ({
      user,
      username,
      isAuthenticated,
      authLoading,
      isAdmin,
      isDemo,
      login,
      logout,
      refreshUser,
    }),
    [
      user,
      username,
      isAuthenticated,
      authLoading,
      isAdmin,
      isDemo,
      login,
      logout,
      refreshUser,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};
