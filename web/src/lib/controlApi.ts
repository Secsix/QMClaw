/**
 * /control 插件页专用 API 客户端。
 *
 * 为什么不复用 `src/lib/api.ts`：那个文件是 2000+ 行的工作台客户端，
 * 插件页只用到其中很少的几个只读端点；单开一个模块让插件页的依赖面保持最小，
 * 也不必动工作台的老代码。
 *
 * 全部端点都是**只读**的：
 *   GET  /api/quantum/qubit/state-table  比特状态机全表（状态/说明/下一步/证据来源）
 *   GET  /api/quantum/qubits              当前 session 的比特列表
 *   POST /api/quantum/qubit/state         单个比特的实测状态（读执行台账，不碰硬件）
 *   GET  /api/quantum/jobs                微服务作业列表（不含 result 明细）
 *   GET  /jobs                            老队列作业列表（含 stdout / plotPath）
 *   GET  /api/workflow-runs               工作流运行记录（含节点状态）
 *   GET  /api/workflow-runs/:runId        单条运行记录详情
 *   GET  /api/workflows/:id               工作流存档（含 canvas 拓扑）
 *   POST /api/quantum/qubit/registry      只读：某比特的完整 registry 树
 *   GET  /api/lqcs/data/sessions|datasets 历史 DataVault hdf5 数据集（无 LabRAD 依赖）
 */

export const CONTROL_API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002";

async function getJson<T = any>(path: string): Promise<T> {
  const res = await fetch(`${CONTROL_API_BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path} → HTTP ${res.status}`);
  return res.json();
}

async function postJson<T = any>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${CONTROL_API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`${path} → HTTP ${res.status}`);
  return res.json();
}

// ── 类型 ────────────────────────────────────────────────────────────────────

export interface EvidenceSource {
  produced_by?: string[];
  note?: string;
}

/** 边上登记的动作（`config/state_machine.json` 的 `edges[].action`）。 */
export interface EdgeAction {
  fn?: string;
  alternatives?: string[];
  params_hint?: Record<string, string>;
}

/**
 * 状态机的一条边（三类边，设计稿 §5）：
 *   - `forward` 前向：推进状态；
 *   - `self`    自环：同态重测（重扫 / 重扫脉幅 / 重定位），有 `max_attempts` 上限；
 *   - `back`    回退：证据失效时退回去重做。
 */
export interface StateMachineEdge {
  id: string;
  kind?: "forward" | "self" | "back" | string;
  from?: string;
  to?: string;
  action?: EdgeAction;
  requires?: string[];
  max_attempts?: number;
  guard?: { evidence?: string[]; ttl_s?: number | null };
  note?: string;
  semantic?: string;
  trigger?: string;
}

/** 一道闸门（GATE-PRE / GATE-VER / GATE-TTL）的配置。 */
export interface GateConfig {
  id?: string;
  description?: string;
  on_violation?: string;
  on_version_mismatch?: string;
  recovery?: string;
  note?: string;
  report?: string[];
}

export interface QubitStateTable {
  success?: boolean;
  states: string[];
  descriptions: Record<string, string>;
  next_action: Record<string, string>;
  evidence_sources: Record<string, EvidenceSource>;
  missing_by_state: Record<string, string[]>;
  // --- 状态机结构（P0/P1 起由 state_table_extended 提供）---
  edges?: StateMachineEdge[];
  gates?: Record<string, GateConfig>;
  state_version?: string;
  state_ttl?: Record<string, number | null>;
}

/** 状态时效结论（`record_validity` 的返回）。 */
export interface StateValidity {
  valid?: boolean;
  expired?: boolean;
  expires_at?: number | null;
  reason?: string;
}

export interface MissingEvidence {
  key: string;
  produced_by?: string[];
  note?: string;
}

