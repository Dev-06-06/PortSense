import { useEffect, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import api from "../axios/api";

// Reset a user's password via OTP and revoke all prior sessions on the backend.
export default function ResetPasswordPage() {
  const navigate = useNavigate();
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    setError("");
    setSuccess("");
  }, [step]);

  // Send a password-reset OTP email via the same-origin API proxy.
  const handleSendEmail = async (event) => {
    event.preventDefault();
    setError("");

    if (!email.trim()) {
      setError("Email is required");
      return;
    }

    try {
      setSubmitting(true);
      await api.post("/api/auth/forgot-password", { email: email.trim() });

      setStep(2);
      setSuccess("If an account exists, an OTP has been sent.");
    } catch (err) {
      setError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Failed to send OTP. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  // Submit the OTP and new password to reset credentials and revoke active sessions.
  const handleReset = async (event) => {
    event.preventDefault();
    setError("");

    if (!otp.trim() || !newPassword) {
      setError("OTP and new password are required");
      return;
    }

    if (newPassword.length < 6) {
      setError("Password must be at least 6 characters");
      return;
    }

    try {
      setSubmitting(true);
      await api.post("/api/auth/reset-password", {
        email: email.trim(),
        otp: otp.trim(),
        newPassword,
      });

      setSuccess("Password reset successful! Redirecting to login...");
      setTimeout(() => navigate("/login"), 2000);
    } catch (err) {
      setError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Unable to reset password. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main
      className="min-h-screen px-4 py-10 text-slate-100"
      style={{ fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif" }}
    >
      <style>{`
        .score-num { font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; }
      `}</style>

      <div className="mx-auto flex min-h-[calc(100vh-5rem)] w-full max-w-md items-center">
        <section className="w-full rounded-2xl border border-white/12 bg-white/[0.035] p-6 shadow-2xl shadow-black/40 backdrop-blur-xl">
          <div className="mb-6 flex justify-center">
            <button
              onClick={() => navigate("/")}
              style={{ all: "unset", cursor: "pointer" }}
            >
              <div className="flex items-center gap-2">
                <div
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: "50%",
                    background: "#f97316",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <span
                    style={{ fontSize: 14, fontWeight: 900, color: "#0d1117" }}
                  >
                    P
                  </span>
                </div>
                <div
                  style={{
                    fontFamily: "'Barlow Condensed', sans-serif",
                    fontSize: "1.6rem",
                    fontWeight: 900,
                    letterSpacing: "0.18em",
                    textTransform: "uppercase",
                    display: "flex",
                  }}
                >
                  <span style={{ color: "#fff" }}>PORT</span>
                  <span style={{ color: "#f97316" }}>SENSE</span>
                </div>
              </div>
            </button>
          </div>

          <div className="mb-5">
            <p
              className="text-[10px] font-black uppercase tracking-[0.2em]"
              style={{ color: "#f97316" }}
            >
              PortSense Access
            </p>
            <h1 className="score-num mt-2 text-4xl font-extrabold uppercase tracking-wide text-white">
              Reset Password
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Reset your password using an OTP sent to your email.
            </p>
          </div>

          {error && (
            <div role="alert" className="mb-4 rounded-xl border border-red-500/35 bg-red-500/10 px-3 py-2 text-sm text-red-300">
              {error}
            </div>
          )}

          {success && (
            <div role="status" className="mb-4 rounded-xl border border-green-500/35 bg-green-500/10 px-3 py-2 text-sm text-green-300">
              {success}
            </div>
          )}

          {step === 1 && (
            <form onSubmit={handleSendEmail} className="space-y-4">
              <div>
                <label
                  htmlFor="email"
                  className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-400"
                >
                  Email
                </label>
                <input
                  id="email"
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="w-full rounded-xl border border-white/8 bg-slate-800 px-3 py-2.5 text-sm text-white outline-none transition-all"
                  style={{
                    boxShadow:
                      "0 0 0 2px rgba(0,0,0,0), 0 0 0 2px rgba(249, 115, 22, 0) inset",
                  }}
                  onFocus={(e) => {
                    e.target.style.boxShadow =
                      "0 0 0 3px rgba(249, 115, 22, 0.4)";
                    e.target.style.borderColor = "rgba(249, 115, 22, 0.6)";
                  }}
                  onBlur={(e) => {
                    e.target.style.boxShadow = "";
                    e.target.style.borderColor = "rgba(255,255,255,0.08)";
                  }}
                  placeholder="you@example.com"
                  autoComplete="email"
                  required
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                style={{
                  width: "100%",
                  borderRadius: "0.75rem",
                  border: "1px solid rgba(249, 115, 22, 0.4)",
                  backgroundColor: "#f97316",
                  padding: "0.625rem 1rem",
                  fontSize: "0.875rem",
                  fontWeight: 900,
                  textTransform: "uppercase",
                  letterSpacing: "0.15em",
                  color: "#0d1117",
                  transition: "all 0.2s",
                  cursor: submitting ? "not-allowed" : "pointer",
                  opacity: submitting ? 0.6 : 1,
                }}
                onMouseEnter={(e) =>
                  !submitting && (e.target.style.backgroundColor = "#ea580c")
                }
                onMouseLeave={(e) =>
                  !submitting && (e.target.style.backgroundColor = "#f97316")
                }
              >
                {submitting ? "Sending..." : "Send OTP"}
              </button>
            </form>
          )}

          {step === 2 && (
            <form onSubmit={handleReset} className="space-y-4">
              <div>
                <label
                  htmlFor="otp"
                  className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-400"
                >
                  OTP
                </label>
                <input
                  id="otp"
                  type="text"
                  value={otp}
                  onChange={(event) => setOtp(event.target.value)}
                  className="w-full rounded-xl border border-white/8 bg-slate-800 px-3 py-2.5 text-sm text-white outline-none transition-all"
                  style={{
                    boxShadow:
                      "0 0 0 2px rgba(0,0,0,0), 0 0 0 2px rgba(249, 115, 22, 0) inset",
                  }}
                  onFocus={(e) => {
                    e.target.style.boxShadow =
                      "0 0 0 3px rgba(249, 115, 22, 0.4)";
                    e.target.style.borderColor = "rgba(249, 115, 22, 0.6)";
                  }}
                  onBlur={(e) => {
                    e.target.style.boxShadow = "";
                    e.target.style.borderColor = "rgba(255,255,255,0.08)";
                  }}
                  placeholder="Enter OTP"
                  required
                />
              </div>

              <div>
                <label
                  htmlFor="newPassword"
                  className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-400"
                >
                  New Password
                </label>
                <div className="relative">
                  <input
                    id="newPassword"
                    type={showPassword ? "text" : "password"}
                    value={newPassword}
                    onChange={(event) => setNewPassword(event.target.value)}
                    className="w-full rounded-xl border border-white/8 bg-slate-800 px-3 py-2.5 text-sm text-white outline-none transition-all"
                    style={{
                      boxShadow:
                        "0 0 0 2px rgba(0,0,0,0), 0 0 0 2px rgba(249, 115, 22, 0) inset",
                      paddingRight: "3.5rem",
                    }}
                    onFocus={(e) => {
                      e.target.style.boxShadow =
                        "0 0 0 3px rgba(249, 115, 22, 0.4)";
                      e.target.style.borderColor = "rgba(249, 115, 22, 0.6)";
                    }}
                    onBlur={(e) => {
                      e.target.style.boxShadow = "";
                      e.target.style.borderColor = "rgba(255,255,255,0.08)";
                    }}
                    placeholder="Min. 6 characters"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-1 top-1/2 -translate-y-1/2 flex min-h-[44px] min-w-[44px] items-center justify-center text-slate-400 transition-colors hover:text-orange-400"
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
                disabled={submitting}
                style={{
                  width: "100%",
                  borderRadius: "0.75rem",
                  border: "1px solid rgba(249, 115, 22, 0.4)",
                  backgroundColor: "#f97316",
                  padding: "0.625rem 1rem",
                  fontSize: "0.875rem",
                  fontWeight: 900,
                  textTransform: "uppercase",
                  letterSpacing: "0.15em",
                  color: "#0d1117",
                  transition: "all 0.2s",
                  cursor: submitting ? "not-allowed" : "pointer",
                  opacity: submitting ? 0.6 : 1,
                }}
                onMouseEnter={(e) =>
                  !submitting && (e.target.style.backgroundColor = "#ea580c")
                }
                onMouseLeave={(e) =>
                  !submitting && (e.target.style.backgroundColor = "#f97316")
                }
              >
                {submitting ? "Resetting..." : "Reset Password"}
              </button>
            </form>
          )}

          <p className="mt-5 text-center text-sm text-slate-400">
            <Link
              to="/login"
              className="font-semibold"
              style={{ color: "#f97316", textDecoration: "none" }}
              onMouseEnter={(e) => (e.target.style.opacity = "0.8")}
              onMouseLeave={(e) => (e.target.style.opacity = "1")}
            >
              ← Back to Login
            </Link>
          </p>
        </section>
      </div>
    </main>
  );
}
