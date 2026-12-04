import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import api from "../axios/api";

const shellStyle = {
  minHeight: "100vh",
  background: "transparent",
  color: "#e2e8f0",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
  padding: "1.25rem 1rem 2rem 1rem",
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

const inputStyle = {
  background: "rgba(10, 14, 24, 0.72)",
  border: "1px solid rgba(255, 255, 255, 0.14)",
  color: "#f8fafc",
  borderRadius: "10px",
  padding: "9px 12px",
  fontSize: "0.9rem",
  width: "100%",
};

const outlineButtonStyle = {
  borderRadius: "1rem",
  background: "transparent",
  padding: "0.6rem 0.9rem",
  fontSize: "0.9rem",
  fontWeight: 600,
  cursor: "pointer",
};

const formatMemberSince = (createdAt) => {
  const createdDate = createdAt ? new Date(createdAt) : null;

  if (!createdDate || Number.isNaN(createdDate.getTime())) {
    return "Member since -";
  }

  const monthYear = new Intl.DateTimeFormat("en-US", {
    month: "long",
    year: "numeric",
  }).format(createdDate);

  return `Member since ${monthYear}`;
};

const CACHE_KEY = "portsense_account_cache";
const CACHE_TTL_MS = 5 * 60 * 1000;

const getCache = () => {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const { data, timestamp } = JSON.parse(raw);
    if (Date.now() - timestamp > CACHE_TTL_MS) {
      sessionStorage.removeItem(CACHE_KEY);
      return null;
    }
    return data;
  } catch {
    return null;
  }
};

const setCache = (data) => {
  try {
    sessionStorage.setItem(
      CACHE_KEY,
      JSON.stringify({
        data,
        timestamp: Date.now(),
      }),
    );
  } catch {}
};