/**
 * `POST /qubit/state` 的实际返回形状（实测自 services/common/qubit_state.py）：
 *
 * {
 *   "success": true,
 *   "name": "q0",
 *   "state": {                       // ← 派生结果，是个**对象**，不是字符串
 *     "state": "unknown",
 *     "state_index": 0,
 *     "description": "…",
 *     "reasons": [],
 *     "missing": ["freq_locked"],
 *     "missing_detail": [{ key, produced_by, note }],
 *     "next_action": "…",
 *     "metrics": {},
 *     "criteria_version": "1.0.0"
 *   },
 *   "evidence": {},
 *   "evidence_sources": {},
 *   "conflicts": [],
 *   "records": { "considered": 0, "ignored": 27, "ignored_runs": [...], "limit": 200 },
 *   "plan": { "state": "unknown", "missing": [{ key, produced_by, note }], "next_action": "…" }
 * }
 */
export interface QubitStateDetail {
  state: string;
  state_index?: number;
  description?: string;
  reasons?: string[];
  missing?: string[];
  missing_detail?: MissingEvidence[];
  next_action?: string;
  metrics?: Record<string, unknown>;
  criteria_version?: string;
}

/**
 * `POST /api/quantum/qubit/registry` 的返回（真源在 quantum_service:3003）。
 * registry 是 dict，值可能是 str / 数字 / 嵌套 dict / `<unreadable:...>`。
 * 只读快照：本对象在前端仅作副本展示与本地编辑预览，不写回真机。
 */
export interface QubitRegistryResponse {
  name?: string;
  /** 后端给的是分段数组（如 ["", "LQHL", "test", "20251103_LD_SQ"]），兼容历史字符串 */
  session_path?: string | string[];
  source?: string;
  registry?: Record<string, unknown>;
  /** 降级 / Not connected / 读失败时返回 */
  error?: string;
  fallback_message?: string;
}

export interface QubitState {
  success?: boolean;
  name: string;
  state?: QubitStateDetail;
  evidence?: Record<string, unknown>;
  evidence_sources?: Record<string, unknown>;
  conflicts?: unknown[];
  records?: {
    considered?: number;
    ignored?: number;
    ignored_runs?: string[];
    limit?: number;
  };
  plan?: {
    state?: string;
    missing?: MissingEvidence[];
    next_action?: string;
  };
  // --- 以下为 P0/P1 增补（`/qubit/state` 只增不改）---
  state_version?: string;
  /** 该状态的过期时间戳（秒，epoch）；null = 永不过期（unknown）。 */
  expires_at?: number | null;
  valid?: boolean;
  validity?: StateValidity;
  /** A(s)：当前态下允许的全部转移边（前向 + 自环 + 回退）。 */
  edges?: StateMachineEdge[];
  record?: Record<string, unknown>;
  /**
   * 演练证据（manual evidence，BACKLOG O8）。
   * 演示脚本写进 data/state_ledger/evidence.json 的证据；真实台账证据优先，
   * 这里只列「补进来的那些」，前端必须标注来源，不能当成实测。
   */
  drill_evidence?: DrillEvidence;
}

/** 一条演练证据的来源信息（后端 evidence_sources 里对应的那一条）。 */
export interface DrillEvidenceEntry {
  source?: string;
  run_id?: string | null;
  note?: string;
  created_at?: number | null;
  expires_at?: number | null;
  qubit?: string;
}

export interface DrillEvidence {
  count?: number;
  keys?: string[];
  entries?: Record<string, DrillEvidenceEntry>;
}

/** `POST /qubit/evidence` 的返回（写入时带 written，读取时带 entries）。 */
export interface DrillEvidenceResponse {
  success?: boolean;
  name?: string;
  count?: number;
  entries?: Array<{
    key?: string;
    value?: unknown;
    source?: string;
    run_id?: string | null;
    note?: string;
    created_at?: number | null;
    expires_at?: number | null;
    active?: boolean;
  }>;
  written?: Array<Record<string, unknown>>;
  summary?: Record<string, unknown>;
  path?: string;
}

export interface QuantumJob {
  job_id?: string;
  task_id?: string;
  run_id?: string;
  status?: string;
  created_at?: number;
  started_at?: number;
  finished_at?: number;
  error?: string;
  abandoned?: boolean;
  code?: string;
  timeout?: number;
}

