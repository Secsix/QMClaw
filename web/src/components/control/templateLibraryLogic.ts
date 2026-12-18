/**
 * 模板库面板的纯逻辑（无 React、无副作用），便于单测与复用。
 *
 * 覆盖：catalog → 统一条目模型 → 三档筛选（fn / edge / 状态）+ 原有筛选
 *       判据指标关联（只做「指标正文提及该 fn」的文本级关联，不推断阈值）
 */

export type Rec = Record<string, unknown>;
export type EntryKind = "sequence" | "step";

export interface TemplateV2 {
  id: string;
  name?: string;
  edge: string;
  action?: { fn?: string; params?: Rec };
  fn?: string;
  params?: Rec;
  scope?: string;
  status?: string;
  source?: string;
  success_rate?: number | null;
  prior_success_rate?: number | null;
  observed?: { success?: number; failure?: number };
  effect_stats?: {
    success_count?: number;
    failure_count?: number;
    last_success_at?: string | number | null;
    last_failure_at?: string | number | null;
  };
  applicability?: { chip?: string | null; qubits?: string[]; scope?: string | null };
  preconditions?: Rec;
  param_defaults?: Rec;
  param_ranges?: Rec;
  history?: Rec[];
  schema_version?: number;
  [k: string]: unknown;
}

export interface CatalogItem {
  kind?: string;
  id?: string;
  name?: string;
  source?: string;
  path?: string | null;
  description?: string | null;
  tags?: string[];
  error?: string | null;
  stats?: Rec;
  updated_at?: number | null;
  applicability?: { chip?: string | null; qubits?: string[]; scope?: string | null };
  params?: Rec;
  /* step 专有 */
  fingerprint?: string;
  edge?: string;
  action?: { fn?: string; params?: Rec };
  scope?: string;
  preconditions?: Rec;
  param_defaults?: Rec;
  param_ranges?: Rec;
  prior_success_rate?: number | null;
  observed?: Rec;
  effect_stats?: Rec;
  success_rate?: number | null;
  status?: string;
  [k: string]: unknown;
}

export interface Entry {
  key: string;
  kind: EntryKind;
  item: CatalogItem;
  rt: TemplateV2 | null;
}

export interface EntryFilters {
  fn?: string;
  edge?: string;
  status?: string;
  qubit?: string;
  scope?: string;
  minRate?: number | null;
  sortBy?: "rate" | "uses" | "recent" | "name";
}

export function asRec(v: unknown): Rec {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {};
}

export function asStr(v: unknown): string {
  if (typeof v === "string") return v;
  if (v === null || v === undefined) return "";
  return String(v);
}

export function asNum(v: unknown): number | null {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN;
  return Number.isFinite(n) ? n : null;
}

