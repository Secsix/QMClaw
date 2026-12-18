"use client";

import { useMemo, useState } from "react";

import type { WorkflowRun } from "@/lib/controlApi";

/**
 * 第二卡底部「运行结论」区（默认展开；结论文字默认折叠）。
 *
 * 指标只展示与当前 QWF 实验相关的主指标 chip（单条综合行，按实验内顺序），
 * 全量原始指标放到「全部指标」次级折叠抽屉；对比基线为
 * 「同比特 + 同实验 fn 的最近一次运行」，不按 workflowName 松口径匹配。
 * 不造数：无 metrics 时显示「本次无数值指标」，保留文字结论。
 */

interface Props {
  /** 当前展示的 run（跟随选中 / 最新）。 */
  run: WorkflowRun | null;
  /** 全部 run（用来找同比特 + 同实验 fn 的上一次运行）。 */
  runs: WorkflowRun[];
}

/** 元数据 / 派生噪声：既不进主 chip 行，也不进全量表。 */
const EXCLUDED_KEYS = new Set([
  "threshold",
  "passed",
  "dataset",
  "dataset_id",
  "experiment_type",
  "position",
]);

/** 归一化 key：大小写 + 下划线 + 别名。用于去重 / 查表 / 对比。 */
function canonKey(raw: string): string {
  const key = raw.trim().toLowerCase();
  if (key === "t1_us") return "t1_us";
  if (key === "t2_us" || key === "t2star_us") return "t2star_us";
  if (key === "xeb_fid" || key === "gate_fidelity" || key === "fidelity") return "gate_fidelity";
  if (key === "snr") return "snr";
  return key;
}

interface MetricSpec {
  key: string;
  label: string;
  unit: string;
  direction: "high" | "low" | "neutral";
}

/** 主指标规格（用户确认清单）：每个实验最多 3 项。 */
const PRIMARY: Record<string, MetricSpec[]> = {
  iqraw: [
    { key: "contrast", label: "读取区分度", unit: "", direction: "high" },
    { key: "snr", label: "信噪比", unit: "", direction: "high" },
  ],
  t1: [{ key: "t1_us", label: "T1", unit: "µs", direction: "high" }],
  ramsey: [
    { key: "t2star_us", label: "T2*", unit: "µs", direction: "high" },
    { key: "r_squared", label: "拟合优度 R²", unit: "", direction: "high" },
  ],
  xeb: [{ key: "gate_fidelity", label: "单比特门保真度", unit: "", direction: "high" }],
  piamp: [{ key: "pi_amp", label: "π 脉冲幅度", unit: "", direction: "neutral" }],
  ramsey_df: [{ key: "f10_ghz", label: "f10", unit: "GHz", direction: "neutral" }],
};

/** 全量表（兜底显示）的中文名表，保留未收录 key 原名。 */
const META_LABELS: Record<string, string> = {
  snr: "信噪比 SNR",
  contrast: "读取区分度",
  separation: "分离度",
  sigma: "噪声 σ",
  p1_x: "P1x",
  p1_i: "P1i",
  shots: "采样数",
  t1_us: "T1",
  t2_us: "T2",
  t2star_us: "T2*",
  r_squared: "拟合优度 R²",
  gate_fidelity: "单比特门保真度",
  xeb_fid: "XEB 保真度",
  fidelity: "保真度",
  pi_amp: "π 脉冲幅度",
  alpha: "α",
  f10_ghz: "f10",
  f01_ghz: "f01",
  t2_echo: "T2 echo",
  fread: "腔频 fread",
  depth_db: "腔频深度",
  freq: "频率",
};

/** fn → 实验 chip 显示名。 */
const EXPERIMENT_NAMES: Record<string, string> = {
  iqraw: "IQraw",
  t1: "T1",
  ramsey: "Ramsey",
  ramsey_t2: "Ramsey",
  ramsey_df: "Ramsey DF",
  xeb: "XEB",
  piamp: "PiAmp",
};