export interface LegacyJob {
  id: string;
  status?: string;
  stdout?: string;
  stderr?: string;
  error?: string;
  submittedAt?: string | number;
  completedAt?: string | number;
  plotPath?: string;
  qubit?: string;
  experiment?: string;
}

export interface RunNode {
  nodeId: string;
  nodeType: string;
  status: string;
  startedAt?: string;
  completedAt?: string;
  duration?: number | null;
  input?: { config?: Record<string, unknown>; resolvedContext?: Record<string, unknown> };
  output?: {
    stdout?: string;
    stderr?: string;
    error?: string;
    metrics?: unknown;
    plotPath?: string;
  };
}

export interface WorkflowRun {
  id: string;
  workflowId: string;
  workflowName: string;
  status: string;
  startedAt?: string;
  completedAt?: string;
  totalDuration?: number;
  context?: Record<string, unknown>;
  nodes?: RunNode[];
  /** RunRecord 里记的 QWF 原文（真机编排器写的运行常常为空/null，要降级到 ir/statements）。 */
  source?: string | null;
  /** 结构化语句（source 缺失时的代码形态降级）。 */
  statements?: unknown;
  /** IR（再降级）。 */
  ir?: unknown;
  dryRun?: boolean;
  backend?: string;
  outcome?: string;
}

export interface CanvasNode {
  id: string;
  type: string;
  position?: { x: number; y: number };
  label?: string;
  config?: Record<string, unknown>;
  dsl?: { op?: string; as?: string; stmt?: string };
  depends?: string[];
}

export interface CanvasEdge {
  id: string;
  source: string;
  target: string;
  data?: { type?: string };
}

export interface WorkflowCanvas {
  nodes: CanvasNode[];
  edges: CanvasEdge[];
}

/**
 * 已保存的工作流条目（GET /api/workflows）。
 * 注意：`id` 才是能取到 canvas 的键；`workflowId` 是 DSL 侧的标识，
 * 而运行记录里的 workflowId 往往是一次性临时 id，两者不一定相等。
 */
export interface SavedWorkflow {
  id: string;
  workflowId?: string;
  name?: string;
  title?: string;
  nodeCount?: number;
}

// ── scope 摘要（状态图配置化 P1：一个芯片启用哪几张状态图）──────────────────

/**
 * 后端 `GET /api/quantum/qubit/scopes` 的一行。
 * `enabled` 决定"要不要画这张图"，`reason` / `source` 说明为什么——
 * 状态图会随芯片调控难点变化（可调比特才有 tunable，需要 DRAG 才有 pulse），
 * 所以前端不硬编码有哪几张图，只照着后端启用的画。
 */
export interface ScopeSummary {
  scope: string;
  label?: string;
  enabled: boolean;
  reason?: string;
  /** structure = 结构表默认；capabilities = 能力标签推导；override = 人工覆盖 */
  source?: string;
  enabled_by?: string[];
  missing?: string[];
  engine?: string;
  prerequisite?: { scope?: string; state?: string };
  states?: string[];
  edge_count?: number;
}

export interface ScopesResponse {
  success?: boolean;
  structure_version?: string;
  chip?: string;
  capabilities?: Record<string, boolean> | string[];
  capabilities_source?: string;
  scopes?: ScopeSummary[];
}

// ── 双比特（pair）状态 ─────────────────────────────────────────────────────

/** pair 状态表与单比特表同形（states / descriptions / next_action / evidence_sources）。 */
export type PairStateTable = QubitStateTable;

export interface PairPrerequisite {
  required_state?: string;
  required_state_index?: number;
  satisfied?: boolean;
  reason?: string;
  shortfall?: string[];
  per_qubit?: Array<{ qubit: string; state?: string; state_index?: number; ok?: boolean }>;
}

/**
 * pair 状态里的状态体。
 *
 * 后端 `state` 是一个对象（`state` / `state_index` / `description` / `next_action` /
 * `reasons` / `missing` / `metrics`），不是字符串；早期前端按字符串读，
 * 所以状态图一直不亮。
 */
