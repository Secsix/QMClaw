"use client";

/**
 * 运行画布 A（QwfRunFlow）→ 模板库 B 的「收纳为模板」闸门与弹窗。
 *
 * 约束（t5，用户 2026-12-08 拍板）：
 * - 只有 run 成功且关键指标达标才允许沉淀；失败/半成品一律拒绝，不伪造数据。
 * - 复用 handleDuplicate 的 qwfBridge 归一化 + api.saveWorkflow，不新增后端端点。
 * - 把 run 里固定的 qubit 抽成 {{qubit}} 占位符；来源 run_id 写进 meta 供审计。
 */

import { useCallback, useMemo, useState } from "react";
import { api, WorkflowRun } from "../../lib/api";
import { normalizeStoredWorkflow } from "../../lib/qwfBridge";

interface Props {
  run: WorkflowRun;
  runId: string;
  workflowId: string;
  onClose: () => void;
  onSaved: (name: string) => void;
}

interface Gate {
  ok: boolean;
  reasons: string[];
  r2: number | null;
}

const R2_WARN = 0.5;
const PLACEHOLDER = "{{qubit}}";

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

/** 从任意形状的 node results / stdout 中摊平数值指标。 */
function flattenMetrics(value: unknown, out: Record<string, number> = {}): Record<string, number> {
  if (value === null || value === undefined) return out;
  if (typeof value === "number" && Number.isFinite(value)) {
    // 匿名数值不归 key，忽略
    return out;
  }
  if (Array.isArray(value)) {
    value.forEach(v => flattenMetrics(v, out));
    return out;
  }
  if (typeof value === "object") {
    const rec = value as Record<string, unknown>;
    for (const [k, v] of Object.entries(rec)) {
      if (typeof v === "number" && Number.isFinite(v)) out[k] = v;
      else if (typeof v === "string" && /^-?\d+(?:\.\d+)?$/.test(v.trim())) out[k] = parseFloat(v);
      else if (v && typeof v === "object") flattenMetrics(v, out);
    }
    // stdout 里的 R2/r2=0.98 之类
    const stdout = typeof rec.stdout === "string" ? rec.stdout : "";
    if (stdout) {
      const re = /(?:^|\n)\s*(R2|r2|R²|r_squared|r_sq)\s*[:=]\s*(-?\d+(?:\.\d+)?)/g;
      let m: RegExpExecArray | null;
      while ((m = re.exec(stdout)) !== null) {
        const n = parseFloat(m[2]);
        if (Number.isFinite(n)) out.r_squared = n;
      }
    }
  }
  return out;
}

/** 成功态 + 关键指标达标闸门（复用 EnhancedMetrics 的 R²<0.5 口径）。 */
export function evaluateTemplateGate(run: WorkflowRun): Gate {
  const reasons: string[] = [];
  const status = String((run as unknown as Record<string, unknown>)?.status || "").toLowerCase();
  const okStatus = status === "completed" || status === "success";
  if (!okStatus) reasons.push(`运行状态为「${status || "未知"}」，只有成功运行可收纳为模板`);

  const nodeResults = asRecord(run.nodeResults);
  const nodes = asRecord((run as unknown as Record<string, unknown>).nodes);
  const metrics = { ...flattenMetrics(nodeResults), ...flattenMetrics(nodes) };
  const r2 = typeof metrics.r_squared === "number" ? metrics.r_squared
    : typeof metrics.r2 === "number" ? metrics.r2
    : typeof metrics.R_squared === "number" ? metrics.R_squared
    : null;
  if (r2 !== null && r2 < R2_WARN) {
    reasons.push(`R²=${r2.toFixed(4)} 低于 ${R2_WARN}，拟合质量差，不能沉淀为模板`);
  }

  // 节点级失败才算半成品；单纯一个 warning 不拦。
  const failedNodes = Object.entries(nodeResults).filter(([, v]) => {
    const r = asRecord(v);
    const s = String(r.status || "").toLowerCase();
    return s === "failed" || s === "error" || s === "timeout";
  }).map(([id]) => id);
  if (failedNodes.length > 0) {
    reasons.push(`存在失败节点（${failedNodes.slice(0, 3).join(", ")}），半成品不能沉淀为模板`);
  }

  return { ok: reasons.length === 0, reasons, r2 };
}

/** 递归把固定 qubit 值替换为 {{qubit}}（不动已有占位符/引用）。 */
function placeholderize(value: unknown, sourceQubit: string): unknown {
  if (typeof value === "string") {
    if (value.includes(PLACEHOLDER)) return value;
    if (sourceQubit && value === sourceQubit) return PLACEHOLDER;
    if (sourceQubit && value.includes(sourceQubit)) return value.split(sourceQubit).join(PLACEHOLDER);
    return value;
  }
  if (Array.isArray(value)) return value.map(v => placeholderize(v, sourceQubit));
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) out[k] = placeholderize(v, sourceQubit);
    return out;
  }
  return value;
}