type MetricSource = "experiment" | "outcome" | "text" | "quality_gate";
interface MetricEntry {
  /** 归一化后的 key（主指标查表键）。 */
  key: string;
  /** 原始 key（全量表保留原名）。 */
  rawKey: string;
  value: number;
  source: MetricSource;
  nodeId: string;
  /** 数字来源说明：实测 / 演练。 */
  origin: "real" | "dryrun";
}

interface ExperimentData {
  fn: string;
  name: string;
  metrics: MetricEntry[];
}

interface RunRef {
  id: string;
  ts: number;
  qubit: string;
  fn: string;
}

function labelOf(key: string): string {
  return META_LABELS[canonKey(key)] ?? key;
}

/** run 的排序时间（毫秒）；缺失返回 NaN。 */
function runTimestamp(run: WorkflowRun): number {
  const raw = run.completedAt ?? run.startedAt;
  if (raw === undefined || raw === null || raw === "") return NaN;
  const n = typeof raw === "number" ? (raw > 1e12 ? raw : raw * 1000) : Date.parse(String(raw));
  return Number.isFinite(n) ? n : NaN;
}

function clock(v?: string | number): string {
  if (v === undefined || v === null || v === "") return "—";
  const n = typeof v === "number" ? (v > 1e12 ? v : v * 1000) : Date.parse(v);
  if (!Number.isFinite(n)) return String(v);
  return new Date(n).toLocaleString("zh-CN", { hour12: false });
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return String(value);
    const abs = Math.abs(value);
    if (abs === 0) return "0";
    const trim = (s: string) => s.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
    if (abs >= 1000) return trim(value.toFixed(1));
    if (abs >= 1) return trim(value.toFixed(3));
    if (abs >= 1e-3) return trim(value.toFixed(4));
    return value.toExponential(2);
  }
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return "[object]";
    }
  }
  return String(value);
}

/** 把任意来源的 metrics 对象摊平成 { rawKey: number }（跳过元数据 / 非数值）。 */
function flattenMetrics(obj: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return out;
  for (const [key, value] of Object.entries(obj as Record<string, unknown>)) {
    if (EXCLUDED_KEYS.has(key) || key === "metrics") continue;
    if (typeof value === "number" && Number.isFinite(value)) {
      out[key] = value;
    } else if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [sub, v] of Object.entries(value)) {
        if (typeof v === "number" && Number.isFinite(v) && !EXCLUDED_KEYS.has(sub)) {
          out[sub] = v;
        }
      }
    }
  }
  return out;
}

/** 从 stdout / print 文本里解析主指标（兜底；只在没有结构化指标时补）。 */
function parseTextMetrics(stdout: string): Record<string, number> {
  const out: Record<string, number> = {};
  const patterns: Array<[RegExp, string]> = [
    [/QMCLAW_CONTRAST\s+\d+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)/i, "contrast"],
    [/\bT1\s*[=:]\s*([\d.]+)\s*(?:us|µs|μs)\b/i, "t1_us"],
    [/\bT2\*?\s*[=:]\s*([\d.]+)\s*(?:us|µs|μs)\b/i, "t2star_us"],
    [/\b(?:gate[_ ]?fidelity|xeb[_ ]?fid|fidelity)\s*[=:]\s*([\d.]+)/i, "gate_fidelity"],
  ];
  for (const [re, key] of patterns) {
    const m = re.exec(stdout);
    if (m) out[key] = Number(m[1]);
  }
  if (/QMCLAW_CONTRAST/i.test(stdout)) {
    const m = /QMCLAW_CONTRAST\s+\d+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)/i.exec(stdout);
    if (m) {
      if (!("p1_i" in out)) out.p1_i = Number(m[1]);
      if (!("p1_x" in out)) out.p1_x = Number(m[2]);
      if (!("separation" in out)) out.separation = Number(m[4]);
      if (!("sigma" in out)) out.sigma = Number(m[5]);
      if (!("snr" in out)) out.snr = Number(m[6]);
    }
  }
  return out;
}

