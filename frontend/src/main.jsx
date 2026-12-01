import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Analytics } from "@vercel/analytics/react";
import { SpeedInsights } from "@vercel/speed-insights/react";
import App from "./App.jsx";
import AppErrorBoundary from "./components/AppErrorBoundary.jsx";
import ServerWakeupGate from "./components/ServerWakeupGate.jsx";
import { AuthProvider } from "./context/AuthContext";
import { initFrontendSentry } from "./observability/sentry";
import "./index.css";

initFrontendSentry();

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <BrowserRouter>
        <ServerWakeupGate>
          <AuthProvider>
            <App />
          </AuthProvider>
        </ServerWakeupGate>
      </BrowserRouter>
      <Analytics />
      <SpeedInsights />
    </AppErrorBoundary>
  </React.StrictMode>,
);
