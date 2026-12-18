/**
 * 自动抽取的接口契约（由 api.ts 抽取，勿手改）
 * 用途：「最小重建包」的前后端字段契约基线
 * 生成方式：只保留类型声明与客户端方法签名，运行时实现（fetch/axios/函数体）已剔除
 */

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

export interface WorkflowRunListResponse {
  runs: WorkflowRun[];
  count: number;
  error?: string;
}

export interface TreeNode {
  name: string;
  path: string[];
  hasChildren: boolean;
}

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

export type ChipCriteria = {
  metric?: string;
  thresholds?: { unusable?: number; weak_but_usable?: number; good?: number; [key: string]: number | undefined };
  version?: string | number;
  source?: string;
};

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

/* ── 客户端方法签名契约 ─────────────────────────────────────────── */

export type ApiClientContract = {
  ping: () => Promise<unknown>;
  getQuickStatus: () => Promise<unknown>;
  getServerStatus: () => Promise<unknown>;
  startServices: () => Promise<unknown>;
  listExperiments: () => Promise<unknown>;
  listQubits: () => Promise<unknown>;
  chipTopology: () => Promise<ChipTopologyResponse>;
  chipState: (window: ChipStateWindow, batch?: string) => Promise<ChipStateResponse>;
  chipBatches: (batch?: string) => Promise<ChipBatchesResponse>;
  chipManual: () => Promise<ChipManualResponse>;
  chipManualWrite: (req: ChipManualWriteRequest) => Promise<ChipManualWriteResponse>;
  chipManualRollback: (snapshotId: string, actor?: string) => Promise<{ ok: boolean; error?: string; restored_from?: string }>;
  chipManualExport: (window?: ChipStateWindow, batch?: string) => Promise<{
    ok: boolean;
    error?: string;
    rows?: Array<Record<string, unknown>>;
    csv?: string;
    stats?: { program_verdict?: Record<string, number>; manual_status?: Record<string, number> };
    count?: number;
  }>;
  getQubitParams: (name: string) => Promise<unknown>;
  setQubitParams: (name: string, params: Record<string, number | null>) => Promise<unknown>;
  listSessions: () => Promise<unknown>;
  switchSession: (path: string[]) => Promise<unknown>;
  getSessionTree: (maxDepth?: number) => Promise<unknown>;
  listDatasets: (path: string) => Promise<unknown>;
  registryWritebackPreview: (payload: { name: string; datasets?: Array<string | number>; run_id?: string; metrics?: Record<string, unknown>; source_kind?: "fit_metrics" | "dataset"; rationale?: string; source_metrics?: Record<string, unknown>; suggested_by?: "fixed_program" | "agent"; snapshots?: Record<string, Record<string, unknown>>; }) => Promise<unknown>;
  registryWritebackApply: (payload: { name: string; datasets?: Array<string | number>; run_id?: string; metrics?: Record<string, unknown>; source_kind?: "fit_metrics" | "dataset"; rationale?: string; source_metrics?: Record<string, unknown>; suggested_by?: "fixed_program" | "agent"; snapshots?: Record<string, Record<string, unknown>>; dry_run?: boolean; confirm?: boolean; confirm_high_risk?: boolean | Array<string | number> | Record<string, boolean>; high_risk_confirmed_by?: string; }) => Promise<unknown>;
  registryWritebackRecords: (filters?: { name?: string; qubit?: string; since?: string; until?: string; result?: "ok" | "failed" | "all"; limit?: number; }) => Promise<unknown>;
  lqcsStack: (log?: string) => Promise<unknown>;
  lqcsStackStart: (component?: string) => Promise<unknown>;
  lqcsStackStop: (component?: string) => Promise<unknown>;
  lqcsUwaveChannels: () => Promise<unknown>;
  lqcsUwaveSetFreq: (device: string, ch: number, freqHz: number) => Promise<unknown>;
  lqcsUwaveSetOutput: (device: string, ch: number, on: boolean) => Promise<unknown>;
  lqcsRegistryStatus: () => Promise<unknown>;
  lqcsRegistrySwitch: (target: string) => Promise<unknown>;
  lqcsDataSessions: (user?: string) => Promise<unknown>;
  lqcsDataDatasets: (path: string) => Promise<unknown>;
  lqcsDataDataset: (path: string, id: string, maxRows?: number) => Promise<unknown>;
  serviceHealth: () => Promise<unknown>;
  serviceProcess: (name: string) => Promise<unknown>;
  serviceControl: (name: string, action: "start" | "stop" | "restart") => Promise<unknown>;
  executeExperiment: (code: string, timeout?: number) => Promise<unknown>;
  quantumMode: (mode?: "online" | "offline" | "auto") => Promise<unknown>;
  quantumBackends: () => Promise<unknown>;
  quantumPreferBackend: (name: string) => Promise<unknown>;
  qiskitHealth: () => Promise<unknown>;
  qiskitExperiments: () => Promise<unknown>;
  qiskitRun: (params: { experiment?: string; qubit?: string; params?: Record<string, unknown>; shots?: number; seed?: number; circuit?: string; }) => Promise<unknown>;
  listOfflineDatasets: (params?: { qubit?: string; experiment_type?: string; date?: string }) => Promise<unknown>;
  getExperimentConfigs: () => Promise<unknown>;
  updateExperimentConfig: (type: string, config: Partial<ExperimentConfig>) => Promise<unknown>;
  runExperiment: (code: string, options?: { taskId?: string; timeout?: number; onProgress?: (job: QuantumJobState) => void; }) => Promise<ExperimentRunResult>;
  runAsync: (code: string, options?: { plotCommand?: string; analysisPrompt?: string; autoAnalyze?: boolean; model?: string; _modelProvider?: string; _modelBaseUrl?: string; temperature?: number; }) => Promise<unknown>;
  waitForJob: (jobId: string, onProgress?: (job: JobResult) => void) => Promise<JobResult>;
  listJobs: () => Promise<unknown>;
  cancelJob: (jobId: string) => Promise<unknown>;
  plotUrl: (jobId: string) => string;
  measureMetrics: (qubit: string) => Promise<Metrics>;
  submitWorkflow: (data: { name?: string; nodes: WorkflowNode[]; context?: Record<string, string>; }) => Promise<unknown>;
  waitForWorkflow: (workflowId: string, onProgress?: (status: WorkflowStatus) => void, timeoutMs?: number) => Promise<WorkflowStatus>;
  cancelWorkflow: (workflowId: string) => Promise<unknown>;
  getLane: () => Promise<LaneSnapshot>;
  releaseLease: (leaseId: string) => Promise<unknown>;
  runNode: (node: WorkflowNode, context: Record<string, string>) => Promise<unknown>;
  listSavedWorkflows: () => Promise<unknown>;
  getWorkflow: (id: string) => Promise<unknown>;
  saveWorkflow: (data: { id?: string; name?: string; nodes: unknown[]; edges: unknown[]; context?: Record<string, unknown>; workflow?: Record<string, unknown>; baseIr?: unknown; }) => Promise<unknown>;
  deleteWorkflow: (id: string) => Promise<unknown>;
  listQwfExamples: (includeText?: boolean) => Promise<unknown>;
  qwfToCanvas: (payload: { text?: string; path?: string }) => Promise<unknown>;
  canvasToQwf: (payload: { id?: string; name?: string; nodes: unknown[]; edges: unknown[]; context?: Record<string, unknown>; workflow?: Record<string, unknown>; baseIr?: unknown; }) => Promise<unknown>;
  stmtToQwf: (stmt: unknown) => Promise<unknown>;
  runIr: (payload: { ir: unknown; context?: Record<string, unknown>; dryRun?: boolean; }) => Promise<unknown>;
  listWorkflowRuns: (workflowId?: string, workflowName?: string, opts?: { summary?: boolean; limit?: number; offset?: number }) => Promise<WorkflowRunListResponse>;
  getWorkflowRun: (runId: string) => Promise<unknown>;
  getWorkflowStats: (workflowId: string) => Promise<unknown>;
  deleteWorkflowRun: (runId: string) => Promise<unknown>;
  listTemplates: () => Promise<unknown>;
  saveTemplate: (data: { name: string; type: string; config: Record<string, unknown>; tags?: string[]; author?: string; version?: string; }) => Promise<unknown>;
  deleteTemplate: (id: string) => Promise<unknown>;
  listModels: () => Promise<unknown>;
  getModel: (id: string) => Promise<unknown>;
  createModel: (data: { name: string; provider: string; modelId: string; baseUrl?: string; enabled?: boolean; capabilities?: string[]; config?: Record<string, unknown>; }) => Promise<unknown>;
  updateModel: (id: string, data: Record<string, unknown>) => Promise<unknown>;
  deleteModel: (id: string) => Promise<unknown>;
  testModel: (data: { modelName: string; message: string; systemPrompt?: string; temperature?: number; maxTokens?: number; sessionId?: string; }) => Promise<unknown>;
  listChatSessions: () => Promise<unknown>;
  createChatSession: (modelId: string, modelName: string) => Promise<unknown>;
  getChatSession: (id: string) => Promise<unknown>;
  deleteChatSession: (id: string) => Promise<unknown>;
  plotHistoricalDataset: (name: string, path: string, command: string) => Promise<unknown>;
  plotExperimentDataset: (name: string, path: string) => Promise<unknown>;
  analysisMode: (mode?: "online" | "offline" | "auto") => Promise<unknown>;
  listOfflineDatasetsViaAnalysis: (params?: { qubit?: string; experiment_type?: string; date?: string }) => Promise<unknown>;
  plotOfflineDataset: (params: { dataset_id: string; command?: string }) => Promise<unknown>;
  plotOfflineDatasetV2: (params: { dataset_id: string; command?: string }) => Promise<unknown>;
  plotDataset: (params: { name?: string; path?: string; dataset_id?: string; command?: string; }) => Promise<unknown>;
  plotVendorFitdata: (params: { dataset_num: number; session_path: string[]; command?: string; }) => Promise<unknown>;
  getVariantTypes: () => Promise<unknown>;
  generateVariant: (params: { source_dataset_id: string; variant_type: string; params?: Record<string, number | string | boolean>; seed?: number; }) => Promise<unknown>;
  listVariants: (source_id?: string) => Promise<unknown>;
  plotVariant: (variant_id: string) => Promise<unknown>;
  runAnalysis: (command: string, expType?: string) => Promise<unknown>;
  analyzePlot: (data: { analysis_output?: string; modelName?: string; systemPrompt?: string; }) => Promise<unknown>;
  classifyImages: (params: { folderPath: string; backend?: string; reviewThreshold?: number; marginThreshold?: number; }) => Promise<unknown>;
  classifySingle: (imagePath: string, backend?: string) => Promise<unknown>;
  classifyLatestExperiment: (params: { qubit: string; experimentType?: string; backend?: string; reviewThreshold?: number; marginThreshold?: number; }) => Promise<unknown>;
  getModelInfo: () => Promise<unknown>;
  getClassificationStats: (sinceHours?: number) => Promise<unknown>;
  trainModel: (params: { epochs?: number; batchSize?: number; imbalanceMode?: string; }) => Promise<unknown>;
  agentChat: (message: string, mode?: string, context?: Record<string, unknown>) => Promise<unknown>;
  agentChatStream: (message: string, mode?: string, context?: Record<string, unknown>) => AsyncGenerator<{ type: string; data: any }>;
  agentChatSSE: (message: string, mode?: string, context?: Record<string, unknown>) => Promise<unknown>;
  agentGetModes: () => Promise<unknown>;
  agentResetSession: () => Promise<unknown>;
  hermesChat: (message: string, model?: string, base_url?: string, enabled_toolsets?: string[], session_id?: string) => Promise<unknown>;
  hermesChatStream: (message: string, model?: string, session_id?: string) => AsyncGenerator<{ type: string; data: any }>;
  hermesGetModels: () => Promise<unknown>;
  hermesGetSessions: () => Promise<unknown>;
  hermesGetSession: (sessionId: string) => Promise<unknown>;
  hermesGetSessionMessages: (sessionId: string) => Promise<unknown>;
  hermesDeleteSession: (sessionId: string) => Promise<unknown>;
  hermesGetMemory: () => Promise<unknown>;
  hermesAddMemory: (target: 'memory' | 'user', content: string) => Promise<unknown>;
  hermesEditMemory: (target: 'memory' | 'user', old_text: string, content: string) => Promise<unknown>;
  hermesDeleteMemory: (target: 'memory' | 'user', old_text: string) => Promise<unknown>;
  hermesGetSkills: () => Promise<unknown>;
  hermesGetSkill: (name: string) => Promise<unknown>;
  hermesToggleSkill: (name: string, enabled: boolean) => Promise<unknown>;
  hermesUpdateSkill: (name: string, updates: { description?: string }) => Promise<unknown>;
  hermesDeleteSkill: (name: string) => Promise<unknown>;
  exportSkills: () => Promise<unknown>;
  hermesGetCronJobs: () => Promise<unknown>;
  hermesCreateCronJob: (data: { name: string; schedule: string; task_type: 'quantum' | 'hermes' | 'script'; prompt?: string; model?: string; skills?: string[]; qubit?: string; }) => Promise<unknown>;
  hermesDeleteCronJob: (jobId: string) => Promise<unknown>;
  hermesPauseCronJob: (jobId: string) => Promise<unknown>;
  hermesResumeCronJob: (jobId: string) => Promise<unknown>;
  hermesRunCronJob: (jobId: string) => Promise<unknown>;
  hermesUpdateCronJob: (jobId: string, updates: { name?: string; schedule?: string; prompt?: string; skills?: string[]; model?: string; provider?: string; enabled?: boolean; deliver?: string; script?: string; workdir?: string; continuity?: boolean; no_agent?: boolean; monitor_script?: string; monitor_url?: string; }) => Promise<unknown>;
  memoryListEpisodes: (limit?: number, qubit?: string, status?: string) => Promise<unknown>;
  memoryGetEpisode: (episodeId: string) => Promise<unknown>;
  memoryArchiveEpisode: (episodeId: string) => Promise<unknown>;
  memoryListSkills: () => Promise<unknown>;
  memoryDeleteSkill: (skillId: string) => Promise<unknown>;
  memoryStats: () => Promise<unknown>;
  memoryRecall: (task: string, qubit?: string) => Promise<unknown>;
  memoryReflect: (episodeId?: string, task?: string, resultData?: any) => Promise<unknown>;
  agentGetSessions: (limit?: number) => Promise<unknown>;
  agentGetSessionMessages: (sessionId: string) => Promise<unknown>;
  getMcpTools: () => Promise<unknown>;
  createMcpTool: (data: Record<string, unknown>) => Promise<unknown>;
  updateMcpTool: (id: string, data: Record<string, unknown>) => Promise<unknown>;
  deleteMcpTool: (id: string) => Promise<unknown>;
  testMcpTool: (id: string) => Promise<unknown>;
  getSkills: () => Promise<unknown>;
  createSkill: (data: Record<string, unknown>) => Promise<unknown>;
  updateSkill: (id: string, data: Record<string, unknown>) => Promise<unknown>;
  deleteSkill: (id: string) => Promise<unknown>;
  matchSkills: (message: string) => Promise<unknown>;
  executeSkill: (skillId: string, params: Record<string, string>) => Promise<unknown>;
  importSkills: (skills: unknown[]) => Promise<unknown>;
  qubitHealth: () => Promise<unknown>;
  qubitGetFamilies: () => Promise<unknown>;
  qubitDescribe: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitClassify: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitReasoning: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitAssessFit: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitExtractParams: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitEvaluate: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qubitAnalyzeFull: (params: { image: string; experiment_family: string; language?: 'en' | 'zh' }) => Promise<unknown>;
  qcaCapabilities: () => Promise<unknown>;
  qcaSchema: (name: string) => Promise<unknown>;
  qcaRun: (params: { experiment_name: string; params?: Record<string, unknown>; notes?: string }) => Promise<unknown>;
  qcaLab: (params: { action: string; experiment_name?: string; experiment_id?: string; array_name?: string; last_n?: number; filter_type?: string; }) => Promise<unknown>;
  qcaHistory: (last?: number, type?: string) => Promise<unknown>;
  qcaHistoryDetail: (id: string) => Promise<unknown>;
  qcaWorkflows: () => Promise<unknown>;
  qcaChat: (params: { message: string; thread_id?: string }) => Promise<unknown>;
  tier2Templates: () => Promise<unknown>;
  tier2TemplateWrite: (payload: { edge: string; fn: string; success: boolean; params?: Record<string, unknown>; scope?: string; source?: string; run_id?: string; note?: string; }) => Promise<unknown>;
  tier2TemplateOutcome: (payload: { template_id?: string; id?: string; edge?: string; fn?: string; success: boolean; run_id?: string; }) => Promise<unknown>;
  tier2TemplateRefresh: (payload?: { limit?: number }) => Promise<unknown>;
  tier2TemplateRetire: (payload: { template_id?: string; id?: string; reason?: string }) => Promise<unknown>;
  tier2TemplateReset: () => Promise<unknown>;
  tier2TemplateCatalog: (params?: { kind?: string; chip?: string; qubit?: string; scope?: string; keyword?: string; limit?: number; offset?: number; }) => Promise<unknown>;
  tier2TemplateEnable: (payload: { template_id?: string; id?: string; fingerprint?: string; enabled?: boolean; }) => Promise<unknown>;
  tier2TemplateUpdateScope: (payload: { template_id?: string; id?: string; fingerprint?: string; changes?: { applicability?: { chip?: string | null; qubits?: string[]; scope?: string | null }; param_defaults?: Record<string, unknown>; param_ranges?: Record<string, unknown>; }; }) => Promise<unknown>;
  tier2TemplateDelete: (payload: { template_id?: string; id?: string; fingerprint?: string; expect_fingerprint?: string; confirm?: boolean; }) => Promise<unknown>;
  quantumCriteria: () => Promise<unknown>;
  tier3Evidence: (fingerprint?: string) => Promise<unknown>;
  tier3SuggestionMark: (suggestion_id: string, status: "acknowledged" | "ignored" | "pending") => Promise<unknown>;
};

/* ── 未能可靠提取签名的方法 ───────────────────────────────────── */
// （无）