/** 从 run 的 IR 里抽 pipeline fn 列表（识别实验用）。 */
function fnListOf(run: WorkflowRun | null): string[] {
  if (!run) return [];
  const out: string[] = [];
  const add = (v: unknown) => {
    if (typeof v === "string" && v.trim() && !out.includes(v.trim())) out.push(v.trim());
  };
  const ir = run.ir as { pipeline?: Array<{ fn?: string }>; meta?: { tags?: string[] } } | undefined;
  for (const step of ir?.pipeline ?? []) add(step?.fn);
  for (const node of run.nodes ?? []) {
    const fn = (node.input?.config as Record<string, unknown> | undefined)?.fn;
    add(typeof fn === "string" ? fn : undefined);
  }
  return out;
}

/** fn 归一到实验 chip key（iqraw / t1 / ramsey / xeb / piamp）。 */
function experimentKey(fn: string): string {
  const f = fn.toLowerCase();
  if (f.includes("iqraw")) return "iqraw";
  if (f.includes("ramsey") && !f.includes("df")) return "ramsey";
  if (f.includes("ramsey") && f.includes("df")) return "ramsey_df";
  if (f.includes("t1")) return "t1";
  if (f.includes("xeb")) return "xeb";
  if (f.includes("piamp")) return "piamp";
  return f;
}

