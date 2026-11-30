/* eslint-disable react/prop-types */
import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

const loadingFallbackStyle = {
  minHeight: "100vh",
  display: "grid",
  placeItems: "center",
  color: "#94a3b8",
  backgroundColor: "#0d1117",
  fontFamily: "'DM Sans', sans-serif",
};

// Gate private routes until the cookie session check finishes, redirecting unauthenticated users to /login.
const ProtectedRoute = ({ children }) => {
  const { isAuthenticated, authLoading } = useAuth();

  if (authLoading) {
    return <div style={loadingFallbackStyle}>Loading...</div>;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return children;
};

export default ProtectedRoute;
