import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import api from "../axios/api";

const shellStyle = {
  minHeight: "100vh",
  background: "transparent",
  color: "#e2e8f0",
  fontFamily: "'Plus Jakarta Sans', 'DM Sans', sans-serif",
  padding: "1.25rem 1rem 2rem",
};

const containerStyle = {
  width: "100%",
  maxWidth: "68rem",
  margin: "0 auto",
  display: "grid",
  gap: "1rem",
};

const cardStyle = {
  borderRadius: "1rem",
  border: "1px solid rgba(255, 255, 255, 0.1)",
  backgroundColor: "rgba(255, 255, 255, 0.03)",
  backdropFilter: "blur(14px)",
  WebkitBackdropFilter: "blur(14px)",
  padding: "1.25rem",
};

const categories = [
  { label: "All", value: "all" },
  { label: "Market", value: "market" },
  { label: "Banking", value: "banking" },
  { label: "IT", value: "it" },
  { label: "Pharma", value: "pharma" },
  { label: "Auto", value: "auto" },
  { label: "Energy", value: "energy" },
  { label: "Finance", value: "finance" },
  { label: "Mutual Funds", value: "mf" },
  { label: "IPO", value: "ipo" },
  { label: "Economy", value: "economy" },
  { label: "SEBI", value: "sebi" },
  { label: "Govt Policy", value: "policy" },
  { label: "Rupee", value: "rupee" },
];

