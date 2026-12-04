import { Link, useLocation, useNavigate } from "react-router-dom";
import { LogOut, Sparkles } from "lucide-react";
import { useAuth } from "../hooks/useAuth";

const NAV_LINKS = [
  { label: "Overview", path: "/dashboard" },
  { label: "Analytics", path: "/analytics" },
  { label: "Correlation", path: "/correlation" },
  { label: "Tax", path: "/tax" },
  { label: "Compare", path: "/comparison" },
  { label: "News", path: "/news" },
  { label: "PortSense AI", path: "/ai-centre", isAI: true },
  { label: "Account", path: "/account" },
];

const TopNav = () => {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const isActive = (path) =>
    pathname === path || pathname.startsWith(`${path}/`);

  const handleSignOut = () => {
    logout();
    navigate("/", { replace: true });
  };

  return (
    <header
      className="fixed left-0 right-0 z-40 px-4"
      style={{ top: "0.75rem" }}
    >
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 rounded-full border border-white/12 bg-[#0a0e1a]/75 px-4 py-2 shadow-lg shadow-black/30 backdrop-blur-xl">
        <Link
          to={user ? "/dashboard" : "/"}
          className="flex items-center gap-2.5 text-decoration-none"
          aria-label="PortSense home"
        >
          <span className="h-2.5 w-2.5 rounded-full bg-gradient-to-r from-orange-400 to-amber-300 shadow-[0_0_12px_#fb923c]" />
          <span className="text-[15px] font-semibold tracking-tight text-[#f8fafc]">
            Port<span className="text-orange-400">Sense</span>
          </span>
        </Link>

        {user ? (
          <nav
            className="hidden items-center gap-1 text-[12.5px] font-medium lg:flex"
            aria-label="Primary navigation"
          >
            {NAV_LINKS.map((item) => {
              const active = isActive(item.path);
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  aria-current={active ? "page" : undefined}
                  className={`ps-nav-link inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 transition ${
                    active
                      ? item.isAI
                        ? "bg-orange-400/20 text-orange-200 ring-1 ring-orange-400/40"
                        : "bg-white/12 text-[#f8fafc] ring-1 ring-white/15"
                      : item.isAI
                        ? "text-orange-300/90 hover:bg-orange-400/10 hover:text-orange-200"
                        : "text-slate-400 hover:bg-white/[0.05] hover:text-slate-200"
                  }`}
                >
                  {item.isAI && <Sparkles className="h-3.5 w-3.5" />}
                  {item.label}
                </Link>
              );
            })}
          </nav>
        ) : null}

        <div className="flex items-center gap-2">
          {user ? (
            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/25 bg-rose-500/10 px-3.5 py-1.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20 hover:text-rose-200"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          ) : (
            <div className="flex items-center gap-2">
              <Link
                to="/login"
                className="rounded-full px-3.5 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-white/[0.06] hover:text-white"
              >
                Login
              </Link>
              <Link
                to="/register"
                className="rounded-full bg-gradient-to-r from-orange-400 to-amber-400 px-3.5 py-1.5 text-xs font-semibold text-slate-950 shadow-md shadow-orange-500/20 transition hover:brightness-105"
              >
                Get Started
              </Link>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};

export default TopNav;
