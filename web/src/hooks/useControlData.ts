"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  controlApi,
  DemoJob,
  LegacyJob,
  PairState,
  PairStateTable,
  QuantumJob,
  QubitState,
  QubitStateTable,
  ScopeSummary,
  ScopesResponse,
  WorkflowCanvas,
  WorkflowRun,
} from "@/lib/controlApi";

/** 轮询间隔（ms）。插件页是"跟随后端"的展示面，3 秒一次足够跟手又不至于压后端。 */
const POLL_MS = 3000;

/**
 * scopes 端点拿不到时的兜底（老后端 / 服务没重启）。
 * 兜底只留单比特一张图：pair 图要两比特 + 耦合器，
 * 后端没表态前不凭空画（演示按钮仍可用，它自己会报错）。
 */
const FALLBACK_SCOPES: ScopeSummary[] = [
  { scope: "qubit", label: "单比特六态", enabled: true, reason: "scopes 端点不可用，按旧行为只显示单比特", source: "structure" },
  { scope: "pair", label: "双比特 CZ", enabled: true, reason: "scopes 端点不可用，按结构表兜底显示 CZ 图", source: "structure" },
];

/** 演示默认耦合器（真机上的耦合器名）。 */
const DEFAULT_COUPLER = "c2";

/**
 * run 的轻量指纹：只取会影响界面展示的字段。
 * 3s 轮询返回的 run 是新对象，只要指纹没变就复用上一帧的对象引用，
 * 避免 QwfRunsPanel 的 shown / ReactFlow 因引用抖动而重挂载。
 */
function runFingerprint(r: WorkflowRun): string {
  return [
    r.id,
    r.workflowId,
    r.workflowName,
    r.status,
    r.startedAt ?? "",
    r.completedAt ?? "",
    r.totalDuration ?? "",
    r.outcome ?? "",
    r.dryRun ?? "",
    r.backend ?? "",
    typeof r.source === "string" ? r.source.length : 0,
    r.statements === undefined || r.statements === null ? 0 : 1,
    r.ir === undefined || r.ir === null ? 0 : 1,
    Array.isArray(r.nodes) ? r.nodes.length : 0,
  ].join("|");
}

/** 逐项复用未变化的旧 run 对象；全都未变时连数组引用一起复用。 */
function mergeRuns(prev: WorkflowRun[], next: WorkflowRun[]): WorkflowRun[] {
  if (prev.length !== next.length) return next;
  let changed = false;
  const merged = next.map((n, i) => {
    const p = prev[i];
    if (p && runFingerprint(p) === runFingerprint(n)) return p;
    changed = true;
    return n;
  });
  return changed ? merged : prev;
}


export interface ControlData {
  stateTable: QubitStateTable | null;
  /** 当前芯片启用了哪几张状态图（qubit / pair / pulse / tunable），以及启用依据。 */
  scopes: ScopeSummary[];
  scopeInfo: ScopesResponse | null;
  /** 正在看哪张状态图；默认单比特六态。 */
  currentScope: string;
  setCurrentScope: (scope: string) => void;
  qubits: string[];
  selectedQubit: string;
  setSelectedQubit: (name: string) => void;
  qubitState: QubitState | null;
  /** CZ 图的第二只比特（与 selectedQubit 组成一对）。 */
  secondQubit: string;
  setSecondQubit: (name: string) => void;
  /** 演示用的耦合器名。 */
  coupler: string;
  setCoupler: (name: string) => void;
  /** pair scope 下当前这对的实际状态。 */
  pairState: PairState | null;
  /** pair scope 的状态表（与单比特表同形）。 */
  pairStateTable: PairStateTable | null;
  /** 最近一次演示作业（running 时前端自己轮询）。 */
  demoJob: DemoJob | null;
  demoError: string | null;
  /** 启动一次「单比特 → CZ」演示。 */
  startDemo: (options?: {
    qubits?: string[];
    coupler?: string;
    mode?: "run" | "script";
    stages?: "all" | "single" | "cz";
    /** 演练前重置演练证据（默认 true），让状态图从 unknown 重新演。 */
    reset_before_run?: boolean;
  }) => Promise<void>;
  quantumJobs: QuantumJob[];
  legacyJobs: LegacyJob[];
  runs: WorkflowRun[];
  activeRun: WorkflowRun | null;
  /**
   * 给流程图节点上色用的运行：聚焦的演示阶段优先，否则最近一次运行。
   *
   * 演示分 17 段、每段一条工作流；只看 activeRun 会让用户点第 3 段却看到
   * 最后一段的图，误以为"流程图只有一个实验"。
   */
  canvasRun: WorkflowRun | null;
  /** 聚焦的演示阶段工作流（null = 自动跟随最近一次运行）。 */
  focusWorkflowId: string | null;
  focusDemoStage: (workflowId: string | null) => void;
  canvas: WorkflowCanvas | null;
  /** 按 workflowId 查已缓存画布（历史作业选中时复用，不触发新请求）。 */
  canvasForWorkflow: (workflowId: string) => WorkflowCanvas | null;
  loading: boolean;
  error: string | null;
  /** 部分端点失败时的降级提示（不阻断其它面板）。 */
  partialErrors: string[];
  lastUpdated: number | null;
  refresh: () => void;
}

