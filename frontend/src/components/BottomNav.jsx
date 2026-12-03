import { Link, useLocation } from "react-router-dom";
import {
  LayoutDashboard,
  BarChart2,
  TrendingUp,
  UserCircle,
  Receipt,
  BookOpen,
} from "lucide-react";
import { prefetchRoute } from "../performance/prefetchPages";
const tabs = [
  {
    label: "Dashboard",
    icon: <LayoutDashboard size={20} />,
    path: "/dashboard",
  },
  { label: "Analytics", icon: <BarChart2 size={20} />, path: "/analytics" },
  {
    label: "Tax",
    icon: <Receipt size={20} />,
    path: "/tax",
  },
  { label: "Compare", icon: <TrendingUp size={20} />, path: "/comparison" },
  { label: "Account", icon: <UserCircle size={20} />, path: "/account" },
  { label: "AI", icon: <BookOpen size={20} />, path: "/knowledge-base" },
];

const BottomNav = () => {
  const { pathname } = useLocation();

  const isActive = (path) =>
    pathname === path || pathname.startsWith(`${path}/`);

  return (
    <>
      <style>{`
        .bottom-nav {
          position: fixed;
          left: 0;
          right: 0;
          bottom: 0;
          z-index: 40;
          width: 100%;
          height: 64px;
          background: var(--bg-surface);
          border-top: 1px solid var(--border-subtle);
          display: grid;
          grid-template-columns: repeat(6, minmax(0, 1fr));
        }

        .bottom-nav-link {
          color: var(--text-muted);
          text-decoration: none;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 3px;
          font-size: 11px;
          line-height: 1.1;
          font-weight: 600;
          min-width: 0;
          padding: 4px 2px;
          transition: color var(--transition-fast);
        }

        .bottom-nav-link:hover {
          color: var(--text-primary);
        }

        .bottom-nav-link.active,
        .bottom-nav-link[aria-current="page"] {
          color: var(--accent);
        }

        .bottom-nav-icon {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          line-height: 1;
        }

        .bottom-nav-label {
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
          text-align: center;
          line-height: 1.1;
          max-width: 100%;
        }

        @media (max-width: 360px) {
          .bottom-nav {
            height: 68px;
          }

          .bottom-nav-link {
            font-size: 10px;
            gap: 2px;
          }
        }
      `}</style>

      <nav aria-label="Bottom navigation" className="bottom-nav">
        {tabs.map((tab) => {
          const active = isActive(tab.path);

          return (
            <Link
              key={tab.path}
              to={tab.path}
              aria-current={active ? "page" : undefined}
              className={`bottom-nav-link ${active ? "active" : ""}`}
              onMouseEnter={() => prefetchRoute(tab.path)}
              onFocus={() => prefetchRoute(tab.path)}
              onTouchStart={() => prefetchRoute(tab.path)}
            >
              <span className="bottom-nav-icon" aria-hidden="true">
                {tab.icon}
              </span>
              <span className="bottom-nav-label">{tab.label}</span>
            </Link>
          );
        })}
      </nav>
    </>
  );
};

export default BottomNav;