export default function RunToTemplateDialog({ run, runId, workflowId, onClose, onSaved }: Props) {
  const gate = useMemo(() => evaluateTemplateGate(run), [run]);
  const [name, setName] = useState(`${run.workflowName || workflowId || "run"} 模板`);
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("标定流程");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sourceQubit = useMemo(() => {
    const ctx = asRecord(run.context);
    return String(ctx.qubit || ctx.qubit_id || ctx.targetQubit || "");
  }, [run.context]);

  const submit = useCallback(async () => {
    if (!gate.ok) { setError(gate.reasons.join("；")); return; }
    if (!name.trim()) { setError("请填写模板名称"); return; }
    setBusy(true);
    setError(null);
    try {
      // 与 handleDuplicate 同链路：拿存档 → 归一化 → saveWorkflow 为新模板。
      const payload = await api.getWorkflow(workflowId);
      const full = normalizeStoredWorkflow(payload, workflowId);
      if (!full.canvas.nodes.length) throw new Error("该运行对应的工作流没有可用画布，无法收纳");

      const trimmedName = name.trim();
      // 列表接口只回 meta 里的 description/tags，来源 run_id 同时写进 tags，
      // 这样模板列表卡片无需新增后端字段即可展示审计信息与「换比特」入口。
      const priorTags = Array.isArray(asRecord(full.workflow.meta).tags)
        ? (asRecord(full.workflow.meta).tags as unknown[]).map(String)
        : [];
      const meta = {
        ...asRecord(full.workflow.meta),
        name: trimmedName,
        description: description.trim()
          ? `${description.trim()}（来源 run ${runId}）`
          : `来源 run ${runId}`,
        category: category.trim(),
        sourceRunId: runId,
        createdFrom: "run-canvas",
        creator: "frontend-agent",
        createdAt: new Date().toISOString(),
        qubitPlaceholder: PLACEHOLDER,
        // 机器可识别标记：列表接口会把 meta.tags 原样带出来。
        tags: Array.from(new Set([...priorTags, "run-template", `run:${runId}`])),
      };
      const nodes = placeholderize(full.canvas.nodes, sourceQubit);
      const edges = placeholderize(full.canvas.edges, sourceQubit);
      const context = placeholderize(asRecord(full.canvas.context), sourceQubit);
      const workflow = placeholderize({ ...full.workflow, meta }, sourceQubit);

      await api.saveWorkflow({
        name: trimmedName,
        nodes: nodes as unknown[],
        edges: edges as unknown[],
        workflow: workflow as Record<string, unknown>,
        context: context as Record<string, unknown>,
        baseIr: full.ir,
      });
      onSaved(trimmedName);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [gate.ok, gate.reasons, name, description, category, workflowId, runId, run.workflowName, sourceQubit, onSaved]);

  return (
    <div style={{
      position: "fixed", inset: 0, background: "rgba(0,0,0,0.65)",
      display: "flex", alignItems: "center", justifyContent: "center", zIndex: 1200,
    }} onClick={onClose}>
      <div onClick={e => e.stopPropagation()} style={{
        width: "min(460px, 92vw)", background: "#0f172a", border: "1px solid #334155",
        borderRadius: "0.5rem", padding: "1.1rem", color: "#e2e8f0",
        display: "flex", flexDirection: "column", gap: "0.75rem",
      }}>
        <div style={{ fontSize: "0.95rem", fontWeight: 700 }}>收纳为模板 · {run.workflowName || workflowId}</div>
        <div style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
          来源 run_id：<code>{runId || "—"}</code> · 工作流：{workflowId || "—"} · 固定比特将抽成 <code>{PLACEHOLDER}</code>
        </div>

        {gate.r2 !== null && (
          <div style={{ fontSize: "0.75rem", color: gate.r2 < R2_WARN ? "#f87171" : "#22c55e" }}>
            R² = {gate.r2.toFixed(4)}{gate.r2 < R2_WARN ? "（不达标）" : "（达标）"}
          </div>
        )}
        {!gate.ok && (
          <div style={{
            fontSize: "0.75rem", color: "#fca5a5", background: "#3f1d1d",
            border: "1px solid #7f1d1d", borderRadius: "0.35rem", padding: "0.5rem",
          }}>
            ⛔ 不能收纳：{gate.reasons.join("；")}
          </div>
        )}

        <label style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
          模板名称
          <input value={name} onChange={e => setName(e.target.value)} disabled={!gate.ok}
            style={{
              display: "block", width: "100%", marginTop: "0.25rem", padding: "0.4rem 0.5rem",
              background: "#1e293b", border: "1px solid #334155", borderRadius: "0.25rem", color: "#e2e8f0",
            }} />
        </label>
        <label style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
          描述
          <input value={description} onChange={e => setDescription(e.target.value)} disabled={!gate.ok}
            placeholder="这次运行验证了什么？"
            style={{
              display: "block", width: "100%", marginTop: "0.25rem", padding: "0.4rem 0.5rem",
              background: "#1e293b", border: "1px solid #334155", borderRadius: "0.25rem", color: "#e2e8f0",
            }} />
        </label>
        <label style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
          类别
          <select value={category} onChange={e => setCategory(e.target.value)} disabled={!gate.ok}
            style={{
              display: "block", width: "100%", marginTop: "0.25rem", padding: "0.4rem 0.5rem",
              background: "#1e293b", border: "1px solid #334155", borderRadius: "0.25rem", color: "#e2e8f0",
            }}>
            {["标定流程", "读取校准", "脉冲优化", "相干测量", "其他"].map(c => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>

        {error && <div style={{ fontSize: "0.72rem", color: "#f87171" }}>保存失败：{error}</div>}

        <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", marginTop: "0.25rem" }}>
          <button onClick={onClose} style={{
            padding: "0.35rem 0.9rem", background: "#1e293b", border: "1px solid #334155",
            borderRadius: "0.25rem", color: "#94a3b8", cursor: "pointer", fontSize: "0.75rem",
          }}>取消</button>
          <button onClick={submit} disabled={!gate.ok || busy || !name.trim()} style={{
            padding: "0.35rem 1rem", background: gate.ok ? "#22c55e" : "#334155",
            border: "none", borderRadius: "0.25rem", color: "#fff",
            cursor: gate.ok && !busy ? "pointer" : "not-allowed", fontSize: "0.75rem", fontWeight: 700,
          }}>{busy ? "保存中…" : "收纳为模板"}</button>
        </div>
      </div>
    </div>
  );
}
