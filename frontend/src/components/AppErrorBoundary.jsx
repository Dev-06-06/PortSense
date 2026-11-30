/* eslint-disable react/prop-types */
import * as Sentry from "@sentry/react";

const containerStyle = {
  minHeight: "100vh",
  display: "grid",
  placeItems: "center",
  backgroundColor: "#0d1117",
  color: "#e2e8f0",
  fontFamily: "'DM Sans', sans-serif",
  padding: "1.5rem",
};

const cardStyle = {
  maxWidth: "28rem",
  width: "100%",
  borderRadius: "1rem",
  border: "1px solid rgba(255, 255, 255, 0.1)",
  backgroundColor: "rgba(15, 23, 42, 0.85)",
  padding: "2rem",
  textAlign: "center",
};

const buttonStyle = {
  marginTop: "1.25rem",
  border: "none",
  borderRadius: "0.75rem",
  padding: "0.7rem 1.25rem",
  backgroundColor: "#f97316",
  color: "#ffffff",
  fontWeight: 600,
  cursor: "pointer",
};

// Render a safe dark-mode fallback view when an unexpected React error occurs.
function FallbackScreen() {
  return (
    <div style={containerStyle}>
      <div style={cardStyle}>
        <h2 style={{ margin: "0 0 0.5rem", fontSize: "1.25rem", color: "#f8fafc" }}>
          Something went wrong
        </h2>
        <p style={{ margin: 0, fontSize: "0.95rem", color: "#94a3b8", lineHeight: 1.5 }}>
          An unexpected display error occurred. Reload the page to continue.
        </p>
        <button
          type="button"
          style={buttonStyle}
          onClick={() => window.location.reload()}
        >
          Reload page
        </button>
      </div>
    </div>
  );
}

// Catch unexpected React rendering errors and report scrubbed context via Sentry.
export default function AppErrorBoundary({ children }) {
  return (
    <Sentry.ErrorBoundary fallback={<FallbackScreen />}>
      {children}
    </Sentry.ErrorBoundary>
  );
}