/** 从 run 推断比特名：context.stdout 的 q: [...] > ir.meta.tags > workflowName。 */
function qubitOf(run: WorkflowRun): string {
  const ctx = run.context as Record<string, { stdout?: string }> | undefined;
  for (const v of Object.values(ctx ?? {})) {
    const m = /\bq(?:rr|read)?\s*:\s*\[\s*['"]([^'"]+)['"]/i.exec(v?.stdout ?? "");
    if (m) return m[1];
  }
  const tags = (run.ir as { meta?: { tags?: string[] } } | undefined)?.meta?.tags ?? [];
  for (const tag of tags) {
    if (/^q[a-z0-9]+$/i.test(tag) && tag.toLowerCase() !== "qiskit") return tag;
  }
  const name = String(run.workflowName ?? "");
  const m = /\b(q[a-z0-9]+)\b/i.exec(name);
  return m ? m[1] : "";
}

/** 哪个实验产生这个 key（用于多来源归属 / 未归属指标保留）。 */
function ownerExperiment(key: string): string {
  const k = canonKey(key);
  if (k === "contrast" || k === "snr" || k === "separation" || k === "sigma" || k === "p1_i" || k === "p1_x" || k === "shots") return "iqraw";
  if (k === "t1_us") return "t1";
  if (k === "t2star_us" || k === "alpha") return "ramsey";
  if (k === "gate_fidelity") return "xeb";
  if (k === "pi_amp") return "piamp";
  if (k === "f10_ghz" || k === "f01_ghz") return "ramsey_df";
  return "";
}

/**
 * 汇总本次 run 的指标：
 * - metricsFromNodes：node.input.config.fn 明确的实验节点，其 output.metrics 归属该实验；
 * - outcomeMetrics：run.outcome.metrics 是 { nodeId: {key:value} } 结构，按 nodeId 找对应 fn；
 * - quality gate / analyze 无 fn：按 key 归属到 ownerExperiment，与实验 Metrics 去重（优先级 experiment > outcome > text > quality_gate）。
 */
function experimentsOf(run: WorkflowRun | null): ExperimentData[] {
  if (!run) return [];
  const out: ExperimentData[] = [];
  const byFn = new Map<string, ExperimentData>();
  const ensure = (fn: string): ExperimentData => {
    let e = byFn.get(fn);
    if (!e) {
      e = { fn, name: EXPERIMENT_NAMES[fn] ?? fn, metrics: [] };
      byFn.set(fn, e);
      out.push(e);
    }
    return e;
  };
  const addMetric = (e: ExperimentData, rawKey: string, value: number, source: MetricSource, nodeId: string) => {
    const key = canonKey(rawKey);
    const existing = e.metrics.find((m) => m.key === key);
    const priority: MetricSource[] = ["quality_gate", "text", "outcome", "experiment"];
    if (existing && priority.indexOf(source) > priority.indexOf(existing.source)) {
      existing.value = value;
      existing.source = source;
      existing.nodeId = nodeId;
    } else if (!existing) {
      e.metrics.push({ key, rawKey, value, source, nodeId, origin: run.dryRun ? "dryrun" : "real" });
    }
  };
  const dryrun = run.dryRun === true;
  // contrast 节点的 config.kind=IQraw，但 fn 为空 —— 作为 IQraw 实验的一部分。
  const kindFnOf = (node: WorkflowRun["nodes"] extends Array<infer N> | undefined ? N : never): string => {
    const kind = String((node.input?.config as Record<string, unknown> | undefined)?.kind ?? "").toLowerCase();
    return kind === "iqraw" ? "iqraw" : "";
  };

  for (const node of run.nodes ?? []) {
    const rawFn = (node.input?.config as Record<string, unknown> | undefined)?.fn;
    const fn = typeof rawFn === "string" ? experimentKey(rawFn) : kindFnOf(node);
    const metrics = flattenMetrics(node.output?.metrics);
    if (!fn) {
      // 无 fn：quality_gate / analyze 节点，按 key 归属到对应实验。
      const type = String(node.nodeType ?? "").toLowerCase();
      const nodeId = String(node.nodeId ?? "");
      for (const [key, value] of Object.entries(metrics)) {
        const target = ownerExperiment(key);
        if (!target) continue;
        addMetric(ensure(target), key, value, type === "quality_gate" ? "quality_gate" : "outcome", nodeId);
      }
      // 没有结构化 metrics 的 print 节点：文本兜底。
      if (Object.keys(metrics).length === 0 && (type === "print" || type === "notify")) {
        const stdout = String(node.output?.stdout ?? "");
        for (const [key, value] of Object.entries(parseTextMetrics(stdout))) {
          const target = ownerExperiment(key) || fnListOf(run).find((f) => experimentKey(f) === "iqraw") || "iqraw";
          addMetric(ensure(target), key, value, "text", String(node.nodeId ?? ""));
        }
      }
      continue;
    }
    const e = ensure(fn);
    for (const [key, value] of Object.entries(metrics)) {
      addMetric(e, key, value, "experiment", String(node.nodeId ?? ""));
    }
  }

  // outcome.metrics：兼容 { nodeId: {key:value} } 与扁平对象。
  const rawOutcome = (run as unknown as { outcome?: unknown }).outcome;
  const rawOutcomeMetrics = rawOutcome && typeof rawOutcome === "object"
    ? (rawOutcome as { metrics?: unknown }).metrics
    : undefined;
  for (const [nodeId, payload] of Object.entries(flattenMetrics(rawOutcomeMetrics))) {
    const matchingNode = (run.nodes ?? []).find((n) => String(n.nodeId ?? "") === nodeId);
    const rawFn = (matchingNode?.input?.config as Record<string, unknown> | undefined)?.fn;
    const target = typeof rawFn === "string" ? experimentKey(rawFn) : ownerExperiment(nodeId) || (matchingNode ? kindFnOf(matchingNode) : "");
    if (!target) continue;
    addMetric(ensure(target), nodeId, payload, "outcome", nodeId);
  }

  // 全 run 兜底：文本里出现但节点 metrics 为空时补。
  const hasAny = out.some((e) => e.metrics.length > 0);
  if (!hasAny) {
    for (const node of run.nodes ?? []) {
      const stdout = String(node.output?.stdout ?? "");
      for (const [key, value] of Object.entries(parseTextMetrics(stdout))) {
        const target = ownerExperiment(key) || "iqraw";
        addMetric(ensure(target), key, value, "text", String(node.nodeId ?? ""));
      }
    }
  }

  // 排序：用户指定的实验顺序；没识别到 fn 的落在后面。
  const order = ["iqraw", "t1", "ramsey", "ramsey_df", "xeb", "piamp"];
  out.sort((a, b) => {
    const ai = order.indexOf(a.fn);
    const bi = order.indexOf(b.fn);
    return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi);
  });
  // 标注演练来源（任何一个 metric 是 dryrun 时整体标注）。
  if (dryrun) {
    for (const e of out) for (const m of e.metrics) m.origin = "dryrun";
  }
  return out;
}

