"use client";

import { useCallback, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { controlApi, type QubitRegistryResponse } from "@/lib/controlApi";

import { WritebackAuditList, WritebackResultCard, type WritebackResultView } from "./WritebackAuditPanel";
import styles from "./RegisterPanel.module.css";

/**
 * Register 卡（子任务④）：比特寄存器查看 / 编辑。
 *
 * 安全红线：
 * - 读仍是只读：`/qubit/registry` 只返回快照。
 * - 写只走**白名单键**：`POST /api/quantum/qubit/registry/write`。
 *   白名单 = `server/config/registry_bounds.json` 的 `bounds` 块；服务端还会
 *   再校验单次改动幅度 + 写闸门（allow_set_params，默认 false）。
 * - `timing.*` / `discriminator.*` 不在白名单里，界面上直接禁用并标注原因。
 *
 * 下面的 WHITELIST 只是**界面提示用的镜像**（用于禁用/标注），真正判定在服务端。
 * 改白名单请改 `server/config/registry_bounds.json`。
 */

interface Props {
  /** 当前选中的比特（来自 ControlDashboard 的 data.selectedQubit） */
  qubit: string;
  /** 可选择的比特列表（来自 data.qubits） */
  qubits?: string[];
}

interface Leaf {
  /** 完整路径（点号拼接用于 key，数组用于显示） */
  path: string[];
  /** 顶层分组（registry 第一级键） */
  group: string;
  /** 原始值（只用于类型提示，不参与写回） */
  raw: unknown;
  /** 可编辑文本表示 */
  text: string;
  /** `<unreadable:...>` 报错占位，不允许编辑 */
  unreadable: boolean;
}

interface WriteChange {
  key: string;
  from: unknown;
  to: unknown;
  allowed?: number;
  unit?: string;
  ok?: boolean;
}

interface WriteResult {
  ok: boolean;
  title: string;
  lines: string[];
}

/** 参数回写方案 C：服务端返回的候选（只经微服务端点产生，前端不碰厂商库）。 */
interface WritebackCandidate {
  key: string;
  current: unknown;
  proposed: unknown;
  delta: number | null;
  bounds?: { hard?: number | null; quality?: number | null; unit?: string | null };
  source?: string;
  source_kind?: string;
  source_dataset?: string;
  run_id?: string;
  quality?: { passed?: boolean; checks?: Record<string, { value?: unknown; threshold?: number; status?: string }> };
  action: "write" | "manual" | "skip";
  reasons?: string[];
  unique_key?: string;
  risk_level?: "high" | "low";
  /** A1 分级：low / critical / forbidden（纯判定字段，不改变既有 action 语义）。 */
  level?: "low" | "critical" | "forbidden";
  /** A1+A2 合成判定：是否允许自动写；critical / 证据不可信时为 false。 */
  allowed?: boolean;
  requires_confirm?: boolean;
  reason?: string;
  rationale?: string;
  source_metrics?: Record<string, unknown>;
  suggested_by?: string;
  eligible?: boolean;
  auto_write?: boolean;
  high_risk_pending?: boolean;
  confirm_field?: string;
  confirmed_by?: string;
}

interface WritebackResponse extends WritebackResultView {
  candidates?: WritebackCandidate[];
  writable?: WritebackCandidate[];
  gate?: { allow_set_params?: boolean; note?: string };
}

/** A4 人工确认：信任判定不通过（critical / 证据不可信）时不允许直接写。 */
function needsManualConfirm(c: WritebackCandidate): boolean {
  return c.level === "critical" || c.level === "forbidden" ||
    c.allowed === false || c.requires_confirm === true;
}

const ROOT_GROUP = "(root)";

/** 白名单键 → 单次允许改动幅度（镜像 server/config/registry_bounds.json）。 */
const WHITELIST: Record<string, number> = {
  f10: 0.05,
  f21: 0.05,
  fread: 0.002,
  fc_read: 0.002,
  "PiGate.amp": 0.2,
  "PiGate.alpha": 0.5,
  "PiHalf.amp": 0.2,
  "PiHalf.alpha": 0.5,
  "ReadIn.power": 3.0,
  "ReadIn.ring_power": 3.0,
  "ReadIn.length": 500.0,
  "ReadIn.ring_length": 50.0,
  "ReadIn.zpa": 0.5,
};

/** 永不可代理的键前缀（服务端白名单里也没有，双保险）。 */
const FORBIDDEN_PREFIXES = ["timing.", "discriminator."];

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002";

function toText(v: unknown): string {
  if (v == null) return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return JSON.stringify(v);
}

function isUnreadable(text: string): boolean {
  return text.startsWith("<unreadable:");
}

/** 把 registry 树摊平成叶子键；嵌套 dict 按点号路径展开。 */
function flattenRegistry(reg: Record<string, unknown>): Leaf[] {
  const leaves: Leaf[] = [];
  const walk = (obj: Record<string, unknown>, prefix: string[], group: string) => {
    for (const k of Object.keys(obj)) {
      const v = obj[k];
      const path = [...prefix, k];
      if (v && typeof v === "object" && !Array.isArray(v)) {
        walk(v as Record<string, unknown>, path, group);
        continue;
      }
      const text = toText(v);
      leaves.push({ path, group, raw: v, text, unreadable: isUnreadable(text) });
    }
  };
  for (const k of Object.keys(reg)) {
    const v = reg[k];
    if (v && typeof v === "object" && !Array.isArray(v)) {
      walk(v as Record<string, unknown>, [k], k);
    } else {
      const text = toText(v);
      leaves.push({ path: [k], group: ROOT_GROUP, raw: v, text, unreadable: isUnreadable(text) });
    }
  }
  return leaves;
}

/** 出错文案按后端原因分层，别只说「读取失败」。 */
function readError(res: QubitRegistryResponse | null, thrown: unknown): string {
  if (thrown) {
    return `读取失败：${thrown instanceof Error ? thrown.message : String(thrown)}（检查 Express :3002 / quantum_service :3003）`;
  }
  const err = res?.error ?? "未知错误";
  if (err.includes("降级") || err.includes("fallback")) {
    return `无法读取 registry：LabRAD 处于降级模式，真机未连接。${res?.fallback_message ?? ""}`.trim();
  }
  if (err.toLowerCase().includes("not connected")) {
    return "无法读取 registry：quantum_service 未连接 LabRAD（Not connected）。";
  }
  return `无法读取 registry：${err}`;
}

/** 某个键能不能写回真机（白名单 + 前缀黑名单）。 */
function writeReason(key: string): { writable: boolean; why: string } {
  if (FORBIDDEN_PREFIXES.some((p) => key.startsWith(p))) {
    return { writable: false, why: "不在白名单，不可写" };
  }
  if (!(key in WHITELIST)) {
    return { writable: false, why: "不在白名单，不可写" };
  }
  return { writable: true, why: `白名单键，单次改动 ≤ ${WHITELIST[key]}` };
}

/** 输入框里的文本 → 数值（能转就转，转不了按字符串发，服务端会拒）。 */
function parseTarget(text: string): number | string {
  const t = text.trim();
  if (t === "") return text;
  const n = Number(t);
  return Number.isFinite(n) ? n : text;
}

export default function RegisterPanel({ qubit, qubits = [] }: Props) {
  const [name, setName] = useState(qubit || "q2ld3");
  const [busy, setBusy] = useState(false);
  const [writing, setWriting] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState<QubitRegistryResponse | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [originals, setOriginals] = useState<Record<string, string>>({});
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [writeResult, setWriteResult] = useState<WriteResult | null>(null);
  const [writebackBusy, setWritebackBusy] = useState(false);
  const [writebackData, setWritebackData] = useState<WritebackResponse | null>(null);
  const [writebackDatasets, setWritebackDatasets] = useState("");
  const [writebackMetrics, setWritebackMetrics] = useState("");
  const [writebackRationale, setWritebackRationale] = useState("");
  const [highRiskConfirm, setHighRiskConfirm] = useState(false);
  const [highRiskConfirmedBy, setHighRiskConfirmedBy] = useState("");
  const [auditRefreshKey, setAuditRefreshKey] = useState(0);

  const leaves = useMemo(
    () => (data?.registry ? flattenRegistry(data.registry) : []),
    [data]
  );

  const groups = useMemo(() => {
    const order: string[] = [];
    for (const l of leaves) if (!order.includes(l.group)) order.push(l.group);
    return order;
  }, [leaves]);

  const changed = useMemo(
    () => leaves.filter((l) => !l.unreadable && drafts[l.path.join(".")] !== originals[l.path.join(".")]),
    [leaves, drafts, originals]
  );

  /** 改动过、且在白名单里的键 —— 只有这些能写回真机。 */
  const writableChanges = useMemo(
    () =>
      changed
        .map((l) => l.path.join("."))
        .filter((key) => writeReason(key).writable),
    [changed]
  );

  const read = useCallback(async () => {
    if (!name.trim()) {
      setError("请先填写比特名");
      return;
    }
    setBusy(true);
    setError("");
    setData(null);
    setDrafts({});
    setOriginals({});
    setCollapsed(new Set());
    setWriteResult(null);
    let thrown: unknown = null;
    let res: QubitRegistryResponse | null = null;
    try {
      res = await controlApi.qubitRegistry(name.trim());
    } catch (exc) {
      thrown = exc;
    }
    if (thrown || !res || res.error) {
      setError(readError(res, thrown));
    } else {
      setData(res);
      const next: Record<string, string> = {};
      for (const l of flattenRegistry(res.registry ?? {})) next[l.path.join(".")] = l.text;
      setOriginals({ ...next });
      setDrafts({ ...next });
    }
    setBusy(false);
  }, [name]);

  const resetCopy = useCallback(() => {
    setDrafts({ ...originals });
    setWriteResult(null);
  }, [originals]);

  const setDraft = useCallback((key: string, value: string) => {
    setDrafts((prev) => ({ ...prev, [key]: value }));
  }, []);

  const toggleGroup = useCallback((g: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(g)) next.delete(g);
      else next.add(g);
      return next;
    });
  }, []);

  const nameOptions = useMemo(() => {
    const set = new Set(qubits.filter(Boolean));
    if (name) set.add(name);
    return Array.from(set);
  }, [qubits, name]);

  /** 调后端写回端点（白名单 + 幅度 + 写闸门都由服务端判）。 */
  const writeBack = useCallback(
    async (dryRun: boolean) => {
      const qname = name.trim();
      if (!qname) {
        setError("请先填写比特名");
        return;
      }
      if (writableChanges.length === 0) {
        setWriteResult({ ok: false, title: "没有可写回的改动", lines: ["只有白名单键的改动才能写回真机。"] });
        return;
      }

      const params: Record<string, number | string> = {};
      for (const key of writableChanges) params[key] = parseTarget(drafts[key] ?? "");

      const lines = writableChanges.map(
        (key) => `${key}: ${originals[key] ?? "∅"} → ${drafts[key] ?? "∅"}`
      );
      if (!dryRun) {
        const ok = window.confirm(
          `确认把下列改动写回真机 ${qname} 的寄存器？\n\n${lines.join("\n")}\n\n（白名单键，单次幅度由服务端校验；越界会被拒）`
        );
        if (!ok) return;
      }

      setWriting(true);
      setWriteResult(null);
      try {
        const res = await fetch(`${API_BASE}/api/quantum/qubit/registry/write`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: qname, params, confirm: true, dry_run: dryRun }),
        });
        const body = (await res.json().catch(() => ({}))) as {
          success?: boolean;
          error?: string;
          applied?: WriteChange[];
          rejected?: Array<{ key: string; reason: string; detail?: string; current?: unknown; target?: unknown; allowed?: number }>;
          errors?: string[] | null;
          changes?: WriteChange[];
          note?: string;
        };

        const out: string[] = [];
        for (const a of body.applied ?? []) {
          out.push(`✓ ${a.key}: ${toText(a.from)} → ${toText(a.to)}`);
        }
        for (const r of body.rejected ?? []) {
          out.push(
            `✗ ${r.key} 被拒（${r.reason}）：${r.detail ?? ""}${
              r.allowed != null ? ` 允许幅度 ${r.allowed}` : ""
            }`
          );
        }
        for (const e of body.errors ?? []) out.push(`! ${e}`);
        if (body.note) out.push(body.note);
        if (out.length === 0 && body.error) out.push(body.error);

        setWriteResult({
          ok: Boolean(body.success),
          title: dryRun
            ? "试算（dry-run，未写回）"
            : body.success
            ? "已写回真机"
            : "写回未完成",
          lines: out,
        });

        // 真写成功后刷新 registry 快照（读仍走只读端点）。
        if (!dryRun && body.success) {
          await read();
        }
      } catch (exc) {
        setWriteResult({
          ok: false,
          title: "写回请求失败",
          lines: [exc instanceof Error ? exc.message : String(exc)],
        });
      } finally {
        setWriting(false);
      }
    },
    [drafts, name, originals, read, writableChanges]
  );

  /** 方案 C：构造候选请求的公共载荷（只发端点，不碰厂商库）。 */
  const writebackPayload = useCallback(() => {
    const datasets = writebackDatasets
      .split(/[,;\s]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    let metrics: Record<string, unknown> | undefined;
    const raw = writebackMetrics.trim();
    if (raw) {
      try {
        metrics = JSON.parse(raw) as Record<string, unknown>;
      } catch {
        throw new Error("指标必须是合法 JSON 对象，例如 {\"f10\": 3.62, \"r2\": 0.95}");
      }
    }
    const rationale = writebackRationale.trim();
    return {
      name: name.trim() || "q2ld3",
      datasets: datasets.length ? datasets : undefined,
      metrics,
      source_kind: (metrics ? "fit_metrics" : "dataset") as "fit_metrics" | "dataset",
      rationale: rationale || undefined,
      source_metrics: metrics || undefined,
      suggested_by: "agent" as const,
    };
  }, [name, writebackDatasets, writebackMetrics, writebackRationale]);

  const scanWriteback = useCallback(async () => {
    setError("");
    setWritebackBusy(true);
    try {
      const body = (await api.registryWritebackPreview(writebackPayload())) as WritebackResponse;
      setWritebackData(body);
      if (!body.success && body.error) setError(body.error);
    } catch (exc) {
      setWritebackData({ success: false, error: exc instanceof Error ? exc.message : String(exc) });
    } finally {
      setWritebackBusy(false);
    }
  }, [writebackPayload]);

  const applyWriteback = useCallback(
    async (dryRun: boolean) => {
      setError("");
      let payload: ReturnType<typeof writebackPayload>;
      try {
        payload = writebackPayload();
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : String(exc));
        return;
      }
      const candidates = writebackData?.candidates ?? [];
      const highPending = candidates.filter((c) => c.high_risk_pending);
      const manualPending = candidates.filter(needsManualConfirm);
      const confirmedOnce = highRiskConfirm && highRiskConfirmedBy.trim().length > 0;
      // 人工确认闸门：高风险 timing/discriminator 与 A1 critical / 证据不可信的候选
      // 必须显式确认并留确认人；试算应用不受此限（本来就不写真机）。
      if (!dryRun && (highPending.length > 0 || manualPending.length > 0) && !confirmedOnce) {
        setError("高风险候选（timing/discriminator）或交叉判定不通过的候选（critical / 证据不可信）需勾选“我已人工确认”并填写确认人后才可应用");
        return;
      }
      if (!dryRun) {
        const writable = writebackData?.writable ?? [];
        const lines = writable.map(
          (c) => `${c.key}: ${toText(c.current)} → ${toText(c.proposed)}${c.risk_level === "high" ? "（高风险，人工已确认）" : ""}`
        );
        const ok = window.confirm(
          `确认应用参数回写候选到真机 ${payload.name}？\n\n${lines.join("\n") || "（无）"}\n\n` +
            `写闸门由用户控制；高风险 timing/discriminator 需人工确认并逐条审计。闸门关时服务端会返回 read_only。`
        );
        if (!ok) return;
      }
      setWritebackBusy(true);
      try {
        const body = (await api.registryWritebackApply({
          ...payload,
          dry_run: dryRun,
          confirm: !dryRun,
          confirm_high_risk: highPending.length ? true : undefined,
          high_risk_confirmed_by: highPending.length ? highRiskConfirmedBy.trim() : undefined,
        })) as WritebackResponse;
        setWritebackData(body);
        if (!dryRun && body.success) {
          setAuditRefreshKey((k) => k + 1);
          await read();
        }
      } catch (exc) {
        setWritebackData({ success: false, error: exc instanceof Error ? exc.message : String(exc) });
      } finally {
        setWritebackBusy(false);
      }
    },
    [read, writebackData, writebackPayload, highRiskConfirm, highRiskConfirmedBy]
  );

  return (
    <div className="qm-reg-root">
      <div className="qm-reg-bar">
        <label className="qm-field">
          <span className="qm-field-label">比特</span>
          <input
            className="qm-reg-input"
            list="qm-reg-qubit-options"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="q2ld3"
            aria-label="比特名"
          />
          <datalist id="qm-reg-qubit-options">
            {nameOptions.map((q) => <option key={q} value={q} />)}
          </datalist>
        </label>
        <button type="button" className="qm-btn" disabled={busy} onClick={() => void read()}>
          {busy ? "读取中…" : "读取 Registry"}
        </button>
        <button type="button" className="qm-btn" disabled={!data || busy} onClick={resetCopy} title="把本地副本还原成刚读到的真机快照">
          ↺ 重置副本
        </button>
        {changed.length > 0 ? (
          <span className="qm-reg-count">{changed.length} 处改动</span>
        ) : null}
      </div>

      <div className="qm-reg-notice">
        <strong>白名单写回真机</strong>
        <span>
          只有白名单键（f10 / f21 / fread / fc_read / PiGate.* / PiHalf.* / ReadIn.*）可以写回真机；
          非白名单键的输入框已禁用。写回前会二次确认，服务端再校验单次改动幅度与写闸门。
        </span>
      </div>

      {data ? (
        <div className={styles.writeBar}>
          <button
            type="button"
            className={styles.writeBtnGhost}
            disabled={writing || writableChanges.length === 0}
            onClick={() => void writeBack(true)}
            title="只算 diff，不写真机"
          >
            试算（dry-run）
          </button>
          <button
            type="button"
            className={styles.writeBtn}
            disabled={writing || writableChanges.length === 0}
            onClick={() => void writeBack(false)}
            title="把白名单键的改动写回真机 LabRAD 寄存器"
          >
            写回真机（白名单键）
          </button>
          <span className={styles.writeNote}>
            可写回改动：{writableChanges.length} 处
            {writableChanges.length > 0 ? `（${writableChanges.join("、")}）` : ""}
            {writing ? " · 提交中…" : ""}
          </span>
        </div>
      ) : null}

      {/* 参数回写方案 C：候选扫描/应用。只调微服务端点，闸门由用户控制。 */}
      <div className={styles.writebackPanel}>
        <div className={styles.writebackHead}>
          <strong>自动回写候选（方案 C · 仅 q2ld3）</strong>
          <span className={styles.writeNote}>
            闸门：
            {writebackData?.gate?.allow_set_params === undefined
              ? "未扫描"
              : writebackData.gate.allow_set_params
              ? "已开（可写）"
              : "关闭（只读，apply 返回 read_only）"}
          </span>
        </div>
        <div className={styles.writeBar}>
          <input
            className="qm-reg-input"
            value={writebackDatasets}
            onChange={(e) => setWritebackDatasets(e.target.value)}
            placeholder="数据集编号，逗号分隔，如 04864,04859"
            aria-label="候选数据集编号"
          />
          <input
            className="qm-reg-input"
            value={writebackMetrics}
            onChange={(e) => setWritebackMetrics(e.target.value)}
            placeholder='拟合指标 JSON，如 {"f10":3.62,"r2":0.95}'
            aria-label="候选拟合指标 JSON"
          />
          <input
            className="qm-reg-input"
            value={writebackRationale}
            onChange={(e) => setWritebackRationale(e.target.value)}
            placeholder="写入理由（可选，审计留痕）"
            aria-label="写入理由"
          />
          <button
            type="button"
            className={styles.writeBtnGhost}
            disabled={writebackBusy}
            onClick={() => void scanWriteback()}
            title="只读扫描候选，不写真机"
          >
            {writebackBusy ? "扫描中…" : "扫描候选"}
          </button>
          <button
            type="button"
            className={styles.writeBtnGhost}
            disabled={writebackBusy || !writebackData?.candidates?.length}
            onClick={() => void applyWriteback(true)}
            title="强制 dry_run，不写真机"
          >
            试算应用
          </button>
          <button
            type="button"
            className={styles.writeBtn}
            disabled={
              writebackBusy ||
              !writebackData?.writable?.length ||
              writebackData?.gate?.allow_set_params === false ||
              ((writebackData?.candidates?.some((c) => c.high_risk_pending || needsManualConfirm(c)) ?? false) &&
                !(highRiskConfirm && highRiskConfirmedBy.trim().length > 0))
            }
            onClick={() => void applyWriteback(false)}
            title="经服务端闸门写回真机，需二次确认；闸门关时禁用"
          >
            应用候选
          </button>
        </div>
        {(writebackData?.candidates?.some((c) => c.high_risk_pending || needsManualConfirm(c)) ?? false) ? (
          <div className={styles.writebackPanel} style={{ marginTop: 8 }}>
            <label className={styles.writeNote}>
              <input
                type="checkbox"
                checked={highRiskConfirm}
                onChange={(e) => setHighRiskConfirm(e.target.checked)}
                aria-label="我已人工确认高风险候选"
              />{" "}
              我已人工确认高风险候选（timing/discriminator / critical / 证据不可信项）
            </label>
            <input
              className="qm-reg-input"
              value={highRiskConfirmedBy}
              onChange={(e) => setHighRiskConfirmedBy(e.target.value)}
              placeholder="确认人姓名（审计留痕，必填）"
              aria-label="高风险确认人"
              style={{ marginLeft: 8, width: 220 }}
            />
            {writebackData?.candidates
              ?.filter((c) => c.high_risk_pending || needsManualConfirm(c))
              .map((c) => (
                <div key={c.unique_key ?? c.key} className={styles.writeNote}>
                  {c.level === "critical" || c.level === "forbidden"
                    ? `需人工确认：${c.key}（分级 ${c.level}）`
                    : `高风险：${c.key}`}{" "}
                  {toText(c.current)} → {toText(c.proposed)}
                  {c.rationale ? ` · 理由：${c.rationale}` : ""}
                  {c.reason ? ` · 判定：${c.reason}` : ""}
                  {c.reasons?.length ? ` · ${c.reasons.join("；")}` : ""}
                </div>
              ))}
          </div>
        ) : null}
        {writebackData?.candidates?.length ? (
          <ul className={styles.writebackList}>
            {writebackData.candidates.map((c) => {
              const quality = c.quality?.checks
                ? Object.entries(c.quality.checks)
                    .map(([k, v]) => `${k}=${toText(v?.value)}/${v?.status}`)
                    .join(" ")
                : "";
              return (
                <li key={c.unique_key ?? `${c.key}-${c.source}`} className={styles.writebackItem}>
                  <b>{c.key}</b>：{toText(c.current)} → {toText(c.proposed)}
                  {c.delta != null ? `（Δ=${c.delta.toExponential(2)}）` : ""}
                  <span className={styles.writeNote}>
                    {" "}· {c.action} · 风险 {c.risk_level === "high" ? "高" : "低"} · 来源 {c.source ?? "—"}
                    {c.suggested_by ? ` / 建议方 ${c.suggested_by}` : ""}
                    {c.run_id ? ` / run ${c.run_id}` : ""}
                    {quality ? ` · 质量 ${quality}` : ""}
                    {c.reasons?.length ? ` · ${c.reasons.join("；")}` : ""}
                  </span>
                  {c.rationale ? (
                    <div className={styles.writeNote}>理由：{c.rationale}</div>
                  ) : null}
                  {c.high_risk_pending || needsManualConfirm(c) ? (
                    <div className={styles.writeNote}>需人工确认后方可写入（高风险 / critical / 证据不可信）</div>
                  ) : null}
                  {c.level ? (
                    <span className={styles.writeNote}>
                      {" "}· A1 分级 {c.level} · {c.allowed === true ? "判定允许" : c.allowed === false ? "判定不允许" : "判定未返回"}
                      {c.reason ? ` · ${c.reason}` : ""}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        ) : null}
        {writebackData?.errors?.length ? (
          <div className={styles.resultErr}>
            {writebackData.errors.map((e, i) => (
              <div key={`${i}-${e}`}>! {e}</div>
            ))}
          </div>
        ) : null}
        {writebackData && !writebackData.success && writebackData.error ? (
          <div className={styles.resultErr}>{writebackData.error}</div>
        ) : null}
        {writebackData?.note ? <div className={styles.writeNote}>{writebackData.note}</div> : null}
      </div>

      {writebackData && ("applied" in writebackData || "post_write" in writebackData) ? (
        <WritebackResultCard data={writebackData} />
      ) : null}
      <WritebackAuditList qubit={name.trim() || undefined} refreshKey={auditRefreshKey} />

      {error ? <div className="qm-reg-error">{error}</div> : null}

      {writeResult ? (
        <div className={writeResult.ok ? styles.resultOk : styles.resultErr}>
          <span className={styles.resultTitle}>{writeResult.title}</span>
          {writeResult.lines.length > 0 ? (
            <ul className={styles.resultList}>
              {writeResult.lines.map((l, i) => (
                <li key={`${i}-${l}`} className={styles.resultItem}>
                  {l}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {data ? (
        <>
          <div className="qm-reg-meta">
            <span>name: <b>{data.name ?? name}</b></span>
            <span>session_path: <b>{Array.isArray(data.session_path) ? (data.session_path.filter(Boolean).join("/") || "—") : (data.session_path ?? "—")}</b></span>
            <span>source: <b>{data.source ?? "—"}</b>（只读快照）</span>
          </div>

          {changed.length > 0 ? (
            <details className="qm-reg-diff">
              <summary>预览 Diff（{changed.length} 处）</summary>
              <div className="qm-reg-diff-list">
                {changed.map((l) => {
                  const key = l.path.join(".");
                  return (
                    <div key={key} className="qm-reg-diff-row">
                      <span className="qm-reg-diff-path">{key}</span>
                      <span className="qm-reg-diff-old">{originals[key] || "∅"}</span>
                      <span className="qm-reg-diff-arrow">→</span>
                      <span className="qm-reg-diff-new">{drafts[key] || "∅"}</span>
                    </div>
                  );
                })}
              </div>
            </details>
          ) : null}

          <div className="qm-reg-tree">
            {groups.map((g) => {
              const open = !collapsed.has(g);
              const groupLeaves = leaves.filter((l) => l.group === g);
              return (
                <section key={g} className="qm-reg-group">
                  <button type="button" className="qm-reg-group-head" onClick={() => toggleGroup(g)}>
                    <span className="qm-reg-chevron">{open ? "▾" : "▸"}</span>
                    <span className="qm-reg-group-name">{g}</span>
                    <span className="qm-reg-group-count">{groupLeaves.length} 键</span>
                  </button>
                  {open ? (
                    <div className="qm-reg-group-body">
                      {groupLeaves.map((l) => {
                        const key = l.path.join(".");
                        const dirty = !l.unreadable && drafts[key] !== originals[key];
                        const reason = writeReason(key);
                        const editable = !l.unreadable && reason.writable;
                        return (
                          <div key={key} className="qm-reg-row" data-dirty={dirty ? "true" : "false"}>
                            <span className="qm-reg-key" title={key}>
                              {l.path[l.path.length - 1]}
                            </span>
                            <input
                              className="qm-reg-input"
                              value={drafts[key] ?? l.text}
                              readOnly={!editable}
                              disabled={!editable}
                              data-unreadable={l.unreadable ? "true" : "false"}
                              onChange={(e) => setDraft(key, e.target.value)}
                              title={
                                l.unreadable
                                  ? "读取失败的占位值，不可编辑"
                                  : reason.writable
                                  ? `原始类型：${Array.isArray(l.raw) ? "array" : typeof l.raw}；${reason.why}`
                                  : `${reason.why}`
                              }
                            />
                            {dirty ? <span className="qm-reg-dirty">改</span> : null}
                            {l.unreadable ? <span className="qm-reg-unreadable">读取失败</span> : null}
                            {!l.unreadable && reason.writable ? (
                              <span className={styles.whitelisted}>白名单</span>
                            ) : null}
                            {!l.unreadable && !reason.writable ? (
                              <span className={styles.locked}>{reason.why}</span>
                            ) : null}
                          </div>
                        );
                      })}
                    </div>
                  ) : null}
                </section>
              );
            })}
            {leaves.length === 0 ? (
              <div className="qm-reg-empty">registry 为空（后端返回空 dict）</div>
            ) : null}
          </div>
        </>
      ) : (
        !error ? <div className="qm-reg-empty">点「读取 Registry」加载比特寄存器快照（只读）。</div> : null
      )}
    </div>
  );
}
