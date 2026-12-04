import { useMemo } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";
import {
  Bookmark,
  BookmarkCheck,
  Download,
  ExternalLink,
  FileSearch,
  Sparkles,
  Wrench,
} from "lucide-react";

const CHART_COLORS = ["#fb923c", "#38bdf8", "#4ade80", "#f59e0b", "#a78bfa", "#f472b6"];

function renderInlineMarkdown(text) {
  const tokens = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*|\[[^\]]+\]\(https?:\/\/[^)]+\))/g;
  let lastIndex = 0;
  let match;
  let key = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push(text.slice(lastIndex, match.index));
    }
    const raw = match[0];
    if (raw.startsWith("**") && raw.endsWith("**")) {
      tokens.push(
        <strong key={key++} style={{ color: "#f8fafc", fontWeight: 700 }}>
          {raw.slice(2, -2)}
        </strong>,
      );
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push(
        <code
          key={key++}
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: "0.82em",
            backgroundColor: "rgba(255,255,255,0.08)",
            border: "1px solid rgba(255,255,255,0.1)",
            borderRadius: "0.35rem",
            padding: "0.08rem 0.35rem",
            color: "#fdba74",
          }}
        >
          {raw.slice(1, -1)}
        </code>,
      );
    } else if (raw.startsWith("*") && raw.endsWith("*")) {
      tokens.push(
        <em key={key++} style={{ color: "#cbd5e1" }}>
          {raw.slice(1, -1)}
        </em>,
      );
    } else if (raw.startsWith("[")) {
      const linkMatch = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(raw);
      if (linkMatch) {
        tokens.push(
          <a
            key={key++}
            href={linkMatch[2]}
            target="_blank"
            rel="noopener noreferrer"
            style={{ color: "#38bdf8", textDecoration: "underline", textUnderlineOffset: "2px" }}
          >
            {linkMatch[1]}
          </a>,
        );
      } else {
        tokens.push(raw);
      }
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    tokens.push(text.slice(lastIndex));
  }
  return tokens.length ? tokens : text;
}

function isTableSeparator(line) {
  return /^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/.test(line);
}

function splitTableRow(line) {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function parseMarkdownBlocks(text) {
  const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i += 1;
      continue;
    }

    // Fenced code block
    if (line.trim().startsWith("```")) {
      const codeLines = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      i += 1;
      blocks.push({ type: "code", content: codeLines.join("\n") });
      continue;
    }

    // GFM table
    if (line.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }
      blocks.push({ type: "table", headers, rows });
      continue;
    }

    // Heading
    const headingMatch = /^(#{1,3})\s+(.+)$/.exec(line.trim());
    if (headingMatch) {
      blocks.push({
        type: "heading",
        level: headingMatch[1].length,
        content: headingMatch[2].trim(),
      });
      i += 1;
      continue;
    }

    // Blockquote
    if (line.trim().startsWith("> ")) {
      const quoteLines = [];
      while (i < lines.length && lines[i].trim().startsWith("> ")) {
        quoteLines.push(lines[i].trim().slice(2));
        i += 1;
      }
      blocks.push({ type: "quote", content: quoteLines.join(" ") });
      continue;
    }

    // Unordered list
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, "").trim());
        i += 1;
      }
      blocks.push({ type: "ul", items });
      continue;
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, "").trim());
        i += 1;
      }
      blocks.push({ type: "ol", items });
      continue;
    }

    // Paragraph
    const paraLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().startsWith("```") &&
      !/^(#{1,3})\s+/.test(lines[i].trim()) &&
      !lines[i].trim().startsWith("> ") &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
    ) {
      paraLines.push(lines[i]);
      i += 1;
    }
    blocks.push({ type: "paragraph", content: paraLines.join("\n") });
  }

  return blocks;
}