/** 主指标 chip：每实验 1–3 个，只显示真实有值的。 */
function primaryChips(exp: ExperimentData): Array<MetricSpec & { value: number; origin: "real" | "dryrun"; source: MetricSource }> {
  const specs = PRIMARY[exp.fn] ?? [];
  const chips: Array<MetricSpec & { value: number; origin: "real" | "dryrun"; source: MetricSource }> = [];
  for (const spec of specs) {
    const m = exp.metrics.find((x) => x.key === spec.key);
    if (!m) continue;
    chips.push({ ...spec, value: m.value, origin: m.origin, source: m.source });
    if (chips.length >= 3) break;
  }
  // 主指标表为空但有结构化数值时，兜底取该实验前 3 个，避免空 chip 行。
  if (chips.length === 0) {
    for (const m of exp.metrics.slice(0, 3)) {
      chips.push({
        key: m.key,
        label: labelOf(m.key),
        unit: "",
        direction: "neutral",
        value: m.value,
        origin: m.origin,
        source: m.source,
      });
    }
  }
  return chips;
}

/** 全量表行（次级抽屉）：保留原始数值，但排除元数据 key。 */
function allRows(exps: ExperimentData[]): Array<{ key: string; label: string; value: number; exp: string; origin: "real" | "dryrun" }> {
  const seen = new Set<string>();
  const rows: Array<{ key: string; label: string; value: number; exp: string; origin: "real" | "dryrun" }> = [];
  for (const exp of exps) {
    for (const m of exp.metrics) {
      if (seen.has(m.key)) continue;
      seen.add(m.key);
      rows.push({ key: m.rawKey, label: labelOf(m.rawKey), value: m.value, exp: exp.name, origin: m.origin });
    }
  }
  return rows;
}

interface Notice {
  nodeId: string;
  text: string;
}

/** 通知节点：nodeType=notify / 节点名带 notify / stdout 里带 [NOTIFY]。 */
function noticesOf(run: WorkflowRun | null): Notice[] {
  if (!run) return [];
  const out: Notice[] = [];
  for (const node of run.nodes ?? []) {
    const output = node.output as unknown as { stdout?: string; message?: string } | undefined;
    const stdout = (output?.stdout ?? "").trim();
    const type = String(node.nodeType ?? "").toLowerCase();
    const isNotify = type === "notify" || /notify/i.test(String(node.nodeId ?? ""));
    const marked = stdout.includes("[NOTIFY]");
    if (!isNotify && !marked) continue;
    const raw = stdout || String(output?.message ?? "").trim();
    const text = raw.replace(/^\[NOTIFY\]\s*/i, "").trim();
    if (!text) continue;
    out.push({ nodeId: String(node.nodeId ?? ""), text });
  }
  return out;
}

/** print 节点的文字输出（notify 节点在实际 run 里常为空/被 skip，print 才是结论输出）。 */
function printsOf(run: WorkflowRun | null): Notice[] {
  if (!run) return [];
  const seen = new Set<string>();
  const out: Notice[] = [];
  for (const node of run.nodes ?? []) {
    if (String(node.nodeType ?? "").toLowerCase() !== "print") continue;
    if (String(node.status ?? "").toLowerCase() === "skipped") continue;
    const text = (node.output?.stdout ?? "").trim();
    if (!text) continue;
    const key = text.replace(/\s+/g, " ");
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ nodeId: String(node.nodeId ?? ""), text });
    if (out.length >= 8) break;
  }
  return out;
}

/** 同比特 + 同实验 fn 的最近一次（更早的）run（每个 fn 一条）。 */
function baselineOf(run: WorkflowRun | null, runs: WorkflowRun[], fns: string[]): Map<string, RunRef> {
  const result = new Map<string, RunRef>();
  if (!run || fns.length === 0) return result;
  const curTs = runTimestamp(run);
  const curQubit = qubitOf(run);
  for (const fn of fns) {
    const candidates: RunRef[] = [];
    for (const r of runs) {
      if (r.id === run.id) continue;
      if (!fnListOf(r).some((f) => experimentKey(f) === fn)) continue;
      const q = qubitOf(r);
      // 比特口径：当前 run 有比特时要求一致；当前无比特时接受任意带比特 run。
      if (curQubit && q !== curQubit) continue;
      const ts = runTimestamp(r);
      if (Number.isNaN(ts)) continue;
      if (!Number.isNaN(curTs) && ts >= curTs) continue;
      candidates.push({ id: r.id, ts, qubit: q, fn });
    }
    candidates.sort((a, b) => b.ts - a.ts);
    if (candidates.length > 0) result.set(fn, candidates[0]);
  }
  return result;
}

