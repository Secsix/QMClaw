"use client";

import { useState, useEffect, useCallback, useMemo } from "react";
import { api } from "../lib/api";
import { statusMeta } from "../lib/workflowNodeStyle";

interface Props {
  currentWorkflowId?: string;
  /** 点中一条 run：把后端原始记录一并抛上去（画布要靠 nodes/ir 出图）。 */
  onSelectWorkflow: (workflowId: string, raw?: Record<string, unknown>) => void;
}

/** 侧栏里渲染一条 run 所需的最小字段（都保证可渲染）。 */
interface RunEntry {
  id: string;
  workflowName: string;
  workflowId: string;
  status: string;
  /** epoch ms；NaN 表示后端没给时间（显示 "—"） */
  startedAt: number;
  /** 后端是否给了真正的 run id（没给的不能点：点了下游也找不到这个工作流） */
  selectable: boolean;
  error?: string;
  /** 后端原始记录（列表摘要；点开时再换成完整体），画布渲染用 */
  raw: Record<string, unknown>;
}

/** 时间字段 → epoch ms；非法/缺失返回 undefined（不当成 1970）。 */
function toMs(value: unknown): number | undefined {
  if (value === undefined || value === null || value === "") return undefined;
  const t = new Date(value as string | number).getTime();
  return Number.isFinite(t) ? t : undefined;
}

/**
 * 后端 /api/workflow-runs 里混着一类「运行前就失败」的记录：没有 id，
 * 只有 workflowId / failedAt / error（见 workflow_service 的失败落盘分支）。
 * 老代码直接 run.id.slice(...) 会抛 TypeError 把整个页面打崩，这里统一兜底。
 */
function normalizeRun(raw: unknown, index: number): RunEntry | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const rawId = typeof r.id === "string" ? r.id.trim() : "";
  const workflowId = typeof r.workflowId === "string" ? r.workflowId.trim() : "";
  const id = rawId || `${workflowId || "run"}#${index}`;
  const workflowName =
    (typeof r.workflowName === "string" && r.workflowName.trim()) || workflowId || "Unknown Workflow";
  const status = typeof r.status === "string" && r.status.trim() ? r.status.trim() : "failed";
  const startedAt = toMs(r.startedAt) ?? toMs(r.failedAt) ?? toMs(r.completedAt) ?? NaN;
  return {
    id,
    workflowName,
    workflowId,
    status,
    startedAt,
    selectable: Boolean(rawId),
    error: typeof r.error === "string" && r.error ? r.error : undefined,
    raw: r,
  };
}

type TimeRange = "all" | "7d" | "30d";
const PAGE_SIZES = [5, 10, 20, 50];
const STATUS_OPTIONS = ["all", "completed", "failed", "running", "cancelled", "pending"];
const RANGE_DAYS: Record<TimeRange, number | null> = { all: null, "7d": 7, "30d": 30 };