function formatMetricLabel(key) {
  return String(key || "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatMetricValue(key, val) {
  if (typeof val !== "number" || !Number.isFinite(val)) return String(val);
  const lower = String(key).toLowerCase();
  if (lower.includes("pct") || lower.includes("percent") || lower.includes("xirr") || lower.includes("weight") || lower.includes("return") || lower.includes("volatility")) {
    return `${val.toFixed(2)}%`;
  }
  if (lower.includes("value") || lower.includes("amount") || lower.includes("gain") || lower.includes("pnl") || lower.includes("tax") || lower.includes("invested") || lower.includes("price")) {
    return `₹${val.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  }
  return Number.isInteger(val) ? val.toLocaleString("en-IN") : val.toFixed(2);
}

const PRIORITY_METRIC_KEYS = [
  "portfolio_beta",
  "beta",
  "xirr",
  "sharpe_ratio",
  "volatility",
  "total_value",
  "current_value",
  "total_gain",
  "net_pnl",
  "return_pct",
  "tax_liability",
  "estimated_tax",
  "pe_ratio",
  "concentration_pct",
];

function extractToolAnalytics(toolResults) {
  if (!Array.isArray(toolResults) || toolResults.length === 0) {
    return { metrics: [], chartData: null, chartTitle: "" };
  }

  const metrics = [];
  const seenKeys = new Set();
  let chartData = null;
  let chartTitle = "";

  const scanObject = (obj) => {
    if (!obj || typeof obj !== "object") return;
    if (Array.isArray(obj)) {
      if (!chartData && obj.length >= 2 && obj.length <= 12 && typeof obj[0] === "object" && obj[0] !== null) {
        const sample = obj[0];
        const labelKey = ["ticker", "symbol", "sector", "name", "label", "category", "asset"].find(
          (k) => typeof sample[k] === "string" && sample[k].trim(),
        );
        const valueKey = ["weight_pct", "weight", "beta_contribution", "contribution", "value", "current_value", "pnl", "return_pct", "allocation", "score"].find(
          (k) => typeof sample[k] === "number" && Number.isFinite(sample[k]),
        );
        if (labelKey && valueKey) {
          chartData = obj
            .slice(0, 8)
            .map((row) => ({
              name: String(row[labelKey]).slice(0, 14),
              value: Number(row[valueKey].toFixed(2)),
            }));
          chartTitle = `${formatMetricLabel(valueKey)} Breakdown`;
        }
      }
      return;
    }

    for (const [k, v] of Object.entries(obj)) {
      if (typeof v === "number" && Number.isFinite(v) && !seenKeys.has(k)) {
        const isPriority = PRIORITY_METRIC_KEYS.some((pk) => k.toLowerCase().includes(pk));
        if (isPriority && metrics.length < 4) {
          seenKeys.add(k);
          metrics.push({
            key: k,
            label: formatMetricLabel(k),
            value: formatMetricValue(k, v),
          });
        }
      } else if (v && typeof v === "object") {
        scanObject(v);
      }
    }
  };

  for (const tool of toolResults) {
    if (tool?.success && tool?.output) {
      scanObject(tool.output);
    }
  }

  return { metrics, chartData, chartTitle };
}

function buildFollowUpPrompts(message) {
  const text = String(message?.text || "").toLowerCase();
  const tools = Array.isArray(message?.response?.tool_results)
    ? message.response.tool_results.map((t) => String(t?.name || "").toLowerCase()).join(" ")
    : "";
  const hasSources = Array.isArray(message?.response?.sources) && message.response.sources.length > 0;
  const prompts = [];

  if (text.includes("beta") || text.includes("risk") || text.includes("concentration") || tools.includes("risk")) {
    prompts.push("Which 3 holdings drive most of my downside risk?");
    prompts.push("Suggest ways to reduce sector concentration");
  }
  if (text.includes("tax") || text.includes("xirr") || text.includes("ltcg") || text.includes("stcg")) {
    prompts.push("Check tax-loss harvesting opportunities before FY end");
  }
  if (hasSources) {
    prompts.push("List key management risks & guidance from these cited docs");
  }
  if (prompts.length < 2) {
    prompts.push("Compare my portfolio performance against Nifty 50");
    prompts.push("Summarize actionable next steps from this analysis");
  }
  return prompts.slice(0, 3);
}

export default function AiRichResponse({
  message,
  isSaved = false,
  onInspectEvidence,
  onToggleSave,
  onExportReport,
  onSelectFollowUp,
  isStreaming = false,
}) {
  const blocks = useMemo(() => parseMarkdownBlocks(message?.text || ""), [message?.text]);
  const { metrics, chartData, chartTitle } = useMemo(
    () => extractToolAnalytics(message?.response?.tool_results),
    [message?.response?.tool_results],
  );
  const sources = Array.isArray(message?.response?.sources) ? message.response.sources : [];
  const toolResults = Array.isArray(message?.response?.tool_results)
    ? message.response.tool_results
    : [];
  const followUps = useMemo(
    () => (isStreaming || message?.isFailure ? [] : buildFollowUpPrompts(message)),
    [isStreaming, message],
  );

  return (
    <div style={{ display: "grid", gap: "0.7rem" }}>
      {/* Extracted Tool KPI Strip */}
      {metrics.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))",
            gap: "0.5rem",
          }}
        >
          {metrics.map((m) => (
            <div
              key={m.key}
              style={{
                borderRadius: "0.7rem",
                border: "1px solid rgba(251,146,60,0.22)",
                background: "rgba(251,146,60,0.06)",
                padding: "0.5rem 0.7rem",
              }}
            >
              <div style={{ fontSize: "0.66rem", color: "#94a3b8", textTransform: "uppercase", letterSpacing: "0.05em" }}>
                {m.label}
              </div>
              <div
                style={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: "0.95rem",
                  fontWeight: 700,
                  color: "#f8fafc",
                  marginTop: "0.15rem",
                }}
              >
                {m.value}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Markdown & GFM Table Blocks */}
      <div style={{ display: "grid", gap: "0.55rem", fontSize: "0.9rem", lineHeight: 1.62, color: "#e2e8f0" }}>
        {blocks.map((block, idx) => {
          if (block.type === "heading") {
            const fontSize = block.level === 1 ? "1.06rem" : block.level === 2 ? "0.98rem" : "0.92rem";
            return (
              <div
                key={idx}
                style={{
                  fontSize,
                  fontWeight: 700,
                  color: "#f8fafc",
                  letterSpacing: "-0.01em",
                  marginTop: idx === 0 ? 0 : "0.35rem",
                }}
              >
                {renderInlineMarkdown(block.content)}
              </div>
            );
          }

          if (block.type === "table") {
            return (
              <div
                key={idx}
                style={{
                  overflowX: "auto",
                  borderRadius: "0.75rem",
                  border: "1px solid rgba(255,255,255,0.1)",
                  backgroundColor: "rgba(2, 6, 23, 0.55)",
                }}
              >
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.82rem" }}>
                  <thead>
                    <tr style={{ backgroundColor: "rgba(255,255,255,0.04)", borderBottom: "1px solid rgba(255,255,255,0.1)" }}>
                      {block.headers.map((h, hIdx) => (
                        <th
                          key={hIdx}
                          style={{
                            textAlign: "left",
                            padding: "0.5rem 0.7rem",
                            fontWeight: 700,
                            color: "#fdba74",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {renderInlineMarkdown(h)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {block.rows.map((row, rIdx) => (
                      <tr
                        key={rIdx}
                        style={{
                          borderBottom: rIdx < block.rows.length - 1 ? "1px solid rgba(255,255,255,0.06)" : "none",
                        }}
                      >
                        {row.map((cell, cIdx) => {
                          const isNumeric = /^[₹$+\-\d.,%()x]+$/.test(cell.trim());
                          return (
                            <td
                              key={cIdx}
                              style={{
                                padding: "0.45rem 0.7rem",
                                color: "#e2e8f0",
                                fontFamily: isNumeric ? "'JetBrains Mono', monospace" : "inherit",
                              }}
                            >
                              {renderInlineMarkdown(cell)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          }

          if (block.type === "quote") {
            return (
              <div
                key={idx}
                style={{
                  borderLeft: "3px solid #fb923c",
                  padding: "0.45rem 0.75rem",
                  backgroundColor: "rgba(251,146,60,0.07)",
                  borderRadius: "0 0.6rem 0.6rem 0",
                  color: "#cbd5e1",
                  fontSize: "0.86rem",
                }}
              >
                {renderInlineMarkdown(block.content)}
              </div>
            );
          }

          if (block.type === "code") {
            return (
              <pre
                key={idx}
                style={{
                  margin: 0,
                  padding: "0.65rem 0.8rem",
                  borderRadius: "0.65rem",
                  backgroundColor: "rgba(2, 6, 23, 0.75)",
                  border: "1px solid rgba(255,255,255,0.08)",
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: "0.78rem",
                  color: "#cbd5e1",
                  overflowX: "auto",
                }}
              >
                {block.content}
              </pre>
            );
          }

          if (block.type === "ul" || block.type === "ol") {
            const ListTag = block.type === "ol" ? "ol" : "ul";
            return (
              <ListTag
                key={idx}
                style={{
                  margin: 0,
                  paddingLeft: "1.2rem",
                  display: "grid",
                  gap: "0.28rem",
                }}
              >
                {block.items.map((item, itemIdx) => (
                  <li key={itemIdx}>{renderInlineMarkdown(item)}</li>
                ))}
              </ListTag>
            );
          }

          return (
            <p key={idx} style={{ margin: 0, whiteSpace: "pre-wrap" }}>
              {renderInlineMarkdown(block.content)}
            </p>
          );
        })}
      </div>

      {/* Auto-Visualized Chart from Tool Output */}
      {chartData && chartData.length >= 2 && (
        <div
          style={{
            borderRadius: "0.8rem",
            border: "1px solid rgba(255,255,255,0.08)",
            backgroundColor: "rgba(2, 6, 23, 0.45)",
            padding: "0.65rem 0.75rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 700, color: "#94a3b8", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "0.4rem" }}>
            {chartTitle}
          </div>
          <div style={{ width: "100%", height: "160px" }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 6, right: 8, left: -12, bottom: 0 }}>
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    border: "1px solid rgba(255,255,255,0.12)",
                    borderRadius: "0.6rem",
                    fontSize: "0.78rem",
                    color: "#f8fafc",
                  }}
                />
                <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                  {chartData.map((_, i) => (
                    <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Evidence, Tools & Export Action Strip */}
      {!isStreaming && !message?.isFailure && (sources.length > 0 || toolResults.length > 0 || onToggleSave || onExportReport) && (
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.45rem",
            paddingTop: "0.5rem",
            borderTop: "1px solid rgba(255,255,255,0.08)",
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
            {sources.length > 0 && onInspectEvidence && (
              <button
                type="button"
                onClick={() => onInspectEvidence("evidence", message)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.3rem",
                  borderRadius: "999px",
                  border: "1px solid rgba(56,189,248,0.35)",
                  backgroundColor: "rgba(56,189,248,0.1)",
                  color: "#7dd3fc",
                  padding: "0.24rem 0.6rem",
                  fontSize: "0.72rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <FileSearch size={12} />
                {sources.length} {sources.length === 1 ? "Source" : "Sources"}
                <ExternalLink size={10} />
              </button>
            )}
            {toolResults.length > 0 && onInspectEvidence && (
              <button
                type="button"
                onClick={() => onInspectEvidence("tools", message)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.3rem",
                  borderRadius: "999px",
                  border: "1px solid rgba(251,146,60,0.35)",
                  backgroundColor: "rgba(251,146,60,0.1)",
                  color: "#fdba74",
                  padding: "0.24rem 0.6rem",
                  fontSize: "0.72rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <Wrench size={12} />
                {toolResults.length} {toolResults.length === 1 ? "Tool" : "Tools"}
              </button>
            )}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
            {onToggleSave && (
              <button
                type="button"
                onClick={() => onToggleSave(message)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.3rem",
                  borderRadius: "999px",
                  border: isSaved
                    ? "1px solid rgba(74,222,128,0.4)"
                    : "1px solid rgba(255,255,255,0.12)",
                  backgroundColor: isSaved
                    ? "rgba(34,197,94,0.14)"
                    : "rgba(255,255,255,0.04)",
                  color: isSaved ? "#86efac" : "#cbd5e1",
                  padding: "0.24rem 0.6rem",
                  fontSize: "0.72rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {isSaved ? <BookmarkCheck size={12} /> : <Bookmark size={12} />}
                {isSaved ? "Saved" : "Save"}
              </button>
            )}
            {onExportReport && (
              <button
                type="button"
                onClick={() => onExportReport(message)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.3rem",
                  borderRadius: "999px",
                  border: "1px solid rgba(255,255,255,0.12)",
                  backgroundColor: "rgba(255,255,255,0.04)",
                  color: "#cbd5e1",
                  padding: "0.24rem 0.6rem",
                  fontSize: "0.72rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <Download size={12} />
                Export
              </button>
            )}
          </div>
        </div>
      )}

      {/* Contextual Follow-up Intelligence */}
      {followUps.length > 0 && onSelectFollowUp && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.38rem" }}>
          {followUps.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => onSelectFollowUp(prompt)}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "0.3rem",
                borderRadius: "999px",
                border: "1px solid rgba(255,255,255,0.1)",
                backgroundColor: "rgba(255,255,255,0.03)",
                color: "#cbd5e1",
                padding: "0.26rem 0.62rem",
                fontSize: "0.73rem",
                cursor: "pointer",
                transition: "border-color 0.15s ease, color 0.15s ease",
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.borderColor = "rgba(251,146,60,0.45)";
                e.currentTarget.style.color = "#fdba74";
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.borderColor = "rgba(255,255,255,0.1)";
                e.currentTarget.style.color = "#cbd5e1";
              }}
            >
              <Sparkles size={11} style={{ color: "#fb923c" }} />
              {prompt}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
