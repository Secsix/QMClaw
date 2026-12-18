/**
 * 自动抽取的接口契约（由 controlApi.ts 抽取，勿手改）
 * 用途：「最小重建包」的前后端字段契约基线
 * 生成方式：只保留类型声明与客户端方法签名，运行时实现（fetch/axios/函数体）已剔除
 */

export interface EvidenceSource {
  produced_by?: string[];
  note?: string;
}

export interface EdgeAction {
  fn?: string;
  alternatives?: string[];
  params_hint?: Record<string, string>;
}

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

export interface QubitRegistryResponse {
  name?: string;
  /** 后端给的是分段数组（如 ["", "<LAB_ID>", "test", "<SESSION_ID>"]），兼容历史字符串 */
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

export interface SavedWorkflow {
  id: string;
  workflowId?: string;
  name?: string;
  title?: string;
  nodeCount?: number;
}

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

export type PairStateTable = QubitStateTable;

export interface PairPrerequisite {
  required_state?: string;
  required_state_index?: number;
  satisfied?: boolean;
  reason?: string;
  shortfall?: string[];
  per_qubit?: Array<{ qubit: string; state?: string; state_index?: number; ok?: boolean }>;
}

export interface PairStateDetail extends QubitStateDetail {
  /** 两个比特是否都到了前置态（后端 state 体里的 `ready`）。 */
  ready?: boolean;
  /** 前置条件明细（后端在 state 体和顶层各放一份）。 */
  prerequisites?: PairPrerequisite;
}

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

/* ── 客户端方法签名契约 ─────────────────────────────────────────── */

export type ControlApiClientContract = {
  scopes: () => Promise<ScopesResponse>;
  stateTable: (scope?: string) => Promise<QubitStateTable>;
  qubits: () => Promise<unknown>;
  qubitState: (name: string, scope?: string) => Promise<QubitState>;
  qubitRegistry: (name: string) => Promise<QubitRegistryResponse>;
  quantumJobs: () => Promise<{ jobs?: QuantumJob[] }>;
  legacyJobs: () => Promise<LegacyJob[]>;
  workflowRuns: () => Promise<{ runs?: WorkflowRun[]; count?: number; error?: string }>;
  workflowRunDetail: (runId: string) => Promise<WorkflowRun | { error?: string }>;
  workflowCanvas: (id: string) => Promise<{ ok?: boolean; id?: string; name?: string; canvas?: WorkflowCanvas }>;
  workflows: () => Promise<{ ok?: boolean; workflows?: SavedWorkflow[] }>;
  lqcsDataSessions: (user?: string) => Promise<{ ok?: boolean; root?: string; users?: string[]; user?: string; samples?: string[]; error?: string; available?: boolean; }>;
  lqcsDataDatasets: (p: string) => Promise<{ ok?: boolean; path?: string; groups?: string[]; datasets?: Array<{ id: string; name: string; size?: number; mtime?: number }>; session_info?: Record<string, Record<string, string>>; error?: string; available?: boolean; }>;
  drillEvidence: (name: string) => Promise<DrillEvidenceResponse>;
  setDrillEvidence: (payload: { name: string; entries: Record<string, unknown>; source?: string; ttl_s?: number; note?: string; run_id?: string; }) => Promise<DrillEvidenceResponse>;
  resetDrillEvidence: (name?: string) => Promise<DrillEvidenceResponse>;
  plotUrl: (path: string) => unknown;
  pairStateTable: () => Promise<PairStateTable>;
  pairState: (qubits: string[]) => Promise<PairState>;
  pairRoute: (qubits: string[]) => Promise<{ success?: boolean; route?: Record<string, unknown>; error?: string }>;
  demoScenario: (payload: { qubits?: string[]; qubit?: string; coupler?: string; mode?: "run" | "script"; stages?: "all" | "single" | "cz"; reset_before_run?: boolean; }) => Promise<DemoScenarioStart>;
  demoScenarioStatus: (jobId?: string) => Promise<{ success?: boolean; job?: DemoJob | null; jobs?: unknown[]; error?: string }>;
  tuneupStart: (payload: { qubit?: string; stages?: string; dry_run?: boolean; stage_timeout?: number; }) => Promise<{ success?: boolean; job_id?: string; status?: string; steps?: number; params?: Record<string, unknown>; stage_titles?: string[]; error?: string; }>;
  tuneupStatus: (jobId?: string) => Promise<{ success?: boolean; job?: Record<string, any> | null; jobs?: unknown[]; error?: string }>;
};

/* ── 未能可靠提取签名的方法 ───────────────────────────────────── */
// （无）
