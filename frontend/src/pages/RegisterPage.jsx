import { useEffect, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import api from "../axios/api";
import { Link, useNavigate } from "react-router-dom";
import { useGoogleAuth } from "../hooks/useGoogleAuth";
import { prefetchRoute } from "../performance/prefetchPages";

const RegisterPage = () => {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const { initGoogleButton } = useGoogleAuth("/dashboard");

  useEffect(() => {
    document.title = "Register | PortSense";
  }, []);

  useEffect(() => {
    initGoogleButton("google-register-btn");
  }, [initGoogleButton]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    setLoading(true);
    try {
      await api.post("/api/auth/register", { username, email, password });
      navigate("/verify-email", {
        state: { email: email.trim().toLowerCase() },
      });
    } catch (err) {
      const detail =
        err?.response?.data?.detail || err?.response?.data?.message;
      if (detail === "Email already registered") {
        setError(
          "An account with this email already exists. Please log in instead.",
        );
      } else {
        setError(detail || "Registration failed. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: "100vh",
        background: "transparent",
        display: "grid",
        placeItems: "center",
        padding: "1.5rem",
        fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
      }}
    >
      <div
        style={{
          width: "100%",
          maxWidth: "26rem",
          backgroundColor: "rgba(255,255,255,0.035)",
          backdropFilter: "blur(18px)",
          WebkitBackdropFilter: "blur(18px)",
          border: "1px solid rgba(255,255,255,0.12)",
          borderRadius: "1.25rem",
          padding: "2rem",
          color: "#f8fafc",
          boxShadow: "0 25px 50px rgba(0,0,0,0.45)",
        }}
      >
        {/* Logo button */}
        <button
          type="button"
          onClick={() => navigate("/")}
          style={{
            display: "flex",
            alignItems: "center",
            gap: "0.6rem",
            background: "none",
            border: "none",
            padding: 0,
            marginBottom: "1.75rem",
            cursor: "pointer",
            justifyContent: "center",
            width: "100%",
          }}
        >
          <div
            style={{
              width: "32px",
              height: "32px",
              borderRadius: "50%",
              backgroundColor: "#f97316",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <span
              style={{
                color: "#fff",
                fontSize: "14px",
                fontWeight: 900,
                fontFamily: "'DM Sans', sans-serif",
              }}
            >
              P
            </span>
          </div>
          <div
            style={{
              fontFamily: "'Barlow Condensed', sans-serif",
              fontWeight: 900,
              letterSpacing: "0.18em",
              fontSize: "1.6rem",
            }}
          >
            <span style={{ color: "#fff" }}>PORT</span>
            <span style={{ color: "#f97316" }}>SENSE</span>
          </div>
        </button>

        <div style={{ marginBottom: "1.5rem" }}>
          <p
            style={{
              margin: "0 0 0.25rem",
              fontSize: "0.7rem",
              fontWeight: 800,
              letterSpacing: "0.2em",
              textTransform: "uppercase",
              color: "#f97316",
            }}
          >
            GET STARTED
          </p>
          <h1
            style={{
              margin: 0,
              fontFamily: "'Barlow Condensed', sans-serif",
              fontSize: "2.5rem",
              fontWeight: 900,
              letterSpacing: "0.04em",
              color: "#fff",
              lineHeight: 1,
            }}
          >
            REGISTER
          </h1>
          <p
            style={{
              margin: "0.25rem 0 0",
              fontSize: "0.85rem",
              color: "#94a3b8",
            }}
          >
            Create your account to manage your portfolio.
          </p>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              marginBottom: "1rem",
              padding: "0.65rem 0.9rem",
              backgroundColor: "rgba(239,68,68,0.1)",
              border: "1px solid rgba(239,68,68,0.3)",
              borderRadius: "0.75rem",
              color: "#fca5a5",
              fontSize: "0.85rem",
            }}
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div style={{ display: "grid", gap: "0.9rem" }}>
            <div>
              <label
                htmlFor="register-username"
                style={{
                  display: "block",
                  marginBottom: "0.4rem",
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.12em",
                  textTransform: "uppercase",
                  color: "#94a3b8",
                }}
              >
                USERNAME
              </label>
              <input
                id="register-username"
                type="text"
                placeholder="Your name"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                autoComplete="name"
                style={{
                  width: "100%",
                  border: "1px solid rgba(255,255,255,0.12)",
                  backgroundColor: "#0f172a",
                  color: "#fff",
                  borderRadius: "0.75rem",
                  padding: "0.75rem 1rem",
                  boxSizing: "border-box",
                  fontFamily: "'DM Sans', sans-serif",
                  fontSize: "0.9rem",
                  transition: "border-color 0.2s",
                }}
                onFocus={(e) => (e.currentTarget.style.borderColor = "#f97316")}
                onBlur={(e) =>
                  (e.currentTarget.style.borderColor = "rgba(255,255,255,0.12)")
                }
              />
            </div>

            <div>
              <label
                htmlFor="register-email"
                style={{
                  display: "block",
                  marginBottom: "0.4rem",
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.12em",
                  textTransform: "uppercase",
                  color: "#94a3b8",
                }}
              >
                EMAIL
              </label>
              <input
                id="register-email"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
                style={{
                  width: "100%",
                  border: "1px solid rgba(255,255,255,0.12)",
                  backgroundColor: "#0f172a",
                  color: "#fff",
                  borderRadius: "0.75rem",
                  padding: "0.75rem 1rem",
                  boxSizing: "border-box",
                  fontFamily: "'DM Sans', sans-serif",
                  fontSize: "0.9rem",
                  transition: "border-color 0.2s",
                }}
                onFocus={(e) => (e.currentTarget.style.borderColor = "#f97316")}
                onBlur={(e) =>
                  (e.currentTarget.style.borderColor = "rgba(255,255,255,0.12)")
                }
              />
            </div>

            <div>
              <label
                htmlFor="register-password"
                style={{
                  display: "block",
                  marginBottom: "0.4rem",
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.12em",
                  textTransform: "uppercase",
                  color: "#94a3b8",
                }}
              >
                PASSWORD
              </label>
              <div style={{ position: "relative" }}>
                <input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  placeholder="Minimum 6 characters"
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="new-password"
                  style={{
                    width: "100%",
                    border: "1px solid rgba(255,255,255,0.12)",
                    backgroundColor: "#0f172a",
                    color: "#fff",
                    borderRadius: "0.75rem",
                    padding: "0.75rem 3.5rem 0.75rem 1rem",
                    boxSizing: "border-box",
                    fontFamily: "'DM Sans', sans-serif",
                    fontSize: "0.9rem",
                    transition: "border-color 0.2s",
                  }}
                  onFocus={(e) =>
                    (e.currentTarget.style.borderColor = "#f97316")
                  }
                  onBlur={(e) =>
                    (e.currentTarget.style.borderColor =
                      "rgba(255,255,255,0.12)")
                  }
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((p) => !p)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  style={{
                    position: "absolute",
                    right: "0.25rem",
                    top: "50%",
                    transform: "translateY(-50%)",
                    background: "none",
                    border: "none",
                    minWidth: "44px",
                    minHeight: "44px",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    cursor: "pointer",
                    color: "#94a3b8",
                  }}
                >
                  {showPassword ? (
                    <EyeOff size={18} aria-hidden="true" />
                  ) : (
                    <Eye size={18} aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              style={{
                width: "100%",
                border: "none",
                borderRadius: "0.75rem",
                padding: "0.85rem 1rem",
                backgroundColor: loading ? "#7c3a10" : "#f97316",
                color: "#fff",
                textTransform: "uppercase",
                fontWeight: 900,
                letterSpacing: "0.15em",
                cursor: loading ? "not-allowed" : "pointer",
                fontSize: "0.85rem",
                fontFamily: "'DM Sans', sans-serif",
                transition: "background-color 0.2s",
              }}
            >
              REGISTER
            </button>
          </div>
        </form>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: "0.75rem",
            margin: "1.25rem 0",
          }}
        >
          <div
            style={{
              height: "1px",
              flex: 1,
              background: "rgba(255,255,255,0.08)",
            }}
          />
          <span
            style={{
              fontSize: "0.75rem",
              color: "#475569",
              whiteSpace: "nowrap",
            }}
          >
            or continue with
          </span>
          <div
            style={{
              height: "1px",
              flex: 1,
              background: "rgba(255,255,255,0.08)",
            }}
          />
        </div>

        <div
          id="google-register-btn"
          style={{ width: "100%", display: "flex", justifyContent: "center" }}
        />

        <p
          style={{
            marginTop: "1.25rem",
            marginBottom: 0,
            textAlign: "center",
            fontSize: "0.875rem",
            color: "#94a3b8",
          }}
        >
          Already have an account?{" "}
          <Link
            to="/login"
            style={{
              color: "#f97316",
              fontWeight: 700,
              textDecoration: "none",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = "#fb923c";
              prefetchRoute("/login");
            }}
            onMouseLeave={(e) => (e.currentTarget.style.color = "#f97316")}
          >
            Login
          </Link>
        </p>
      </div>
    </div>
  );
};

export default RegisterPage;
