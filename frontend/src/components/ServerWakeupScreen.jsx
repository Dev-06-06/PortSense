import { Clock } from "lucide-react";

/* eslint-disable react/prop-types */
export default function ServerWakeupScreen({ status, onRetry }) {
  if (status === "checking") {
    return (
      <div
        role="status"
        aria-live="polite"
        aria-label="Checking server availability"
        style={{
          minHeight: "100vh",
          backgroundColor: "#0d1117",
          display: "grid",
          placeItems: "center",
          color: "#94a3b8",
          fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
        }}
      >
        <div style={{ display: "grid", justifyItems: "center", gap: "0.75rem" }}>
          <div
            aria-hidden="true"
            style={{
              width: "32px",
              height: "32px",
              borderRadius: "50%",
              border: "3px solid rgba(249, 115, 22, 0.2)",
              borderTopColor: "#f97316",
              animation: "portsenseSpin 0.9s linear infinite",
            }}
          />
          <style>{`@keyframes portsenseSpin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
          <span style={{ fontSize: "0.85rem" }}>Connecting to PortSense...</span>
        </div>
      </div>
    );
  }

  const isTimeout = status === "timeout";

  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        minHeight: "100vh",
        backgroundColor: "#0d1117",
        display: "grid",
        placeItems: "center",
        padding: "1.5rem",
        fontFamily: "'DM Sans', sans-serif",
        color: "#e5e7eb",
      }}
    >
      <style>{`
        @keyframes portsenseSpin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @keyframes portsensePulse {
          0%, 100% { opacity: 0.45; transform: scale(0.95); }
          50% { opacity: 1; transform: scale(1.05); }
        }
      `}</style>

      <div
        style={{
          width: "100%",
          maxWidth: "26rem",
          backgroundColor: "#111827",
          border: "1px solid rgba(255, 255, 255, 0.1)",
          borderRadius: "1.25rem",
          padding: "2.25rem 2rem",
          boxShadow: "0 25px 50px rgba(0, 0, 0, 0.5)",
          textAlign: "center",
        }}
      >
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            gap: "0.6rem",
            marginBottom: "1.75rem",
          }}
        >
          <div
            style={{
              width: "34px",
              height: "34px",
              borderRadius: "50%",
              backgroundColor: "#f97316",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
            }}
          >
            <span
              style={{
                color: "#ffffff",
                fontSize: "15px",
                fontWeight: 900,
                fontFamily: "'DM Sans', sans-serif",
                lineHeight: 1,
              }}
            >
              P
            </span>
          </div>
          <span
            style={{
              fontFamily: "'Barlow Condensed', 'DM Sans', sans-serif",
              fontSize: "1.35rem",
              fontWeight: 900,
              letterSpacing: "0.14em",
              lineHeight: 1,
            }}
          >
            <span style={{ color: "#ffffff" }}>PORT</span>
            <span style={{ color: "#f97316" }}>SENSE</span>
          </span>
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "center",
            marginBottom: "1.5rem",
          }}
        >
          {isTimeout ? (
            <div
              aria-hidden="true"
              style={{
                width: "52px",
                height: "52px",
                borderRadius: "50%",
                backgroundColor: "rgba(249, 115, 22, 0.12)",
                border: "1px solid rgba(249, 115, 22, 0.35)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#f97316",
              }}
            >
              <Clock size={24} aria-hidden="true" />
            </div>
          ) : (
            <div
              aria-hidden="true"
              style={{
                position: "relative",
                width: "52px",
                height: "52px",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  borderRadius: "50%",
                  border: "3px solid rgba(249, 115, 22, 0.18)",
                  borderTopColor: "#f97316",
                  animation: "portsenseSpin 0.9s linear infinite",
                }}
              />
              <div
                style={{
                  width: "12px",
                  height: "12px",
                  borderRadius: "50%",
                  backgroundColor: "#f97316",
                  animation: "portsensePulse 1.6s ease-in-out infinite",
                }}
              />
            </div>
          )}
        </div>

        <h1
          style={{
            margin: "0 0 0.75rem",
            fontSize: "1.35rem",
            fontWeight: 700,
            color: "#ffffff",
            letterSpacing: "-0.01em",
          }}
        >
          {isTimeout
            ? "The server is taking longer than expected."
            : "Waking up the server..."}
        </h1>

        <p
          style={{
            margin: isTimeout ? "0 0 1.5rem" : "0",
            fontSize: "0.9375rem",
            lineHeight: 1.6,
            color: "#94a3b8",
          }}
        >
          {isTimeout
            ? "We could not reach the PortSense server within 2 minutes. Please try again."
            : "Our server is starting after a period of inactivity. This usually takes up to a minute."}
        </p>

        {isTimeout && (
          <button
            type="button"
            onClick={onRetry}
            style={{
              width: "100%",
              padding: "0.8rem 1.25rem",
              borderRadius: "0.75rem",
              border: "none",
              backgroundColor: "#f97316",
              color: "#ffffff",
              fontSize: "0.95rem",
              fontWeight: 700,
              fontFamily: "'DM Sans', sans-serif",
              cursor: "pointer",
              transition: "background-color 0.15s ease",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.backgroundColor = "#ea580c";
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.backgroundColor = "#f97316";
            }}
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