export default function RunConclusionPanel({ run, runs }: Props) {
  // 折叠默认值：整区默认展开；结论文字默认折叠；全量表默认折叠。
  const [open, setOpen] = useState(true);
  const [textOpen, setTextOpen] = useState(false);
  const [allMetricsOpen, setAllMetricsOpen] = useState(false);

  const notices = useMemo(() => noticesOf(run), [run]);
  const prints = useMemo(() => printsOf(run), [run]);
  const exps = useMemo(() => experimentsOf(run), [run]);
  const fns = useMemo(() => exps.map((e) => e.fn), [exps]);
  const chipRows = useMemo(() => exps.map((e) => ({ exp: e, chips: primaryChips(e) })), [exps]);
  const allRows = useMemo(() => allRowsFn(exps), [exps]);
  const baseline = useMemo(() => baselineOf(run, runs, ["iqraw", "t1", "ramsey", "xeb", "piamp"].filter((fn) => fns.includes(fn))), [run, runs, fns]);

  /** 对比指标：按同比特 + 同实验 fn 的最近一次运行。 */
  const prevMetrics = useMemo(() => {
    const map = new Map<string, { value: number; run: RunRef }>();
    baseline.forEach((ref, fn) => {
      const prevRun = runs.find((r) => r.id === ref.id) ?? null;
      if (prevRun) {
        for (const exp of experimentsOf(prevRun)) {
        if (exp.fn !== fn) continue;
        for (const m of exp.metrics) {
          const k = `${fn}:${m.key}`;
          if (!map.has(k)) map.set(k, { value: m.value, run: ref });
        }
        }
      }
    });
    return map;
  }, [baseline, runs]);

  const chipsWithDelta = useMemo(
    () =>
      chipRows.map(({ exp, chips }) => ({
        exp,
        chips: chips.map((chip) => {
          const prev = prevMetrics.get(`${exp.fn}:${chip.key}`);
          const delta = prev ? chip.value - prev.value : null;
          return { ...chip, delta, prevValue: prev?.value ?? null, prevRunId: prev?.run.id ?? null };
        }),
      })),
    [chipRows, prevMetrics]
  );

  const hasChips = chipsWithDelta.some((r) => r.chips.length > 0);
  const chipCount = chipsWithDelta.reduce((n, r) => n + r.chips.length, 0);
  const qubit = run ? qubitOf(run) : "";
  const empty = notices.length === 0 && prints.length === 0 && !hasChips;
  const runId = run?.id ?? "";
  const title = run?.workflowName || run?.workflowId || "";
  // outcome 字段在不同 run 里可能是字符串、对象或数组 —— 只把字符串直接渲染成文字
  const rawOutcome = (run as unknown as { outcome?: unknown } | null)?.outcome;
  const outcomeText =
    typeof rawOutcome === "string"
      ? rawOutcome.trim()
      : rawOutcome && typeof rawOutcome === "object"
        ? formatValue(rawOutcome)
        : "";
  const baselineCount = baseline.size;
  const hasDryrun = chipsWithDelta.some((r) => r.chips.some((c) => c.origin === "dryrun"));

  return (
    <section
      className="qm-concl"
      data-qm-concl="true"
      data-open={open ? "true" : "false"}
      data-text-open={textOpen ? "true" : "false"}
      data-metrics-open={allMetricsOpen ? "true" : "false"}
      data-chips={chipCount}
      data-baseline={baselineCount}
    >
      <button
        type="button"
        className="qm-concl-toggle"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        title={open ? "收起运行结论" : "展开运行结论（指标 chip + 文字 + 全部指标）"}
      >
        <span className="qm-concl-caret" aria-hidden="true">
          {open ? "▾" : "▸"}
        </span>
        <span className="qm-kicker">运行结论</span>
        <span className="qm-concl-summary">
          {empty
            ? "本次运行没有可展示的指标/通知"
            : `${chipCount} 项主指标 · ${notices.length + prints.length} 条输出${
                baselineCount > 0 ? " · 含同比特同实验对比" : " · 无同比特同实验基线"
              }`}
        </span>
        {runId ? <span className="qm-concl-run">{runId}</span> : null}
      </button>

      {open ? (
        <div className="qm-concl-body" data-qm-concl-body="true">
          <div className="qm-concl-head">
            <span className="qm-kicker">{title || "本次运行"}</span>
            <span className="qm-mono-note">{runId || "—"}</span>
            <span className="qm-mono-note">结束 {clock(run?.completedAt ?? run?.startedAt)}</span>
            {qubit ? (
              <span className="qm-concl-qubit" data-qm-concl-qubit="true" title="本次比特">
                比特 {qubit}
              </span>
            ) : null}
            {chipsWithDelta.filter((r) => r.chips.length > 0).length > 0 ? (
              <span className="qm-concl-exps" data-qm-concl-experiments="true">
                {chipsWithDelta.filter((r) => r.chips.length > 0).map((r) => (
                  <span className="qm-concl-exp-chip" key={r.exp.fn} data-fn={r.exp.fn}>
                    {r.exp.name}
                  </span>
                ))}
              </span>
            ) : null}
          </div>

          {/* 单条综合主指标行：每个实验 1–3 个 chip，带中文名/数值/单位/方向/差值 */}
          {hasChips ? (
            <div className="qm-concl-mainrow" data-qm-concl-mainrow="true">
              {chipsWithDelta.map(({ exp, chips }) =>
                chips.map((chip) => {
                  const dir = chip.direction === "high" ? "high" : chip.direction === "low" ? "low" : "neutral";
                  const deltaClass =
                    chip.delta === null
                      ? "none"
                      : chip.delta === 0
                        ? "flat"
                        : (dir === "high") === (chip.delta > 0)
                          ? "good"
                          : "bad";
                  return (
                    <span
                      className="qm-concl-chip"
                      key={`${exp.fn}:${chip.key}`}
                      data-experiment={exp.fn}
                      data-metric={chip.key}
                      data-direction={dir}
                      data-source={chip.source}
                      data-origin={chip.origin}
                      title={`${exp.name} · ${chip.label} · 来源 ${chip.source}${chip.prevRunId ? ` · 对比 ${chip.prevRunId}` : ""}`}
                    >
                      <span className="qm-concl-chip-name">{chip.label}</span>
                      <span className="qm-concl-chip-value">
                        {formatValue(chip.value)}
                        {chip.unit ? <span className="qm-concl-chip-unit">{chip.unit}</span> : null}
                      </span>
                      <span className="qm-concl-chip-dir" aria-hidden="true">
                        {dir === "high" ? "↑优" : dir === "low" ? "↓优" : "—"}
                      </span>
                      {chip.delta !== null ? (
                        <span className="qm-concl-chip-delta" data-delta={deltaClass}>
                          {chip.delta > 0 ? "↑" : chip.delta < 0 ? "↓" : "→"}{" "}
                          {formatValue(Math.abs(chip.delta))}
                        </span>
                      ) : null}
                      {chip.origin === "dryrun" ? (
                        <span className="qm-concl-chip-origin" title="演练值，非实测">
                          演练
                        </span>
                      ) : null}
                    </span>
                  );
                })
              )}
            </div>
          ) : (
            <p className="qm-concl-empty" data-qm-concl-no-metrics="true">
              本次无数值指标
            </p>
          )}

          {hasDryrun ? (
            <p className="qm-concl-src" data-qm-concl-dryrun="true">
              注：部分指标来源为 DRY-RUN / qiskit 演练，非实测。
            </p>
          ) : null}

          <button
            type="button"
            className="qm-concl-toggle qm-concl-sub"
            data-qm-concl-text-toggle="true"
            aria-expanded={textOpen}
            onClick={() => setTextOpen((v) => !v)}
            title={textOpen ? "收起结论文字（输出 / 通知）" : "展开结论文字（输出 / 通知）"}
          >
            <span className="qm-concl-caret" aria-hidden="true">
              {textOpen ? "▾" : "▸"}
            </span>
            <span className="qm-kicker">结论文字</span>
            <span className="qm-concl-summary">{notices.length + prints.length} 条输出</span>
          </button>

          {textOpen ? (
            <>
              {outcomeText ? (
                <p className="qm-concl-outcome" data-qm-concl-outcome="true">
                  {outcomeText}
                </p>
              ) : null}
              {notices.length > 0 ? (
                <div className="qm-concl-block" data-qm-concl-notices="true">
                  <span className="qm-kicker">通知</span>
                  <ul className="qm-concl-notice-list">
                    {notices.map((n, i) => (
                      <li key={`${n.nodeId}-${i}`} className="qm-concl-notice">
                        <span className="qm-concl-node">{n.nodeId}</span>
                        <span className="qm-concl-text">{n.text}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {prints.length > 0 ? (
                <div className="qm-concl-block" data-qm-concl-prints="true">
                  <span className="qm-kicker">结论输出</span>
                  <ul className="qm-concl-notice-list">
                    {prints.map((n, i) => (
                      <li key={`${n.nodeId}-${i}`} className="qm-concl-notice">
                        <span className="qm-concl-node">{n.nodeId}</span>
                        <span className="qm-concl-text">{n.text}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : null}

          {/* 「全部指标」次级折叠抽屉：原始全量表，保留排查能力，不再默认铺开 */}
          {allRows.length > 0 ? (
            <div className="qm-concl-block qm-concl-all" data-qm-concl-all="true">
              <button
                type="button"
                className="qm-concl-toggle qm-concl-sub"
                data-qm-concl-all-toggle="true"
                aria-expanded={allMetricsOpen}
                onClick={() => setAllMetricsOpen((v) => !v)}
                title={allMetricsOpen ? "收起全部指标" : "展开全部指标（排查用）"}
              >
                <span className="qm-concl-caret" aria-hidden="true">
                  {allMetricsOpen ? "▾" : "▸"}
                </span>
                <span className="qm-kicker">全部指标</span>
                <span className="qm-concl-summary">{allRows.length} 项原始指标（排查用）</span>
              </button>
              {allMetricsOpen ? (
                <>
                  <table className="qm-concl-table" data-qm-concl-table="true">
                    <thead>
                      <tr>
                        <th scope="col">指标</th>
                        <th scope="col">实验</th>
                        <th scope="col">本次</th>
                        <th scope="col">来源</th>
                      </tr>
                    </thead>
                    <tbody>
                      {allRows.map((row) => (
                        <tr key={`${row.exp}:${row.key}`} data-metric={row.key}>
                          <th scope="row" title={row.key}>
                            {row.label}
                          </th>
                          <td className="qm-concl-prev">{row.exp}</td>
                          <td className="qm-concl-cur">{formatValue(row.value)}</td>
                          <td className="qm-concl-prev">
                            {row.origin === "dryrun" ? "演练" : "实测"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {baselineCount > 0 ? (
                    <p className="qm-concl-src" data-qm-concl-prev="true">
                      对比基线：同比特 + 同实验 fn 的最近一次运行 ·{" "}
                      {Array.from(baseline.values())
                        .map((ref) => `${ref.fn}→${ref.id} (${clock(ref.ts)})`)
                        .join(" · ")}
                    </p>
                  ) : (
                    <p className="qm-concl-src" data-qm-concl-prev="none">
                      没有同比特 + 同实验 fn 的基线运行，本次不做对比。
                    </p>
                  )}
                </>
              ) : null}
            </div>
          ) : null}

          {empty ? (
            <p className="qm-concl-empty" data-qm-concl-empty="true">
              本次运行没有可展示的指标/通知
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

/** 别名导出，避免与 state 变量名冲突。 */
const allRowsFn = allRows;