const NewsPage = () => {
  const [articles, setArticles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [activeCategory, setActiveCategory] = useState("all");
  const [hoveredIndex, setHoveredIndex] = useState(null);

  const fetchNews = async (category) => {
    setLoading(true);
    setError("");

    try {
      const response = await api.get(
        `/api/news/feed?category=${encodeURIComponent(category)}`,
      );

      const payload = response?.data || {};
      if (payload?.error) {
        setArticles([]);
        setError("News feed unavailable. Try again later.");
        return;
      }

      const nextArticles = Array.isArray(payload?.articles)
        ? payload.articles
        : [];
      setArticles(nextArticles);
    } catch {
      setArticles([]);
      setError("News feed unavailable. Try again later.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    document.title = "Market News | PortSense";
  }, []);

  useEffect(() => {
    fetchNews(activeCategory);
  }, [activeCategory]);

  useEffect(() => {
    const intervalId = window.setInterval(
      () => {
        fetchNews(activeCategory);
      },
      15 * 60 * 1000,
    );

    return () => window.clearInterval(intervalId);
  }, [activeCategory]);

  return (
    <div style={shellStyle}>
      <style>{`
        .news-skeleton {
          animation: news-pulse 1.2s ease-in-out infinite;
        }

        @keyframes news-pulse {
          0% { opacity: 0.35; }
          50% { opacity: 0.8; }
          100% { opacity: 0.35; }
        }
      `}</style>

      <div style={containerStyle}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-end",
            flexWrap: "wrap",
            gap: "0.75rem",
          }}
        >
          <div>
            <h1
              style={{
                margin: "0 0 0.25rem",
                fontSize: "1.45rem",
                fontWeight: 600,
                color: "#f8fafc",
                letterSpacing: "-0.02em",
              }}
            >
              Market News
            </h1>
            <p
              style={{
                margin: 0,
                color: "#94a3b8",
                fontSize: "0.88rem",
              }}
            >
              Live NSE/BSE headlines across sectors, macro, and policy
            </p>
          </div>
          <button
            type="button"
            onClick={() => fetchNews(activeCategory)}
            style={{
              background: "rgba(255,255,255,0.05)",
              border: "1px solid rgba(255,255,255,0.12)",
              color: "#e2e8f0",
              borderRadius: "999px",
              padding: "6px 14px",
              fontSize: "12px",
              fontWeight: 500,
              cursor: "pointer",
              fontFamily: "inherit",
              display: "inline-flex",
              alignItems: "center",
              gap: "0.35rem",
            }}
          >
            <RefreshCw size={13} aria-hidden="true" />
            Refresh
          </button>
        </div>

        <div
          style={{
            ...cardStyle,
            padding: "0.45rem",
            overflowX: "auto",
            display: "flex",
            gap: "0.25rem",
            whiteSpace: "nowrap",
          }}
        >
          {categories.map((category) => {
            const active = activeCategory === category.value;
            return (
              <button
                key={category.value}
                type="button"
                onClick={() => setActiveCategory(category.value)}
                style={{
                  border: active
                    ? "1px solid rgba(251, 146, 60, 0.4)"
                    : "1px solid transparent",
                  borderRadius: "8px",
                  padding: "0.4rem 0.85rem",
                  fontSize: "0.78rem",
                  fontWeight: 500,
                  cursor: "pointer",
                  fontFamily: "inherit",
                  color: active ? "#fdba74" : "#94a3b8",
                  backgroundColor: active
                    ? "rgba(251, 146, 60, 0.16)"
                    : "transparent",
                  transition: "all 0.15s ease",
                }}
              >
                {category.label}
              </button>
            );
          })}
        </div>

        <div style={{ ...cardStyle, padding: "1rem" }}>
          {loading ? (
            <div style={{ display: "grid", gap: "0.75rem" }}>
              {Array.from({ length: 3 }).map((_, idx) => (
                <div
                  key={`skeleton-${idx}`}
                  className="news-skeleton"
                  style={{
                    backgroundColor: "#111827",
                    borderRadius: "12px",
                    padding: "16px",
                    marginBottom: "12px",
                    border: "1px solid rgba(148, 163, 184, 0.18)",
                  }}
                >
                  <div
                    style={{
                      height: "16px",
                      width: "84%",
                      borderRadius: "6px",
                      backgroundColor: "rgba(148, 163, 184, 0.2)",
                      marginBottom: "12px",
                    }}
                  />
                  <div
                    style={{
                      height: "12px",
                      width: "60%",
                      borderRadius: "6px",
                      backgroundColor: "rgba(148, 163, 184, 0.18)",
                    }}
                  />
                </div>
              ))}
            </div>
          ) : error ? (
            <div
              style={{
                minHeight: "12rem",
                display: "grid",
                placeItems: "center",
                textAlign: "center",
                gap: "0.8rem",
              }}
            >
              <p style={{ margin: 0, color: "#cbd5e1" }}>
                News feed unavailable. Try again later.
              </p>
              <button
                type="button"
                onClick={() => fetchNews(activeCategory)}
                style={{
                  border: "none",
                  borderRadius: "0.6rem",
                  padding: "0.5rem 0.9rem",
                  fontWeight: 700,
                  color: "#111827",
                  backgroundColor: "#f97316",
                  cursor: "pointer",
                }}
              >
                Retry
              </button>
            </div>
          ) : articles.length === 0 ? (
            <div
              style={{
                minHeight: "12rem",
                display: "grid",
                placeItems: "center",
                textAlign: "center",
                color: "#94a3b8",
                fontSize: "0.95rem",
              }}
            >
              No news available for this category
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {articles.map((article, index) => {
                const url = article.url || article.link;

                const Tag = url ? "a" : "div";

                return (
                  <Tag
                    key={`${url || article.title}-${index}`}
                    href={url || undefined}
                    target={url ? "_blank" : undefined}
                    rel={url ? "noopener noreferrer" : undefined}
                    onMouseEnter={() => setHoveredIndex(index)}
                    onMouseLeave={() => setHoveredIndex(null)}
                    style={{
                      width: "100%",
                      textAlign: "left",
                      textDecoration: "none",
                      borderRadius: "12px",
                      padding: "0",
                      border:
                        hoveredIndex === index
                          ? "1px solid rgba(251,146,60,0.45)"
                          : "1px solid rgba(255,255,255,0.08)",
                      backgroundColor: "rgba(0,0,0,0.28)",
                      cursor: url ? "pointer" : "default",
                      overflow: "hidden",
                      display: "flex",
                      alignItems: "stretch",
                      transition: "border-color 0.15s ease",
                    }}
                  >
                    {article.image && (
                      <div
                        style={{
                          width: "90px",
                          minWidth: "90px",
                          overflow: "hidden",
                          flexShrink: 0,
                        }}
                      >
                        <img
                          src={article.image}
                          alt=""
                          style={{
                            width: "100%",
                            height: "100%",
                            objectFit: "cover",
                            display: "block",
                          }}
                          onError={(e) => {
                            e.currentTarget.parentElement.style.display =
                              "none";
                          }}
                        />
                      </div>
                    )}

                    <div style={{ padding: "12px 14px", flex: 1, minWidth: 0 }}>
                      <p
                        style={{
                          margin: "0 0 6px",
                          color: "#ffffff",
                          fontSize: "14px",
                          fontWeight: 600,
                          lineHeight: 1.4,
                          display: "-webkit-box",
                          WebkitLineClamp: 2,
                          WebkitBoxOrient: "vertical",
                          overflow: "hidden",
                        }}
                      >
                        {article.title || "Untitled article"}
                      </p>

                      {article.description && (
                        <p
                          style={{
                            margin: "0 0 8px",
                            color: "#94a3b8",
                            fontSize: "12px",
                            lineHeight: 1.4,
                            display: "-webkit-box",
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: "vertical",
                            overflow: "hidden",
                          }}
                        >
                          {article.description}
                        </p>
                      )}

                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: "0.5rem",
                          flexWrap: "wrap",
                        }}
                      >
                        {article.source && (
                          <span
                            style={{
                              fontSize: "11px",
                              fontWeight: 700,
                              color: "#f97316",
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {article.source}
                          </span>
                        )}
                        {article.pubDate && (
                          <span
                            style={{
                              fontSize: "11px",
                              color: "#94a3b8",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {(() => {
                              try {
                                const d = new Date(article.pubDate);
                                if (isNaN(d.getTime())) return article.pubDate;
                                return d.toLocaleDateString("en-IN", {
                                  day: "numeric",
                                  month: "short",
                                  year: "numeric",
                                  hour: "2-digit",
                                  minute: "2-digit",
                                  hour12: true,
                                });
                              } catch {
                                return article.pubDate;
                              }
                            })()}
                          </span>
                        )}
                      </div>
                    </div>
                  </Tag>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default NewsPage;