export function fmtRate(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

export function fmtJson(v: unknown): string {
  if (v === null || v === undefined) return "—";
  try {
    const s = JSON.stringify(v);
    return s === undefined ? "—" : s;
  } catch {
    return "—";
  }
}

export function shortTime(v: unknown): string {
  if (typeof v === "number" && Number.isFinite(v)) return fmtEpoch(v);
  const s = asStr(v);
  if (!s) return "—";
  if (/^\d+(\.\d+)?$/.test(s)) return fmtEpoch(Number(s));
  return s.replace("T", " ").slice(0, 19);
}

/** epoch 秒 → 本地时间字符串（catalog 的 updated_at / effect_stats 是 epoch 秒）。 */
export function fmtEpoch(v: unknown): string {
  const n = asNum(v);
  if (n === null) return "—";
  const d = new Date(n * 1000);
  if (Number.isNaN(d.getTime())) return "—";
  const p = (x: number) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

export function unique(list: string[]): string[] {
  return Array.from(new Set(list.filter(Boolean)));
}

/** 判据条目里除参考值以外的文本 —— 用来判断某个 fn 是否与该指标相关。 */
export function metricSearchText(metric: Rec): string {
  const { reference_values: _rv, ...rest } = metric;
  try {
    return JSON.stringify(rest).toLowerCase();
  } catch {
    return "";
  }
}

/**
 * 该指标是否与给定 fn 相关：指标正文出现完整 fn，或出现 fn 尾名（去 sq./cz. 前缀）。
 * 只做「文本提及」级别的关联，不对阈值做任何推断。
 */
export function metricMatchesFn(metric: Rec, fn: string): boolean {
  const f = fn.trim().toLowerCase();
  if (!f) return false;
  const hay = metricSearchText(metric);
  if (!hay) return false;
  if (hay.includes(f)) return true;
  const tail = f.replace(/^(sq|cz)\./, "");
  if (tail.length >= 3 && new RegExp(`\\b${tail.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`).test(hay)) return true;
  return false;
}

/** catalog items + 运行期实例 → 统一条目。 */
export function buildEntries(items: CatalogItem[], runtime: TemplateV2[]): Entry[] {
  return items.map((item) => {
    const kind: EntryKind = item.kind === "sequence" ? "sequence" : "step";
    const id = asStr(item.id) || asStr(item.name) || "(无 id)";
    const rt = kind === "step" ? runtime.find((x) => x.id === id) ?? null : null;
    return { key: `${kind}:${id}`, kind, item, rt };
  });
}

/** 条目涉及的 fn 列表：step 取 action.fn；sequence 取 .qwf IR pipeline 里出现过的 fn。 */
export function fnsOf(entry: Entry, pipeline: Rec[] = []): string[] {
  if (entry.kind === "step") {
    const fn = asStr(entry.item.action?.fn ?? entry.item.name);
    return fn ? [fn] : [];
  }
  return unique(pipeline.map((s) => asStr(asRec(s).fn)).filter(Boolean));
}

export function edgeOf(entry: Entry): string {
  return entry.kind === "step" ? asStr(entry.item.edge) : "";
}

export function statusOf(entry: Entry): string {
  if (entry.kind === "sequence") return "序列模板";
  return asStr(entry.item.status) || "normal";
}

export function qubitsOf(entry: Entry): string[] {
  const q = asRec(entry.item.applicability).qubits;
  return Array.isArray(q) && q.length ? q.map(asStr) : [];
}

export function scopeOf(entry: Entry): string {
  const a = asRec(entry.item.applicability);
  return asStr(a.scope ?? entry.item.scope) || "";
}

export function chipOf(entry: Entry): string {
  return asStr(asRec(entry.item.applicability).chip);
}

export function successRateOf(entry: Entry): number | null {
  if (entry.kind === "sequence") return null;
  const rt = entry.rt;
  return asNum(rt?.success_rate ?? entry.item.success_rate ?? asRec(rt?.observed).success);
}

export function usesOf(entry: Entry): number {
  if (entry.kind === "sequence") return 0;
  const e = asRec(entry.rt?.effect_stats ?? entry.item.effect_stats);
  const o = asRec(entry.rt?.observed ?? entry.item.observed);
  return (asNum(e.success_count) ?? asNum(o.success) ?? 0) + (asNum(e.failure_count) ?? asNum(o.failure) ?? 0);
}

export function lastSuccessOf(entry: Entry): string {
  if (entry.kind === "sequence") return "";
  const e = asRec(entry.rt?.effect_stats ?? entry.item.effect_stats);
  if (e.last_success_at) return shortTime(e.last_success_at);
  const hist = Array.isArray(entry.rt?.history) ? entry.rt?.history ?? [] : [];
  const hit = [...hist].reverse().find((h) => asRec(h).success === true);
  return hit ? shortTime(asRec(hit).created_at) : "—";
}

export function priorRateOf(entry: Entry): number | null {
  return asNum(entry.rt?.prior_success_rate ?? entry.item.prior_success_rate);
}

export function successCountOf(entry: Entry): number {
  const e = asRec(entry.rt?.effect_stats ?? entry.item.effect_stats);
  const o = asRec(entry.rt?.observed ?? entry.item.observed);
  return asNum(e.success_count) ?? asNum(o.success) ?? 0;
}

export function failureCountOf(entry: Entry): number {
  const e = asRec(entry.rt?.effect_stats ?? entry.item.effect_stats);
  const o = asRec(entry.rt?.observed ?? entry.item.observed);
  return asNum(e.failure_count) ?? asNum(o.failure) ?? 0;
}

/** 筛选选项：fn / edge / 状态 / 比特 / scope。 */
export function filterOptions(entries: Entry[], pipelineFor: (id: string) => Rec[]) {
  const fns: string[] = [];
  const edges: string[] = [];
  const statuses: string[] = [];
  const qubits: string[] = [];
  const scopes: string[] = [];
  entries.forEach((e) => {
    fns.push(...fnsOf(e, e.kind === "sequence" ? pipelineFor(asStr(e.item.id)) : []));
    edges.push(edgeOf(e));
    statuses.push(statusOf(e));
    qubits.push(...qubitsOf(e));
    const s = scopeOf(e);
    if (s) scopes.push(s);
  });
  return {
    fn: unique(fns).sort(),
    edge: unique(edges).sort(),
    status: unique(statuses).sort(),
    qubit: unique(qubits).sort(),
    scope: unique(scopes).sort(),
  };
}

/** 三档筛选（fn / edge / 状态）+ 原有筛选（比特 / scope / 成功率）+ 排序。 */
export function filterEntries(
  entries: Entry[],
  filters: EntryFilters,
  pipelineFor: (id: string) => Rec[] = () => []
): Entry[] {
  const threshold = typeof filters.minRate === "number" && Number.isFinite(filters.minRate) ? filters.minRate : null;
  const list = entries.filter((e) => {
    if (filters.fn && filters.fn !== "all") {
      const fns = fnsOf(e, e.kind === "sequence" ? pipelineFor(asStr(e.item.id)) : []);
      if (!fns.includes(filters.fn)) return false;
    }
    if (filters.edge && filters.edge !== "all" && edgeOf(e) !== filters.edge) return false;
    if (filters.status && filters.status !== "all" && statusOf(e) !== filters.status) return false;
    if (filters.qubit && filters.qubit !== "all" && !qubitsOf(e).includes(filters.qubit)) return false;
    if (filters.scope && filters.scope !== "all" && scopeOf(e) !== filters.scope) return false;
    if (threshold !== null) {
      const r = successRateOf(e);
      if (r === null || r < threshold) return false;
    }
    return true;
  });
  const sortBy = filters.sortBy ?? "rate";
  list.sort((a, b) => {
    if (sortBy === "name") return a.key.localeCompare(b.key);
    if (sortBy === "uses") return usesOf(b) - usesOf(a);
    if (sortBy === "recent") return lastSuccessOf(b).localeCompare(lastSuccessOf(a));
    return (successRateOf(b) ?? -1) - (successRateOf(a) ?? -1);
  });
  return list;
}

export interface RelatedMetric {
  key: string;
  metric: Rec;
}

export interface RelatedCriteria {
  available: boolean;
  list: RelatedMetric[];
  gates: Rec | null;
  version: string;
  updated: string;
}

/**
 * 从判据响应里挑出与给定 fn 相关的指标条目。
 * 只读响应里的阈值本身；响应不可用时 available=false，前端显示「阈值未提供」。
 */
export function relatedCriteria(body: Rec | null, fns: string[]): RelatedCriteria {
  if (!body) return { available: false, list: [], gates: null, version: "", updated: "" };
  const metrics = asRec(body.metrics);
  const list: RelatedMetric[] = Object.keys(metrics)
    .map((key) => ({ key, metric: asRec(metrics[key]) }))
    .filter((m) => fns.some((fn) => metricMatchesFn(m.metric, fn)));
  const gates = asRec(asRec(body.calibration_gates).thresholds);
  return {
    available: true,
    list,
    gates: Object.keys(gates).length ? gates : null,
    version: asStr(body.version),
    updated: asStr(body.updated),
  };
}