// Render account profile settings, portfolio health score, and RBAC-gated AI Center shortcut.
const AccountPage = () => {
  const navigate = useNavigate();
  const { logout, isAdmin } = useAuth();

  const [userDetails, setUserDetails] = useState(null);
  const [healthData, setHealthData] = useState(null);
  const [sinceData, setSinceData] = useState(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [sinceLoading, setSinceLoading] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [usernameInput, setUsernameInput] = useState("");
  const [usernameError, setUsernameError] = useState("");
  const [photoUrl, setPhotoUrl] = useState("");
  const [profileName, setProfileName] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState("");
  const [profileError, setProfileError] = useState("");
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  useEffect(() => {
    document.title = "Account | PortSense";
  }, []);

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true);
      setHealthLoading(true);
      setSinceLoading(true);
      setError("");

      const cached = getCache();
      if (cached) {
        setUserDetails(cached.userDetails);
        setHealthData(cached.healthData);
        setSinceData(cached.sinceData);
        setLoading(false);
        setHealthLoading(false);
        setSinceLoading(false);
        return;
      }

      try {
        const [meResponse, healthResponse, sinceResponse] = await Promise.all([
          api.get("/api/auth/me"),
          api.get("/api/analytics/health-score"),
          api.get("/api/holdings/since"),
        ]);

        setUserDetails(meResponse.data || null);
        setHealthData(healthResponse.data || null);
        setSinceData(sinceResponse.data || null);
        setCache({
          userDetails: meResponse.data,
          healthData: healthResponse.data,
          sinceData: sinceResponse.data,
        });
        setHealthLoading(false);
        setSinceLoading(false);
      } catch {
        setError(
          "Unable to load account details. Please refresh and try again.",
        );
        setHealthData(null);
        setSinceData(null);
        setHealthLoading(false);
        setSinceLoading(false);
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, []);

  useEffect(() => {
    if (userDetails) {
      setProfileName(userDetails.username || "");
      setUsernameInput(userDetails.username || "");
      setPhotoUrl(userDetails.photoUrl || "");
    }
  }, [userDetails]);

  const displayName = userDetails?.username?.trim() || "User";
  const avatarLetter = (displayName.charAt(0) || "U").toUpperCase();

  const handleProfileSave = async () => {
    const trimmedUsername = usernameInput.trim();
    const trimmedPhotoUrl = photoUrl.trim();
    const currentPhotoUrl = userDetails?.photoUrl || "";

    if (trimmedUsername.length < 3 || trimmedUsername.length > 30) {
      setUsernameError("Username must be between 3 and 30 characters");
      return;
    }

    setUsernameError("");
    setProfileError("");
    setSavingProfile(true);

    try {
      if (trimmedUsername !== displayName) {
        await api.put("/api/auth/update-username", {
          new_username: trimmedUsername,
        });
      }

      if (trimmedPhotoUrl !== currentPhotoUrl) {
        await api.put("/api/auth/update-profile", {
          photoUrl: trimmedPhotoUrl,
        });
      }

      setUserDetails((prev) =>
        prev
          ? {
              ...prev,
              username:
                trimmedUsername !== displayName
                  ? trimmedUsername
                  : prev.username,
              photoUrl:
                trimmedPhotoUrl !== currentPhotoUrl
                  ? trimmedPhotoUrl
                  : prev.photoUrl,
            }
          : prev,
      );
      sessionStorage.removeItem("portsense_account_cache");
      setProfileName(trimmedUsername);
      setUsernameInput(trimmedUsername);
      setPhotoUrl(trimmedPhotoUrl);
      setProfileSuccess("Profile updated");
      window.setTimeout(() => setProfileSuccess(""), 2000);
    } catch (err) {
      if (err?.response?.status === 409) {
        setUsernameError("Username already taken");
      } else {
        setProfileError(
          err?.response?.data?.detail || "Unable to update profile",
        );
      }
    } finally {
      setSavingProfile(false);
    }
  };

  const onLogout = () => {
    logout();
    navigate("/", { replace: true });
  };

  const handleDeleteAccount = async () => {
    setDeletingAccount(true);
    setDeleteError("");
    try {
      await api.delete("/api/auth/delete-account");
      logout();
      navigate("/", { replace: true });
    } catch (err) {
      setDeleteError(err?.response?.data?.detail || "Unable to delete account");
      setDeletingAccount(false);
    }
  };

  return (
    <div style={shellStyle}>
      <style>{`
        .account-grid {
          display: grid;
          grid-template-columns: 1fr;
          gap: 0.75rem;
        }

        .account-stat {
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 0.9rem;
          padding: 0.85rem 1rem;
          background: rgba(0, 0, 0, 0.28);
        }

        @media (min-width: 640px) {
          .account-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
          }
        }
      `}</style>

      <div style={containerStyle}>
        <div style={{ ...cardStyle, padding: "1.25rem", position: "relative" }}>
          <div style={{ marginBottom: "1rem" }}>
            <p
              style={{
                margin: 0,
                color: "#f97316",
                fontSize: "0.65rem",
                fontWeight: 800,
                letterSpacing: "0.2em",
                textTransform: "uppercase",
              }}
            >
              User Profile
            </p>
            <h1
              style={{
                margin: "0.2rem 0 0",
                fontSize: "1.35rem",
                fontWeight: 700,
                color: "#f8fafc",
                letterSpacing: "-0.02em",
              }}
            >
              Account &amp; Portfolio Health
            </h1>
          </div>

          <div
            style={{
              display: "flex",
              gap: "1.5rem",
              alignItems: "flex-start",
              flexWrap: "wrap",
            }}
          >
            <div
              style={{
                width: "80px",
                height: "80px",
                borderRadius: "9999px",
                background: "rgba(249, 115, 22, 0.2)",
                border: "1px solid rgba(249, 115, 22, 0.45)",
                color: "#fb923c",
                display: "grid",
                placeItems: "center",
                fontSize: "1.75rem",
                fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
                fontWeight: 700,
                lineHeight: 1,
                flexShrink: 0,
                overflow: "hidden",
              }}
              aria-label="Avatar"
            >
              {photoUrl.trim() ? (
                <img
                  src={photoUrl.trim()}
                  alt={profileName || "User avatar"}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    borderRadius: "50%",
                  }}
                />
              ) : (
                avatarLetter
              )}
            </div>

            <div
              style={{
                display: "flex",
                flex: 1,
                flexDirection: "column",
                gap: "0.75rem",
                minWidth: 0,
              }}
            >
              <div>
                <label
                  htmlFor="account-username"
                  style={{
                    display: "block",
                    margin: "0 0 0.35rem",
                    color: "#94a3b8",
                    fontSize: "0.82rem",
                  }}
                >
                  NAME
                </label>
                <input
                  id="account-username"
                  type="text"
                  value={usernameInput}
                  onChange={(event) => setUsernameInput(event.target.value)}
                  style={inputStyle}
                  maxLength={30}
                />
                {usernameError && (
                  <p
                    role="alert"
                    style={{
                      margin: "0.45rem 0 0",
                      color: "#f87171",
                      fontSize: "0.85rem",
                    }}
                  >
                    {usernameError}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="account-email"
                  style={{
                    display: "block",
                    margin: "0 0 0.35rem",
                    color: "#94a3b8",
                    fontSize: "0.82rem",
                  }}
                >
                  EMAIL
                </label>
                <input
                  id="account-email"
                  type="text"
                  value={userDetails?.email || "-"}
                  disabled
                  style={{
                    ...inputStyle,
                    opacity: 0.6,
                    cursor: "not-allowed",
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="account-avatar"
                  style={{
                    display: "block",
                    margin: "0 0 0.35rem",
                    color: "#94a3b8",
                    fontSize: "0.82rem",
                  }}
                >
                  AVATAR URL
                </label>
                <input
                  id="account-avatar"
                  type="url"
                  value={photoUrl}
                  onChange={(event) => setPhotoUrl(event.target.value)}
                  placeholder="https://..."
                  style={inputStyle}
                />
              </div>

              <button
                type="button"
                onClick={handleProfileSave}
                disabled={savingProfile}
                style={{
                  width: "100%",
                  background: "linear-gradient(90deg, #fb923c, #fbbf24)",
                  color: "#090d16",
                  border: "none",
                  borderRadius: "0.75rem",
                  padding: "0.75rem 1rem",
                  fontFamily: "inherit",
                  fontSize: "0.88rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  opacity: savingProfile ? 0.75 : 1,
                }}
              >
                {savingProfile ? "Saving..." : "Save Profile"}
              </button>

              {profileSuccess && (
                <p
                  style={{
                    margin: 0,
                    color: "#22c55e",
                    fontSize: "0.85rem",
                  }}
                >
                  {profileSuccess}
                </p>
              )}

              {profileError && (
                <p
                  style={{
                    margin: 0,
                    color: "#f87171",
                    fontSize: "0.85rem",
                  }}
                >
                  {profileError}
                </p>
              )}
            </div>
          </div>
        </div>

        <div style={{ ...cardStyle, padding: "1rem" }}>
          <h2
            style={{
              margin: "0 0 0.85rem",
              color: "#f8fafc",
              fontSize: "1.05rem",
              fontWeight: 600,
            }}
          >
            Portfolio Health Score
          </h2>
          {healthLoading ? (
            <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem" }}>
              Calculating...
            </p>
          ) : !healthData ? (
            <p style={{ margin: 0, color: "#64748b", fontSize: "0.88rem" }}>
              Not enough data
            </p>
          ) : (
            <>
              <div
                style={{
                  display: "flex",
                  alignItems: "baseline",
                  gap: "0.5rem",
                  marginBottom: "1rem",
                }}
              >
                <span
                  style={{
                    ...numberStyle,
                    fontSize: "2.8rem",
                    fontWeight: 600,
                    color: healthData.color,
                    lineHeight: 1,
                  }}
                >
                  {healthData.score}
                </span>
                <span
                  style={{
                    fontSize: "1.2rem",
                    color: "#475569",
                    fontWeight: 600,
                  }}
                >
                  /100
                </span>
                <span
                  style={{
                    marginLeft: "0.5rem",
                    fontSize: "0.85rem",
                    fontWeight: 700,
                    color: healthData.color,
                    backgroundColor: `${healthData.color}18`,
                    borderRadius: "20px",
                    padding: "3px 10px",
                  }}
                >
                  {healthData.label}
                </span>
              </div>

              {[
                { key: "diversification", label: "Diversification", max: 40 },
                { key: "beta", label: "Beta Stability", max: 30 },
                { key: "sector", label: "Sector Balance", max: 30 },
              ].map(({ key, label, max }) => {
                const val = healthData.breakdown?.[key] || 0;
                const pct = Math.round((val / max) * 100);
                return (
                  <div key={key} style={{ marginBottom: "0.65rem" }}>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: "0.75rem",
                        marginBottom: "3px",
                      }}
                    >
                      <span style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                        {label}
                      </span>
                      <span
                        style={{
                          fontSize: "0.78rem",
                          color: "#f8fafc",
                          fontWeight: 600,
                        }}
                      >
                        {val}/{max}
                      </span>
                    </div>
                    <div
                      style={{
                        height: "5px",
                        backgroundColor: "rgba(255,255,255,0.08)",
                        borderRadius: "999px",
                        overflow: "hidden",
                      }}
                    >
                      <div
                        style={{
                          width: `${pct}%`,
                          height: "100%",
                          backgroundColor: healthData.color,
                          borderRadius: "999px",
                          transition: "width 0.5s ease",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </div>

        <div style={{ ...cardStyle, padding: "1rem" }}>
          <h2
            style={{
              margin: "0 0 0.85rem",
              color: "#f8fafc",
              fontSize: "1.05rem",
              fontWeight: 600,
            }}
          >
            Holding Since
          </h2>
          {sinceLoading ? (
            <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.88rem" }}>
              Loading...
            </p>
          ) : !sinceData || !sinceData.earliestBuyDate ? (
            <p style={{ margin: 0, color: "#64748b", fontSize: "0.88rem" }}>
              No holdings yet
            </p>
          ) : (
            <div className="account-grid">
              <div className="account-stat">
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.78rem" }}>
                  Investing Since
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.2rem 0 0",
                    fontSize: "1.1rem",
                    fontWeight: 700,
                    color: "#f8fafc",
                  }}
                >
                  {new Date(sinceData.earliestBuyDate).toLocaleDateString(
                    "en-IN",
                    {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    },
                  )}
                </p>
              </div>
              <div className="account-stat">
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.78rem" }}>
                  Days Invested
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.2rem 0 0",
                    fontSize: "1.55rem",
                    fontWeight: 700,
                    color: "#f97316",
                  }}
                >
                  {sinceData.totalDaysInvested}
                </p>
              </div>
              <div className="account-stat">
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.78rem" }}>
                  Longest Held
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.2rem 0 0",
                    fontSize: "1.1rem",
                    fontWeight: 700,
                    color: "#f8fafc",
                  }}
                >
                  {sinceData.longestHeldTicker}
                </p>
                <p
                  style={{
                    margin: "2px 0 0",
                    color: "#64748b",
                    fontSize: "0.75rem",
                  }}
                >
                  {sinceData.longestHeldDays} days
                </p>
              </div>
              <div className="account-stat">
                <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.78rem" }}>
                  Total Holdings
                </p>
                <p
                  style={{
                    ...numberStyle,
                    margin: "0.2rem 0 0",
                    fontSize: "1.55rem",
                    fontWeight: 700,
                    color: "#f8fafc",
                  }}
                >
                  {sinceData.totalHoldings}
                </p>
              </div>
            </div>
          )}
        </div>

        <div style={{ ...cardStyle, padding: "1rem" }}>
          <button
            type="button"
            onClick={() => navigate("/reset-password")}
            style={{
              ...outlineButtonStyle,
              width: "100%",
              border: "1px solid rgba(249, 115, 22, 0.45)",
              color: "#fb923c",
              padding: "0.85rem 1rem",
              fontSize: "0.95rem",
            }}
          >
            Change Password
          </button>
        </div>

        {(String(userDetails?.role || "").toUpperCase() === "ADMIN" || isAdmin) && (
          <div style={{ ...cardStyle, padding: "1rem" }}>
            <button
              type="button"
              onClick={() => navigate("/ai-centre")}
              style={{
                ...outlineButtonStyle,
                width: "100%",
                border: "1px solid rgba(249, 115, 22, 0.45)",
                color: "#fb923c",
                padding: "0.85rem 1rem",
                fontSize: "0.95rem",
              }}
            >
              Open AI Center
            </button>
          </div>
        )}

        {/* Only show delete option if not demo user */}
        {userDetails?.email !== "demo@portsense.in" && (
          <div style={{ ...cardStyle, padding: "1rem" }}>
            {!showDeleteConfirm ? (
              <button
                type="button"
                onClick={() => setShowDeleteConfirm(true)}
                style={{
                  ...outlineButtonStyle,
                  width: "100%",
                  border: "1px solid rgba(239,68,68,0.45)",
                  color: "#f87171",
                  padding: "0.85rem 1rem",
                  fontSize: "0.95rem",
                }}
              >
                Delete Account
              </button>
            ) : (
              <div style={{ display: "grid", gap: "0.75rem" }}>
                <p
                  style={{
                    margin: 0,
                    color: "#f87171",
                    fontSize: "0.9rem",
                    fontWeight: 600,
                  }}
                >
                  Are you sure? This action is permanent and cannot be undone.
                </p>
                {deleteError && (
                  <p
                    style={{ margin: 0, color: "#f87171", fontSize: "0.85rem" }}
                  >
                    {deleteError}
                  </p>
                )}
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <button
                    type="button"
                    onClick={handleDeleteAccount}
                    disabled={deletingAccount}
                    style={{
                      ...outlineButtonStyle,
                      border: "1px solid rgba(239,68,68,0.6)",
                      color: "#f87171",
                      backgroundColor: "rgba(239,68,68,0.1)",
                    }}
                  >
                    {deletingAccount ? "Deleting..." : "Yes, Delete My Account"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setShowDeleteConfirm(false);
                      setDeleteError("");
                    }}
                    style={{
                      ...outlineButtonStyle,
                      border: "1px solid rgba(148,163,184,0.45)",
                      color: "#cbd5e1",
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {loading && (
          <p style={{ margin: 0, color: "#94a3b8", fontSize: "0.9rem" }}>
            Loading account details...
          </p>
        )}

        {error && (
          <div
            role="alert"
            style={{
              ...cardStyle,
              padding: "0.9rem 1rem",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "0.75rem",
              flexWrap: "wrap",
            }}
          >
            <p style={{ margin: 0, color: "#f87171", fontSize: "0.9rem" }}>
              {error}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="ps-btn-primary"
              style={{ padding: "0.4rem 0.9rem", fontSize: "0.8rem" }}
            >
              Retry
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

export default AccountPage;
