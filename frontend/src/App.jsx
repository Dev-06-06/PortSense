import { lazy, Suspense } from "react";
import { Link, Navigate, Route, Routes } from "react-router-dom";
import BottomNav from "./components/BottomNav";
import ProtectedRoute from "./components/ProtectedRoute";
import TopNav from "./components/TopNav";

const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const VerifyEmailPage = lazy(() => import("./pages/VerifyEmailPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage"));
const ComparisonPage = lazy(() => import("./pages/ComparisonPage"));
const NewsPage = lazy(() => import("./pages/NewsPage"));
const TaxPage = lazy(() => import("./pages/TaxPage"));
const CorrelationPage = lazy(() => import("./pages/CorrelationPage"));
const AccountPage = lazy(() => import("./pages/AccountPage"));
const ResetPasswordPage = lazy(() => import("./pages/ResetPasswordPage"));
const AiCentrePage = lazy(() => import("./pages/AiCentrePage"));

const routeTransitionStyle = {
  animation: "fadeIn 0.2s ease-in",
};

const PageTransition = ({ children }) => (
  <div style={routeTransitionStyle}>{children}</div>
);

const routeFallbackStyle = {
  minHeight: "100vh",
  display: "grid",
  placeItems: "center",
  color: "#94a3b8",
  backgroundColor: "#060811",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
};

const RouteFallback = () => <div style={routeFallbackStyle}>Loading...</div>;

const ProtectedLayout = ({ children }) => {
  return (
    <ProtectedRoute>
      <div style={{ minHeight: "100vh", paddingBottom: "72px" }}>
        <TopNav />
        <main id="main-content" style={{ paddingTop: "68px" }}>
          {children}
        </main>
        <BottomNav />
      </div>
    </ProtectedRoute>
  );
};

const NotFoundPage = () => (
  <main
    style={{
      minHeight: "100vh",
      display: "grid",
      placeItems: "center",
      padding: "1.5rem",
      color: "var(--text-primary)",
    }}
  >
    <div
      className="ps-glass-card"
      style={{
        maxWidth: "26rem",
        width: "100%",
        padding: "2rem",
        textAlign: "center",
        display: "grid",
        gap: "0.85rem",
      }}
    >
      <p style={{ margin: 0, fontSize: "0.75rem", fontWeight: 700, letterSpacing: "0.14em", textTransform: "uppercase", color: "var(--accent)" }}>
        404 · Page Not Found
      </p>
      <h1 style={{ margin: 0, fontSize: "1.5rem", fontWeight: 700 }}>
        We couldn&apos;t find that page
      </h1>
      <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--text-muted)", lineHeight: 1.55 }}>
        The link may be outdated or the address was mistyped.
      </p>
      <div style={{ display: "flex", gap: "0.6rem", justifyContent: "center", marginTop: "0.35rem", flexWrap: "wrap" }}>
        <Link
          to="/dashboard"
          className="ps-btn-primary"
          style={{ padding: "0.6rem 1.15rem", fontSize: "0.85rem", textDecoration: "none" }}
        >
          Go to Dashboard
        </Link>
        <Link
          to="/"
          style={{
            padding: "0.6rem 1.15rem",
            fontSize: "0.85rem",
            borderRadius: "var(--radius-control)",
            border: "1px solid var(--border-default)",
            color: "var(--text-secondary)",
            textDecoration: "none",
            fontWeight: 600,
          }}
        >
          Home
        </Link>
      </div>
    </div>
  </main>
);

function App() {
  return (
    <>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route
            path="/"
            element={
              <PageTransition>
                <LandingPage />
              </PageTransition>
            }
          />
          <Route
            path="/login"
            element={
              <PageTransition>
                <LoginPage />
              </PageTransition>
            }
          />
          <Route
            path="/register"
            element={
              <PageTransition>
                <RegisterPage />
              </PageTransition>
            }
          />
          <Route
            path="/reset-password"
            element={
              <PageTransition>
                <ResetPasswordPage />
              </PageTransition>
            }
          />
          <Route
            path="/verify-email"
            element={
              <PageTransition>
                <VerifyEmailPage />
              </PageTransition>
            }
          />
          <Route
            path="/dashboard"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <DashboardPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/analytics"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <AnalyticsPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/comparison"
            element={
              <ProtectedLayout>
                <ComparisonPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/news"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <NewsPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/tax"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <TaxPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/correlation"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <CorrelationPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/account"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <AccountPage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route
            path="/ai-centre"
            element={
              <ProtectedLayout>
                <PageTransition>
                  <AiCentrePage />
                </PageTransition>
              </ProtectedLayout>
            }
          />
          <Route path="/knowledge-base" element={<Navigate to="/ai-centre" replace />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
    </>
  );
}

export default App;
