import { Link } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

const TopNav = () => {
  const { user } = useAuth();

  return (
    <>
      <style>{`
        .top-nav {
          position: fixed;
          top: 0;
          left: 0;
          right: 0;
          z-index: 50;
          height: 3rem;
          background-color: var(--bg-canvas);
          border-bottom: 1px solid var(--border-subtle);
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: 0 1.25rem;
        }
        .top-nav-logo {
          font-family: 'Barlow Condensed', 'DM Sans', sans-serif;
          font-size: 1.3rem;
          font-weight: 900;
          letter-spacing: 0.08em;
          text-decoration: none;
          user-select: none;
          line-height: 1;
          border-radius: 4px;
        }
        .top-nav-login {
          font-size: 0.82rem;
          font-weight: 700;
          color: var(--text-muted);
          text-decoration: none;
          letter-spacing: 0.05em;
          padding: 0.35rem 0.6rem;
          border-radius: 6px;
          transition: color var(--transition-fast);
        }
        .top-nav-login:hover,
        .top-nav-login:focus-visible {
          color: var(--accent);
        }
      `}</style>
      <header className="top-nav">
        <Link to="/" className="top-nav-logo" aria-label="PortSense home">
          <span style={{ color: "#ffffff" }}>PORT</span>
          <span style={{ color: "var(--accent)" }}>SENSE</span>
        </Link>

        {!user && (
          <Link to="/login" className="top-nav-login">
            Login
          </Link>
        )}
      </header>
    </>
  );
};

export default TopNav;