export interface PairStateDetail extends QubitStateDetail {
  /** 两个比特是否都到了前置态（后端 state 体里的 `ready`）。 */
  ready?: boolean;
  /** 前置条件明细（后端在 state 体和顶层各放一份）。 */
  prerequisites?: PairPrerequisite;
}

/** pair 状态（`/api/quantum/qubit/pair/state` 的返回）。 */
export interface PairState extends QubitState {
  state?: PairStateDetail;
  /** 这一对的合成名字（`q0+q1`），与 `name` 同值。 */
  pair?: string;
  qubits?: string[];
  coupler?: string | null;
  prerequisites?: PairPrerequisite;
  qubit_states?: Array<{ qubit: string; state?: string; description?: string }>;
  drill_evidence?: DrillEvidence;
  execution?: Record<string, unknown>;
  error?: string;
}

// ── 控制台演示（单比特 → CZ）──────────────────────────────────────────────

export interface DemoStage {
  index?: number;
  scope?: "qubit" | "pair";
  title?: string;
  qubits?: string[];
  coupler?: string;
  probe?: string | null;
  evidence_key?: string | null;
  target_state?: string;
  status?: "pending" | "running" | "done" | "failed" | "skipped";
  evidence?: Record<string, unknown>;
  evidence_source?: string;
  notes?: string[];
  error?: string;
  workflow_id?: string | null;
  run_status?: string | null;
  /** 本阶段产出的图像路径（相对 /plots/… 或绝对路径），模拟数据。 */
  plot_path?: string | null;
  /** 本阶段全部图像（复合剧本每段有多个实验，每张图一个节点）。 */
  plot_paths?: string[];
  /** 本阶段实跑拿到的数值指标（qiskit 模拟，不是台账实测）。 */
  metrics?: Record<string, number>;
  /** 本阶段 workfow 的节点执行摘要（`experiment×2／contrast×2／…`）。 */
  node_digest?: string | null;
  /**
   * 这一次 workflow 运行的失败原文（基线 error）。
   *
   * 只写"运行未走完（failed）"看不出原因 —— 2026-12-01 演示里前两个节点就
   * 失败、后面全 skip，报告里却没有一句报错，得把基线 error 带上来。
   */
  run_error?: string | null;
  /**
   * 本阶段跑完后的状态快照（比特状态 + pair 状态）。
   *
   * 有了它，状态图才是"看着一步步走"的，而不是最后才动一次。
   */
  state_after?: {
    qubits?: Record<string, { state?: string; ok?: boolean; error?: string }>;
    pair?: { state?: string; ok?: boolean; prerequisites?: PairPrerequisite; error?: string };
    error?: string;
  };
  /** 本次运行换算不出 wanted_evidence 的键（缺就是缺，不补值）。 */
  evidence_missing?: string[];
  /** 本阶段降级（缺证据键 / 指标没出来）。 */
  degraded?: boolean;
  /** dryRun 流程图的合成指标（只作流程图/运行记录，不作状态机证据）。 */
  workflow_metrics?: Record<string, number>;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface DemoJob {
  job_id: string;
  status?: "running" | "completed" | "completed_with_errors";
  created_at?: string;
  updated_at?: string;
  params?: {
    qubits?: string[];
    coupler?: string;
    mode?: string;
    stages?: string;
    ttl_s?: number;
    /** 演练前是否清空演练证据通道（默认 true；只清演练通道，不碰台账）。 */
    reset_before_run?: boolean;
  };
  plan_labels?: string[];
  stages?: DemoStage[];
  failed_stages?: number;
  states?: {
    qubits?: Record<string, { state?: string; ok?: boolean; error?: string }>;
    pair?: { state?: string; ok?: boolean; prerequisites?: PairPrerequisite; error?: string };
  };
  report_path?: string | null;
}

export interface DemoScenarioStart {
  success?: boolean;
  job_id?: string;
  status?: string;
  stages?: number;
  params?: Record<string, unknown>;
  plan_labels?: string[];
  error?: string;
}

// ── 端点 ────────────────────────────────────────────────────────────────────

export const controlApi = {
  /** 状态图清单（含每张图是否启用、启用依据）。 */
  scopes: () => getJson<ScopesResponse>("/api/quantum/qubit/scopes"),

  /** 某张状态图的全表；不传 scope 就是单比特六态（老行为不变）。 */
  stateTable: (scope?: string) =>
    getJson<QubitStateTable>(
      scope && scope !== "qubit"
        ? `/api/quantum/qubit/state-table?scope=${encodeURIComponent(scope)}`
        : "/api/quantum/qubit/state-table"
    ),

  /**
   * 后端返回的是对象数组（{ name, f10, fread, bias_z } …），
   * 这里统一收敛成比特名字数组，方便下拉框直接使用。
   */
  qubits: async () => {
    const res = await getJson<{
      qubits?: Array<string | { name?: string }>;
      count?: number;
      source?: string;
    }>("/api/quantum/qubits");
    const names = (res?.qubits ?? [])
      .map((q) => (typeof q === "string" ? q : (q?.name ?? "")))
      .filter((n) => !!n);
    return {
      qubits: names,
      count: res?.count ?? names.length,
      source: res?.source,
    };
  },

  qubitState: (name: string, scope?: string) =>
    postJson<QubitState>(
      "/api/quantum/qubit/state",
      scope && scope !== "qubit" ? { name, scope } : { name }
    ),

  /**
   * 只读：某比特的完整 registry 树（quantum_service 的 /qubit/registry）。
   * 返回 {name, session_path, registry, source} 或 {error}。
   * 注意：这是真机 registry 的快照副本；前端编辑只做本地预览，绝不写回。
   */
  qubitRegistry: (name: string) =>
    postJson<QubitRegistryResponse>("/api/quantum/qubit/registry", { name }),

  quantumJobs: () => getJson<{ jobs?: QuantumJob[] }>("/api/quantum/jobs"),

  legacyJobs: () => getJson<LegacyJob[]>("/jobs"),

  workflowRuns: () =>
    getJson<{ runs?: WorkflowRun[]; count?: number; error?: string }>("/api/workflow-runs"),

  /** 单条运行记录详情（含完整 node 摘要）。 */
  workflowRunDetail: (runId: string) =>
    getJson<WorkflowRun | { error?: string }>(
      `/api/workflow-runs/${encodeURIComponent(runId)}`
    ),

  workflowCanvas: (id: string) =>
    getJson<{ ok?: boolean; id?: string; name?: string; canvas?: WorkflowCanvas }>(
      `/api/workflows/${encodeURIComponent(id)}`
    ),

  /**
   * 已保存的工作流列表。
   * 运行记录里的 workflowId 常常是一次性临时 id，取不到 canvas；
   * 需要用这份列表把它映射到已保存工作流的 id（只有 id 能取到 canvas）。
   */
  workflows: () =>
    getJson<{ ok?: boolean; workflows?: SavedWorkflow[] }>("/api/workflows"),

  // ── 历史 DataVault 数据集（lqcs_gateway :3013，无 LabRAD 依赖）───────────

  /** 历史数据根下的用户列表；传 user 则列该 user 下的 sample。 */
  lqcsDataSessions: (user?: string) =>
    getJson<{
      ok?: boolean;
      root?: string;
      users?: string[];
      user?: string;
      samples?: string[];
      error?: string;
      available?: boolean;
    }>(`/api/lqcs/data/sessions${user ? `?user=${encodeURIComponent(user)}` : ""}`),

  /** 某 session 路径下的子分组与 hdf5 数据集（含 size / mtime）。 */
  lqcsDataDatasets: (p: string) =>
    getJson<{
      ok?: boolean;
      path?: string;
      groups?: string[];
      datasets?: Array<{ id: string; name: string; size?: number; mtime?: number }>;
      session_info?: Record<string, Record<string, string>>;
      error?: string;
      available?: boolean;
    }>(`/api/lqcs/data/datasets?path=${encodeURIComponent(p)}`),

  /**
   * 静态图 URL。Express 把 web/public/plots 挂在 `/plots` 下，
   * 而后端产出的 plotPath 形如 `/plots/xxx.png`（也可能只是文件名）。
   * 语义与 lib/api.ts 的 normalizePlotUrl 保持一致。
   */
  /**
   * 演练证据（manual evidence）：演示脚本写，前端只读 + 展示来源。
   * 传 name 只读/清该比特；不传则清全表（reset）。
   */
  drillEvidence: (name: string) =>
    postJson<DrillEvidenceResponse>("/api/quantum/qubit/evidence", { name }),

  setDrillEvidence: (payload: {
    name: string;
    entries: Record<string, unknown>;
    source?: string;
    ttl_s?: number;
    note?: string;
    run_id?: string;
  }) =>
    postJson<DrillEvidenceResponse>("/api/quantum/qubit/evidence", payload),

  resetDrillEvidence: (name?: string) =>
    postJson<DrillEvidenceResponse>(
      "/api/quantum/qubit/evidence/reset",
      name ? { name } : {}
    ),

  plotUrl: (path: string) => {
    if (!path) return "";
    if (path.startsWith("http") || path.startsWith("data:")) return path;
    if (path.startsWith("/")) return `${CONTROL_API_BASE}${path}`;
    return `${CONTROL_API_BASE}/plots/${path}`;
  },

  // ── 双比特（pair）───────────────────────────────────────────────────────

  /** 双比特状态表（pair 六态：pair_ready → … → gate_verified）。 */
  pairStateTable: () =>
    getJson<PairStateTable>("/api/quantum/qubit/pair/state-table"),

  /** 双比特当前状态 + 前置条件 + 证据。 */
  pairState: (qubits: string[]) =>
    postJson<PairState>("/api/quantum/qubit/pair/state", { qubits }),

  /** 双比特下一步动作建议（state machine 的路由）。 */
  pairRoute: (qubits: string[]) =>
    postJson<{ success?: boolean; route?: Record<string, unknown>; error?: string }>(
      "/api/quantum/qubit/pair/route",
      { qubits }
    ),

  // ── 控制台演示（单比特 → CZ）───────────────────────────────────────────

  /** 起一个演示作业（后台跑，立刻返回 job_id）。 */
  demoScenario: (payload: {
    qubits?: string[];
    qubit?: string;
    coupler?: string;
    mode?: "run" | "script";
    stages?: "all" | "single" | "cz";
    /** 演练前重置演练证据（默认 true）：让状态图从 unknown 重新演一遍。 */
    reset_before_run?: boolean;
  }) => postJson<DemoScenarioStart>("/api/quantum/demo/scenario", payload),

  /** 读演示作业进度（不传 job_id 就取最近一个）。 */
  demoScenarioStatus: (jobId?: string) =>
    getJson<{ success?: boolean; job?: DemoJob | null; jobs?: unknown[]; error?: string }>(
      jobId
        ? `/api/quantum/demo/scenario/status?job_id=${encodeURIComponent(jobId)}`
        : "/api/quantum/demo/scenario/status"
    ),

  // ── 真机单比特全流程调控（编排器 real_tuneup_runner.py）────────────────

  /** 起一个真机/软件验证的全流程调控作业（后台串行跑）。 */
  tuneupStart: (payload: {
    qubit?: string;
    stages?: string;
    dry_run?: boolean;
    stage_timeout?: number;
  }) =>
    postJson<{
      success?: boolean;
      job_id?: string;
      status?: string;
      steps?: number;
      params?: Record<string, unknown>;
      stage_titles?: string[];
      error?: string;
    }>("/api/quantum/tuneup/start", payload),

  /** 读全流程调控作业进度（不传 job_id 取最近一个）。 */
  tuneupStatus: (jobId?: string) =>
    postJson<{ success?: boolean; job?: Record<string, any> | null; jobs?: unknown[]; error?: string }>(
      "/api/quantum/tuneup/status",
      jobId ? { job_id: jobId } : {}
    ),
};
