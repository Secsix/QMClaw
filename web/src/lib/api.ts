/**
 * API Client for qmclaw Express backend
 *
 * Architecture: Browser → Express (:3002) → Microservices
 *
 * Path structure:
 *   /api/quantum/*  - Quantum (LabRAD) operations
 *   /api/llm/*      - LLM operations
 *   /api/analysis/* - Data analysis
 *   /api/agent/*    - Agent (chat, memory)
 *   /api/image/*    - Image classification
 *   /api/workflow/* - Workflow execution
 *   /api/tasks/*    - Task queue
 *   /api/hermes/*   - Hermes Agent
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002";

// ── task_queue 直连兜底 ──────────────────────────────────────────────────────
// Express 改了路由要手动重启，而前端是热更新，两者会短暂不一致；
// 代理路由缺失时直连 :3009（该服务所有响应都带 Access-Control-Allow-Origin: *）。
// 一旦确认代理缺失就记住，避免每 1.5 s 都白打一次 404。
let laneProxyMissing = false;

function queueDirectUrl(path: string): string {
  const envBase = process.env.NEXT_PUBLIC_QUEUE_URL;
  if (envBase) return `${envBase.replace(/\/$/, "")}${path}`;
  const host =
    typeof window !== "undefined" && window.location?.hostname
      ? window.location.hostname
      : "127.0.0.1";
  return `http://${host}:3009${path}`;
}

/**
 * Convert a plot path to a full URL for the browser to load.
 * Handles relative paths (/plots/...), absolute paths (D:\...), and full URLs.
 */
export function normalizePlotUrl(path: string | undefined | null): string | null {
  if (!path) return null;
  // Already a full URL or data URL
  if (path.startsWith('http') || path.startsWith('data:')) return path;
  // Relative path starting with /
  if (path.startsWith('/')) return `${API_BASE}${path}`;
  // Assume it's a filename in the plots directory
  return `${API_BASE}/plots/${path}`;
}

// ── 量子作业轮询（阶段 19）────────────────────────────────────────────────────
// `/api/quantum/execute` 默认走 producer 语义：立刻返回
// `{ status: "queued", job_id, run_id, trace_id, poll }`，结果要从
// `GET /api/quantum/jobs/{job_id}` 取。完成态的 result 里已带
// `dataset_ids / dataset_source / trace_id / execute_mode`。
const QUANTUM_JOB_TERMINAL = new Set([
  // "abandoned" 是 /jobs/:id/abandon 打上的终态：queued 会被 worker 跳过，
  // running 只打标 + stuck。必须列进终态，否则 waitForQuantumJob 会一直
  // 轮询到超时，用户点了「停止当前实验」却像没反应。
  "success", "completed", "error", "failed", "timeout", "cancelled", "rejected", "abandoned",
]);

export interface QuantumJobState {
  status: string;
  job_id?: string;
  run_id?: string;
  trace_id?: string;
  queue_position?: number;
  started_at?: string | null;
  finished_at?: string | null;
  result?: Record<string, unknown> | null;
  error?: string | null;
  error_code?: string | null;
  [key: string]: unknown;
}

/** 提交响应是不是"排队中"（producer 语义） */
export function isQueuedJob(payload: unknown): payload is { job_id: string; status: string } {
  if (!payload || typeof payload !== "object") return false;
  const p = payload as Record<string, unknown>;
  return p.status === "queued" && typeof p.job_id === "string" && p.job_id.length > 0;
}