export default function WorkflowHistorySidebar({ currentWorkflowId, onSelectWorkflow }: Props) {
  const [runs, setRuns] = useState<RunEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [timeRange, setTimeRange] = useState<TimeRange>("all");
  const [pageSize, setPageSize] = useState(10);
  const [page, setPage] = useState(1);

  const loadRuns = useCallback(async () => {
    try {
      // 列表只拉摘要字段（后端 summary=1）：916 条完整体 ~23MB，每次进页面重传
      // 是 workflow tab 慢的主因。完整体在点中某条时按需 GET /runs/<id>。
      const result = (await api.listWorkflowRuns(undefined, undefined, { summary: true })) as { runs?: unknown[]; error?: string };
      // 后端返回 {runs: [...], count: X}，兼容直接返回数组的情况
      const raw = Array.isArray(result?.runs)
        ? result.runs
        : Array.isArray(result)
          ? (result as unknown as unknown[])
          : [];
      const normalized = raw
        .map((r, i) => normalizeRun(r, i))
        .filter((r): r is RunEntry => r !== null);
      setRuns(normalized);
    } catch (e) {
      console.error("Failed to load workflow runs:", e);
      setRuns([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  const formatTime = (ms: number) => {
    if (!Number.isFinite(ms)) return "—";
    const d = new Date(ms);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "Just now";
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays < 7) return `${diffDays}d ago`;
    return d.toLocaleDateString();
  };

  // 状态色统一来自共享模块（与两个运行视图同一口径）
  const getStatusColor = (status: string) => statusMeta(status).color;

  /** 搜索 + 状态 + 时间范围过滤，再按时间倒序（无时间的排最后）。 */
  const filteredRuns = useMemo(() => {
    const q = query.trim().toLowerCase();
    const days = RANGE_DAYS[timeRange];
    const cutoff = days === null ? null : Date.now() - days * 24 * 60 * 60 * 1000;

    const list = runs.filter((run) => {
      if (statusFilter !== "all") {
        const s = run.status.toLowerCase();
        // completed/passed 同义，都归到 completed
        const hit =
          s === statusFilter ||
          (statusFilter === "completed" && s === "passed") ||
          (statusFilter === "failed" && s === "error");
        if (!hit) return false;
      }
      if (cutoff !== null) {
        if (!Number.isFinite(run.startedAt)) return false;
        if (run.startedAt < cutoff) return false;
      }
      if (q) {
        const hay = `${run.workflowName} ${run.workflowId} ${run.id} ${run.status}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    return list.sort((a, b) => {
      const av = Number.isFinite(a.startedAt) ? a.startedAt : -Infinity;
      const bv = Number.isFinite(b.startedAt) ? b.startedAt : -Infinity;
      return bv - av;
    });
  }, [runs, query, statusFilter, timeRange]);

  const totalPages = Math.max(1, Math.ceil(filteredRuns.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pageRuns = filteredRuns.slice((safePage - 1) * pageSize, safePage * pageSize);

  // 过滤条件变化后回到第 1 页
  useEffect(() => {
    setPage(1);
  }, [query, statusFilter, timeRange, pageSize]);

  const inputStyle: React.CSSProperties = {
    padding: "0.2rem 0.35rem",
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "0.25rem",
    color: "#cbd5e1",
    fontSize: "0.65rem",
    outline: "none",
    minWidth: 0,
  };

  if (loading) {
    return (
      <div style={{
        border: "1px solid #1e293b",
        borderRadius: "0.5rem",
        background: "#0a0f1a",
        overflow: "hidden",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}>
        <span style={{ color: "#64748b", fontSize: "0.75rem" }}>Loading...</span>
      </div>
    );
  }

  return (
    <div style={{
      border: "1px solid #1e293b",
      borderRadius: "0.5rem",
      background: "#0a0f1a",
      overflow: "hidden",
      height: "100%",
      display: "flex",
      flexDirection: "column",
    }}>
      {/* Header */}
      <div style={{
        padding: "0.5rem 0.75rem",
        fontSize: "0.7rem", fontWeight: 600,
        color: "#475569", letterSpacing: "0.1em",
        borderBottom: "1px solid #1e293b",
        background: "#0f172a",
        display: "flex", justifyContent: "space-between", alignItems: "center",
        flexShrink: 0,
      }}>
        <span>📊 WORKFLOW HISTORY ({filteredRuns.length})</span>
        <button
          onClick={() => { loadRuns(); }}
          title="Refresh"
          style={{
            padding: "0.1rem 0.3rem",
            background: "transparent", border: "1px solid #334155",
            borderRadius: "0.2rem", color: "#64748b", cursor: "pointer",
            fontSize: "0.55rem",
          }}
        >
          ↻
        </button>
      </div>

      {/* Filters */}
      <div style={{
        padding: "0.4rem 0.5rem",
        borderBottom: "1px solid #1e293b",
        background: "#0a0f1a",
        display: "flex",
        flexDirection: "column",
        gap: "0.3rem",
        flexShrink: 0,
      }}>
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索工作流 / run id / 状态"
          aria-label="搜索工作流历史"
          style={{ ...inputStyle, width: "100%" }}
        />
        <div style={{ display: "flex", gap: "0.3rem", alignItems: "center" }}>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="按状态筛选"
            style={inputStyle}
          >
            {STATUS_OPTIONS.map((s) => (
              <option key={s} value={s}>
                {s === "all" ? "全部状态" : s}
              </option>
            ))}
          </select>
          <select
            value={timeRange}
            onChange={(e) => setTimeRange(e.target.value as TimeRange)}
            aria-label="按时间范围筛选"
            style={inputStyle}
          >
            <option value="all">全部时间</option>
            <option value="7d">近 7 天</option>
            <option value="30d">近 30 天</option>
          </select>
          <select
            value={String(pageSize)}
            onChange={(e) => setPageSize(Number(e.target.value))}
            aria-label="每页条数"
            style={inputStyle}
          >
            {PAGE_SIZES.map((n) => (
              <option key={n} value={n}>{n} 条/页</option>
            ))}
          </select>
        </div>
      </div>

      {/* Runs list */}
      <div style={{ flex: 1, overflow: "auto" }}>
        {pageRuns.length === 0 && (
          <div style={{ padding: "1rem", color: "#334569", fontSize: "0.75rem", textAlign: "center" }}>
            {runs.length === 0 ? "No workflow runs yet" : "没有符合筛选条件的运行记录"}
          </div>
        )}

        {pageRuns.map((run) => (
          <div
            key={run.id}
            data-testid="wf-run-row"
            data-run-id={run.id}
            onClick={() => {
              if (!run.selectable) return;
              // 摘要行只带列表字段；点开时按需补完整体（nodes/context/ir），
              // 失败就退回摘要，图谱会回退用 run.nodes 画。
              void api.getWorkflowRun(run.id)
                .then((full: unknown) => {
                  const obj = full && typeof full === "object" && !("error" in full)
                    ? full as Record<string, unknown>
                    : run.raw;
                  onSelectWorkflow(run.id, obj);
                })
                .catch(() => onSelectWorkflow(run.id, run.raw));
            }}
            title={run.error || `${run.workflowName} · ${run.id}`}
            style={{
              padding: "0.4rem 0.75rem",
              borderBottom: "1px solid #1e293b",
              cursor: run.selectable ? "pointer" : "default",
              background: run.id === currentWorkflowId ? "#1e3a5f" : "transparent",
              transition: "background 0.15s",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", minWidth: 0 }}>
                <span style={{
                  width: "6px", height: "6px",
                  borderRadius: "50%",
                  background: getStatusColor(run.status),
                  flexShrink: 0,
                }} />
                <span style={{
                  fontSize: "0.7rem",
                  color: run.id === currentWorkflowId ? "#38bdf8" : "#94a3b8",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}>
                  {run.workflowName}
                </span>
              </div>
              <span style={{ fontSize: "0.6rem", color: "#475569", flexShrink: 0 }}>
                {formatTime(run.startedAt)}
              </span>
            </div>
            <div style={{
              marginTop: "0.15rem",
              fontSize: "0.58rem",
              fontFamily: "monospace",
              color: "#475569",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}>
              {run.id.slice(0, 14)}… · {run.status}
              {run.error ? ` · ${run.error}` : ""}
            </div>
          </div>
        ))}
      </div>

      {/* Pagination */}
      <div style={{
        padding: "0.3rem 0.5rem",
        borderTop: "1px solid #1e293b",
        background: "#0f172a",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        fontSize: "0.6rem",
        color: "#475569",
        flexShrink: 0,
      }}>
        <button
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          disabled={safePage <= 1}
          style={{
            padding: "0.1rem 0.4rem",
            background: "transparent",
            border: "1px solid #334155",
            borderRadius: "0.2rem",
            color: safePage <= 1 ? "#334569" : "#94a3b8",
            cursor: safePage <= 1 ? "default" : "pointer",
            fontSize: "0.6rem",
          }}
        >
          ‹ 上一页
        </button>
        <span>第 {safePage} / {totalPages} 页</span>
        <button
          onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          disabled={safePage >= totalPages}
          style={{
            padding: "0.1rem 0.4rem",
            background: "transparent",
            border: "1px solid #334155",
            borderRadius: "0.2rem",
            color: safePage >= totalPages ? "#334569" : "#94a3b8",
            cursor: safePage >= totalPages ? "default" : "pointer",
            fontSize: "0.6rem",
          }}
        >
          下一页 ›
        </button>
      </div>
    </div>
  );
}
