import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  LayoutDashboard,
  BarChart2,
  TrendingUp,
  UserCircle,
  Receipt,
  BookOpen,
  MoreHorizontal,
  Activity,
  Newspaper,
} from "lucide-react";
import { prefetchRoute } from "../performance/prefetchPages";

const primaryTabs = [
  {
    label: "Dashboard",
    icon: <LayoutDashboard size={19} />,
    path: "/dashboard",
  },
  { label: "Analytics", icon: <BarChart2 size={19} />, path: "/analytics" },
  {
    label: "Tax",
    icon: <Receipt size={19} />,
    path: "/tax",
  },
  { label: "Compare", icon: <TrendingUp size={19} />, path: "/comparison" },
  { label: "AI", icon: <BookOpen size={19} />, path: "/ai-centre" },
];

const moreTabs = [
  { label: "Correlation", icon: <Activity size={16} />, path: "/correlation" },
  { label: "News", icon: <Newspaper size={16} />, path: "/news" },
  { label: "Account", icon: <UserCircle size={16} />, path: "/account" },
];

const BottomNav = () => {
  const { pathname } = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  const menuWrapRef = useRef(null);

  const isActive = (path) =>
    pathname === path || pathname.startsWith(`${path}/`);

  const moreActive = moreTabs.some((tab) => isActive(tab.path));

  useEffect(() => {
    setMoreOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!moreOpen) return undefined;

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setMoreOpen(false);
      }
    };

    const handleClickOutside = (event) => {
      if (menuWrapRef.current && !menuWrapRef.current.contains(event.target)) {
        setMoreOpen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handleClickOutside);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [moreOpen]);

  return (
    <nav
      ref={menuWrapRef}
      aria-label="Mobile navigation"
      className="fixed bottom-0 left-0 right-0 z-40 grid h-16 grid-cols-6 border-t border-white/10 bg-[#0a0e1a]/90 backdrop-blur-xl lg:hidden"
    >
      {primaryTabs.map((tab) => {
        const active = isActive(tab.path);
        return (
          <Link
            key={tab.path}
            to={tab.path}
            onMouseEnter={() => prefetchRoute(tab.path)}
            onFocus={() => prefetchRoute(tab.path)}
            className={`flex min-w-0 flex-col items-center justify-center gap-1 px-1 text-[11px] font-medium transition ${
              active
                ? "text-orange-300"
                : "text-slate-400 hover:text-slate-200"
            }`}
            aria-current={active ? "page" : undefined}
          >
            <span className="inline-flex items-center justify-center">
              {tab.icon}
            </span>
            <span className="max-w-full truncate">{tab.label}</span>
          </Link>
        );
      })}

      <div className="relative flex items-center justify-center">
        <button
          type="button"
          onClick={() => setMoreOpen((prev) => !prev)}
          aria-expanded={moreOpen}
          aria-haspopup="menu"
          aria-label="More navigation pages"
          className={`flex h-full w-full min-w-0 flex-col items-center justify-center gap-1 px-1 text-[11px] font-medium transition ${
            moreActive || moreOpen
              ? "text-orange-300"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <MoreHorizontal size={19} aria-hidden="true" />
          <span className="max-w-full truncate">More</span>
        </button>

        {moreOpen && (
          <div
            role="menu"
            aria-label="Additional pages"
            className="absolute bottom-[4.35rem] right-2 z-50 min-w-[165px] rounded-xl border border-white/15 bg-[#0f172a]/95 p-1.5 shadow-2xl shadow-black/60 backdrop-blur-xl"
          >
            {moreTabs.map((tab) => {
              const active = isActive(tab.path);
              return (
                <Link
                  key={tab.path}
                  role="menuitem"
                  to={tab.path}
                  onMouseEnter={() => prefetchRoute(tab.path)}
                  onFocus={() => prefetchRoute(tab.path)}
                  onClick={() => setMoreOpen(false)}
                  aria-current={active ? "page" : undefined}
                  className={`flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-xs font-medium transition ${
                    active
                      ? "bg-orange-400/20 text-orange-200"
                      : "text-slate-300 hover:bg-white/[0.06] hover:text-white"
                  }`}
                >
                  {tab.icon}
                  <span>{tab.label}</span>
                </Link>
              );
            })}
          </div>
        )}
      </div>
    </nav>
  );
};

export default BottomNav;
