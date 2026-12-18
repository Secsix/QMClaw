"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";

/**
 * A4 参数写入可视化（纯展示 + 只读审计查询，不新增写路径）。
 *
 * 数据来源全部来自 A3 既有端点的真实响应：
 * - 结果卡片：writeback/apply 的响应（candidates / trust / applied / post_write）；
 * - 审计列表：GET /api/quantum/qubit/registry/writeback/records（A3 只读查询）。
 *
 * 红线：响应里没有的字段一律显示「未返回」，不补默认值、不伪造成功。
 * 样式复用 control-swiss.css 的 qm-param-recovery-* 一套，不另起设计语言。
 */

export interface WritebackResultView {
  success?: boolean;
  name?: string;
  dry_run?: boolean;
  candidates?: Array<{
    key?: string;
    current?: unknown;
    proposed?: unknown;
    risk_level?: string;
    level?: string;
    allowed?: boolean;
    requires_confirm?: boolean;
    reason?: string;
    reasons?: string[];
    action?: string;
    high_risk_pending?: boolean;
    /** 方案 C 既有字段（RegisterPanel 类型传来的额外字段，展示不依赖）。 */
    delta?: number | null;
    unique_key?: string;
    source?: string;
    suggested_by?: string;
    run_id?: string;
    quality?: unknown;
    rationale?: string;
    bounds?: unknown;
    source_kind?: string;
    source_dataset?: string;
    eligible?: boolean;
    auto_write?: boolean;
    confirm_field?: string;
    confirmed_by?: string;
    trust?: unknown;
  }>;
  applied?: Array<{ key?: string; ok?: boolean; [key: string]: unknown }>;
  changes?: Array<{ key?: string; [key: string]: unknown }>;
  trust?: {
    trusted?: boolean;
    score?: number;
    reason?: string;
    checks?: Array<{ name?: string; passed?: boolean; detail?: string }>;
  };
  post_write?: {
    degraded?: boolean;
    reason?: string;
    errors?: string[];
    readings?: Record<string, unknown>;
    thresholds?: Record<string, unknown>;
    rollback?: {
      attempted?: boolean;
      success?: boolean;
      mode?: string;
      reason?: string;
      result?: unknown;
    };
  };
  note?: string;
  error?: string;
  error_code?: string;
  errors?: string[] | null;
  gate?: { allow_set_params?: boolean; note?: string };
  actuation_allowed?: boolean;
}

interface AuditRecord {
  kind?: string;
  time?: string;
  timestamp?: string;
  name?: string;
  key?: string;
  current?: unknown;
  proposed?: unknown;
  ok?: boolean;
  success?: boolean;
  degraded?: boolean;
  action?: string;
  risk_level?: string;
  level?: string;
  reason?: string;
  post_reason?: string;
  source?: string;
  source_dataset?: string;
  run_id?: string;
  gate_via?: string;
  dry_run?: boolean;
  confirmed_by?: string;
  source_metrics?: Record<string, unknown>;
  readings?: Record<string, unknown>;
  thresholds?: Record<string, unknown>;
  rollback?: Record<string, unknown>;
  event?: string;
  [key: string]: unknown;
}

interface RecordsResponse {
  success?: boolean;
  records?: AuditRecord[];
  count?: number;
  filters?: Record<string, unknown>;
  error?: string;
  error_code?: string;
}

function fmt(v: unknown): string {
  if (v === undefined || v === null || v === "") return "—";
  if (typeof v === "object") {
    try {
      return JSON.stringify(v);
    } catch {
      return String(v);
    }
  }
  return String(v);
}