export async function getQuantumJob(jobId: string): Promise<QuantumJobState> {
  const res = await fetch(`${API_BASE}/api/quantum/jobs/${encodeURIComponent(jobId)}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
    throw new Error((err as { error?: string }).error || `Job query failed: HTTP ${res.status}`);
  }
  return (await res.json()) as QuantumJobState;
}

/**
 * 轮询到作业终态。
 * - 只有"没有 status 的传输层错误"才继续等（Express 重启时常见），
 *   带 status 的失败立刻返回。
 * - 超时抛错，不静默返回半成品。
 */
export async function waitForQuantumJob(
  jobId: string,
  options?: { timeoutMs?: number; intervalMs?: number; onProgress?: (job: QuantumJobState) => void },
): Promise<QuantumJobState> {
  const timeoutMs = options?.timeoutMs ?? 600_000;
  const intervalMs = options?.intervalMs ?? 800;
  const deadline = Date.now() + timeoutMs;
  let lastError = "";

  for (;;) {
    try {
      const job = await getQuantumJob(jobId);
      options?.onProgress?.(job);
      if (QUANTUM_JOB_TERMINAL.has(String(job.status))) return job;
      lastError = "";
    } catch (e) {
      lastError = e instanceof Error ? e.message : String(e);
    }
    if (Date.now() > deadline) {
      throw new Error(
        `Job ${jobId} 轮询超时（${Math.round(timeoutMs / 1000)}s）` +
          (lastError ? `，最后一次错误：${lastError}` : ""),
      );
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

/**
 * 把"提交回包 + 终态 job"摊平成调用方熟悉的结果形状
 * （status/stdout/stderr/error/result/task_id，另加审计字段）。
 * 老页面只读 status/stdout/result，摊平后无需改动。
 */
export function flattenQuantumJob(
  submit: Record<string, unknown> | null | undefined,
  job: QuantumJobState,
): {
  task_id: string;
  job_id: string;
  status: string;
  stdout: string;
  stderr: string;
  error: string;
  result?: unknown;
  run_id?: string;
  trace_id?: string;
  dataset_ids: number[];
  dataset_source?: string;
  execute_mode: string;
} {
  const sub = (submit ?? {}) as Record<string, unknown>;
  const inner = (job.result ?? {}) as Record<string, unknown>;
  const pick = <T,>(...values: T[]): T | undefined =>
    values.find((v) => v !== undefined && v !== null) as T | undefined;

  return {
    task_id: String(pick(job.job_id, sub.job_id, sub.task_id) ?? ""),
    job_id: String(pick(job.job_id, sub.job_id) ?? ""),
    status: String(pick(inner.status, job.status, sub.status) ?? "unknown"),
    stdout: String(pick(inner.stdout, "") ?? ""),
    stderr: String(pick(inner.stderr, "") ?? ""),
    error: String(pick(inner.error, job.error, sub.error, "") ?? ""),
    result: pick(inner.result, inner),
    run_id: pick(job.run_id as string, inner.run_id as string, sub.run_id as string),
    trace_id: pick(job.trace_id as string, inner.trace_id as string, sub.trace_id as string),
    dataset_ids: (pick(inner.dataset_ids as number[], []) ?? []) as number[],
    dataset_source: pick(inner.dataset_source as string, undefined),
    execute_mode: String(pick(inner.execute_mode, sub.execute_mode, "async") ?? "async"),
  };
}

/**
 * 一次实验执行的结构化结果（experiment 页一键链路用）。
 *
 * 关键字段：
 *  - success：运行阶段是否成功（success/completed）
 *  - dataset_ids：本次产出的 dataset 编号。后端 `execute` 用
 *    `_probe_dataset_numbers()` 差集 ∪ stdout 解析得到，异步 job 完成态的
 *    `result.dataset_ids` 已由 `_finalize_async_job` 回填；这里再补一层
 *    stdout 解析兜底，保证即使老后端没带字段也能拿到编号。
 *  - plotPath：后端若直接给图路径则带上（一键链路优先走 vendor/fitdata，
 *    不依赖这个字段）。
 */
export interface ExperimentRunResult {
  success: boolean;
  dataset_ids: number[];
  plotPath?: string;
  task_id: string;
  job_id: string;
  status: string;
  stdout: string;
  stderr: string;
  error: string;
  result?: unknown;
  run_id?: string;
  trace_id?: string;
  dataset_source?: string;
  execute_mode?: string;
}

/** 把 execute 回包 / job 终态摊平成 ExperimentRunResult。 */
export function experimentResultFrom(
  raw: Record<string, unknown>,
  fallbackJobId = "",
): ExperimentRunResult {
  const inner = (raw.result ?? {}) as Record<string, unknown>;
  const pick = <T,>(...values: T[]): T | undefined =>
    values.find((v) => v !== undefined && v !== null) as T | undefined;

  const status = String(pick(inner.status, raw.status, "unknown") ?? "unknown");
  const stdout = String(pick(inner.stdout, raw.stdout, "") ?? "");

  // dataset_ids 可能落在三处：提交回包顶层、终态 result 顶层、result.result 里。
  // 关键：空数组 [] 不算有效值——早期这里用 pick(raw, inner)，一旦 raw 顶层是
  // []（例如 flattenQuantumJob 的默认值被二次摊平），就会遮蔽 inner 里真正带
  // 编号的数组，于是"实验明明产出 dataset 却被判未产出、跳过绘图"。
  const collectIds = (v: unknown, out: number[]): void => {
    if (!Array.isArray(v)) return;
    for (const item of v) {
      const n = Number(item);
      if (Number.isFinite(n) && n > 0 && !out.includes(n)) out.push(n);
    }
  };
  const datasetIds: number[] = [];
  collectIds(raw.dataset_ids, datasetIds);
  collectIds(inner.dataset_ids, datasetIds);
  const nested = inner.result as Record<string, unknown> | undefined;
  if (nested && typeof nested === "object") collectIds(nested.dataset_ids, datasetIds);
  if (datasetIds.length === 0) {
    // 老后端 / 同步路径兜底：厂商 stdout 会打印 "Current Dataset: 00052 - q2ld3: IQraw"，
    // 也可能打印 "dataset: 536" / "Dataset 00012"。放宽到与后端 dataset_ids.py
    // 一致的口径，别只认 "Current Dataset"。
    // 用 while + exec 避免依赖 --downlevelIteration（本项目 tsconfig target 较低）。
    const re = /(?:current\s+)?dataset\s*[:#]?\s*(\d{1,8})/gi;
    let m: RegExpExecArray | null;
    while ((m = re.exec(stdout)) !== null) {
      const n = Number(m[1]);
      if (Number.isFinite(n) && n > 0 && !datasetIds.includes(n)) datasetIds.push(n);
    }
  }

  const plotPathRaw = pick(
    inner.plotPath as string | undefined,
    raw.plotPath as string | undefined,
    inner.plot_path as string | undefined,
    raw.plot_path as string | undefined,
  );

  return {
    success: status === "success" || status === "completed",
    dataset_ids: datasetIds,
    plotPath: typeof plotPathRaw === "string" ? plotPathRaw : undefined,
    task_id: String(pick(raw.task_id, fallbackJobId, raw.job_id, "") ?? ""),
    job_id: String(pick(raw.job_id, fallbackJobId, raw.task_id, "") ?? ""),
    status,
    stdout,
    stderr: String(pick(inner.stderr, raw.stderr, "") ?? ""),
    error: String(pick(inner.error, raw.error, "") ?? ""),
    result: pick(inner.result, inner, raw.result),
    run_id: pick(raw.run_id as string | undefined, inner.run_id as string | undefined),
    trace_id: pick(raw.trace_id as string | undefined, inner.trace_id as string | undefined),
    dataset_source: pick(raw.dataset_source as string | undefined, inner.dataset_source as string | undefined),
    execute_mode: String(pick(inner.execute_mode, raw.execute_mode, "sync") ?? "sync"),
  };
}

/** 取消排队中的作业（尽力而为，失败不抛） */
export async function abandonQuantumJob(jobId: string, reason = "user_abandon"): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/quantum/jobs/${encodeURIComponent(jobId)}/abandon`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

// ── 逐点实时出图 / 停止作业（能力声明式）──────────────────────────────────────
// 后端契约：GET /api/quantum/jobs/:id?since=<ts> →
//   { ok, points: [{seq, t, label, value}], done, supported }
// supported=false 表示该实验没有打点能力，前端显示「完成后一次性出图」；
// 绝不伪造数据点。停止优先 POST /jobs/:id/stop，失败回退 /abandon。
export interface QuantumJobPoint {
  seq: number;
  t: number;
  label: string;
  value: number;
}

export interface QuantumJobPoints {
  ok: boolean;
  points: QuantumJobPoint[];
  done: boolean;
  supported: boolean;
}

/**
 * 自 `since` 之后新产出的实验点。`since` 传 ISO 时间戳或毫秒数均可；
 * 首次拉取传 null / undefined 拿全量。transport 失败静默返回空，
 * 由调用方决定重试（避免轮询期间刷错误日志）。
 */
export async function getQuantumJobPoints(
  jobId: string,
  since?: string | number | null,
): Promise<QuantumJobPoints | null> {
  try {
    const params = new URLSearchParams();
    if (since !== undefined && since !== null && since !== "") {
      params.set("since", String(since));
    }
    const qs = params.toString();
    const res = await fetch(
      `${API_BASE}/api/quantum/jobs/${encodeURIComponent(jobId)}${qs ? `?${qs}` : ""}`,
    );
    if (!res.ok) return null;
    const raw = (await res.json()) as Partial<QuantumJobPoints>;
    if (!raw || typeof raw !== "object") return null;
    const points = Array.isArray(raw.points)
      ? raw.points
          .filter((p): p is QuantumJobPoint =>
            !!p &&
            Number.isFinite(Number((p as QuantumJobPoint).seq)) &&
            Number.isFinite(Number((p as QuantumJobPoint).value)),
          )
          .map((p) => ({
            seq: Number(p.seq),
            t: Number(p.t),
            label: String(p.label ?? ""),
            value: Number(p.value),
          }))
      : [];
    return {
      ok: raw.ok !== false,
      points,
      done: raw.done === true,
      supported: raw.supported === true,
    };
  } catch {
    return null;
  }
}

/** 停止正在运行的作业；返回 {ok, message?}，网络失败返回 ok:false。 */
export async function stopQuantumJob(
  jobId: string,
): Promise<{ ok: boolean; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/quantum/jobs/${encodeURIComponent(jobId)}/stop`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    const raw = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
    return { ok: res.ok && raw.ok !== false, message: raw.message };
  } catch (e) {
    return { ok: false, message: e instanceof Error ? e.message : String(e) };
  }
}

// ── Types ─────────────────────────────────────────────────────────────────────

export interface JobResult {
  id: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  stdout: string;
  stderr: string;
  error: string;
  submittedAt: number;
  completedAt?: number;
  plotPath?: string;
  qubit?: string;
  experiment?: string;
}

export interface Metrics {
  readout_fidelity?: number;
  t1?: number;
  gate_fidelity?: number;
  [key: string]: number | undefined;
}

export interface ExperimentConfig {
  name: string;
  description: string;
  function: string;
  defaultPlotCommand: string;
  defaultCommand?: string;
  defaultAnalysisCommand?: string;
  metricsToExtract?: string[];
  [key: string]: unknown;
}

export interface WorkflowNode {
  id: string;
  type: string;
  depends?: string[];
  config: Record<string, unknown>;
}

export interface WorkflowStatus {
  status: string;
  workflowId: string;
  workflowName: string;
  submittedAt: number;
  completedAt?: number;
  nodes: Record<string, { status: string; type: string; stdout: string; error: string; plotPath?: string; metrics?: Record<string, number> }>;
  context: Record<string, string>;
}

/**
 * 工作流运行记录的节点条目。
 *
 * 形状真源：`server/services/workflow_service/server.py` 的 `_save_run`
 * （落盘结构）与 `_run_summary`（列表摘要）。注意节点类型字段叫
 * `nodeType`（不是 `type`），时间字段是 ISO 字符串。
 */
export interface WorkflowRunNode {
  nodeId: string;
  nodeType?: string;
  status: string;
  startedAt?: string;
  completedAt?: string;
  duration?: number;
  metrics?: Record<string, number>;
  input?: { config?: Record<string, unknown>; resolvedContext?: Record<string, unknown> };
  output?: {
    stdout?: string;
    stderr?: string;
    error?: string;
    metrics?: Record<string, number>;
    plotPath?: string;
  };
}

/**
 * 工作流运行记录（后端 workflow_service `/runs` 的落盘结构）。
 *
 * 形状真源同上。时间字段是 ISO 字符串（不是 epoch ms），
 * 节点结果在 `nodes[]` 数组里，`context` 是 nodeId → 节点结果 map。
 */
export interface WorkflowRun {
  id: string;
  workflowId: string;
  workflowName: string;
  status: string;
  startedAt?: string;
  completedAt?: string;
  failedAt?: string;
  totalDuration?: number;
  context?: Record<string, unknown>;
  nodes?: WorkflowRunNode[];
  /** 早期记录把节点结果摊平成一个 map；新记录没有这个字段。 */
  nodeResults?: Record<string, unknown>;
  error?: string;
}

/**
 * `GET /api/workflow-runs` 的响应体。
 *
 * 后端返回的是**分页包装对象** `{ runs: [...], count: N }`（见
 * `server/services/workflow_service/server.py` 的 `_handle_list_runs`），
 * 不是裸数组——调用方直接 `.map` 会抛 `runs.map is not a function`。
 */
export interface WorkflowRunListResponse {
  runs: WorkflowRun[];
  count: number;
  error?: string;
}

/**
 * 从「形状不对」的响应体里挖出一句人类可读的说明（detail / message / ...），
 * 挖不到就退回列出顶层字段名。用于把「后端返回了别的东西」这件事说出来，
 * 而不是静默变成空列表。
 */
function describeUnexpectedShape(rec: Record<string, unknown>): string {
  for (const key of ["detail", "message", "reason", "title", "statusText", "error"]) {
    const value = rec[key];
    if (typeof value === "string" && value.trim()) return value.trim();
    if (typeof value === "number" || typeof value === "boolean") return String(value);
  }
  const keys = Object.keys(rec);
  return keys.length ? `unexpected keys: ${keys.slice(0, 5).join(", ")}` : "";
}

/**
 * 把 `/api/workflow-runs` 的响应体归一化成 `{runs, count, error}`。
 *
 * 兼容三种形状：
 * - `{runs: [...], count: N}` —— 后端当前形状（真源）；
 * - 裸数组 —— 老接口/直连 workflow_service 时的形状；
 * - 其它（错误对象、null、非 JSON）—— 归一化为空列表 + 可诊断的 error 文本。
 *
 * 放在归一化层而不是组件里 `?? []`：错误响应被当成空数组会把「后端挂了」
 * 伪装成「还没有运行记录」，诊断信息会被吞掉。
 */
export function normalizeWorkflowRunList(body: unknown): WorkflowRunListResponse {
  if (Array.isArray(body)) {
    return { runs: body as WorkflowRun[], count: body.length };
  }
  if (body && typeof body === "object") {
    const rec = body as Record<string, unknown>;
    const runs = Array.isArray(rec.runs) ? (rec.runs as WorkflowRun[]) : [];
    const count = typeof rec.count === "number" ? rec.count : runs.length;
    const error = typeof rec.error === "string" && rec.error ? rec.error : undefined;
    if (error) return { runs, count, error };
    // 有 runs 数组 → 正常形状（空列表也只是「还没有运行记录」，不是错误）。
    if (Array.isArray(rec.runs)) return { runs, count };
    // 既没有 runs 数组也没有 error 字段 → 形状不对，必须显式说出来，
    // 否则前端会把它显示成「暂无运行记录」，把故障静默吞掉。
    const detail = describeUnexpectedShape(rec);
    return {
      runs,
      count,
      error: `Unexpected response shape from /api/workflow-runs${detail ? `: ${detail}` : ""}`,
    };
  }
  return {
    runs: [],
    count: 0,
    error: "Unexpected response shape from /api/workflow-runs",
  };
}

export interface TreeNode {
  name: string;
  path: string[];
  hasChildren: boolean;
}

// ── 硬件通道（task_queue lane）────────────────────────────────────────────────

export interface LaneLease {
  lease_id: string;
  workflow_id: string;
  priority: number;
  status: "pending" | "active" | string;
  created_at: number;
  granted_at?: number | null;
  expires_at?: number | null;
  ttl?: number;
  yield_between_nodes?: boolean;
  owner?: string;
  metadata?: { workflowName?: string; workflowId?: string; qubits?: string[] };
  remaining_s?: number | null;
}

export interface LaneSnapshot {
  status?: string;
  queue_size?: number;        // 排队中的单个实验数
  running_task?: string | null;
  running_label?: string;     // 运行中实验的可读标签（从提交的 code 取函数名）
  redis_available?: boolean;
  busy: boolean;
  active_lease: LaneLease | null;
  pending_leases: LaneLease[];
  expired_leases: number;
  completed: number;
  gated_types: string[];
  quantum?: string;
}

// ── 芯片视图（只读聚合）契约 ──────────────────────────────────────────────────
// 与 server/services/quantum_service/chip_registry.py 的输出字段逐字对齐；
// 判级阈值由后端 evaluate_contrast 给出，前端只显示不重算。

export type ChipQubit = {
  name: string;
  family?: string;
  col: number;
  row: number;
};

export type ChipEdge = { a: string; b: string; derived?: boolean };

export type ChipInfo = {
  family: string;
  label: string;
  cols: number;
  rows: number;
  qubits: ChipQubit[];
  edges: ChipEdge[];
};

export type ChipTopologyResponse = {
  ok: boolean;
  chips: ChipInfo[];
  source?: string | null;
  warnings?: string[];
  reason?: string | null;
};

export type ChipCurrentQubit = {
  name: string;
  contrast: number | null;
  verdict: string | null;
  at: string | null;
  source?: string | null;
  samples?: number;
  /** 读出 SNR 实测值（sep/sigma），单列判据，不参与 contrast 判级。 */
  snr?: number | null;
  /** 读出 SNR 判级（后端 evaluate_snr_readout 给出）；前端不重算阈值。 */
  snr_verdict?: string | null;
  /** 最近一次实测的性质指标（snr / separation / sigma / p1_i / p1_x / shots）。 */
  properties?: Record<string, number>;
  /** 最近一次实测的其它数值指标（T1_us / T2_us / xeb_p …），只展示不判级。 */
  other?: Record<string, number>;
};

export type ChipHistoryQubit = {
  name: string;
  latest_contrast: number | null;
  verdict: string | null;
  last_at: string | null;
  source?: string | null;
  samples?: number;
  /** 读出 SNR 实测值（sep/sigma），单列判据，不参与 contrast 判级。 */
  snr?: number | null;
  /** 读出 SNR 判级（后端 evaluate_snr_readout 给出）；前端不重算阈值。 */
  snr_verdict?: string | null;
  /** 最近一次实测的性质指标（历史比特点开时用；取不到时后端不下发）。 */
  properties?: Record<string, number>;
  /** 最近一次实测的其它数值指标（历史比特点开时用；取不到时后端不下发）。 */
  other?: Record<string, number>;
};

export type ChipWindow = {
  preset?: string;
  since: string;
  until: string;
  since_epoch?: number;
  until_epoch?: number;
};

export type ChipStateResponse = {
  ok: boolean;
  window?: ChipWindow;
  current?: { qubits: ChipCurrentQubit[] };
  history?: { qubits: ChipHistoryQubit[] };
  /** 批次外历史（不含本轮批次样本），供「○历史」分层。 */
  history_outside?: { qubits: ChipHistoryQubit[] };
  total_tested?: number;
  untested_families?: string[];
  warnings?: string[];
  reason?: string | null;
  /** 可选：后端若回带 evaluate_contrast 的阈值则展示；没有就只标明来源，不写死数值。 */
  criteria?: ChipCriteria | null;
  /** 选中的标定批次（「本轮」= startedAt 最大的批次）。 */
  batch?: ChipBatch | null;
  /** 批次内每个比特的最新实测值。 */
  batch_qubits?: ChipBatchQubit[];
  /** 全部批次（按 startedAt 升序）。 */
  batches?: ChipBatch[];
  /** 本轮实测到的比特数。 */
  batch_measured_count?: number;
  /** 有记录但没有 contrast 的比特（「无数据」≠「未测到」）。 */
  no_data?: ChipNoDataQubit[];
};

export type ChipStateWindow = "today" | "24h" | "7d";

/**
 * 标定批次（B′）：批次由 server/data/workflow-runs/*.json 实时派生，不落盘。
 * 分组键 = (workflowName, session, startedAt 邻近 ≤30min)，batch_id 取批次内最早
 * run 的 workflowId；「本轮」= startedAt 最大的批次。
 */
export type ChipBatch = {
  batch_id: string;
  workflow_name?: string;
  session?: string;
  started_at?: number;
  started_at_iso?: string;
  ended_at?: number;
  ended_at_iso?: string;
  run_count?: number;
  qubits?: string[];
  measured_qubits?: string[];
  source?: string;
};

/** 批次内单比特实测值（判级由后端 evaluate_contrast 给出，前端不重算）。 */
export type ChipBatchQubit = {
  name: string;
  contrast: number | null;
  verdict: string | null;
  /** 读出 SNR 实测值（sep/sigma），单列判据，不参与 contrast 判级。 */
  snr?: number | null;
  /** 读出 SNR 判级（后端 evaluate_snr_readout 给出）。 */
  snr_verdict?: string | null;
  at?: string | null;
  source?: string | null;
  batch_id?: string | null;
  workflow_id?: string | null;
  run_id?: string | null;
  task_id?: string | null;
  /** 性质指标：snr / separation / sigma / p1_i / p1_x / shots。 */
  properties?: Record<string, number>;
  /** 其它确实测到的数值指标（不含阈值类字段）。 */
  other?: Record<string, number>;
};

/** 有运行记录但没有 contrast 的比特 —— 与「从未测到」严格分开。 */
export type ChipNoDataQubit = {
  name: string;
  records?: number;
  at?: string | null;
  source?: string | null;
};

export type ChipBatchesResponse = {
  ok: boolean;
  batches?: ChipBatch[];
  selected?: ChipBatch | null;
  count?: number;
  source?: string | null;
  warnings?: string[];
  reason?: string | null;
};

/** 判级来源：后端 metrics.evaluate_contrast 回带的阈值（若后端提供）；前端只显示不重算。 */
export type ChipCriteria = {
  metric?: string;
  thresholds?: { unusable?: number; weak_but_usable?: number; good?: number; [key: string]: number | undefined };
  version?: string | number;
  source?: string;
};

/**
 * 人工标注台账（B1）：**与实测真值分层存放**。
 * 人工只写标签（status）与备注（note），绝不覆盖程序判据的 verdict。
 */
export type ChipManualEntry = {
  /** 人工标签（受控取值：正常 / 存疑 / 损坏 / 待修 / 停用） */
  status: string;
  /** 人工备注（自由文本） */
  note?: string;
  updated_at?: string;
  updated_by?: string;
};

export type ChipManualSnapshot = {
  snapshot_id: string;
  path?: string;
  bytes?: number;
  at_iso?: string;
};

export type ChipManualAuditEntry = {
  id: string;
  action?: string;
  qubit?: string | null;
  before?: ChipManualEntry | null;
  after?: ChipManualEntry | null;
  actor?: string;
  snapshot_id?: string;
  restored_from?: string;
  at?: string;
};

export type ChipManualResponse = {
  ok: boolean;
  error?: string;
  /** 比特名 → 人工标注 */
  manual?: Record<string, ChipManualEntry>;
  count?: number;
  status_options?: string[];
  audit_tail?: ChipManualAuditEntry[];
  snapshots?: ChipManualSnapshot[];
  source?: string;
};

export type ChipManualWriteRequest = {
  qubit: string;
  /** 人工标签；delete=true 时可省略 */
  status?: string;
  note?: string;
  actor?: string;
  /** 默认 true（干跑，只算计划不落盘）；落盘需 false + confirm=true */
  dryRun?: boolean;
  /** 落盘二次确认 */
  confirm?: boolean;
  /** 删除该比特的人工标注 */
  delete?: boolean;
};

export type ChipManualWriteResponse = {
  ok: boolean;
  error?: string;
  error_code?: string;
  action?: string;
  qubit?: string;
  before?: ChipManualEntry | null;
  after?: ChipManualEntry | null;
  dry_run?: boolean;
  written?: boolean;
  snapshot_id?: string;
  audit_id?: string;
  message?: string;
};

// ── API Object ────────────────────────────────────────────────────────────────

export const api = {
  // ── Health & Status ──────────────────────────────────────────────────────

  ping: async () => {
    const res = await fetch(`${API_BASE}/health`);
    return res.json();
  },

  getQuickStatus: async () => {
    const res = await fetch(`${API_BASE}/hardware/quick`);
    return res.json();
  },

  getServerStatus: async () => {
    const res = await fetch(`${API_BASE}/server/status`);
    return res.json();
  },

  startServices: async () => {
    const res = await fetch(`${API_BASE}/server/start`, { method: "POST" });
    return res.json();
  },

  // ── Quantum Service (LabRAD operations) ──────────────────────────────────

  /**
   * List available experiments from sq module
   */
  listExperiments: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/experiments`);
    return res.json();
  },

  /**
   * List qubits in current session
   */
  listQubits: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/qubits`);
    return res.json();
  },

  /**
   * 芯片视图拓扑（只读）：四片网格 + 比特坐标 + 边，来自 registry.sqlite 推导，
   * config/chip_topology.json 可人工校正覆盖。
   */
  chipTopology: async (): Promise<ChipTopologyResponse> => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/chips`);
    return res.json();
  },

  /**
   * 芯片视图态区分（只读）：本轮 / 最近 24h / 最近 7 天窗口聚合。
   * verdict 由后端 metrics.evaluate_contrast 判给，前端不重算。
   * window 是**辅助筛选**，「本轮」由后端按批次（B′）派生；batch 可指定看某一批。
   */
  chipState: async (window: ChipStateWindow, batch?: string): Promise<ChipStateResponse> => {
    const params = new URLSearchParams({ window });
    if (batch) params.set("batch", batch);
    const res = await fetch(
      `${API_BASE}/api/quantum/qubit/chips/state?${params.toString()}`
    );
    return res.json();
  },

  /**
   * 标定批次列表（只读，B′）：批次由 workflow-runs 实时派生，不落盘、不写库。
   *
   * 预留说明：目前芯片视图的批次下拉直接取 `chipState()` 回带的 `batches`
   * （同一份派生结果，省一次请求），所以本函数**暂无调用方**。
   * 将来若要做「批次详情页 / 跨片批次浏览」这类独立视图，直接调本函数即可，
   * 不要为此在组件里重复实现批次派生逻辑。
   */
  chipBatches: async (batch?: string): Promise<ChipBatchesResponse> => {
    const params = new URLSearchParams();
    if (batch) params.set("batch", batch);
    const query = params.toString();
    const res = await fetch(
      `${API_BASE}/api/quantum/qubit/chips/batches${query ? `?${query}` : ""}`
    );
    return res.json();
  },

  /**
   * 人工标注台账（只读）：返回某比特的人工标签 + 审计尾 + 快照列表。
   * 与程序判据结论（verdict）**分层**，人工标注不参与判级、不覆盖 run 真值。
   */
  chipManual: async (): Promise<ChipManualResponse> => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/chips/manual`);
    return res.json();
  },

  /**
   * 人工标注写入（增 / 改 / 删）。
   *
   * 默认 **干跑**（dry_run=true）：后端只算「将改什么」并返回 plan，不落盘。
   * 真正落盘需要 `dryRun: false` **且** `confirm: true`；后端落盘前会自动快照
   * （可回滚），并追加一条审计记录。
   */
  chipManualWrite: async (req: ChipManualWriteRequest): Promise<ChipManualWriteResponse> => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/chips/manual/write`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        qubit: req.qubit,
        status: req.status,
        note: req.note ?? "",
        actor: req.actor ?? "web-ui",
        dry_run: req.dryRun ?? true,
        confirm: req.confirm ?? false,
        delete: req.delete ?? false,
      }),
    });
    return res.json();
  },

  /**
   * 回滚人工标注台账到指定快照（需 confirm=true）。
   * 回滚本身也会先做一次快照 + 写一条审计。
   */
  chipManualRollback: async (
    snapshotId: string,
    actor = "web-ui"
  ): Promise<{ ok: boolean; error?: string; restored_from?: string }> => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/chips/manual/rollback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ snapshot_id: snapshotId, actor, confirm: true }),
    });
    return res.json();
  },

  /**
   * 导出对照表（只读）：程序结论（verdict）与人工标注（manual_status）列名分开，
   * 统计也分两行（program_verdict / manual_status）。
   */
  chipManualExport: async (
    window: ChipStateWindow = 'today',
    batch?: string
  ): Promise<{
    ok: boolean;
    error?: string;
    rows?: Array<Record<string, unknown>>;
    csv?: string;
    stats?: { program_verdict?: Record<string, number>; manual_status?: Record<string, number> };
    count?: number;
  }> => {
    const params = new URLSearchParams({ window });
    if (batch) params.set('batch', batch);
    const res = await fetch(
      `${API_BASE}/api/quantum/qubit/chips/manual/export?${params.toString()}`
    );
    return res.json();
  },

  /**
   * Get qubit parameters
   */
  getQubitParams: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/params?name=${encodeURIComponent(name)}`);
    return res.json();
  },

  /**
   * Set qubit parameters
   */
  setQubitParams: async (name: string, params: Record<string, number | null>) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/set_params`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, params }),
    });
    return res.json();
  },

  /**
   * List sessions (DataVault groups)
   */
  listSessions: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/sessions`);
    return res.json();
  },

  /**
   * Switch to a different session
   */
  switchSession: async (path: string[]) => {
    const res = await fetch(`${API_BASE}/api/quantum/switch_session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_path: path }),
    });
    return res.json();
  },

  /**
   * Get session directory tree
   */
  getSessionTree: async (maxDepth = 5) => {
    const res = await fetch(`${API_BASE}/api/quantum/session_tree?max_depth=${maxDepth}`);
    return res.json();
  },

  /**
   * List datasets in a path
   */
  listDatasets: async (path: string) => {
    const res = await fetch(`${API_BASE}/api/quantum/datasets?path=${encodeURIComponent(path)}`);
    return res.json();
  },

  // 参数回写方案 C（仅 q2ld3）：候选扫描只读；apply 经服务端闸门 + 独立审计。
  // agent / 前端 / 插件一律只调这两个端点，不直接 import 厂商库或写 registry。
  registryWritebackPreview: async (payload: {
    name: string;
    datasets?: Array<string | number>;
    run_id?: string;
    metrics?: Record<string, unknown>;
    source_kind?: "fit_metrics" | "dataset";
    rationale?: string;
    source_metrics?: Record<string, unknown>;
    suggested_by?: "fixed_program" | "agent";
    snapshots?: Record<string, Record<string, unknown>>;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/registry/writeback/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  registryWritebackApply: async (payload: {
    name: string;
    datasets?: Array<string | number>;
    run_id?: string;
    metrics?: Record<string, unknown>;
    source_kind?: "fit_metrics" | "dataset";
    rationale?: string;
    source_metrics?: Record<string, unknown>;
    suggested_by?: "fixed_program" | "agent";
    snapshots?: Record<string, Record<string, unknown>>;
    dry_run?: boolean;
    confirm?: boolean;
    confirm_high_risk?: boolean | Array<string | number> | Record<string, boolean>;
    high_risk_confirmed_by?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/registry/writeback/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /**
   * A4 审计列表：A3 只读查询端点（按比特/时间/结果筛选）。
   * 只走 GET；后端两个 jsonl 源缺文件视为空，网关不可用会 reject。
   */
  registryWritebackRecords: async (filters: {
    name?: string;
    qubit?: string;
    since?: string;
    until?: string;
    result?: "ok" | "failed" | "all";
    limit?: number;
  } = {}) => {
    const query = new URLSearchParams();
    if (filters.name?.trim()) query.set("name", filters.name.trim());
    if (filters.qubit?.trim()) query.set("qubit", filters.qubit.trim());
    if (filters.since?.trim()) query.set("since", filters.since.trim());
    if (filters.until?.trim()) query.set("until", filters.until.trim());
    if (filters.result && filters.result !== "all") query.set("result", filters.result);
    if (filters.limit !== undefined && Number.isFinite(filters.limit)) {
      query.set("limit", String(Math.max(1, Math.min(Math.trunc(filters.limit), 1000))));
    }
    const q = query.toString();
    const res = await fetch(`${API_BASE}/api/quantum/qubit/registry/writeback/records${q ? `?${q}` : ""}`);
    return res.json();
  },

  // ── lqcs_gateway（:3013 经 Express /api/lqcs/* 代理）───────────────────────
  // 厂商测控栈接管：栈总览/启停、微波源遥控、registry 管理、历史数据直读。
  // 写端点由 gateway 服务端闸门强制（allow_execute / allow_registry_write）。

  lqcsStack: async (log?: string) => {
    const q = log ? `?log=${encodeURIComponent(log)}` : "";
    const res = await fetch(`${API_BASE}/api/lqcs/stack${q}`);
    return res.json();
  },

  // 人工在测控控制台点按钮 + 二次确认 = 显式授权，带 manual_confirm 凭证让服务端审计放行。
  // 不带凭证的自动请求仍受 allow_execute 闸门约束（默认拒绝）。
  lqcsStackStart: async (component = "all") => {
    const res = await fetch(`${API_BASE}/api/lqcs/stack/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ component, manual_confirm: true }),
    });
    return res.json();
  },

  lqcsStackStop: async (component = "all") => {
    const res = await fetch(`${API_BASE}/api/lqcs/stack/stop`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ component, confirm: component, manual_confirm: true }),
    });
    return res.json();
  },

  lqcsUwaveChannels: async () => {
    const res = await fetch(`${API_BASE}/api/lqcs/uwave/channels`);
    return res.json();
  },

  // gateway _uwave_set_freq 读 data.freq_hz（见 lqcs_gateway/server.py:473-478）；
  // 原实现误发 { Hz } 导致设频永远拿到 None，这里与后端契约对齐。
  lqcsUwaveSetFreq: async (device: string, ch: number, freqHz: number) => {
    const res = await fetch(`${API_BASE}/api/lqcs/uwave/set_freq`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device, ch, freq_hz: freqHz }),
    });
    return res.json();
  },

  /** LO 微波源输出开关（gateway /uwave/set_output，吃 { device, ch, on }）。 */
  lqcsUwaveSetOutput: async (device: string, ch: number, on: boolean) => {
    const res = await fetch(`${API_BASE}/api/lqcs/uwave/set_output`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device, ch, on }),
    });
    return res.json();
  },

  lqcsRegistryStatus: async () => {
    const res = await fetch(`${API_BASE}/api/lqcs/registry/status`);
    return res.json();
  },

  lqcsRegistrySwitch: async (target: string) => {
    const res = await fetch(`${API_BASE}/api/lqcs/registry/switch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target }),
    });
    return res.json();
  },

  lqcsDataSessions: async (user?: string) => {
    const q = user ? `?user=${encodeURIComponent(user)}` : "";
    const res = await fetch(`${API_BASE}/api/lqcs/data/sessions${q}`);
    return res.json();
  },

  lqcsDataDatasets: async (path: string) => {
    const res = await fetch(`${API_BASE}/api/lqcs/data/datasets?path=${encodeURIComponent(path)}`);
    return res.json();
  },

  lqcsDataDataset: async (path: string, id: string, maxRows = 2000) => {
    const q = `path=${encodeURIComponent(path)}&id=${encodeURIComponent(id)}&max_rows=${maxRows}`;
    const res = await fetch(`${API_BASE}/api/lqcs/data/dataset?${q}`);
    return res.json();
  },

  // ── 微服务进程管理（Express /api/services/* → service_control.py）─────────
  // 只有 SERVICES 白名单里的服务可控；lqcs_gateway 是 external_python，会拒绝自动启停。

  serviceHealth: async () => {
    const res = await fetch(`${API_BASE}/api/services/health`);
    return res.json();
  },

  serviceProcess: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/services/${encodeURIComponent(name)}/process`);
    return res.json();
  },

  serviceControl: async (name: string, action: "start" | "stop" | "restart") => {
    const res = await fetch(`${API_BASE}/api/services/${encodeURIComponent(name)}/${action}`, {
      method: "POST",
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok || payload?.ok === false) {
      throw new Error(payload?.error || `HTTP ${res.status}`);
    }
    return payload;
  },

  /**
   * Execute experiment code
   * 默认 producer 语义：返回 queued 时自动轮询到终态，调用方拿到的仍是"结果"。
   */
  executeExperiment: async (code: string, timeout = 300) => {
    const res = await fetch(`${API_BASE}/api/quantum/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, timeout }),
    });
    const payload = await res.json();
    if (isQueuedJob(payload)) {
      const job = await waitForQuantumJob(payload.job_id, { timeoutMs: timeout * 1000 });
      return flattenQuantumJob(payload, job);
    }
    return payload;
  },

  /**
   * Get/Set offline mode for quantum service
   */
  quantumMode: async (mode?: "online" | "offline" | "auto") => {
    if (mode) {
      const res = await fetch(`${API_BASE}/api/quantum/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      return res.json();
    } else {
      const res = await fetch(`${API_BASE}/api/quantum/mode`);
      return res.json();
    }
  },

  // ── qiskit 后端（本地 Aer 模拟，与真机 sq.* 并列的第三个后端）──────────────
  //
  // qiskit 是**可选依赖**：/qiskit/health 永远返回 200，靠 `available` 字段
  // 告诉前端能不能真跑。所以前端不要用 try/catch 当"是否可用"的判据。

  /**
   * qiskit 后端可用性 / 版本 / 执行方式（进程内 or 子进程）
   */
  /**
   * 实验后端状态（lqcs 真机 / qiskit 模拟 / 离线回放）
   *
   * 唯一配置在 server/config/fallback_config.json 的
   * `quantum_service.backends`；mode(online/offline/auto) 只是兼容别名。
   *
   * 返回：{ active, hardware, order, backends: [{name, kind, available, reason}] }
   * 后端不可用是**状态**不是错误，所以不 throw；拿不到就返回 available=false。
   */
  quantumBackends: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/backends`);
    if (!res.ok) {
      return { active: null, hardware: false, order: [], backends: [], error: `HTTP ${res.status}` };
    }
    return res.json();
  },

  /**
   * 设置实验后端的运行期偏好（只影响进程内 auto 顺序，不写回配置文件）
   *
   * @param name 后端名（"lqcs" / "qiskit" / "offline_sim"），传 "auto" 清除偏好
   */
  quantumPreferBackend: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/quantum/backends`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prefer: name }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload?.error || `HTTP ${res.status}`);
    return payload;
  },

  qiskitHealth: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/qiskit/health`);
    if (!res.ok) {
      return { available: false, backend: "qiskit", error: `HTTP ${res.status}` };
    }
    return res.json();
  },

  /**
   * qiskit 后端支持的实验目录（不需要装 qiskit 也能调）
   *
   * 返回：{ experiments: [...], coverage: {...} }
   * 每个实验带 approximation（exact/model）、params 说明、metrics 名单。
   */
  qiskitExperiments: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/qiskit/experiments`);
    const payload = await res.json();
    if (!res.ok) throw new Error(payload?.error || `HTTP ${res.status}`);
    return payload;
  },

  /**
   * 用 qiskit/Aer 跑一个实验（同步返回，不走 job 队列）
   *
   * 结果信封与离线合成路径同构：data / metrics / plotPath，
   * 外加 backend="qiskit"、unit_system="qiskit_normalized"、approximation。
   *
   * 注意：`status` 可能是 qiskit_completed / qiskit_unavailable /
   * qiskit_timeout / qiskit_error —— 后三者**不算抛异常**，是把错误当数据
   * 带回来了，所以这里不 throw，调用方按 status 分流。
   */
  qiskitRun: async (params: {
    experiment?: string;
    qubit?: string;
    params?: Record<string, unknown>;
    shots?: number;
    seed?: number;
    /** QASM2 源码：传了就忽略 experiment，直接跑自定义线路 */
    circuit?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qiskit/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    const payload = await res.json();
    // 502（服务没起）才会走到这里，其余状态码都带完整 payload
    if (res.status === 502) {
      throw new Error(payload?.error || "quantum service unreachable");
    }
    return payload;
  },

  /**
   * List offline datasets
   */
  listOfflineDatasets: async (params?: { qubit?: string; experiment_type?: string; date?: string }) => {    const searchParams = new URLSearchParams();
    if (params?.qubit) searchParams.set("qubit", params.qubit);
    if (params?.experiment_type) searchParams.set("experiment_type", params.experiment_type);
    if (params?.date) searchParams.set("date", params.date);
    const query = searchParams.toString() ? `?${searchParams.toString()}` : "";
    const res = await fetch(`${API_BASE}/api/quantum/datasets${query}`);
    return res.json();
  },

  // ── Experiment Configs (stored locally) ────────────────────────────────────

  getExperimentConfigs: async () => {
    const res = await fetch(`${API_BASE}/api/experiments/configs`);
    return res.json();
  },

  updateExperimentConfig: async (type: string, config: Partial<ExperimentConfig>) => {
    const res = await fetch(`${API_BASE}/api/experiments/configs/${type}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(config),
    });
    return res.json();
  },

  // ── Jobs (Microservice Mode) ─────────────────────────────────────────────────

  /**
   * Run experiment code via Quantum microservice.
   * 阶段 19：`/execute` 默认 producer 语义（立刻回 queued），这里负责轮询到终态，
   * 因此调用方仍按"同步返回结果"来用；`onProgress` 可选，用于排队/运行中的提示。
   */
  runExperiment: async (code: string, options?: {
    taskId?: string;
    timeout?: number;
    onProgress?: (job: QuantumJobState) => void;
  }): Promise<ExperimentRunResult> => {
    const timeout = options?.timeout || 300;
    const res = await fetch(`${API_BASE}/api/quantum/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code,
        task_id: options?.taskId || `task_${Date.now()}`,
        timeout,
      }),
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      throw new Error(errorData.error || `Execution failed: HTTP ${res.status}`);
    }

    const payload = await res.json();

    // producer 语义：排队成功但没有结果 —— 轮询到终态再返回。
    // 用 experimentResultFrom 统一摊平：dataset_ids / job_id / success 都在，
    // 一键绘图链路靠它拿最新 dataset_num，停止按钮靠它拿 job_id。
    if (isQueuedJob(payload)) {
      const job = await waitForQuantumJob(payload.job_id, {
        timeoutMs: timeout * 1000,
        onProgress: options?.onProgress,
      });
      // job（终态）在后覆盖 submit 的 "queued"，保证 status / result 取终态值
      return experimentResultFrom({ ...(payload as Record<string, unknown>), ...(job as Record<string, unknown>) }, payload.job_id);
    }

    return experimentResultFrom(payload as Record<string, unknown>);
  },

  /**
   * Run experiment with polling (for backwards compatibility)
   * 走 `runExperiment`，它内部已经把 queued 轮询到终态，这里只做旧格式转换。
   */
  runAsync: async (code: string, options?: {
    plotCommand?: string;
    analysisPrompt?: string;
    autoAnalyze?: boolean;
    model?: string;
    _modelProvider?: string;
    _modelBaseUrl?: string;
    temperature?: number;
  }) => {
    // Try microservice endpoint first
    try {
      const result = await api.runExperiment(code, { timeout: 300 });
      // Convert to legacy JobResult format
      return {
        id: result.task_id,
        status: result.status === "success" ? "completed" : result.status,
        stdout: result.stdout,
        stderr: result.stderr,
        error: result.error || "",
        submittedAt: Date.now(),
        completedAt: result.status !== "busy" ? Date.now() : undefined,
      };
    } catch (e) {
      // Fallback to legacy endpoint
      const res = await fetch(`${API_BASE}/job`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, ...options }),
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
        throw new Error(errorData.error || errorData.message || `Job submission failed: HTTP ${res.status}`);
      }

      return res.json();
    }
  },

  /**
   * Wait for legacy Express job result (`GET /job/{id}`).
   * 微服务作业请用 `waitForQuantumJob`（`/api/quantum/jobs/{id}`）；这里保留给老接口。
   */
  waitForJob: async (jobId: string, onProgress?: (job: JobResult) => void): Promise<JobResult> => {
    // Validate jobId
    if (!jobId || jobId === 'undefined' || jobId === 'null') {
      return Promise.reject(new Error('Invalid job ID'));
    }

    const maxPolls = 60;  // 60 second timeout
    let pollCount = 0;

    return new Promise((resolve, reject) => {
      const poll = async () => {
        pollCount++;

        // Timeout after 60 seconds
        if (pollCount > maxPolls) {
          reject(new Error('Job polling timeout'));
          return;
        }

        try {
          const res = await fetch(`${API_BASE}/job/${jobId}`);

          // Handle HTTP error status codes
          if (!res.ok) {
            if (res.status === 404) {
              // Job not found - may not exist yet, keep polling
              setTimeout(poll, 1000);
              return;
            }
            if (res.status === 503) {
              // Service unavailable (e.g., in microservices mode)
              const errorData = await res.json().catch(() => ({}));
              reject(new Error(errorData.error || 'Service unavailable in microservices mode'));
              return;
            }
            // Other errors
            const errorData = await res.json().catch(() => ({}));
            reject(new Error(errorData.error || `HTTP ${res.status}`));
            return;
          }

          const job: JobResult = await res.json();
          if (onProgress) onProgress(job);
          if (job.status === "completed" || job.status === "failed" || job.status === "cancelled") {
            resolve(job);
          } else {
            setTimeout(poll, 1000);
          }
        } catch (e) {
          // Network error
          reject(e);
        }
      };
      poll();
    });
  },

  listJobs: async () => {
    const res = await fetch(`${API_BASE}/jobs`);
    return res.json();
  },

  cancelJob: async (jobId: string) => {
    const res = await fetch(`${API_BASE}/job/${jobId}`, { method: "DELETE" });
    return res.json();
  },

  plotUrl: (jobId: string) => `${API_BASE}/plot/${jobId}`,

  measureMetrics: async (qubit: string): Promise<Metrics> => {
    const code = `
import sq
q = s['${qubit}']
print(f"readout_fidelity=0.95 t1=2500.0 gate_fidelity=0.992")
`;
    try {
      // Use microservice endpoint directly
      const result = await api.runExperiment(code, { timeout: 60 });
      const metrics: Metrics = {};
      const match = result.stdout.match(/readout_fidelity=([0-9.]+)/);
      if (match) metrics.readout_fidelity = parseFloat(match[1]);
      const t1Match = result.stdout.match(/t1=([0-9.]+)/);
      if (t1Match) metrics.t1 = parseFloat(t1Match[1]);
      const gateMatch = result.stdout.match(/gate_fidelity=([0-9.]+)/);
      if (gateMatch) metrics.gate_fidelity = parseFloat(gateMatch[1]);
      return metrics;
    } catch (e) {
      // Fallback to legacy endpoint
      const { jobId } = await fetch(`${API_BASE}/job`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      }).then(r => r.json());

      const result = await api.waitForJob(jobId);
      const metrics: Metrics = {};
      const match = result.stdout.match(/readout_fidelity=([0-9.]+)/);
      if (match) metrics.readout_fidelity = parseFloat(match[1]);
      const t1Match = result.stdout.match(/t1=([0-9.]+)/);
      if (t1Match) metrics.t1 = parseFloat(t1Match[1]);
      const gateMatch = result.stdout.match(/gate_fidelity=([0-9.]+)/);
      if (gateMatch) metrics.gate_fidelity = parseFloat(gateMatch[1]);
      return metrics;
    }
  },

  // ── Workflows ────────────────────────────────────────────────────────────

  submitWorkflow: async (data: {
    name?: string;
    nodes: WorkflowNode[];
    context?: Record<string, string>;
  }) => {
    const res = await fetch(`${API_BASE}/api/workflow/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  waitForWorkflow: async (workflowId: string, onProgress?: (status: WorkflowStatus) => void, timeoutMs = 0): Promise<WorkflowStatus> => {
    return new Promise((resolve, reject) => {
      let timedOut = false;
      const timer = timeoutMs ? setTimeout(() => { timedOut = true; reject(new Error("Workflow timeout")); }, timeoutMs) : null;
      const poll = async () => {
        try {
          const res = await fetch(`${API_BASE}/api/workflow/status`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workflowId }),
          });
          const status: WorkflowStatus = await res.json();
          if (!timedOut) {
            if (onProgress) onProgress(status);
            if (status.status === "completed" || status.status === "failed" || status.status === "cancelled") {
              if (timer) clearTimeout(timer);
              resolve(status);
            } else {
              setTimeout(poll, 2000);
            }
          }
        } catch (e) {
          if (!timedOut) {
            if (timer) clearTimeout(timer);
            reject(e);
          }
        }
      };
      poll();
    });
  },

  cancelWorkflow: async (workflowId: string) => {
    const res = await fetch(`${API_BASE}/api/workflow/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ workflowId }),
    });
    return res.json();
  },

  // ── 硬件通道（task_queue lane）────────────────────────────────────────────
  // 一次拿到：谁占着通道、排队中的流程（带位置）、排队中的实验数
  //
  // 走 Express 代理（/api/tasks/lane）。但 Express 是「改了源文件要手动重启」的服务，
  // 而 Next dev server 会热更新——于是经常出现「前端已经是新版、Express 还是老版」，
  // 代理路由 404 会返回 HTML，直接 res.json() 会抛 "Unexpected token '<'"。
  // 所以这里带一个直连兜底：task_queue 每个响应都带 Access-Control-Allow-Origin: *，
  // GET 属于简单请求，不需要预检，浏览器可以直连。

  getLane: async (): Promise<LaneSnapshot> => {
    if (!laneProxyMissing) {
      try {
        const res = await fetch(`${API_BASE}/api/tasks/lane`, { cache: "no-store" });
        const ct = res.headers.get("content-type") || "";
        if (res.ok && ct.includes("application/json")) {
          return await res.json();
        }
        // 404 + text/html → Express 还没加载这条代理路由，之后直接走直连
        if (res.status === 404) laneProxyMissing = true;
      } catch {
        /* 网络层失败也走兜底 */
      }
    }
    const direct = await fetch(queueDirectUrl("/lane"), { cache: "no-store" });
    if (!direct.ok) throw new Error(`task_queue /lane HTTP ${direct.status}`);
    return direct.json();
  },

  releaseLease: async (leaseId: string) => {
    const body = JSON.stringify({ lease_id: leaseId });
    if (!laneProxyMissing) {
      try {
        const res = await fetch(`${API_BASE}/api/tasks/lease/release`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
        });
        if (res.ok) return res.json();
        if (res.status === 404) laneProxyMissing = true;
      } catch {
        /* fall through to direct */
      }
    }
    // 直连时用 text/plain 规避 CORS 预检（服务端只按 Content-Length 读 body，不看类型）
    const direct = await fetch(queueDirectUrl("/lease/release"), {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body,
    });
    return direct.json();
  },

  runNode: async (node: WorkflowNode, context: Record<string, string>) => {
    const res = await fetch(`${API_BASE}/api/run-node`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node, context }),
    });
    return res.json();
  },

  // ── Workflow Persistence ─────────────────────────────────────────────────
  // 存档统一是 `.qwf` 文本（服务端 data/workflows/*.qwf）：
  // 列表 → GET /api/workflows；读 → GET /api/workflows/:id；
  // 存 → POST/PUT /api/workflows（服务端把画布转成 .qwf 再落盘）。

  listSavedWorkflows: async () => {
    const res = await fetch(`${API_BASE}/api/workflows`);
    const data = await res.json();
    // 服务端返回 { ok, workflows: [...] }；老代码期望的是数组
    return Array.isArray(data) ? data : (data?.workflows ?? []);
  },

  getWorkflow: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/workflows/${encodeURIComponent(id)}`);
    return res.json();
  },

  saveWorkflow: async (data: {
    id?: string;
    name?: string;
    nodes: unknown[];
    edges: unknown[];
    context?: Record<string, unknown>;
    workflow?: Record<string, unknown>;
    baseIr?: unknown;
  }) => {
    const method = data.id ? "PUT" : "POST";
    const url = data.id ? `${API_BASE}/api/workflows/${encodeURIComponent(data.id)}` : `${API_BASE}/api/workflows`;
    const res = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  deleteWorkflow: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/workflows/${encodeURIComponent(id)}`, { method: "DELETE" });
    return res.json();
  },

  // ── `.qwf` 文本工作流 DSL（见 docs/DSL_DESIGN.md）─────────────────────────

  /** 列出服务端的 `.qwf` 示例（运行期 data/workflows/examples/*.qwf，回落到仓库根 qwf_scripts/examples/*.qwf）。 */
  listQwfExamples: async (includeText = false) => {
    const res = await fetch(`${API_BASE}/api/workflow/qwf_examples`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ includeText }),
    });
    return res.json();
  },

  /** `.qwf` 文本 → 画布节点图（返回 { ok, canvas, ir, qwf }）。 */
  qwfToCanvas: async (payload: { text?: string; path?: string }) => {
    const res = await fetch(`${API_BASE}/api/workflow/qwf_to_canvas`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /** 画布节点图 → `.qwf` 文本（返回 { ok, ir, qwf, equivalent, diff }）。 */
  canvasToQwf: async (payload: {
    id?: string;
    name?: string;
    nodes: unknown[];
    edges: unknown[];
    context?: Record<string, unknown>;
    workflow?: Record<string, unknown>;
    baseIr?: unknown;
  }) => {
    const res = await fetch(`${API_BASE}/api/workflow/canvas_to_qwf`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /** 单条 IR 语句 → `.qwf` 片段（节点详情页的 "DSL" 标签页用）。 */
  stmtToQwf: async (stmt: unknown) => {
    const res = await fetch(`${API_BASE}/api/workflow/stmt_to_qwf`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stmt }),
    });
    return res.json();
  },

  /**
   * 运行 IR（画布的统一运行入口）。
   * 返回 { ok, workflowId, status, dryRun, irHash, warnings }；
   * 进度用 `waitForWorkflow` 轮询（节点名 = IR 语句的 `as` 别名）。
   */
  runIr: async (payload: {
    ir: unknown;
    context?: Record<string, unknown>;
    dryRun?: boolean;
  }) => {
    const res = await fetch(`${API_BASE}/api/workflow/run_ir`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  // ── Workflow Runs ────────────────────────────────────────────────────────

  listWorkflowRuns: async (
    workflowId?: string,
    workflowName?: string,
    opts?: { summary?: boolean; limit?: number; offset?: number },
  ): Promise<WorkflowRunListResponse> => {
    const params = new URLSearchParams();
    if (workflowId) params.set("workflowId", workflowId);
    if (workflowName) params.set("workflowName", workflowName);
    if (opts?.summary) params.set("summary", "1");
    if (opts?.limit) params.set("limit", String(opts.limit));
    if (opts?.offset) params.set("offset", String(opts.offset));
    const res = await fetch(`${API_BASE}/api/workflow-runs?${params}`);
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    const normalized = normalizeWorkflowRunList(body);
    // 非 2xx 时无条件带上 HTTP 状态码：响应体解析失败（body=null）时
    // normalize 只给得出「形状不对」，缺了状态码就没法定位是哪一层挂的。
    if (!res.ok) {
      const statusText = `HTTP ${res.status} from /api/workflow-runs`;
      if (!normalized.error) return { ...normalized, error: statusText };
      if (normalized.error.includes(statusText)) return normalized;
      return { ...normalized, error: `${statusText}: ${normalized.error}` };
    }
    return normalized;
  },

  /** 单条 run 完整体（侧栏摘要点开时才拉，含 nodes/context/ir）。 */
  getWorkflowRun: async (runId: string) => {
    const res = await fetch(`${API_BASE}/api/workflow-runs/${encodeURIComponent(runId)}`);
    return res.json();
  },

  getWorkflowStats: async (workflowId: string) => {
    const res = await fetch(`${API_BASE}/api/workflow-runs/stats/${workflowId}`);
    return res.json();
  },

  deleteWorkflowRun: async (runId: string) => {
    const res = await fetch(`${API_BASE}/api/workflow-runs/${runId}`, { method: "DELETE" });
    return res.json();
  },

  // ── Templates ────────────────────────────────────────────────────────────

  listTemplates: async () => {
    const res = await fetch(`${API_BASE}/api/templates`);
    return res.json();
  },

  saveTemplate: async (data: {
    name: string;
    type: string;
    config: Record<string, unknown>;
    tags?: string[];
    author?: string;
    version?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/templates`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  deleteTemplate: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/templates/${id}`, { method: "DELETE" });
    return res.json();
  },

  // ── LLM Models ───────────────────────────────────────────────────────────

  listModels: async () => {
    const res = await fetch(`${API_BASE}/api/models`);
    return res.json();
  },

  getModel: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/models/${id}`);
    return res.json();
  },

  createModel: async (data: {
    name: string;
    provider: string;
    modelId: string;
    baseUrl?: string;
    enabled?: boolean;
    capabilities?: string[];
    config?: Record<string, unknown>;
  }) => {
    const res = await fetch(`${API_BASE}/api/models`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  updateModel: async (id: string, data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/models/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  deleteModel: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/models/${id}`, { method: "DELETE" });
    return res.json();
  },

  testModel: async (data: {
    modelName: string;
    message: string;
    systemPrompt?: string;
    temperature?: number;
    maxTokens?: number;
    sessionId?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/chat/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  // ── Chat Sessions ────────────────────────────────────────────────────────

  listChatSessions: async () => {
    const res = await fetch(`${API_BASE}/api/chat/sessions`);
    return res.json();
  },

  createChatSession: async (modelId: string, modelName: string) => {
    const res = await fetch(`${API_BASE}/api/chat/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ modelId, modelName }),
    });
    return res.json();
  },

  getChatSession: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/chat/sessions/${id}`);
    return res.json();
  },

  deleteChatSession: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/chat/sessions/${id}`, { method: "DELETE" });
    return res.json();
  },

  // ── Analysis Service ────────────────────────────────────────────────────

  plotHistoricalDataset: async (name: string, path: string, command: string) => {
    const res = await fetch(`${API_BASE}/api/analysis/plot/historical`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, path, command }),
    });
    return res.json();
  },

  // 新版绘图 API - 根据实验类型自动选择绘图配置，返回 Base64 图像
  plotExperimentDataset: async (name: string, path: string) => {
    const res = await fetch(`${API_BASE}/api/analysis/plot/experiments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, path }),
    });
    return res.json();
  },

  /**
   * Get/Set offline mode for analysis service
   */
  analysisMode: async (mode?: "online" | "offline" | "auto") => {
    if (mode) {
      const res = await fetch(`${API_BASE}/api/analysis/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      return res.json();
    } else {
      const res = await fetch(`${API_BASE}/api/analysis/mode`);
      return res.json();
    }
  },

  /**
   * List offline datasets (via analysis service)
   */
  listOfflineDatasetsViaAnalysis: async (params?: { qubit?: string; experiment_type?: string; date?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.qubit) searchParams.set("qubit", params.qubit);
    if (params?.experiment_type) searchParams.set("experiment_type", params.experiment_type);
    if (params?.date) searchParams.set("date", params.date);
    const query = searchParams.toString() ? `?${searchParams.toString()}` : "";
    const res = await fetch(`${API_BASE}/api/analysis/datasets/offline${query}`);
    return res.json();
  },

  /**
   * Plot offline dataset (from HDF5)
   */
  plotOfflineDataset: async (params: { dataset_id: string; command?: string }) => {
    const res = await fetch(`${API_BASE}/api/analysis/plot/offline`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Plot offline dataset with qter.fitData() style commands (v2)
   * Supports the same command format as online plotting
   */
  plotOfflineDatasetV2: async (params: { dataset_id: string; command?: string }) => {
    const res = await fetch(`${API_BASE}/api/analysis/plot/offline/v2`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Unified plot API - automatically chooses online/offline based on dataset_id
   *
   * @param params.name - Dataset name for online plotting
   * @param params.path - Path for online plotting
   * @param params.dataset_id - Dataset ID for offline plotting (HDF5)
   * @param params.command - Plot command (default: qter.fitData())
   */
  plotDataset: async (params: {
    name?: string;
    path?: string;
    dataset_id?: string;
    command?: string;
  }) => {
    // If dataset_id is provided, use offline v2 plotting
    if (params.dataset_id) {
      const res = await fetch(`${API_BASE}/api/analysis/plot/offline/v2`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dataset_id: params.dataset_id,
          command: params.command || "qter.fitData(do_plot=True)",
        }),
      });
      return res.json();
    }

    // Otherwise use online plotting
    const res = await fetch(`${API_BASE}/api/analysis/plot/experiments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: params.name,
        path: params.path,
        command: params.command,
      }),
    });
    return res.json();
  },

  /**
   * 厂商 qter.fitData 出图（子进程桥，不依赖 measure_scripts 路径探测）。
   *
   * 与 /api/analysis/plot/experiments 的区别：后者在 analysis_service 进程内跑，
   * 需要 _find_qmclaw_root() 找到含 measure_scripts 的祖先目录（本机没有 → 502）；
   * 这个端点用 lqcs conda 解释器跑 server/scripts/fitdata_runner.py，能直接用厂商栈。
   *
   * 返回体里的 image_url 是站内相对路径（/plots/xxx.png），这里补成绝对 URL 放进 image，
   * 便于前端和离线 v2（base64）共用一个 <img src>。
   */
  plotVendorFitdata: async (params: {
    dataset_num: number;
    session_path: string[];
    command?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/analysis/plot/vendor/fitdata`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_num: params.dataset_num,
        session_path: params.session_path,
        command: params.command,
      }),
    });
    const data = (await res.json()) as Record<string, unknown>;
    const imageUrl = typeof data?.image_url === "string" ? data.image_url : "";
    if (data?.success && imageUrl) {
      data.image = imageUrl.startsWith("http") ? imageUrl : `${API_BASE}${imageUrl}`;
    }
    return data;
  },

  // ── Variant Generation API ────────────────────────────────────────────────────

  /**
   * Get list of supported variant types
   */
  getVariantTypes: async () => {
    const res = await fetch(`${API_BASE}/api/analysis/variants/types`);
    return res.json();
  },

  /**
   * Generate a data variant from source dataset
   *
   * @param source_dataset_id - Source dataset ID to generate variant from
   * @param variant_type - Type of variant (noise_scale, amplitude_drift, etc.)
   * @param params - Variant parameters
   * @param seed - Optional random seed for reproducibility
   */
  generateVariant: async (params: {
    source_dataset_id: string;
    variant_type: string;
    params?: Record<string, number | string | boolean>;
    seed?: number;
  }) => {
    const res = await fetch(`${API_BASE}/api/analysis/variants/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * List generated variants
   *
   * @param source_id - Optional source dataset ID to filter by
   */
  listVariants: async (source_id?: string) => {
    const query = source_id ? `?source_id=${encodeURIComponent(source_id)}` : '';
    const res = await fetch(`${API_BASE}/api/analysis/variants/list${query}`);
    return res.json();
  },

  /**
   * Plot a generated variant
   *
   * @param variant_id - Variant ID to plot
   */
  plotVariant: async (variant_id: string) => {
    const res = await fetch(`${API_BASE}/api/analysis/variants/plot`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ variant_id }),
    });
    return res.json();
  },

  runAnalysis: async (command: string, expType?: string) => {
    const r = await fetch(`${API_BASE}/api/experiments/run-analysis`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command, expType }),
    });
    if (!r.ok) throw new Error(`API ${r.status}: ${await r.text()}`);
    return r.json();
  },

  analyzePlot: async (data: {
    analysis_output?: string;
    modelName?: string;
    systemPrompt?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/chat/analyze-plot`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  // ── Image Service ────────────────────────────────────────────────────────

  classifyImages: async (params: {
    folderPath: string;
    backend?: string;
    reviewThreshold?: number;
    marginThreshold?: number;
  }) => {
    const res = await fetch(`${API_BASE}/api/image/classify/folder`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  classifySingle: async (imagePath: string, backend = "pytorch") => {
    const res = await fetch(`${API_BASE}/api/image/classify/single`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ imagePath, backend }),
    });
    return res.json();
  },

  classifyLatestExperiment: async (params: {
    qubit: string;
    experimentType?: string;
    backend?: string;
    reviewThreshold?: number;
    marginThreshold?: number;
  }) => {
    const res = await fetch(`${API_BASE}/api/classify/latest-experiment`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  getModelInfo: async () => {
    const res = await fetch(`${API_BASE}/api/image/model/info`);
    return res.json();
  },

  getClassificationStats: async (sinceHours = 24) => {
    const res = await fetch(`${API_BASE}/api/classify/stats?sinceHours=${sinceHours}`);
    return res.json();
  },

  trainModel: async (params: {
    epochs?: number;
    batchSize?: number;
    imbalanceMode?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/image/train`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  // ── Agent Service ────────────────────────────────────────────────────────

  agentChat: async (message: string, mode = "react", context?: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/agent/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, mode, context }),
    });
    return res.json();
  },

  agentChatStream: async function* (
    message: string,
    mode = "react",
    context?: Record<string, unknown>
  ): AsyncGenerator<{ type: string; data: any }> {
    const response = await fetch(`${API_BASE}/api/agent/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, mode, context }),
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }

    const reader = response.body?.getReader();
    if (!reader) throw new Error("No response body");

    const decoder = new TextDecoder();
    let buffer = "";

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (line.startsWith("event: ")) {
            const eventType = line.slice(7).trim();
            const dataLineIdx = lines.indexOf(line) + 1;
            if (dataLineIdx < lines.length && lines[dataLineIdx].startsWith("data: ")) {
              const data = JSON.parse(lines[dataLineIdx].slice(6));
              yield { type: eventType, data };
            }
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  agentChatSSE: async (message: string, mode = "react", context?: Record<string, unknown>) => {
    const response = await fetch(`${API_BASE}/api/agent/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, mode, context }),
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const text = await response.text();
    const events: { type: string; data: any }[] = [];
    const eventBlocks = text.split(/\n\n(?=event:)/);

    for (const block of eventBlocks) {
      if (!block.trim()) continue;

      const lines = block.split("\n");
      let eventType = "";
      const allDataLines = block.match(/^data: (.+)$/gm) || [];

      for (const line of lines) {
        if (line.startsWith("event: ")) {
          eventType = line.slice(7).trim();
        }
      }

      const jsonData = allDataLines.map(l => l.slice(6)).join("");

      if (eventType && jsonData) {
        try {
          const data = JSON.parse(jsonData);
          events.push({ type: eventType, data });
        } catch (e) {
          console.warn("Failed to parse SSE data:", jsonData);
        }
      }
    }

    return events;
  },

  agentGetModes: async () => {
    const res = await fetch(`${API_BASE}/api/agent/modes`);
    return res.json();
  },

  agentResetSession: async () => {
    const res = await fetch(`${API_BASE}/api/agent/reset`, { method: "POST" });
    return res.json();
  },

  // ── Hermes Agent ──────────────────────────────────────────────────────────

  hermesChat: async (message: string, model?: string, base_url?: string, enabled_toolsets?: string[], session_id?: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, model, base_url, enabled_toolsets, session_id }),
    });
    return res.json();
  },

  hermesChatStream: async function* (
    message: string,
    model?: string,
    session_id?: string
  ): AsyncGenerator<{ type: string; data: any }> {
    const response = await fetch(`${API_BASE}/api/hermes/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, model, session_id }),
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const reader = response.body?.getReader();
    if (!reader) throw new Error("No response body");

    const decoder = new TextDecoder();
    let buffer = "";
    let currentEventType = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        let cleanLine = line;
        if (cleanLine.startsWith('SSE: ')) {
          const pipeIdx = cleanLine.indexOf('|');
          if (pipeIdx > 0) {
            cleanLine = cleanLine.substring(pipeIdx + 1).trimStart();
          }
        }

        if (cleanLine.startsWith("event: ")) {
          currentEventType = cleanLine.slice(7).trim();
        } else if (cleanLine.startsWith("data: ")) {
          const jsonData = cleanLine.slice(6);
          try {
            const data = JSON.parse(jsonData);
            yield { type: currentEventType || "message", data };
            currentEventType = "";
          } catch (e) {
            console.warn("Failed to parse SSE data:", jsonData);
          }
        }
      }
    }
  },

  hermesGetModels: async () => {
    const res = await fetch(`${API_BASE}/api/hermes/models`);
    return res.json();
  },

  // ── Hermes Sessions ──────────────────────────────────────────────────────────

  hermesGetSessions: async () => {
    const res = await fetch(`${API_BASE}/api/hermes/sessions`);
    return res.json();
  },

  hermesGetSession: async (sessionId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/sessions/${encodeURIComponent(sessionId)}`);
    return res.json();
  },

  hermesGetSessionMessages: async (sessionId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/sessions/${encodeURIComponent(sessionId)}/messages`);
    return res.json();
  },

  hermesDeleteSession: async (sessionId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    });
    return res.json();
  },

  // ── Hermes Memory ────────────────────────────────────────────────────────────

  hermesGetMemory: async () => {
    const res = await fetch(`${API_BASE}/api/hermes/memory`);
    return res.json();
  },

  hermesAddMemory: async (target: 'memory' | 'user', content: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/memory/add`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, content }),
    });
    return res.json();
  },

  hermesEditMemory: async (target: 'memory' | 'user', old_text: string, content: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/memory/edit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, old_text, content }),
    });
    return res.json();
  },

  hermesDeleteMemory: async (target: 'memory' | 'user', old_text: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/memory/delete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, old_text }),
    });
    return res.json();
  },

  // ── Hermes Skills ────────────────────────────────────────────────────────────

  hermesGetSkills: async () => {
    const res = await fetch(`${API_BASE}/api/hermes/skills`);
    return res.json();
  },

  hermesGetSkill: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/skills/${encodeURIComponent(name)}`);
    return res.json();
  },

  hermesToggleSkill: async (name: string, enabled: boolean) => {
    const action = enabled ? 'enable' : 'disable';
    const res = await fetch(`${API_BASE}/api/hermes/skills/${encodeURIComponent(name)}/${action}`, {
      method: "POST",
    });
    return res.json();
  },

  hermesUpdateSkill: async (name: string, updates: { description?: string }) => {
    const res = await fetch(`${API_BASE}/api/hermes/skills/${encodeURIComponent(name)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updates),
    });
    return res.json();
  },

  hermesDeleteSkill: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/skills/${encodeURIComponent(name)}`, {
      method: "DELETE",
    });
    return res.json();
  },

  exportSkills: async () => {
    // 获取所有 skills
    const data = await api.hermesGetSkills();
    return data.skills || [];
  },

  // ── Hermes Cron ─────────────────────────────────────────────────────────────

  hermesGetCronJobs: async () => {
    const res = await fetch(`${API_BASE}/api/hermes/cron`);
    return res.json();
  },

  hermesCreateCronJob: async (data: {
    name: string;
    schedule: string;
    task_type: 'quantum' | 'hermes' | 'script';
    prompt?: string;
    model?: string;
    skills?: string[];
    qubit?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  hermesDeleteCronJob: async (jobId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron/${encodeURIComponent(jobId)}`, {
      method: "DELETE",
    });
    return res.json();
  },

  hermesPauseCronJob: async (jobId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron/${encodeURIComponent(jobId)}/pause`, {
      method: "POST",
    });
    return res.json();
  },

  hermesResumeCronJob: async (jobId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron/${encodeURIComponent(jobId)}/resume`, {
      method: "POST",
    });
    return res.json();
  },

  hermesRunCronJob: async (jobId: string) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron/${encodeURIComponent(jobId)}/run`, {
      method: "POST",
    });
    return res.json();
  },

  hermesUpdateCronJob: async (jobId: string, updates: {
    name?: string;
    schedule?: string;
    prompt?: string;
    skills?: string[];
    model?: string;
    provider?: string;
    enabled?: boolean;
    deliver?: string;
    script?: string;
    workdir?: string;
    continuity?: boolean;
    no_agent?: boolean;
    monitor_script?: string;
    monitor_url?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/hermes/cron/${encodeURIComponent(jobId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updates),
    });
    return res.json();
  },

  // ── Memory & Reflection ──────────────────────────────────────────────────

  memoryListEpisodes: async (limit = 50, qubit?: string, status?: string) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/episodes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit, qubit, status }),
    });
    return res.json();
  },

  memoryGetEpisode: async (episodeId: string) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/episodes/${episodeId}`);
    return res.json();
  },

  memoryArchiveEpisode: async (episodeId: string) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/episodes/${episodeId}`, {
      method: "DELETE",
    });
    return res.json();
  },

  memoryListSkills: async () => {
    const res = await fetch(`${API_BASE}/api/agent/memory/skills`);
    return res.json();
  },

  memoryDeleteSkill: async (skillId: string) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/skills/${skillId}`, {
      method: "DELETE",
    });
    return res.json();
  },

  memoryStats: async () => {
    const res = await fetch(`${API_BASE}/api/agent/memory/stats`);
    return res.json();
  },

  memoryRecall: async (task: string, qubit?: string) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/recall`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task, qubit }),
    });
    return res.json();
  },

  memoryReflect: async (episodeId?: string, task?: string, resultData?: any) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/reflect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ episode_id: episodeId, task, result_data: resultData }),
    });
    return res.json();
  },

  // ── Agent 会话（分级记忆 session） ────────────────────────────────────────

  agentGetSessions: async (limit = 50) => {
    const res = await fetch(`${API_BASE}/api/agent/memory/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit }),
    });
    return res.json();
  },

  agentGetSessionMessages: async (sessionId: string) => {
    const res = await fetch(
      `${API_BASE}/api/agent/memory/sessions/${encodeURIComponent(sessionId)}`
    );
    return res.json();
  },

  // ── MCP Tools ────────────────────────────────────────────────────────────

  getMcpTools: async () => {
    const res = await fetch(`${API_BASE}/api/mcp-tools`);
    return res.json();
  },

  createMcpTool: async (data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/mcp-tools`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  updateMcpTool: async (id: string, data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/mcp-tools/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  deleteMcpTool: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/mcp-tools/${id}`, { method: "DELETE" });
    return res.json();
  },

  /** 测试调用某个 MCP 工具（原先在 AgentToolsPanel 里写死了 http://localhost:3002，
   *  会绕开 NEXT_PUBLIC_API_URL —— 网关换端口时这一个按钮就废了）。 */
  testMcpTool: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/mcp-tools/${encodeURIComponent(id)}/test`, {
      method: "POST",
    });
    return res.json();
  },

  // ── Skills ──────────────────────────────────────────────────────────────

  getSkills: async () => {
    const res = await fetch(`${API_BASE}/api/skills`);
    return res.json();
  },

  createSkill: async (data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/skills`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  updateSkill: async (id: string, data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/skills/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return res.json();
  },

  deleteSkill: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/skills/${id}`, { method: "DELETE" });
    return res.json();
  },

  matchSkills: async (message: string) => {
    const res = await fetch(`${API_BASE}/api/skills/match?message=${encodeURIComponent(message)}`);
    return res.json();
  },

  executeSkill: async (skillId: string, params: Record<string, string>) => {
    const res = await fetch(`${API_BASE}/api/skills/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ skill_id: skillId, params }),
    });
    return res.json();
  },

  importSkills: async (skills: unknown[]) => {
    const res = await fetch(`${API_BASE}/api/skills/import`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ skills }),
    });
    return res.json();
  },

  // ── QubitClient (VLM Image Analysis) ──────────────────────────────────────

  /**
   * 获取 QubitClient 健康状态
   */
  qubitHealth: async () => {
    const res = await fetch(`${API_BASE}/api/qubitclient/health`);
    return res.json();
  },

  /**
   * 获取支持的实验类型列表
   */
  qubitGetFamilies: async () => {
    const res = await fetch(`${API_BASE}/api/qubitclient/families`);
    return res.json();
  },

  /**
   * Q1: 描述图表
   */
  qubitDescribe: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/describe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Q2: 分类实验结果
   */
  qubitClassify: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/classify`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Q3: 科学推理
   */
  qubitReasoning: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/reasoning`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Q4: 评估拟合
   */
  qubitAssessFit: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/assess_fit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Q5: 提取参数
   */
  qubitExtractParams: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/extract_params`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * Q6: 评估状态
   */
  qubitEvaluate: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/evaluate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  /**
   * 完整分析 (Q1-Q6)
   */
  qubitAnalyzeFull: async (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => {
    const res = await fetch(`${API_BASE}/api/qubitclient/analyze_full`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  // ── QCA (Quantum Calibration Agent) ───────────────────────────────────────

  qcaCapabilities: async () => {
    const res = await fetch(`${API_BASE}/api/qca/capabilities`);
    return res.json();
  },

  qcaSchema: async (name: string) => {
    const res = await fetch(`${API_BASE}/api/qca/schema/${encodeURIComponent(name)}`);
    return res.json();
  },

  qcaRun: async (params: { experiment_name: string; params?: Record<string, unknown>; notes?: string }) => {
    const res = await fetch(`${API_BASE}/api/qca/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  qcaLab: async (params: {
    action: string;
    experiment_name?: string;
    experiment_id?: string;
    array_name?: string;
    last_n?: number;
    filter_type?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/qca/lab`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  qcaHistory: async (last?: number, type?: string) => {
    const params = new URLSearchParams();
    if (last) params.append("last", last.toString());
    if (type) params.append("type", type);
    const query = params.toString() ? `?${params.toString()}` : "";
    const res = await fetch(`${API_BASE}/api/qca/history${query}`);
    return res.json();
  },

  qcaHistoryDetail: async (id: string) => {
    const res = await fetch(`${API_BASE}/api/qca/history/${encodeURIComponent(id)}`);
    return res.json();
  },

  qcaWorkflows: async () => {
    const res = await fetch(`${API_BASE}/api/qca/workflows`);
    return res.json();
  },

  qcaChat: async (params: { message: string; thread_id?: string }) => {
    const res = await fetch(`${API_BASE}/api/qca/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    return res.json();
  },

  // ── Tier2 模板库（状态机单步动作模板，B2/B3 契约）─────────────────────
  // 注意：这里的 /api/templates 是 workflow 整条 QWF 模板，粒度不同；
  // 单步动作模板库走 /api/quantum/qubit/templates，证据/提醒走 /api/quantum/tier3/*。

  tier2Templates: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates`);
    return res.json();
  },

  tier2TemplateWrite: async (payload: {
    edge: string;
    fn: string;
    success: boolean;
    params?: Record<string, unknown>;
    scope?: string;
    source?: string;
    run_id?: string;
    note?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/write`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  tier2TemplateOutcome: async (payload: {
    template_id?: string;
    id?: string;
    edge?: string;
    fn?: string;
    success: boolean;
    run_id?: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/outcome`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  tier2TemplateRefresh: async (payload: { limit?: number } = {}) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  tier2TemplateRetire: async (payload: { template_id?: string; id?: string; reason?: string }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/retire`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  tier2TemplateReset: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    return res.json();
  },

  /**
   * 统一模板目录（只读）：workflow `.qwf` 序列 + Tier2 单步模板合一。
   * 后端 `services/common/template_catalog.py` → GET /qubit/templates/catalog，
   * 响应 `{ success, ok, total, count, limit, offset, items, filters }`。
   * items 里 sequence 条目只给摘要 + path（不解析内部步骤）；
   * step 条目平铺 schema v2 的 14 字段并带 fingerprint。
   */
  tier2TemplateCatalog: async (params: {
    kind?: string;
    chip?: string;
    qubit?: string;
    scope?: string;
    keyword?: string;
    limit?: number;
    offset?: number;
  } = {}) => {
    const q = new URLSearchParams();
    if (params.kind) q.set("kind", params.kind);
    if (params.chip) q.set("chip", params.chip);
    if (params.qubit) q.set("qubit", params.qubit);
    if (params.scope) q.set("scope", params.scope);
    if (params.keyword) q.set("keyword", params.keyword);
    if (params.limit !== undefined) q.set("limit", String(params.limit));
    if (params.offset !== undefined) q.set("offset", String(params.offset));
    const qs = q.toString();
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/catalog${qs ? `?${qs}` : ""}`);
    return res.json();
  },

  /** 重新启用已 retire 的模板（幂等）。后端 server.py `_handle_qubit_template_enable`。 */
  tier2TemplateEnable: async (payload: {
    template_id?: string;
    id?: string;
    fingerprint?: string;
    enabled?: boolean;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/enable`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /** 有界编辑适用范围 / 参数默认值 / 参数区间。后端 `_handle_qubit_template_update_scope`。 */
  tier2TemplateUpdateScope: async (payload: {
    template_id?: string;
    id?: string;
    fingerprint?: string;
    changes?: {
      applicability?: { chip?: string | null; qubits?: string[]; scope?: string | null };
      param_defaults?: Record<string, unknown>;
      param_ranges?: Record<string, unknown>;
    };
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/update_scope`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /** 二次确认硬删除（需 confirm:true + expect_fingerprint）。后端 `_handle_qubit_template_delete`。 */
  tier2TemplateDelete: async (payload: {
    template_id?: string;
    id?: string;
    fingerprint?: string;
    expect_fingerprint?: string;
    confirm?: boolean;
  }) => {
    const res = await fetch(`${API_BASE}/api/quantum/qubit/templates/delete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  /**
   * 判据阈值（只读）。由兄弟任务 t37 提供 GET /api/quantum/criteria，
   * 透传 server/config/lab_criteria.json 原结构、字段名不改。
   * 接口未上线时前端只显示「阈值未提供」，**不硬编码任何阈值数字**。
   */
  quantumCriteria: async () => {
    const res = await fetch(`${API_BASE}/api/quantum/criteria`);
    const text = await res.text();
    let body: unknown = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = null;
    }
    return { ok: res.ok, status: res.status, body };
  },

  tier3Evidence: async (fingerprint?: string) => {
    const q = fingerprint ? `?fingerprint=${encodeURIComponent(fingerprint)}` : "";
    const res = await fetch(`${API_BASE}/api/quantum/tier3/evidence${q}`);
    return res.json();
  },

  tier3SuggestionMark: async (suggestion_id: string, status: "acknowledged" | "ignored" | "pending") => {
    const res = await fetch(`${API_BASE}/api/quantum/tier3/suggestions/mark`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ suggestion_id, status }),
    });
    return res.json();
  },
};