export function useControlData(): ControlData {
  const [stateTable, setStateTable] = useState<QubitStateTable | null>(null);
  const [scopes, setScopes] = useState<ScopeSummary[]>([]);
  const [scopeInfo, setScopeInfo] = useState<ScopesResponse | null>(null);
  const [currentScope, setCurrentScope] = useState<string>("qubit");
  const [qubits, setQubits] = useState<string[]>([]);
  const [selectedQubit, setSelectedQubit] = useState<string>("");
  const [qubitState, setQubitState] = useState<QubitState | null>(null);
  const [secondQubit, setSecondQubit] = useState<string>("q1");
  const [coupler, setCoupler] = useState<string>(DEFAULT_COUPLER);
  const [pairState, setPairState] = useState<PairState | null>(null);
  const [pairStateTable, setPairStateTable] = useState<PairStateTable | null>(null);
  const [demoJob, setDemoJob] = useState<DemoJob | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [quantumJobs, setQuantumJobs] = useState<QuantumJob[]>([]);
  const [legacyJobs, setLegacyJobs] = useState<LegacyJob[]>([]);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [canvas, setCanvas] = useState<WorkflowCanvas | null>(null);
  /**
   * 演示阶段的"聚焦"工作流：点某一阶段就看那一段的 QWF 流程图。
   *
   * 没有它，画布只会跟着「最近一次运行」走 —— 演示有 17 段，用户点击
   * 第 3 段却看到第 17 段的单条图，就会以为流程图只有一个实验。
   */
  const [focusWorkflowId, setFocusWorkflowId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [partialErrors, setPartialErrors] = useState<string[]>([]);
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);
  const [tick, setTick] = useState(0);

  // 画布按 run 的 workflowId 取；记录上一个取过的 id，避免每次轮询重复请求。
  const canvasFor = useRef<{ id: string; canvas: WorkflowCanvas | null }>({
    id: "",
    canvas: null,
  });

  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      // 用 allSettled：单个端点挂掉（例：后端 python 服务没重启导致 state-table 502）
      // 不应该把整页数据清空，只有"全部失败"才算致命错误。
      const results = await Promise.allSettled([
        // pair scope 走它自己的状态表端点（/qubit/state-table?scope=pair 依赖
        // 芯片能力档案，档案没启用 pair 时会报 scope_disabled）。
        currentScope === "pair"
          ? controlApi.pairStateTable()
          : controlApi.stateTable(currentScope),
        controlApi.qubits(),
        controlApi.quantumJobs(),
        controlApi.legacyJobs(),
        controlApi.workflowRuns(),
        controlApi.scopes(),
      ]);

      if (cancelled) return;

      const labels = [
        "state-table",
        "qubits",
        "quantum-jobs",
        "legacy-jobs",
        "workflow-runs",
        "scopes",
      ];
      const partial: string[] = [];
      results.forEach((r, i) => {
        if (r.status === "rejected") {
          partial.push(
            `${labels[i]}: ${r.reason instanceof Error ? r.reason.message : String(r.reason)}`
          );
        }
      });

      const ok = <T,>(i: number, fallback: T): T =>
        results[i].status === "fulfilled"
          ? ((results[i] as PromiseFulfilledResult<T>).value ?? fallback)
          : fallback;

      const table = ok<QubitStateTable | null>(0, null);
      if (currentScope === "pair") setPairStateTable(table);
      const qubitList = ok<{ qubits?: string[] }>(1, { qubits: [] });
      const qJobs = ok<{ jobs?: QuantumJob[] }>(2, { jobs: [] });
      const lJobs = ok<LegacyJob[]>(3, []);
      const runList = ok<{ runs?: WorkflowRun[] }>(4, { runs: [] });
      const scopeData = ok<ScopesResponse | null>(5, null);

      setStateTable(table);
      setQubits(qubitList?.qubits ?? []);
      setQuantumJobs(qJobs?.jobs ?? []);
      setLegacyJobs(Array.isArray(lJobs) ? lJobs : []);
      setRuns((prev) => mergeRuns(prev, runList?.runs ?? []));
      setScopeInfo(scopeData);
      setScopes(scopeData?.scopes ?? FALLBACK_SCOPES);
      // 全挂才是致命错误；部分失败降级为提示，页面其余部分照常展示。
      setError(partial.length === results.length ? partial.join("；") : null);
      setPartialErrors(partial.length === results.length ? [] : partial);
      setLastUpdated(Date.now());
      if (!cancelled) setLoading(false);
    };

    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [tick, currentScope]);

  // 没选比特时默认取第一个
  useEffect(() => {
    if (!selectedQubit && qubits.length > 0) {
      setSelectedQubit(qubits[0]);
    }
  }, [qubits, selectedQubit]);

  // 单比特状态（换了比特就重新拉）
  useEffect(() => {
    if (!selectedQubit) {
      setQubitState(null);
      return;
    }
    let cancelled = false;
    const load = async () => {
      try {
        const st = await controlApi.qubitState(selectedQubit, currentScope);
        if (!cancelled) setQubitState(st);
      } catch {
        if (!cancelled) setQubitState(null);
      }
    };
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [selectedQubit, currentScope]);

  // 双比特状态：看 pair 图时拉；演示作业在跑的时候也拉（状态图要跟着演练动）。
  const demoRunning = demoJob?.status === "running";
  useEffect(() => {
    if (currentScope !== "pair" && !demoRunning) {
      setPairState(null);
      return;
    }
    const a = selectedQubit;
    const b = secondQubit;
    if (!a || !b || a === b) {
      setPairState(null);
      return;
    }
    let cancelled = false;
    const load = async () => {
      try {
        const st = await controlApi.pairState([a, b]);
        if (!cancelled) setPairState(st);
      } catch {
        if (!cancelled) setPairState(null);
      }
    };
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [selectedQubit, secondQubit, currentScope, demoRunning]);

  // 演示作业：running 时按 1.5 秒轮询，跑完就停。
  useEffect(() => {
    if (!demoJob?.job_id) return;
    if (demoJob.status !== "running") return;
    let cancelled = false;
    const load = async () => {
      try {
        const res = await controlApi.demoScenarioStatus(demoJob.job_id);
        if (!cancelled && res?.job) setDemoJob(res.job);
      } catch {
        /* 轮询失败不打断作业，下一轮再试 */
      }
    };
    const timer = setInterval(load, 1500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [demoJob?.job_id, demoJob?.status]);

  const startDemo = useCallback(
    async (options?: {
      qubits?: string[];
      coupler?: string;
      mode?: "run" | "script";
      stages?: "all" | "single" | "cz";
      reset_before_run?: boolean;
    }) => {
      const qubits =
        options?.qubits ?? [selectedQubit, secondQubit].filter(Boolean);
      const payload = {
        qubits,
        coupler: options?.coupler ?? coupler,
        mode: options?.mode ?? "run",
        stages: options?.stages ?? "all",
        // 演练前重置演练证据（只清演练通道，不碰台账）：状态图从 unknown 重演。
        reset_before_run: options?.reset_before_run ?? true,
      };
      setDemoError(null);
      try {
        const res = await controlApi.demoScenario(payload);
        if (res?.job_id) {
          // 先占位，后端返回完整作业对象后由轮询刷新。
          setDemoJob({
            job_id: res.job_id,
            status: "running",
            params: payload,
            stages: [],
          });
        } else {
          setDemoError(res?.error ?? "演示作业没有返回 job_id");
        }
      } catch (err) {
        setDemoError(err instanceof Error ? err.message : String(err));
      }
    },
    [selectedQubit, secondQubit, coupler]
  );

  /** 当前"活跃"的 run：优先取正在运行的，没有就取最近一次。 */
  const activeRun = useMemo<WorkflowRun | null>(() => {
    if (runs.length === 0) return null;
    const running = runs.find((r) =>
      ["running", "pending", "queued", "started"].includes(
        String(r.status || "").toLowerCase()
      )
    );
    return running ?? runs[0];
  }, [runs]);

  // 画布：跟着 activeRun 的 workflowId 走，同 id 不重复取。
  // 注意：运行记录里的 workflowId 往往是一次性临时 id，直接取 canvas 会 404；
  // 这里先用已保存工作流列表把它映射到 saved id 再取一次。
  useEffect(() => {
    const wfId = focusWorkflowId ?? activeRun?.workflowId;
    if (!wfId) {
      setCanvas(null);
      canvasFor.current = { id: "", canvas: null };
      return;
    }
    if (canvasFor.current.id === wfId && canvasFor.current.canvas) {
      // 命中缓存时仅在不同引用才 set，避免 3s 轮询触发同值重渲染
      setCanvas((prev) => (prev === canvasFor.current.canvas ? prev : canvasFor.current.canvas));
      return;
    }
    let cancelled = false;
    const load = async () => {
      let found: WorkflowCanvas | null = null;

      // ① 直接按 workflowId 取
      try {
        const res = await controlApi.workflowCanvas(wfId);
        if ((res?.canvas?.nodes ?? []).length > 0) found = res.canvas ?? null;
      } catch {
        /* 下面走映射重试 */
      }

      // ② 映射到已保存工作流的 id 再取
      if (!found) {
        try {
          const list = await controlApi.workflows();
          const hit = (list?.workflows ?? []).find(
            (w) => w.id === wfId || w.workflowId === wfId
          );
          if (hit?.id) {
            const res = await controlApi.workflowCanvas(hit.id);
            if ((res?.canvas?.nodes ?? []).length > 0) found = res.canvas ?? null;
          }
        } catch {
          /* 拿不到就让面板回退到 run.nodes 链 */
        }
      }

      if (cancelled) return;
      canvasFor.current = { id: wfId, canvas: found };
      setCanvas(found);
    };
    load();
    return () => {
      cancelled = true;
    };
    // 依赖 run 的 id/status：同一条 workflowId 可能先后对应多次运行，
    // 运行状态变化时重取一次画布，避免一次瞬时失败把画布永久缓存成空。
  }, [focusWorkflowId, activeRun?.workflowId, activeRun?.id, activeRun?.status]);

  /** 给流程图节点上色用的 run：聚焦的演示阶段优先，否则用最近一次运行。 */
  const canvasRun = useMemo<WorkflowRun | null>(() => {
    const id = focusWorkflowId;
    if (!id) return activeRun;
    return runs.find((r) => r.workflowId === id || r.id === id) ?? activeRun;
  }, [focusWorkflowId, runs, activeRun]);

  /** 按 workflowId 查已缓存的画布（历史作业选中时复用，不触发新请求）。 */
  const canvasForWorkflow = useCallback(
    (workflowId: string): WorkflowCanvas | null =>
      canvasFor.current.id === workflowId ? canvasFor.current.canvas : null,
    []
  );

  return {
    canvasRun,
    focusWorkflowId,
    focusDemoStage: setFocusWorkflowId,
    stateTable,
    scopes,
    scopeInfo,
    currentScope,
    setCurrentScope,
    qubits,
    selectedQubit,
    setSelectedQubit,
    qubitState,
    secondQubit,
    setSecondQubit,
    coupler,
    setCoupler,
    pairState,
    pairStateTable,
    demoJob,
    demoError,
    startDemo,
    quantumJobs,
    legacyJobs,
    runs,
    activeRun,
    canvas,
    canvasForWorkflow,
    loading,
    error,
    partialErrors,
    lastUpdated,
    refresh,
  };
}

export default useControlData;