/** 结果卡片：只读呈现 apply 的真实响应，缺字段明说「未返回」。 */
export function WritebackResultCard({ data }: { data: WritebackResultView }) {
  const appliedByKey = useMemo(() => {
    const map = new Map<string, boolean>();
    for (const a of data.applied ?? []) {
      if (a?.key) map.set(String(a.key), a.ok === true);
    }
    return map;
  }, [data.applied]);

  const wroteCount = (data.applied ?? []).filter((a) => a?.ok === true).length;
  const dryRun = data.dry_run === true;
  const gateClosed = data.gate?.allow_set_params === false || data.actuation_allowed === false;
  const failed = data.success !== true;
  const note = data.note?.trim();

  const headline = dryRun
    ? "试算应用：未写回真机"
    : gateClosed
    ? "闸门关闭：仅报告未真写"
    : failed
    ? `未写入：${data.error_code || data.error || note || "端点未报告成功"}`
    : wroteCount > 0
    ? `已写入 ${wroteCount} 项到 ${data.name || "—"}`
    : note || "端点返回成功但未报告任何已写入项";

  return (
    <div className="qm-param-recovery qm-wb-result" data-tone={failed || dryRun || gateClosed ? "warn" : "ok"}>
      <div className="qm-param-recovery-head">
        <span className="qm-param-recovery-title">本次写入结果</span>
        <span>{headline}</span>
      </div>

      <div className="qm-wb-line">
        <b>交叉判断：</b>
        {data.trust ? (
          <>
            {data.trust.trusted === true ? "通过（真机证据齐全）" : "不通过"}
            {data.trust.reason ? ` · ${data.trust.reason}` : ""}
            {typeof data.trust.score === "number" ? ` · 可信分 ${data.trust.score}` : ""}
          </>
        ) : (
          <span className="qm-param-recovery-warn">结果未返回（服务端未携带 trust，未伪造）</span>
        )}
      </div>
      {data.trust?.checks?.length ? (
        <ul className="qm-wb-checks">
          {data.trust.checks.map((c, i) => (
            <li key={`${c.name ?? "check"}-${i}`}>
              {c.passed === true ? "✓" : "✗"} {c.name ?? "未命名检查"}
              {c.detail ? ` · ${c.detail}` : ""}
            </li>
          ))}
        </ul>
      ) : null}

      {data.candidates?.length ? (
        <ul className="qm-wb-cands">
          {data.candidates.map((c, i) => {
            const key = c.key ?? `候选${i + 1}`;
            const writeState = dryRun
              ? "试算（未写）"
              : appliedByKey.has(key)
              ? appliedByKey.get(key) === true
                ? "写入成功"
                : "写入失败"
              : "本次未应用";
            const level = c.level ?? c.risk_level ?? "未提供";
            const decision = c.requires_confirm === true
              ? "需人工确认"
              : c.allowed === true
              ? "判定允许"
              : c.reason || "未返回判定";
            return (
              <li key={`${key}-${i}`}>
                <b>{key}</b>：{fmt(c.current)} → {fmt(c.proposed)}
                <span className="qm-wb-meta">
                  {" "}· 级别 {level} · {decision} · {writeState}
                  {c.action ? ` · 动作 ${c.action}` : ""}
                  {c.reasons?.length ? ` · ${c.reasons.join("；")}` : ""}
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="qm-wb-line">本次响应未携带候选明细（未伪造）。</div>
      )}

      <div className="qm-wb-line">
        <b>回退结果：</b>
        {data.post_write ? (
          <>
            {data.post_write.degraded === true ? "判定变坏" : "未判定变坏"}
            {data.post_write.reason ? ` · ${data.post_write.reason}` : ""}
            {data.post_write.rollback ? (
              <>
                {" · 回退 "}
                {data.post_write.rollback.attempted === true
                  ? data.post_write.rollback.success === true
                    ? "已执行且成功"
                    : "已尝试但失败"
                  : "未尝试"}
                {data.post_write.rollback.mode ? `（模式 ${data.post_write.rollback.mode}）` : ""}
                {data.post_write.rollback.reason ? ` · ${data.post_write.rollback.reason}` : ""}
              </>
            ) : (
              " · 回退字段未返回"
            )}
          </>
        ) : (
          <span className="qm-param-recovery-warn">回退结果未返回（服务端未携带 post_write，未伪造）</span>
        )}
      </div>

      {data.errors?.length ? (
        <div className="qm-param-recovery-warn">
          {data.errors.map((e, i) => (
            <div key={`${i}-${e}`}>! {e}</div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** 单条审计的证据摘要：只显示记录里真实存在的字段。 */
function evidenceLines(r: AuditRecord): string[] {
  const lines: string[] = [];
  const push = (label: string, v: unknown) => {
    if (v !== undefined && v !== null && v !== "" && v !== false) {
      lines.push(`${label}: ${fmt(v)}`);
    }
  };
  push("时间", r.timestamp ?? r.time);
  push("比特", r.name);
  push("事件", r.event);
  push("参数键", r.key);
  push("闸门路径", r.gate_via);
  push("来源", r.source);
  push("数据集", r.source_dataset);
  push("run", r.run_id);
  push("确认人", r.confirmed_by);
  push("理由/原因", r.reason ?? r.post_reason);
  push("来源指标", r.source_metrics);
  push("写后读数", r.readings);
  push("门限", r.thresholds);
  push("回退", r.rollback);
  push("试算", r.dry_run === true ? "是" : undefined);
  return lines;
}

/**
 * 审计列表：按比特 / 时间 / 结果筛选最近写入与回退记录。
 * 端点不可用或缺文件时如实提示，不显示假记录。
 */
export function WritebackAuditList({ qubit, refreshKey = 0 }: { qubit?: string; refreshKey?: number }) {
  const [name, setName] = useState(qubit ?? "");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [result, setResult] = useState<"all" | "ok" | "failed">("all");
  const [limit, setLimit] = useState(100);
  const [records, setRecords] = useState<AuditRecord[]>([]);
  const [count, setCount] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const body = (await api.registryWritebackRecords({
        name: name.trim() || undefined,
        since: since.trim() || undefined,
        until: until.trim() || undefined,
        result,
        limit,
      })) as RecordsResponse;
      if (body?.success !== true) {
        setRecords([]);
        setCount(null);
        setError(`审计端点未返回记录：${body?.error || body?.error_code || "未知原因"}（未伪造数据）`);
      } else {
        setRecords(Array.isArray(body.records) ? body.records : []);
        setCount(typeof body.count === "number" ? body.count : null);
      }
    } catch (exc) {
      setRecords([]);
      setCount(null);
      setError(`审计端点不可用：${exc instanceof Error ? exc.message : String(exc)}（未伪造数据）`);
    } finally {
      setLoaded(true);
      setBusy(false);
    }
  }, [name, since, until, result, limit]);

  // 首次加载与写入后刷新（刷新键来自上层 apply 成功计数）。
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey]);

  const toggle = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="qm-param-recovery qm-wb-audit">
      <div className="qm-param-recovery-head">
        <span className="qm-param-recovery-title">写入 / 回退审计</span>
        <span>只读查询 · 来源 registry_writes.jsonl + registry_writeback_audit.jsonl</span>
      </div>
      <div className="qm-param-recovery-buttons">
        <input
          className="qm-reg-input"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="比特名（留空=全部）"
          aria-label="审计按比特筛选"
        />
        <input
          className="qm-reg-input"
          value={since}
          onChange={(e) => setSince(e.target.value)}
          placeholder="起始时间 ISO8601"
          aria-label="审计起始时间"
        />
        <input
          className="qm-reg-input"
          value={until}
          onChange={(e) => setUntil(e.target.value)}
          placeholder="结束时间 ISO8601"
          aria-label="审计结束时间"
        />
        <select
          className="qm-reg-input"
          value={result}
          onChange={(e) => setResult(e.target.value as "all" | "ok" | "failed")}
          aria-label="审计按结果筛选"
        >
          <option value="all">全部结果</option>
          <option value="ok">成功</option>
          <option value="failed">失败 / 变坏</option>
        </select>
        <input
          className="qm-reg-input"
          type="number"
          min={1}
          max={1000}
          value={limit}
          onChange={(e) => setLimit(Number(e.target.value) || 100)}
          aria-label="审计条数上限"
          style={{ width: 90 }}
        />
        <button
          type="button"
          className="qm-btn qm-btn-sm"
          disabled={busy}
          onClick={() => void load()}
          title="按当前筛选条件重新读取审计记录（只读）"
        >
          {busy ? "查询中…" : "查询审计"}
        </button>
      </div>

      {error ? <div className="qm-param-recovery-warn">{error}</div> : null}
      {loaded && !error && records.length === 0 ? (
        <div className="qm-wb-line">当前筛选下暂无记录（端点返回空，未伪造）。</div>
      ) : null}
      {count !== null && records.length > 0 ? (
        <div className="qm-wb-line">共 {count} 条，显示最近 {records.length} 条。</div>
      ) : null}

      {records.length > 0 ? (
        <ul className="qm-wb-records">
          {records.map((r, i) => {
            const stamp = String(r.timestamp ?? r.time ?? "时间未返回");
            const id = `${stamp}-${r.kind ?? "unknown"}-${r.key ?? r.event ?? i}`;
            const outcome = r.degraded === true
              ? "变坏"
              : r.ok === true || r.success === true
              ? "成功"
              : r.ok === false || r.success === false
              ? "失败"
              : "未标注";
            return (
              <li key={id} className="qm-wb-record">
                <button type="button" className="qm-wb-record-btn" onClick={() => toggle(id)}>
                  {stamp} · {r.kind ?? "未标注来源"} · {r.name ?? "—"} · {r.key ?? r.event ?? "—"} · {outcome}
                </button>
                {expanded.has(id) ? (
                  <pre className="qm-param-recovery-detail">
                    {evidenceLines(r).join("\n") || "（该条未提供更多证据字段）"}
                  </pre>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

export default WritebackAuditList;
