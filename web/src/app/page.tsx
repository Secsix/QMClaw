"use client";

/**
 * qmclaw Dashboard - Quantum Measurement & Calibration Workflow
 *
 * Architecture:
 *   Browser → Express (:3002) → Python subprocess (LabRAD + lqms)
 */

import { useState, useCallback, useEffect, useRef } from "react";
import type { CSSProperties, ReactElement } from "react";
import {
  api,
  Metrics,
  ExperimentConfig,
  normalizePlotUrl,
  abandonQuantumJob,
  getQuantumJobPoints,
  stopQuantumJob,
  type ExperimentRunResult,
  type QuantumJobPoint,
} from "../lib/api";
import { runAutoWriteback } from "../lib/writebackAuto";
import CollapsibleCommand from "../components/CollapsibleCommand";
import UnifiedResults from "../components/UnifiedResults";
import LivePointPlot from "../components/LivePointPlot";
import EnhancedMetrics from "../components/EnhancedMetrics";
import JobsPanel from "../components/JobsPanel";
import QueueStatusBadge from "../components/QueueStatusBadge";
import WorkflowDesigner from "../components/WorkflowDesigner";
import { CompactSessionManager } from "../components/SessionManager";
import ImageClassificationPanel from "../components/ImageClassificationPanel";
import AgentChatPanel from "../components/AgentChatPanel";
import HermesChatPanel from "../components/HermesChatPanel";
import HermesSessionsSidebar from "../components/HermesSessionsSidebar";
import HermesToolbar from "../components/HermesToolbar";
import QubitParamsPanel from "../components/QubitParamsPanel";
import QiskitBackendPanel from "../components/QiskitBackendPanel";
import ModelRegistry from "../components/ModelRegistry";
import ExperimentConfigs from "../components/ExperimentConfigs";
import { useModelStore } from "../store/modelStore";
import useViewport from "../hooks/useViewport";
import ChatHistorySidebar from "../components/ChatHistorySidebar";
import WorkflowHistorySidebar from "../components/WorkflowHistorySidebar";
import QwfRunFlow from "../components/workflows/QwfRunFlow";
import RunToTemplateDialog from "../components/workflows/RunToTemplateDialog";
import QCATab from "../components/QCATab";
import ImageAnalysisTab from "../components/tabs/ImageAnalysisTab";
import ChipViewTab from "../components/tabs/ChipViewTab";
import VariantGenerator from "../components/VariantGenerator";
import ThemeToggle from "../components/ThemeToggle";
import ExpParamsPanel from "../components/ExpParamsPanel";
import {
  buildExpCommand,
  isParamExperiment,
  loadAllFreqValues,
  recordFreqValues,
  validateExpParams,
} from "../lib/expParams";
import Link from "next/link";
import {
  IconLqcsStack,
  IconLiveLab,
  IconMemoryAgent,
  IconQmclawMark,
  IconQwfFlow,
  IconChipGrid,
  IconRunHistory,
  IconServiceManager,
  IconStateMachine,
} from "../components/control/icons/ControlIcons";
import "./workspace-swiss.css";

// Plots directory (must match Express server)
// Uses relative path from project root, or PLOTS_DIR env var
const PLOTS_DIR = process.env.PLOTS_DIR || "/plots";

// ── Server health check ──────────────────────────────────────────────────────────────────────────

async function checkHealth(
  setServerOk: (v: boolean) => void,
  onOfflineStatus?: (mode: string, available: boolean) => void
) {
  try {
    const health = await api.ping() as {
      express: string; backend: { status: string; ready: boolean } | "unreachable";
    };
    setServerOk(true);
    // Fetch quantum service mode status
    if (onOfflineStatus) {
      try {
        const modeResult = await api.quantumMode() as { mode?: string; offline_available?: boolean };
        onOfflineStatus(modeResult.mode || "auto", modeResult.offline_available || false);
      } catch {
        onOfflineStatus("auto", false);
      }
    }
  } catch {
    setServerOk(false);
    if (onOfflineStatus) {
      onOfflineStatus("auto", false);
    }
  }
}

// ── localStorage keys ──────────────────────────────────────────────────────────
const STORAGE_KEYS = {
  qubits: "qmclaw.qubits",
  selectedQubit: "qmclaw.selectedQubit",
  selectedExp: "qmclaw.selectedExp",
  defaultSession: "qmclaw.defaultSession",
};

function loadSavedArray(key: string, fallback: string[]): string[] {
  try {
    const saved = localStorage.getItem(key);
    if (saved) {
      const parsed = JSON.parse(saved);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch { /* ignore */ }
  return fallback;
}

function loadSavedStr(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) || fallback;
  } catch { return fallback; }
}

function saveStr(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* ignore */ }
}

function saveArray(key: string, value: string[]) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ }
}

// Tab: experiments, workflow, agent, images, hermes, qca, image_analysis, chips
type Tab = "experiments" | "workflow" | "agent" | "images" | "hermes" | "qca" | "image_analysis" | "chips";

// 工作台 tab 的图标：与 /control 控制台共用同一套几何图标（400×400、currentColor）
const TAB_ICONS: Record<Tab, (p: { size?: number; className?: string }) => ReactElement> = {
  experiments: IconLiveLab,
  workflow: IconQwfFlow,
  agent: IconMemoryAgent,
  images: IconRunHistory,
  hermes: IconServiceManager,
  qca: IconStateMachine,
  image_analysis: IconLqcsStack,
  chips: IconChipGrid,
};

// tab 的中文副标题（瑞士风：英文 tab 名 + 中文语义）
const TAB_LABELS: Record<Tab, string> = {
  experiments: "实验",
  workflow: "工作流",
  agent: "智能体",
  images: "图像",
  hermes: "会话",
  qca: "量子态",
  image_analysis: "图像分析",
  chips: "芯片",
};
type ExpType = "spectroscopy" | "s21" | "iqraw" | "t1" | "xeb" | "ramsey" | "piamp" | "s21_dis" | "pulsed_spec" | "iqcenter" | "pidf" | "ramsey_t2" | "spinecho_t2" | "s21_power2d" | "s21_zpa2d" | "pulse_shape";

// ── Default values (used for SSR and fallback) ────────────────────────────────
const defaultQubits: string[] = [];  // Will be loaded from backend
const defaultSelectedQubit = "";     // Will be set after loading qubits
const defaultSelectedExp: ExpType = "spectroscopy";

// ── 窄屏抽屉（侧栏）样式 ────────────────────────────────────────────────────
// 宽屏时侧栏是普通栅格列；窄屏/紧凑时变成从边缘滑出的抽屉。
function drawerStyle(side: "left" | "right", open: boolean): CSSProperties {
  return {
    position: "fixed",
    top: 0,
    bottom: 0,
    [side]: 0,
    width: side === "left" ? "min(78vw, 300px)" : "min(86vw, 340px)",
    zIndex: 60,
    background: "var(--qm-panel)",
    display: "flex",
    flexDirection: "column",
    overflow: "hidden",
    borderRight: side === "left" ? "1px solid var(--qm-border)" : undefined,
    borderLeft: side === "right" ? "1px solid var(--qm-border)" : undefined,
    boxShadow: "0 0 30px rgba(0,0,0,0.55)",
    transform: open ? "translateX(0)" : `translateX(${side === "left" ? "-102%" : "102%"})`,
    transition: "transform 0.18s ease",
  };
}

// ── 实验运行状态（方案 A：只做进度条，不承诺逐点数据） ───────────────────────
// 与 QuantumJobState.status / ExperimentRunResult.status 对齐；只用于显示，
// 不改轮询、不改后端、不伪造百分比。
type RunPhase = "idle" | "queued" | "running" | "success" | "abandoned" | "error";

function runPhaseLabel(phase: RunPhase): string {
  switch (phase) {
    case "queued":
      return "排队中";
    case "running":
      return "运行中";
    case "success":
      return "运行完成";
    case "abandoned":
      return "已请求停止";
    case "error":
      return "运行失败";
    default:
      return "";
  }
}

function runPhaseFromStatus(status: string): RunPhase {
  switch (status) {
    case "queued":
    case "pending":
      return "queued";
    case "running":
    case "started":
    case "active":
    case "in_progress":
      return "running";
    case "success":
    case "completed":
    case "qiskit_completed":
    case "offline_simulated":
      return "success";
    case "abandoned":
    case "cancelled":
    case "rejected":
      return "abandoned";
    case "error":
    case "failed":
    case "timeout":
    case "busy":
    case "offline":
    case "qiskit_unavailable":
      return "error";
    default:
      // 未知但非终态：按"已开始"处理，避免误标成功。
      return "running";
  }
}

// ── Main Dashboard ────────────────────────────────────────────────────────────

export default function Dashboard() {
  const [serverOk, setServerOk] = useState(false);
  const [running, setRunning] = useState(false);
  // 进度条专用状态：与 `running`（控制按钮/绘图门）解耦，Execute All 阶段 2/3
  // 期间 runExperiment 的 finally 已将 running 置 false，但进度条要保留 success
  // 终态，直到下一次 run reset，因此不能复用 running。
  const [runPhase, setRunPhase] = useState<RunPhase>("idle");
  const [queuePosition, setQueuePosition] = useState<number | null>(null);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [mounted, setMounted] = useState(false);

  // 当前正在运行的作业 id（来自 /execute 的 queued job_id），「停止当前实验」只针对它。
  // 用 state 驱动按钮启用态，用 ref 供异步闭包读取，避免快照拿到旧值。
  const [currentJobId, setCurrentJobId] = useState<string | null>(null);
  const currentJobIdRef = useRef<string | null>(null);
  const [stopRequested, setStopRequested] = useState(false);
  const stopRequestedRef = useRef(false);

  // 逐点实时出图：由 currentJobId 驱动的 since 轮询，supported 三态由后端声明。
  const [livePoints, setLivePoints] = useState<QuantumJobPoint[]>([]);
  const [liveSupported, setLiveSupported] = useState<boolean | null>(null);
  const [liveDone, setLiveDone] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);
  const liveSinceRef = useRef<string | number | null>(null);
  const livePointsRef = useRef<QuantumJobPoint[]>([]);
  const seenSeqRef = useRef<Set<number>>(new Set());

  // 当前实验描述（用于找同比特/同实验的更早 run 做执行前/后对比）
  const [lastRunMeta, setLastRunMeta] = useState<{
    qubit: string; fn: string; label: string; at: number;
  } | null>(null);
  const [comparePrevious, setComparePrevious] = useState<{
    label: string; metrics: Record<string, number | string>;
  } | null>(null);

  // 完整 session 路径数组（vendor/fitdata 出图要 ["", <group>, <session>, ...]），
  // 跟随 SessionManager 的切换事件 / localStorage 默认值 / listQubits 返回值更新。
  const sessionPathRef = useRef<string[]>([]);

  // Offline mode state
  const [quantumMode, setQuantumMode] = useState<"online" | "offline" | "auto">("auto");
  const [offlineAvailable, setOfflineAvailable] = useState(false);

  // Qubit list — persisted (SSR uses defaults, client hydrates from localStorage)
  const [qubits, setQubits] = useState<string[]>(defaultQubits);
  const [selectedQubit, setSelectedQubitState] = useState<string>(defaultSelectedQubit);
  const [newQubitName, setNewQubitName] = useState<string>("");
  const [qubitSearch, setQubitSearch] = useState<string>("");
  const filteredQubits = qubits.filter(q => q.toLowerCase().includes(qubitSearch.toLowerCase()));

  // Qubit params panel state
  const [paramsQubit, setParamsQubit] = useState<string | null>(null);

  // Model registry modal
  const [showModelRegistry, setShowModelRegistry] = useState(false);
  const [showQiskit, setShowQiskit] = useState(false);

  // Experiment configs modal
  const [showExperimentConfigs, setShowExperimentConfigs] = useState(false);

  // Variant generator modal
  const [variantSourceDataset, setVariantSourceDataset] = useState<{
    id: string;
    name: string;
    qubit?: string;
    experiment_type?: string;
  } | null>(null);

  // Experiment configs loaded from backend
  const [experimentConfigs, setExperimentConfigs] = useState<Record<string, {
    name: string;
    description: string;
    function: string;
    defaultCommand?: string;
    defaultPlotCommand: string;
    defaultAnalysisCommand?: string;
    metricsToExtract?: string[];
    available?: boolean;
    note?: string;
    alternative?: { function?: string; defaultCommand?: string };
  }>>({});

  // Load experiment configs from backend on mount
  useEffect(() => {
    api.getExperimentConfigs().then(data => {
      if (data.success && data.configs) {
        // API returns { configs: { experiments: Record<string, Config> } }
        const configs = data.configs as unknown as Record<string, Record<string, ExperimentConfig>>;
        if (configs.experiments) {
          setExperimentConfigs(configs.experiments);
          // Initialize commands from configs
          const exp = selectedExp as string;
          if (configs.experiments[exp]) {
            setCurrentRunCommand(configs.experiments[exp].defaultCommand || "");
            setCurrentPlotCommand(configs.experiments[exp].defaultPlotCommand || "");
            setCurrentAnalyzeCommand(configs.experiments[exp].defaultAnalysisCommand || "");
          }
        }
      }
    }).catch(console.error);
  }, []);

  // Load models on mount — use getState() to avoid selector causing re-render loops
  useEffect(() => {
    useModelStore.getState().fetchModels();
  }, []);

  // Listen for model registry open event from child components
  useEffect(() => {
    const handler = () => setShowModelRegistry(true);
    window.addEventListener('qmclaw:open-model-registry', handler);
    return () => window.removeEventListener('qmclaw:open-model-registry', handler);
  }, []);

  // UI state
  const [activeTab, setActiveTab] = useState<Tab>("experiments");

  // L2 设置聚合浮层 / 高级命令面板
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);

  // 当前 session（状态条 L3 用）；跟随 CompactSessionManager 的切换事件
  const [currentSession, setCurrentSession] = useState<string>("Root");
  useEffect(() => {
    const applyPath = (path: string[]) => {
      if (!Array.isArray(path) || path.length === 0) return;
      sessionPathRef.current = path;
      setCurrentSession(path[path.length - 1]);
    };
    const readSaved = () => {
      try {
        const raw = localStorage.getItem(STORAGE_KEYS.defaultSession);
        if (raw) applyPath(JSON.parse(raw) as string[]);
      } catch { /* ignore */ }
    };
    readSaved();
    const onSessionChanged = (e: Event) => {
      const detail = (e as CustomEvent<{ path?: string[] }>).detail;
      if (detail?.path) applyPath(detail.path);
    };
    window.addEventListener("qmclaw:session-changed", onSessionChanged);
    return () => window.removeEventListener("qmclaw:session-changed", onSessionChanged);
  }, []);

  // ── 视口 / 窄侧栏适配 ────────────────────────────────────────────────────
  // 宽屏：220px | 1fr | 280px 三栏（不变）
  // 紧凑(≤900)：180px | 1fr，右侧栏转抽屉
  // 窄屏(≤560，IDE 侧栏)：单栏，左右侧栏都转抽屉
  const { isNarrow, isCompact } = useViewport();
  const [leftDrawerOpen, setLeftDrawerOpen] = useState(false);
  const [rightDrawerOpen, setRightDrawerOpen] = useState(false);

  // 切 tab 时收起抽屉，避免遮住新内容
  useEffect(() => {
    setLeftDrawerOpen(false);
    setRightDrawerOpen(false);
  }, [activeTab]);

  // Esc 关闭抽屉
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setLeftDrawerOpen(false);
        setRightDrawerOpen(false);
        setSettingsOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const [selectedExp, setSelectedExpState] = useState<ExpType>(defaultSelectedExp);
  const [logs, setLogs] = useState<string[]>([]);
  const [plotUrl, setPlotUrl] = useState<string | null>(null);
  const [plotLoading, setPlotLoading] = useState(false);
  // 历史 run 流程图（workflow tab：点侧栏一条 run → 画它的 QWF 节点连接图）
  const [selectedRun, setSelectedRun] = useState<Record<string, unknown> | null>(null);
  const [selectedRunCanvas, setSelectedRunCanvas] = useState<Record<string, unknown> | null>(null);
  const [selectedRunName, setSelectedRunName] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  // t5：运行画布 A → 模板库 B 的「收纳为模板」弹窗
  const [templateDialogOpen, setTemplateDialogOpen] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<{
    success: boolean;
    stdout?: string;
    stderr?: string;
    metrics?: Record<string, number | string>;
    error?: string;
  } | null>(null);

  // Command states for collapsible commands
  const [currentRunCommand, setCurrentRunCommand] = useState<string>("");
  const [currentPlotCommand, setCurrentPlotCommand] = useState<string>("");
  const [currentAnalyzeCommand, setCurrentAnalyzeCommand] = useState<string>("");

  // 实验参数面板（14 个单比特实验）：当前值 + 常用值，均由 ExpParamsPanel 落 localStorage。
  // 参数值变化时同步刷新 currentRunCommand，让高级命令框与一键链路拿到同一份代码。
  const [expParamValues, setExpParamValues] = useState<Record<string, string>>({});
  // 每次成功运行后递增，驱动参数面板重新读取常用值小按钮
  const [expParamRefresh, setExpParamRefresh] = useState(0);
  // 普通函数（非 useCallback）：每次渲染拿到最新的 selectedExp/selectedQubit，
  // 避免切换实验/比特后闭包仍是旧值。ExpParamsPanel 的 effect 未把 onChange 列入依赖，
  // 因此引用变化不会触发重复水合。校验错误由面板内联展示，运行入口再独立拦一次。
  const handleExpParamsChange = (values: Record<string, string>, _error: string | null) => {
    setExpParamValues(values);
    if (isParamExperiment(selectedExp)) {
      setCurrentRunCommand(buildExpCommand(selectedExp, values, selectedQubit));
    }
  };

  // Command running states
  const [isRunningCommand, setIsRunningCommand] = useState(false);
  const [isRunningPlot, setIsRunningPlot] = useState(false);
  const [isRunningAnalyze, setIsRunningAnalyze] = useState(false);

  // Command saving states
  const [isSavingCommand, setIsSavingCommand] = useState(false);
  const [isSavingPlot, setIsSavingPlot] = useState(false);
  const [isSavingAnalyze, setIsSavingAnalyze] = useState(false);

  const [autoAnalyze, setAutoAnalyze] = useState<boolean>(true);
  // t9：是否更新参数（默认关）——仅在勾选且 run 成功时才经服务端回写端点尝试回写；闸门仍由服务端控制。
  const [autoWriteback, setAutoWriteback] = useState<boolean>(false);
  // Plot analysis state
  const [plotAnalysisOutput, setPlotAnalysisOutput] = useState<string | null>(null);
  const [llmSummary, setLlmSummary] = useState<string | null>(null);
  const [isSummarizing, setIsSummarizing] = useState(false);
  const logsEndRef = useRef<HTMLDivElement>(null);

  // Hydrate from localStorage after mount (fixes SSR mismatch)
  useEffect(() => {
    setMounted(true);
    setQubits(loadSavedArray(STORAGE_KEYS.qubits, defaultQubits));
    setSelectedQubitState(loadSavedStr(STORAGE_KEYS.selectedQubit, defaultSelectedQubit));
    setSelectedExpState(loadSavedStr(STORAGE_KEYS.selectedExp, defaultSelectedExp) as ExpType);
  }, []);

  const addLog = useCallback((msg: string, isError = false) => {
    const ts = new Date().toLocaleTimeString();
    setLogs((prev) => [...prev.slice(-120), "[" + ts + "] " + msg]);
  }, []);

  /** t9：不勾选则完全不调端点；勾选后未真写（闸门关/影子/高风险）如实记录。 */
  const maybeAutoWriteback = useCallback(
    async (result: ExperimentRunResult) => {
      if (!autoWriteback) return;
      const report = await runAutoWriteback({
        qubit: selectedQubit,
        datasets: result.dataset_ids || [],
        runId: result.run_id,
      });
      addLog(report.message, report.warn);
    },
    [autoWriteback, selectedQubit, addLog]
  );

  // Load qubits from backend when session changes
  const loadQubits = useCallback(async () => {
    try {
      const result = await api.listQubits() as {
        qubits: Array<{ name: string; f10?: number; fread?: number; bias_z?: number }>;
        sessionPath: string[];
        source?: string;
      };
      // 后端给的完整 session 路径是 vendor/fitdata 出图的权威来源
      if (result.sessionPath && result.sessionPath.length > 0) {
        sessionPathRef.current = result.sessionPath;
      }
      if (result.qubits && result.qubits.length > 0) {
        const qubitNames = result.qubits.map(q => q.name);
        setQubits(qubitNames);
        // Auto-select first qubit if current selection is not in list
        setSelectedQubitState(prev => qubitNames.includes(prev) ? prev : qubitNames[0]);
        const source = result.source || (offlineAvailable ? "offline" : "live");
        addLog(`Loaded ${qubitNames.length} qubits (${source})${result.sessionPath ? ' from session: ' + result.sessionPath.join('/') : ''}`);
      } else {
        setQubits([]);
        setSelectedQubitState("");
        addLog("No qubits found", true);
      }
    } catch (e: any) {
      addLog(`Failed to load qubits: ${e.message}`, true);
    }
  }, [addLog]);

  // Load qubits on mount and when backend becomes available
  useEffect(() => {
    if (serverOk) {
      loadQubits();
    }
  }, [serverOk, loadQubits]);

  // 当前生效的实验后端（lqcs 真机 / qiskit 模拟 / 离线回放）
  // 演示机上没有真机，靠这个徽标让看的人知道"跑的是 qiskit 模拟"。
  const [backendInfo, setBackendInfo] = useState<{
    active?: string | null;
    hardware?: boolean;
    order?: string[];
    backends?: Array<{ name: string; kind: string; available: boolean; reason?: string | null }>;
  } | null>(null);

  const loadBackends = useCallback(async () => {
    try {
      const result = await api.quantumBackends();
      setBackendInfo(result as any);
    } catch {
      /* 后端状态拿不到不影响主流程 */
    }
  }, []);

  useEffect(() => {
    if (serverOk) {
      loadBackends();
    }
  }, [serverOk, loadBackends]);

  // Listen for session changes from SessionManager
  useEffect(() => {
    const handleSessionChange = () => {
      loadQubits();
    };
    window.addEventListener('qmclaw:session-changed', handleSessionChange);
    return () => {
      window.removeEventListener('qmclaw:session-changed', handleSessionChange);
    };
  }, [loadQubits]);

  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs]);

  useEffect(() => {
    checkHealth(setServerOk, (mode, available) => {
      setQuantumMode(mode as "online" | "offline" | "auto");
      setOfflineAvailable(available);
    });
    const interval = setInterval(() => checkHealth(setServerOk, (mode, available) => {
      setQuantumMode(mode as "online" | "offline" | "auto");
      setOfflineAvailable(available);
    }), 30_000);
    return () => clearInterval(interval);
  }, []);

  // ── Plot historical dataset from DataVault ──────────────────────────────
  // Unified handler for both online and offline datasets
  const handlePlotHistoricalDataset = async (params: { name?: string; path?: string; dataset_id?: string }) => {
    if (running) {
      addLog("⚠️ Cannot plot while experiment is running", true);
      return;
    }
    setRunning(true);
    setIsRunningPlot(true);
    setPlotUrl(null);
    setPlotLoading(true);
    setAnalysisResult(null);
    setPlotAnalysisOutput(null);
    setLlmSummary(null);

    try {
      let result: any;

      if (params.dataset_id) {
        // Offline dataset - use v2 API
        addLog(`📊 Plotting offline dataset: ${params.dataset_id}...`);
        result = await api.plotOfflineDatasetV2({
          dataset_id: params.dataset_id,
          command: currentPlotCommand || "qter.fitData(do_plot=True)"
        });

        if (result.success && result.image) {
          setPlotUrl(result.image);
          addLog(`✅ Plotted offline: ${result.qubit || 'unknown'} - ${result.experiment_type || 'unknown'}`);
        } else {
          addLog(`❌ Plot failed: ${result.error || "Unknown error"}`, true);
        }
      } else if (params.name && params.path) {
        // Online dataset - use original API
        addLog(`📊 Plotting historical dataset: ${params.name}...`);
        result = await api.plotExperimentDataset(params.name, params.path);

        if (result.success && result.image) {
          // 直接使用 Base64 URL 显示图像
          setPlotUrl(result.image);
          addLog(`✅ Plotted ${result.exp_type} for qubit ${result.qubit} (exp #${result.exp_num})`);
        } else {
          addLog(`❌ Plot failed: ${result.error || "Unknown error"}`, true);
        }
      } else {
        addLog("❌ Invalid plot parameters", true);
      }
    } catch (e: any) {
      addLog(`❌ ${e.message}`, true);
    } finally {
      setRunning(false);
      setIsRunningPlot(false);
      setPlotLoading(false);
    }
  };

  // Listen for "plot in experiments" event from DatasetBrowser (online datasets)
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as { name: string; path: string };
      handlePlotHistoricalDataset({ name: detail.name, path: detail.path });
    };
    window.addEventListener("dataset:plot-in-experiments", handler);
    return () => window.removeEventListener("dataset:plot-in-experiments", handler);
  }, [currentPlotCommand, running]);

  // Listen for "plot offline dataset" event from JobsPanel
  // The event contains the Base64 image directly, no need to re-fetch
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as { dataset_id: string; image?: string };
      if (detail.image) {
        // Image is already in the event, display directly
        setPlotUrl(detail.image);
        addLog(`✅ 出图完成：${detail.dataset_id}`);
      }
    };
    window.addEventListener("dataset:plot-offline", handler);
    return () => window.removeEventListener("dataset:plot-offline", handler);
  }, []);

  // 出图失败时把原因写到日志区（后端 502 / 厂商拟合不可用等；以前只 console.error 用户看不见）
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as { dataset_id?: string; message?: string };
      setPlotLoading(false);
      const who = detail.dataset_id ? `（${detail.dataset_id}）` : "";
      addLog(`❌ 出图失败${who}：${detail.message || "未知错误"}`, true);
    };
    window.addEventListener("dataset:plot-error", handler);
    return () => window.removeEventListener("dataset:plot-error", handler);
  }, [addLog]);

  // Listen for "open variant generator" event from JobsPanel
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as {
        dataset_id: string;
        name: string;
        qubit?: string;
        experiment_type?: string;
      };
      setVariantSourceDataset({
        id: detail.dataset_id,
        name: detail.name,
        qubit: detail.qubit,
        experiment_type: detail.experiment_type,
      });
    };
    window.addEventListener("dataset:open-variant-generator", handler);
    return () => window.removeEventListener("dataset:open-variant-generator", handler);
  }, []);

  // ── Persistence wrappers ────────────────────────────────────────────────
  const setSelectedQubit = (q: string) => {
    setSelectedQubitState(q);
    saveStr(STORAGE_KEYS.selectedQubit, q);
  };

  const setSelectedExp = (e: ExpType) => {
    setSelectedExpState(e);
    saveStr(STORAGE_KEYS.selectedExp, e);
    // Update commands from configs
    if (experimentConfigs[e]) {
      const cfg = experimentConfigs[e];
      // 优先用配置里的 defaultCommand（带扫参），没有才退回 fn({qubit})
      // 不在服务端画图：do_plot 会拉起 GUI 把微服务卡死，画图统一交给 analysis 的 /plot
      setCurrentRunCommand(
        cfg.defaultCommand || (cfg.function ? `${cfg.function}({qubit})` : "")
      );
      setCurrentPlotCommand(cfg.defaultPlotCommand || "");
      setCurrentAnalyzeCommand(cfg.defaultAnalysisCommand || "");
    }
  };

  // 实际下发的运行命令：手改过就用 currentRunCommand，
  // 否则优先用配置里的 defaultCommand（带扫参），最后才退回 fn({qubit})
  // 注意：一律不带 do_plot —— 服务端画图会拉起 GUI 卡死进程，画图走 analysis 的 /plot
  const buildRunCommand = (exp: ExpType) => {
    // 有参数面板的实验：一律用参数框里的值拼代码，确保「改了真正生效」。
    // 只在面板已水合（expParamValues 非空）时才覆盖，避免 SSR/首帧拿到空值。
    if (isParamExperiment(exp) && Object.keys(expParamValues).length > 0) {
      return buildExpCommand(exp, expParamValues, selectedQubit);
    }
    const manual = exp === selectedExp ? currentRunCommand : "";
    const raw =
      manual ||
      experimentConfigs[exp]?.defaultCommand ||
      `${sqMap[exp] || exp}(${selectedQubit})`;
    return raw.replaceAll("{qubit}", selectedQubit);
  };

  const effectiveRunCommand = () => buildRunCommand(selectedExp);

  // ── Add qubit ──────────────────────────────────────────────────────────
  const addQubit = () => {
    const name = newQubitName.trim();
    if (!name || qubits.includes(name)) return;
    const next = [...qubits, name];
    setQubits(next);
    saveArray(STORAGE_KEYS.qubits, next);
    setSelectedQubit(name);
    setNewQubitName("");
  };

  const removeQubit = (name: string) => {
    const next = qubits.filter((q) => q !== name);
    setQubits(next);
    saveArray(STORAGE_KEYS.qubits, next);
    if (selectedQubit === name) setSelectedQubit(next[0] || "");
  };

  // Mapping: UI button name → sq.* function name
  const sqMap: Record<ExpType, string> = {
    spectroscopy: "sq.spectroscopy",
    s21: "sq.s21",
    iqraw: "sq.iqraw",
    t1: "sq.t1",
    ramsey: "sq.ramsey_df",
    piamp: "sq.piamp",
    xeb: "sq.xeb",
    s21_dis: "sq.s21_dis",
    pulsed_spec: "sq.spectroscopy_iq",
    iqcenter: "sq.iqcenter",
    pidf: "sq.pidf",
    ramsey_t2: "sq.ramsey_t2",
    spinecho_t2: "sq.spinecho_t2",
    s21_power2d: "sq.s21_power2d",
    s21_zpa2d: "sq.s21_zpa2d",
    pulse_shape: "sq.pulse_shape",
  };

  // Experiment descriptions (shown when selected)
  const expDescriptions: Record<ExpType, string> = {
    spectroscopy: "VNA spectroscopy — broad frequency scan to find qubit resonance using VNA",
    s21: "Cavity S21 — narrowband frequency scan around cavity resonance (do_plot recommended)",
    iqraw: "IQ Raw — acquire raw I/Q data for qubit state discrimination. Outputs F0/F1/SNR/separation",
    t1: "T1 Relaxation — measure qubit relaxation time via variable delay pulse sequence",
    ramsey: "Ramsey with detuning — measure T2* dephasing time, fit oscillation frequency",
    piamp: "Pi Pulse Amplitude — calibrate π-pulse amplitude for X gate via Rabi oscillation",
    xeb: "Cross-entropy benchmarking — measure single-qubit gate fidelity (target >99%)",
    s21_dis: "S21 Dispersive Shift — measure cavity transmission shift vs qubit state",
    pulsed_spec: "Pulsed spectroscopy — qubit spectroscopy with pump pulse for higher SNR",
    iqcenter: "IQ Center — calibrate the IQ readout center",
    pidf: "Pi Pulse Fine — fine calibration of pi-pulse amplitude",
    ramsey_t2: "Ramsey T2 — measure T2 dephasing time with Ramsey sequence",
    spinecho_t2: "Spin Echo T2 — measure T2 echo time with spin-echo sequence",
    s21_power2d: "S21 Power 2D — 2D scan of S21 versus drive power and frequency",
    s21_zpa2d: "S21 ZPA 2D — 2D scan of S21 versus z-pulse amplitude and frequency",
    pulse_shape: "Pulse Shape — characterize and tune pulse shape",
  };

  /**
   * 把 stdout 里的 QMCLAW_ANALYSIS(/_ERROR) 落到 analysisResult，返回是否成功解析。
   * runExperiment / runCustom 共用，避免一键链路拿不到分析输出。
   */
  const applyAnalysisFromStdout = (stdout: string): boolean => {
    const analysisMatch = stdout.match(/QMCLAW_ANALYSIS:(.+)/);
    let parsed = false;
    if (analysisMatch) {
      try {
        const analysis = JSON.parse(analysisMatch[1]);
        setAnalysisResult({ success: true, stdout: analysis });
        addLog("📊 Analysis: " + JSON.stringify(analysis).slice(0, 100) + "...");
      } catch {
        setAnalysisResult({ success: true, stdout: analysisMatch[1] });
        addLog("📊 Analysis: " + analysisMatch[1].slice(0, 100) + "...");
      }
      parsed = true;
    }
    const analysisErrorMatch = stdout.match(/QMCLAW_ANALYSIS_ERROR:(.+)/);
    if (analysisErrorMatch) {
      setAnalysisResult({ success: false, error: analysisErrorMatch[1] });
      addLog("⚠️ Analysis error: " + analysisErrorMatch[1], true);
    }
    return parsed;
  };

  /** 记录当前作业的 job_id；停止按钮只针对它，绝不按服务进程 kill。 */
  const rememberJob = (jobId: string) => {
    if (!jobId) return;
    currentJobIdRef.current = jobId;
    setCurrentJobId(jobId);
    stopRequestedRef.current = false;
    setStopRequested(false);
    // 新作业：清空逐点缓存，since 归零，等待后端声明能力
    setLivePoints([]);
    livePointsRef.current = [];
    seenSeqRef.current = new Set();
    liveSinceRef.current = null;
    setLiveSupported(null);
    setLiveDone(false);
    setLiveError(null);
  };

  /**
   * 找同比特、同实验 fn 的最近一次更早 run，作为执行前对比基线。
   * 优先用 /api/quantum/jobs 列表（后端有 run_id/status/result），
   * 没有则留空——绝不伪造对比值。
   */
  const findPreviousRun = useCallback(async (qubit: string, fn: string, currentJobId: string) => {
    try {
      const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002"}/api/quantum/jobs?limit=50`);
      if (!res.ok) return;
      const payload = await res.json() as { jobs?: Array<Record<string, unknown>> };
      const jobs = Array.isArray(payload.jobs) ? payload.jobs : [];
      const matches = jobs.filter((j) => {
        if (String(j.job_id ?? "") === currentJobId) return false;
        const status = String(j.status ?? "");
        if (!["success", "completed"].includes(status)) return false;
        const context = (j.result && typeof j.result === "object" ? j.result : {}) as Record<string, unknown>;
        const jQubit = String(context.qubit ?? j.qubit ?? "");
        const jFn = String(context.fn ?? j.fn ?? context.experiment ?? "");
        return (!qubit || jQubit === qubit) && (!fn || jFn === fn);
      });
      if (matches.length === 0) {
        setComparePrevious(null);
        return;
      }
      // 列表按时间倒序：第一条即最近一次更早 run；取详情里的 metrics
      const prev = matches[0];
      const inner = (prev.result && typeof prev.result === "object" ? prev.result : {}) as Record<string, unknown>;
      const metrics = (inner.metrics ?? prev.metrics) as Record<string, number | string> | undefined;
      if (!metrics || typeof metrics !== "object") {
        setComparePrevious(null);
        return;
      }
      setComparePrevious({
        label: `run ${String(prev.run_id ?? prev.job_id ?? "").slice(0, 12)} @ ${String(prev.finished_at ?? "")}`,
        metrics,
      });
    } catch {
      setComparePrevious(null);
    }
  }, []);

  // 逐点轮询：只在有 currentJobId 且作业尚未结束时请求；done=true 后停止，不空转。
  useEffect(() => {
    if (!currentJobId || liveDone) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const tick = async () => {
      const points = await getQuantumJobPoints(currentJobId, liveSinceRef.current);
      if (cancelled) return;
      if (points) {
        setLiveSupported(points.supported);
        setLiveDone(points.done);
        setLiveError(null);
        if (points.points.length) {
          const fresh = points.points.filter((p) => !seenSeqRef.current.has(p.seq));
          if (fresh.length) {
            for (const p of fresh) seenSeqRef.current.add(p.seq);
            const merged = [...livePointsRef.current, ...fresh].sort((a, b) => a.seq - b.seq);
            livePointsRef.current = merged;
            setLivePoints(merged);
            // since 用最后一个点的 t；后端接受 ISO 或毫秒，原样回传避免时区歧义
            liveSinceRef.current = fresh[fresh.length - 1].t;
          }
        }
      } else {
        setLiveError("端点暂不可用（后端尚未实现或网络中断）");
      }
      if (!points?.done) timer = setTimeout(tick, 1200);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [currentJobId, liveDone]);

  const runExperiment = async (exp: ExpType, plotCmd?: string): Promise<ExperimentRunResult> => {
    if (running) {
      return { success: false, dataset_ids: [], task_id: "", job_id: "", status: "busy", stdout: "", stderr: "", error: "A task is already running" };
    }
    // 参数面板校验：t1 的 delay/zpa 留空会隐式展开成 3216 点导致超时 stuck，前端先拦。
    if (isParamExperiment(exp)) {
      const err = validateExpParams(exp, expParamValues);
      if (err) {
        addLog("⛔ " + err, true);
        setRunPhase("error");
        return { success: false, dataset_ids: [], task_id: "", job_id: "", status: "error", stdout: "", stderr: "", error: err };
      }
    }
    setRunning(true);
    setIsRunningCommand(true);
    // 每次 run 先重置进度条到"已开始"（onProgress 拿到 queued 会再改成排队）
    setRunPhase("running");
    setQueuePosition(null);
    // Run 按钮走的是这里，之前硬拼 "fn(qubit, do_plot=True)"，
    // 完全绕过了命令框和配置里的 defaultCommand（spectroscopy 因此丢 freq）
    const code = buildRunCommand(exp);
    addLog("▶ " + exp + " on " + selectedQubit + ": " + code);
    setPlotUrl(null);
    setPlotLoading(true);
    setAnalysisResult(null);
    setLlmSummary(null);
    currentJobIdRef.current = null;
    setCurrentJobId(null);
    setStopRequested(false);
    setComparePrevious(null);
    void findPreviousRun(selectedQubit, String(exp), "");

    const failed = (error: string): ExperimentRunResult => ({
      success: false, dataset_ids: [], task_id: "", job_id: "", status: "error", stdout: "", stderr: "", error,
    });

    try {
      // 阶段 19：/execute 默认 producer 语义，客户端自动排队+轮询（这里只做进度提示）
      let lastPhase = "";
      const result = await api.runExperiment(code, {
        timeout: 300,
        onProgress: (job) => {
          // 拿到 queued 的 job_id 就记下来，一键链路/停止按钮都用同一个 id
          if (job.job_id) rememberJob(job.job_id);
          // 进度条：queue_position 与 status 分两路，互不打架。
          const pos = typeof job.queue_position === "number" ? job.queue_position : null;
          setQueuePosition(job.status === "queued" ? pos : null);
          setRunPhase(runPhaseFromStatus(job.status));
          const phase =
            job.status === "queued"
              ? `queued${pos ? ` #${pos}` : ""}`
              : job.status;
          if (phase !== lastPhase) {
            lastPhase = phase;
            addLog("⏳ " + phase);
          }
        },
      });
      // 同步路径 / execute 回包也带 job_id，补记一次（onProgress 不一定触发）
      if (result.job_id) rememberJob(result.job_id);
      setTaskId(result.task_id);
      addLog("Task: " + result.task_id.slice(0, 12) + "...");

      // Check for offline mode error
      if (result.status === "offline") {
        setRunPhase("error");
        addLog("⚠️ Offline mode: " + (result.error || "Cannot execute experiment"), true);
        return { ...result, success: false };
      }

      // Handle offline simulation results
      if (result.status === "offline_simulated") {
        setRunPhase("success");
        addLog("🔬 [OFFLINE SIM] " + exp + " on " + selectedQubit);
        addLog("   " + (result.stdout || "").split("\n")[0]);
        applyAnalysisFromStdout(result.stdout);
        const actualResult = result.result as { plotPath?: string } | undefined;
        if (actualResult?.plotPath) {
          setPlotUrl(normalizePlotUrl(actualResult.plotPath));
          addLog("📊 Plot generated from historical data");
        }
        return { ...result, success: true };
      }

      if (result.status === "success" || result.status === "completed") {
        setRunPhase("success");
        addLog("✅ Done (stdout " + (result.stdout?.length || 0) + " chars)");
        const snippet = (result.stdout || "").slice(-200).replace(/\n/g, " | ");
        addLog("  → " + snippet);
        if (result.result && typeof result.result === "object" && "plotPath" in result.result) {
          setPlotUrl(normalizePlotUrl((result.result as { plotPath?: string }).plotPath));
        }
        applyAnalysisFromStdout(result.stdout);
        addLog(`  📦 dataset_ids=[${result.dataset_ids.join(", ")}]`);
        await maybeAutoWriteback(result);
        // 记录本次参数组合到常用值（最多 5 组），并刷新面板小按钮
        if (isParamExperiment(exp)) {
          recordFreqValues(exp, expParamValues, loadAllFreqValues(exp));
          setExpParamRefresh((v) => v + 1);
        }

        // Auto LLM summary if enabled
        if (autoAnalyze && plotAnalysisOutput && !llmSummary) {
          addLog("🤖 Auto-generating AI summary...");
          handleAiSummary();
        }
        return { ...result, success: true };
      } else if (result.status === "busy") {
        setRunPhase("error");
        addLog("⏳ Service busy, another task is running", true);
        return { ...result, success: false };
      } else {
        setRunPhase(runPhaseFromStatus(result.status));
        addLog("❌ Failed: " + (result.error || result.status), true);
        if (result.stderr) addLog("  stderr: " + result.stderr.slice(0, 200), true);
        return { ...result, success: false };
      }
    } catch (e: any) {
      // 异常路径（含 stopRequested）：abandoned 保留停止语义，其余按失败。
      setRunPhase(stopRequestedRef.current ? "abandoned" : "error");
      addLog("❌ " + e.message, true);
      return failed(e.message || String(e));
    } finally {
      setRunning(false);
      setIsRunningCommand(false);
      setPlotLoading(false);
    }
  };

  // ── Run custom command ────────────────────────────────────────────────
  const runCustom = async (command: string, plotCmd?: string): Promise<ExperimentRunResult> => {
    if (running) {
      return { success: false, dataset_ids: [], task_id: "", job_id: "", status: "busy", stdout: "", stderr: "", error: "A task is already running" };
    }
    setRunning(true);
    setIsRunningCommand(true);
    // 每次 run 先重置进度条到"已开始"（onProgress 拿到 queued 会再改成排队）
    setRunPhase("running");
    setQueuePosition(null);
    setPlotUrl(null);
    setPlotLoading(true);
    setAnalysisResult(null);
    setLlmSummary(null);
    currentJobIdRef.current = null;
    setCurrentJobId(null);
    stopRequestedRef.current = false;
    setStopRequested(false);
    setComparePrevious(null);
    // 自定义命令：尝试从命令里抠出 fn 名作为对比基线
    const fnMatch = command.match(/\b([a-zA-Z_]\w*)\s*\(/);
    void findPreviousRun(selectedQubit, fnMatch?.[1] || "", "");
    addLog("▶ Custom: " + command.slice(0, 60) + "...");

    const failed = (error: string): ExperimentRunResult => ({
      success: false, dataset_ids: [], task_id: "", job_id: "", status: "error", stdout: "", stderr: "", error,
    });

    try {
      // 阶段 19：自定义命令同样走 producer 语义 + 客户端轮询
      let lastPhase = "";
      const result = await api.runExperiment(command, {
        timeout: 300,
        onProgress: (job) => {
          if (job.job_id) rememberJob(job.job_id);
          // 进度条：queue_position 与 status 分两路，互不打架。
          const pos = typeof job.queue_position === "number" ? job.queue_position : null;
          setQueuePosition(job.status === "queued" ? pos : null);
          setRunPhase(runPhaseFromStatus(job.status));
          const phase =
            job.status === "queued"
              ? `queued${pos ? ` #${pos}` : ""}`
              : job.status;
          if (phase !== lastPhase) {
            lastPhase = phase;
            addLog("⏳ " + phase);
          }
        },
      });
      if (result.job_id) rememberJob(result.job_id);
      setTaskId(result.task_id);
      addLog("Task: " + result.task_id.slice(0, 12) + "...");

      if (result.status === "success" || result.status === "completed") {
        setRunPhase("success");
        addLog("✅ Done (stdout " + (result.stdout?.length || 0) + " chars)");
        const snippet = (result.stdout || "").slice(-200).replace(/\n/g, " | ");
        addLog("  → " + snippet);
        if (result.result && typeof result.result === "object" && "plotPath" in result.result) {
          setPlotUrl(normalizePlotUrl((result.result as { plotPath?: string }).plotPath));
        }
        applyAnalysisFromStdout(result.stdout);
        addLog(`  📦 dataset_ids=[${result.dataset_ids.join(", ")}]`);
        await maybeAutoWriteback(result);
        // 自定义命令成功也记一次参数组合（若当前实验有参数面板）
        if (isParamExperiment(selectedExp)) {
          recordFreqValues(selectedExp, expParamValues, loadAllFreqValues(selectedExp));
          setExpParamRefresh((v) => v + 1);
        }

        // Auto LLM summary if enabled
        if (autoAnalyze && plotAnalysisOutput && !llmSummary) {
          addLog("🤖 Auto-generating AI summary...");
          handleAiSummary();
        }
        return { ...result, success: true };
      } else if (result.status === "busy") {
        setRunPhase("error");
        addLog("⏳ Service busy, another task is running", true);
        return { ...result, success: false };
      } else {
        setRunPhase(runPhaseFromStatus(result.status));
        addLog("❌ Failed: " + (result.error || result.status), true);
        if (result.stderr) addLog("  stderr: " + result.stderr.slice(0, 200), true);
        return { ...result, success: false };
      }
    } catch (e: any) {
      // 异常路径（含 stopRequested）：abandoned 保留停止语义，其余按失败。
      setRunPhase(stopRequestedRef.current ? "abandoned" : "error");
      addLog("❌ " + e.message, true);
      return failed(e.message || String(e));
    } finally {
      setRunning(false);
      setIsRunningCommand(false);
      setPlotLoading(false);
    }
  };

  // ── Plot with custom command ────────────────────────────────────────────
  const handlePlot = async (plotCommand: string) => {
    if (running) return;
    setRunning(true);
    setIsRunningPlot(true);
    setPlotUrl(null);
    setPlotLoading(true);
    setAnalysisResult(null);
    setPlotAnalysisOutput(null);
    setLlmSummary(null);
    addLog("📈 Plotting with custom command...");

    try {
      // Use the dedicated plot endpoint which properly handles the data object
      const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002";
      const res = await fetch(`${API_BASE}/sessions/plot`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: plotCommand }),
      });

      const result = await res.json();

      if (result.success) {
        setPlotUrl(`${result.plotUrl}?t=${Date.now()}`);
        // Capture analysis output from the plot command
        if (result.analysis_output) {
          setPlotAnalysisOutput(result.analysis_output);
        }
        addLog("✅ Plot saved: " + result.dataset_name);
      } else {
        addLog("❌ Plot failed: " + (result.error || "Unknown error"), true);
      }
    } catch (e: any) {
      addLog("❌ " + e.message, true);
    } finally {
      setRunning(false);
      setIsRunningPlot(false);
      setPlotLoading(false);
    }
  };

  // ── AI Summary ───────────────────────────────────────────────────────────
  const handleAiSummary = async () => {
    if (!plotAnalysisOutput || isSummarizing) return;
    setIsSummarizing(true);
    try {
      const result = await api.analyzePlot({
        analysis_output: plotAnalysisOutput,
      });
      if (result.success && result.content) {
        setLlmSummary(result.content);
        addLog("✅ AI Summary generated");
      } else {
        addLog("❌ AI Summary failed", true);
      }
    } catch (e: any) {
      addLog("❌ " + e.message, true);
    } finally {
      setIsSummarizing(false);
    }
  };

  // ── Save plot command to config ─────────────────────────────────────────
  const handleSavePlotCommand = async (expType: string, plotCommand: string) => {
    setIsSavingPlot(true);
    try {
      await api.updateExperimentConfig(expType, { defaultPlotCommand: plotCommand });
      // Reload configs to reflect the change
      const data = await api.getExperimentConfigs();
      if (data.success && data.configs) {
        const configs = data.configs as unknown as Record<string, Record<string, ExperimentConfig>>;
        if (configs.experiments) {
          setExperimentConfigs(configs.experiments);
        }
      }
      addLog(`✅ Plot command for ${expType} saved to config`);
    } catch (e: any) {
      addLog(`❌ Failed to save: ${e.message}`, true);
      throw e;
    } finally {
      setIsSavingPlot(false);
    }
  };

  // ── Save run command to config ─────────────────────────────────────────────
  const handleSaveRunCommand = async (expType: string, command: string) => {
    setIsSavingCommand(true);
    try {
      await api.updateExperimentConfig(expType, {
        defaultCommand: command,
      });
      // Reload configs to reflect the change
      const data = await api.getExperimentConfigs();
      if (data.success && data.configs) {
        const configs = data.configs as unknown as Record<string, Record<string, ExperimentConfig>>;
        if (configs.experiments) {
          setExperimentConfigs(configs.experiments);
        }
      }
      addLog(`✅ Run command for ${expType} saved`);
    } catch (e: any) {
      addLog(`❌ Failed to save: ${e.message}`, true);
      throw e;
    } finally {
      setIsSavingCommand(false);
    }
  };

  // ── Save analysis command to config ─────────────────────────────────────
  const handleSaveAnalysisCommand = async (expType: string, analysisCommand: string, metrics: string[]) => {
    setIsSavingAnalyze(true);
    try {
      await api.updateExperimentConfig(expType, {
        defaultAnalysisCommand: analysisCommand,
        metricsToExtract: metrics,
      });
      // Reload configs to reflect the change
      const data = await api.getExperimentConfigs();
      if (data.success && data.configs) {
        const configs = data.configs as unknown as Record<string, Record<string, ExperimentConfig>>;
        if (configs.experiments) {
          setExperimentConfigs(configs.experiments);
        }
      }
      addLog(`✅ Analysis config for ${expType} saved`);
    } catch (e: any) {
      addLog(`❌ Failed to save: ${e.message}`, true);
      throw e;
    } finally {
      setIsSavingAnalyze(false);
    }
  };

  // ── Execute All: Run → Plot → Analyze（三阶段各自独立判定）──────────────
  // 关键修复：不再读本次点击闭包里的 plotUrl / running（runExperiment 内部
  // setPlotUrl(null) 后异步回填，闭包快照永远是旧的），改用 runExperiment 的
  // 结构化返回值里的 dataset_ids；绘图走厂商 fitdata 桥，不再走 /sessions/plot。
  const handleExecuteAll = async () => {
    if (running) {
      addLog("⚠️ A task is already running", true);
      return;
    }

    // ── 阶段 1/3：运行 ──────────────────────────────────────────────────
    addLog("▶ [1/3] Execute All: 运行实验...");
    const runResult = await runExperiment(selectedExp);
    if (!runResult.success) {
      addLog(`❌ [1/3] 运行失败（${runResult.status || runResult.error || "unknown"}），跳过绘图/分析`, true);
      return;
    }
    addLog(`✅ [1/3] 运行完成，dataset_ids=[${runResult.dataset_ids.join(", ")}]`);

    // ── 阶段 2/3：绘图（最新 dataset，vendor/fitdata 桥）─────────────────
    addLog("▶ [2/3] Execute All: 绘图（vendor/fitdata）...");
    const datasetNum = runResult.dataset_ids.length
      ? Math.max(...runResult.dataset_ids)
      : undefined;
    if (datasetNum === undefined) {
      addLog("⚠️ [2/3] 本次运行未产出 dataset 序号，跳过绘图", true);
    } else {
      // session_path 一律取当前页面 state：SessionManager 切换事件 / localStorage / listQubits。
      // 不写死个人路径；与 JobsPanel.tsx 的出图口径一致（"" + 会话目录分段）。
      const rawPath = sessionPathRef.current.length
        ? sessionPathRef.current
        : [currentSession].filter(Boolean);
      const sessionPath = ["", ...rawPath.map((s) => String(s).trim()).filter(Boolean)];
      setPlotUrl(null);
      setPlotLoading(true);
      try {
        const res = await api.plotVendorFitdata({
          dataset_num: datasetNum,
          session_path: sessionPath,
        }) as {
          success?: boolean;
          image?: string;
          image_url?: string;
          error?: string;
          dataset_name?: string;
        };
        if (res?.success && (res.image || res.image_url)) {
          const img = res.image || normalizePlotUrl(res.image_url || "") || "";
          setPlotUrl(img);
          addLog(`✅ [2/3] 绘图完成（dataset ${datasetNum}）：${res.dataset_name || img}`);
        } else {
          addLog(`❌ [2/3] 绘图失败：${res?.error || "接口未返回图像"}`, true);
        }
      } catch (e: any) {
        addLog(`❌ [2/3] 绘图失败：${e.message || String(e)}`, true);
      } finally {
        setPlotLoading(false);
      }
    }

    // ── 阶段 3/3：分析（独立于绘图，绘图失败也继续）───────────────────────
    if (!currentAnalyzeCommand) {
      addLog("⏭ [3/3] 未配置分析命令，跳过分析");
      return;
    }
    addLog("▶ [3/3] Execute All: 分析...");
    setIsRunningAnalyze(true);
    try {
      const result = await api.runAnalysis(currentAnalyzeCommand, selectedExp);
      if (result.success) {
        setAnalysisResult({
          success: true,
          stdout: result.stdout,
          metrics: result.metrics,
        });
        addLog("✅ [3/3] 分析完成");
        addLog("✅ Execute All: Complete!");
      } else {
        setAnalysisResult({
          success: false,
          error: result.error || "Unknown error",
        });
        addLog(`❌ [3/3] 分析失败：${result.error || "Unknown error"}`, true);
      }
    } catch (e: any) {
      addLog(`❌ [3/3] 分析失败：${e.message || String(e)}`, true);
    } finally {
      setIsRunningAnalyze(false);
    }
  };

  /** 停止当前用户发起的那一个作业（只针对 currentJobId，绝不按服务进程 kill）。 */
  const handleStopCurrent = async () => {
    const jobId = currentJobIdRef.current;
    if (!jobId) {
      addLog("⚠️ 没有正在运行的作业可停止", true);
      return;
    }
    // 优先走 /stop（能真正打断 running），失败回退 /abandon（兼容旧网关）。
    const stopped = await stopQuantumJob(jobId);
    let ok = stopped.ok;
    if (ok) {
      addLog(`🛑 /stop 已受理（${jobId}）${stopped.message ? `：${stopped.message}` : ""}`);
    } else {
      addLog("⚠️ /stop 不可用，回退 /abandon 打停止标记", true);
      ok = await abandonQuantumJob(jobId);
    }
    if (ok) {
      stopRequestedRef.current = true;
      setStopRequested(true);
      // 停止已请求：进度条立刻显示"已请求停止"，不等轮询终态。
      setRunPhase("abandoned");
      setLiveDone(true);
      addLog(`🛑 已请求停止该作业（${jobId}）；running 中的真机实验可能仍会运行至当前序列结束，硬件状态请以仪器为准`);
    } else {
      addLog(`❌ 停止作业请求失败（${jobId}）`, true);
    }
  };

  const expButtons: ExpType[] = ["spectroscopy", "s21", "iqraw", "t1", "ramsey", "piamp", "xeb", "s21_dis", "pulsed_spec", "iqcenter", "pidf", "ramsey_t2", "spinecho_t2", "s21_power2d", "s21_zpa2d", "pulse_shape"];

  // ── Mode 下拉：保持原调用路径与参数（online 只报错，不拿模拟冒充实测）──
  const modeSelect = (
    <select
      value={quantumMode}
      onChange={async (e) => {
        const newMode = e.target.value as "online" | "offline" | "auto";
        setQuantumMode(newMode);
        try {
          await api.quantumMode(newMode);
          addLog(`Mode changed to: ${newMode}`);
        } catch (err: any) {
          addLog(`Failed to change mode: ${err.message}`, true);
        }
      }}
      className="qmws-select"
      data-mode={quantumMode}
      title={offlineAvailable ? "Offline data available" : "Enable offline mode"}
    >
      <option value="auto">🔄 Auto</option>
      <option value="online">🌐 Online</option>
      <option value="offline">📦 Offline {offlineAvailable ? "✓" : ""}</option>
    </select>
  );

  // 当前生效的实验后端徽标：真机绿 / qiskit 或 offline_sim 黄，常驻 L1，不并入状态条。
  const backendBadge = backendInfo?.active ? (
    <span
      className="qmws-status-pill qmws-backend-badge"
      data-state={backendInfo.hardware ? "ok" : "warn"}
      style={{ color: backendInfo.hardware ? "var(--qm-ok)" : "var(--qm-warn)" }}
      title={
        backendInfo.hardware
          ? "当前使用真机（LabRAD）通道"
          : `当前使用 ${backendInfo.active} 后端（不是真机）`
      }
    >
      <span className="qmws-status-dot" aria-hidden="true" />
      {backendInfo.hardware ? <><IconLiveLab size={12} /><span>真机</span></> : <><IconServiceManager size={12} /><span>{backendInfo.active}</span></>}
    </span>
  ) : null;

  // L3 状态条：Express 健康 + 队列 chip（展开面板保留危险操作 confirm）+ 上下文
  const statusBar = (
    <div className="qmws-status-bar" data-qm-status-bar="true">
      <span
        className="qmws-status-pill"
        data-state={serverOk ? "ok" : "fail"}
        style={{ color: serverOk ? "var(--qm-ok)" : "var(--qm-err)" }}
        title="Express server"
      >
        <span className="qmws-status-dot" aria-hidden="true" />
        Express
      </span>
      <QueueStatusBadge />
      <span className="qmws-status-context">
        <span className="qmws-status-context-label">会话</span>
        <span className="qmws-status-context-value">{currentSession}</span>
      </span>
      <span className="qmws-status-context">
        <span className="qmws-status-context-label">比特</span>
        <span className="qmws-status-context-value">{selectedQubit || "—"}</span>
      </span>
      <span className="qmws-status-context">
        <span className="qmws-status-context-label">实验</span>
        <span className="qmws-status-context-value">{selectedExp}</span>
      </span>
      {taskId && (
        <span className="qmws-status-context">
          <span className="qmws-status-context-label">taskId</span>
          <span className="qmws-status-context-value">{taskId.slice(0, 8)}</span>
        </span>
      )}
    </div>
  );

  // ── 工具组：L1 常驻（session + 后端徽标 + /control）+ L2 设置聚合 ──────────
  const toolItems = (
    <>
      <CompactSessionManager />
      {backendBadge}
    </>
  );

  const settingsButton = (
    <button
      className="qmws-btn qmws-settings-btn"
      data-qm-settings-button="true"
      aria-expanded={settingsOpen}
      onClick={() => setSettingsOpen((v) => !v)}
      title="设置：后端与运行 / 配置 / 外观"
    >
      ⚙ 设置
    </button>
  );

  // 宽屏：L1 工具 + 设置按钮跟在 tab 栏后面；窄屏/紧凑屏：收进右侧抽屉
  const wideTools = isCompact || isNarrow ? null : (
    <div style={{ marginLeft: "auto", display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
      {toolItems}
      {settingsButton}
    </div>
  );

  // 窄屏/紧凑屏抽屉里的工具组 + 设置按钮
  const drawerTools = isCompact || isNarrow ? (
    <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap", padding: "0.5rem 0.75rem", borderBottom: "1px solid var(--qm-border)" }}>
      {toolItems}
      {settingsButton}
    </div>
  ) : null;

  // L2 设置浮层（fixed 定位，避免被 header/侧栏裁剪）
  const settingsPopover = settingsOpen ? (
    <>
      <div className="qmws-settings-backdrop" onClick={() => setSettingsOpen(false)} aria-hidden />
      <div className="qmws-settings-popover" data-qm-settings-popover="true" role="dialog" aria-label="设置">
        <div className="qmws-settings-head">
          <span>⚙ 设置</span>
          <button className="qmws-icon-btn qmws-icon-btn-xs" title="关闭设置" aria-label="关闭设置" onClick={() => setSettingsOpen(false)}>✕</button>
        </div>
        <div className="qmws-settings-section">
          <div className="qmws-settings-section-title">① 后端与运行</div>
          <div className="qmws-settings-row">
            <span className="qmws-settings-label">运行模式</span>
            {modeSelect}
          </div>
          <div className="qmws-settings-row">
            <span className="qmws-settings-label">Qiskit</span>
            <button
              onClick={() => { setShowQiskit(true); setSettingsOpen(false); }}
              title="qiskit/Aer 本地模拟（无量纲结果，不打真机）"
              className="qmws-btn"
            >
              ⚛️ Qiskit 模拟
            </button>
          </div>
          <div className="qmws-settings-hint">模拟后端不打真机；真机执行仍走 /api/quantum/execute 写闸门。</div>
        </div>
        <div className="qmws-settings-section">
          <div className="qmws-settings-section-title">② 配置</div>
          <button
            onClick={() => { setShowModelRegistry(true); setSettingsOpen(false); }}
            className="qmws-btn qmws-settings-wide"
          >
            🤖 模型注册
          </button>
          <button
            onClick={() => { setShowExperimentConfigs(true); setSettingsOpen(false); }}
            className="qmws-btn qmws-settings-wide"
          >
            ⚙️ 实验配置
          </button>
        </div>
        <div className="qmws-settings-section">
          <div className="qmws-settings-section-title">③ 外观</div>
          <div className="qmws-settings-row">
            <span className="qmws-settings-label">主题</span>
            <ThemeToggle compact />
          </div>
        </div>
      </div>
    </>
  ) : null;

  // ── Render ─────────────────────────────────────────────────────────────
  return (
    <div className="qm-root qmws-root">

      {/* Header（瑞士风：3px 锚点色上边框 + 发丝线 + 直角） */}
      <header className="qmws-header" style={{ padding: isNarrow ? "0.4rem 0.5rem" : "0.5rem 1rem" }}>
        {/* 窄屏：左抽屉开关 */}
        {isNarrow && (
          <button
            onClick={() => setLeftDrawerOpen((v) => !v)}
            title="展开/收起左侧栏"
            aria-label="展开或收起左侧栏"
            className="qmws-icon-btn"
          >
            ☰
          </button>
        )}
        <span className="qmws-brand">
          <span className="qmws-brand-mark" aria-hidden="true">
            <IconQmclawMark size={22} />
          </span>
          <span className="qmws-brand-text">
            <span className="qmws-kicker">Quantum Measurement &amp; Control</span>
            <span className="qmws-brand-title">qmclaw 工作台</span>
          </span>
        </span>

        {/* Tab bar - fixed at top；窄屏独占第二行并横向滚动 */}
        <div
          className="qm-scroll-x qmws-tabstrip"
          style={{
            marginLeft: isNarrow ? 0 : "1rem",
            order: isNarrow ? 2 : 0,
            flex: isNarrow ? "1 1 100%" : undefined,
          }}
        >
          {(["experiments", "workflow", "agent", "images", "hermes", "qca", "image_analysis", "chips"] as Tab[]).map((t) => {
            const TabIcon = TAB_ICONS[t];
            return (
              <button
                key={t}
                onClick={() => setActiveTab(t)}
                className="qmws-tab"
                data-active={activeTab === t}
                title={`${t} · ${TAB_LABELS[t]}`}
              >
                <TabIcon size={13} />
                <span>{t}</span>
              </button>
            );
          })}
        </div>

        {wideTools}

        {/* 窄屏/紧凑屏：右抽屉开关（工具组 + 输出面板都在里面） */}
        {(isCompact || isNarrow) && (
          <button
            onClick={() => setRightDrawerOpen((v) => !v)}
            title="展开/收起工具与输出面板"
            aria-label="展开或收起工具与输出面板"
            style={{
              marginLeft: "auto",
              padding: "0.15rem 0.45rem", fontSize: "1rem", lineHeight: 1.2,
              background: "var(--qm-panel-2)", color: "var(--qm-text)",
              border: "1px solid var(--qm-border-strong)", cursor: "pointer",
            }}
          >
            »
          </button>
        )}

        {/* 教程索引（/lessons → 各讲义的承载页，目前是 CZ 门交互实验课）
            次级描边，不抢「控制台」主按钮的视觉；窄屏只留图标 */}
        <Link
          href="/lessons"
          title="打开教程列表（CZ 门交互讲义 / 单比特标定讲义…）"
          aria-label="打开教程列表"
          className="qmws-btn"
          data-testid="qmws-lesson-link"
          style={{ padding: isNarrow ? "0.15rem 0.45rem" : "0.25rem 0.6rem" }}
        >
          <IconQwfFlow size={13} />
          {!isNarrow && <span>教程</span>}
        </Link>

        {/* 测控控制台（插件页 /control） */}
        <Link
          href="/control"
          title="打开测控控制台（状态机 / QWF 流程 / 实验动态）"
          className="qmws-btn qmws-btn-accent"
          style={{ padding: isNarrow ? "0.15rem 0.45rem" : "0.25rem 0.6rem" }}
        >
          <IconStateMachine size={13} />
          {!isNarrow && <span>控制台</span>}
        </Link>
      </header>

      {/* L3 状态条：Express + 队列 + 上下文（后端徽标不进状态条，保持 L1 常驻显著） */}
      {statusBar}

      {/* Body */}
      <div className="qmws-body" style={{
        gridTemplateColumns: isNarrow
          ? "1fr"
          : isCompact
            ? "180px 1fr"
            : (activeTab === "hermes" ? "220px 1fr" : "220px 1fr 280px"),
      }}>

        {/* ── Left sidebar: dynamic content based on active tab ── */}
        <aside className="qmws-aside" style={isNarrow
          ? { ...drawerStyle("left", leftDrawerOpen) }
          : { display: "flex", flexDirection: "column", overflow: "hidden" }}>

          {/* Tab-specific content (top area) */}
          {activeTab === "experiments" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", padding: "0.5rem" }}>
              <JobsPanel
                selectedQubit={selectedQubit}
                onSelectQubit={setSelectedQubit}
                qubits={qubits}
                onLoadQubits={loadQubits}
              />
            </div>
          )}

          {activeTab === "workflow" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", padding: "0.5rem" }}>
              <WorkflowHistorySidebar
                currentWorkflowId={selectedRunId}
                onSelectWorkflow={(id, raw) => {
                  const rec = raw ?? null;
                  setSelectedRun(rec);
                  setSelectedRunCanvas(null);
                  setSelectedRunId(String(id));
                  const name =
                    (rec && typeof rec.workflowName === "string" && rec.workflowName) ||
                    (rec && typeof rec.workflowId === "string" && rec.workflowId) ||
                    id;
                  setSelectedRunName(String(name));
                  addLog(`📊 载入历史运行：${name}`);
                  // 画布拓扑来自 GET /api/workflows/:id（后端 ir_to_canvas 生成）；
                  // 拿不到就让 QwfRunFlow 回退用 run.nodes / IR 步骤画。
                  const wfId = rec && typeof rec.workflowId === "string" ? rec.workflowId : "";
                  if (wfId) {
                    api.getWorkflow(wfId)
                      .then((data: unknown) => {
                        const d = (data ?? {}) as Record<string, unknown>;
                        const wf = (d.workflow ?? d) as Record<string, unknown>;
                        const cv = (wf.canvas ?? d.canvas) as Record<string, unknown> | undefined;
                        if (cv && Array.isArray(cv.nodes) && (cv.nodes as unknown[]).length > 0) {
                          setSelectedRunCanvas(cv);
                        }
                      })
                      .catch(() => { /* 画布拿不到不影响：组件会回退到 run.nodes */ });
                  }
                }}
              />
            </div>
          )}

          {activeTab === "agent" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", padding: "0.5rem" }}>
              <ChatHistorySidebar
                currentSessionId={""}
                onSelectSession={(id) => { console.log("Select session:", id); }}
                onNewSession={() => { console.log("New session"); }}
              />
            </div>
          )}

          {activeTab === "images" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", padding: "0.5rem" }}>
              {/* Images tab doesn't need sidebar content */}
            </div>
          )}

          {activeTab === "hermes" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", padding: "0.5rem" }}>
              <HermesSessionsSidebar />
            </div>
          )}

          {/* Compact Qubit selector (bottom, fixed height) - not for images/experiments/hermes tabs */}
          {activeTab !== "images" && activeTab !== "experiments" && activeTab !== "hermes" && (
          <div className="qmws-aside-foot">
            {/* Qubit selector header with search */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.35rem" }}>
              <span className="qmws-kicker">Qubit</span>
              <button
                onClick={loadQubits}
                title="Reload qubits"
                className="qmws-icon-btn qmws-icon-btn-xs"
              >
                ↻
              </button>
            </div>

            {/* Search input */}
            <input
              value={qubitSearch}
              onChange={(e) => setQubitSearch(e.target.value)}
              placeholder="搜索比特…"
              className="qmws-input"
              style={{ width: "100%", marginBottom: "0.35rem" }}
            />

            {/* Selected qubit display */}
            <div className="qmws-qubit-current" data-selected={!!selectedQubit}>
              {selectedQubit || "未选择比特"}
            </div>

            {/* Qubit grid (filtered) */}
            <div style={{ overflow: "auto", maxHeight: "80px", marginBottom: "0.35rem" }}>
              {filteredQubits.length === 0 && qubitSearch && (
                <div className="qmws-meta-text" style={{ padding: "0.25rem", textAlign: "center" }}>
                  无匹配
                </div>
              )}
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.2rem" }}>
                {filteredQubits.slice(0, 12).map((q) => (
                  <div key={q} style={{ display: "flex", alignItems: "center", gap: "0.15rem" }}>
                    <button
                      onClick={() => setSelectedQubit(q)}
                      className="qmws-chip"
                      data-selected={selectedQubit === q}
                    >
                      {q}
                    </button>
                    <button
                      onClick={() => setParamsQubit(q)}
                      title="Parameters"
                      className="qmws-icon-btn qmws-icon-btn-xs"
                    >
                      ⚙
                    </button>
                    <button
                      onClick={() => removeQubit(q)}
                      title="Remove"
                      className="qmws-icon-btn qmws-icon-btn-xs"
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Add qubit input */}
            <div style={{ display: "flex", gap: "0.2rem" }}>
              <input
                value={newQubitName}
                onChange={(e) => setNewQubitName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && addQubit()}
                placeholder="新增…"
                className="qmws-input"
                style={{ flex: 1 }}
              />
              <button onClick={addQubit} className="qmws-btn" style={{ padding: "0.2rem 0.4rem" }}>
                +
              </button>
            </div>
          </div>
          )}  {/* End of Qubit selector conditional */}
        </aside>

        {/* ── Main content ── */}
        <main className="qmws-main" style={{
          padding: isNarrow ? "0.5rem" : "0.9rem 1.1rem 2rem",
          gap: isNarrow ? "0.5rem" : "0.9rem",
        }}>

          {/* EXPERIMENTS TAB */}
          {activeTab === "experiments" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>

              {/* Qubit context */}
              <div style={{ color: "var(--qm-text-dim)", fontSize: "0.875rem" }}>
                <span style={{ fontFamily: "var(--qm-mono)", color: "var(--qm-accent)" }}>{selectedQubit}</span>
                {" — "}
                <span style={{ color: "var(--qm-text-mute)" }}>{selectedExp}</span>
              </div>

              {/* All experiment buttons */}
              <div style={{ display: "flex", gap: "0.375rem", flexWrap: "wrap" }}>
                {expButtons.map((e) => {
                  const cfg = experimentConfigs[e];
                  const unavailable = cfg?.available === false;
                  return (
                  <button key={e} onClick={() => setSelectedExp(e)} title={unavailable ? (cfg?.note || "该实验当前不可用") : undefined} style={{
                    padding: "0.4rem 0.875rem",
                    border: "1px solid",
                    borderColor: selectedExp === e ? "var(--qm-accent)" : "var(--qm-border-strong)",
                    background: selectedExp === e ? "var(--qm-accent-soft)" : "var(--qm-panel)",
                    color: unavailable ? "var(--qm-text-mute)" : "var(--qm-text)", cursor: "pointer",
                    opacity: unavailable ? 0.6 : 1,
                    textDecoration: unavailable ? "line-through" : "none",
                    textTransform: "capitalize", fontSize: "0.8rem",
                  }}>
                    {e.replace(/_/g, " ")}
                  </button>
                  );
                })}
              </div>

              {/* Experiment description */}
              <div style={{
                padding: "0.5rem 0.75rem",
                background: "var(--qm-panel)",
                border: "1px solid var(--qm-border)",
                borderRadius: 0,
                fontSize: "0.75rem",
                color: "var(--qm-text-dim)",
              }}>
                <span style={{ color: "var(--qm-accent)", fontWeight: 600 }}>sq.{sqMap[selectedExp]?.split(".")[1]}: </span>
                {expDescriptions[selectedExp]}
                {experimentConfigs[selectedExp]?.available === false && (
                  <div style={{ marginTop: "0.35rem", color: "var(--qm-warn)" }}>
                    ⚠ {experimentConfigs[selectedExp]?.note}
                    {experimentConfigs[selectedExp]?.alternative?.function && (
                      <> 可改用 <code>{experimentConfigs[selectedExp]?.alternative?.function}</code>。</>
                    )}
                  </div>
                )}
              </div>

              {/* 实验参数面板：14 个单比特实验，每个参数一个文本框 + 默认值/常用值小按钮 */}
              {isParamExperiment(selectedExp) && (
                <ExpParamsPanel
                  exp={selectedExp}
                  qubit={selectedQubit}
                  onChange={handleExpParamsChange}
                  disabled={running}
                  refreshKey={expParamRefresh}
                />
              )}

              {/* 高级命令面板：Command / Plot / Analyze + LLM 勾选，默认收起；组合主按钮常驻 */}
              <button
                className="qmws-btn qmws-advanced-btn"
                data-qm-advanced-toggle="true"
                aria-expanded={advancedOpen}
                onClick={() => setAdvancedOpen((v) => !v)}
                title="展开/收起 Command / Plot / Analyze 命令框"
              >
                ⚙ 高级命令 {advancedOpen ? "▾" : "▸"}
              </button>
              {advancedOpen && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }} data-qm-advanced-panel="true">
                {/* Run Command */}
                <CollapsibleCommand
                  type="command"
                  command={effectiveRunCommand()}
                  onCommandChange={setCurrentRunCommand}
                  onRun={() => {
                    const cfg = experimentConfigs[selectedExp];
                    if (cfg?.available === false) {
                      addLog(`⛔ ${selectedExp} 当前不可用：${cfg?.note || ""}`);
                      return;
                    }
                    runCustom(effectiveRunCommand());
                  }}
                  onSave={() => handleSaveRunCommand(selectedExp, currentRunCommand)}
                  disabled={running}
                  isRunning={isRunningCommand}
                  isSaving={isSavingCommand}
                  showRunButton={true}
                  showSaveButton={true}
                />

                {/* Plot Command */}
                <CollapsibleCommand
                  type="plot"
                  command={currentPlotCommand || "qter.fitData({exp_num})"}
                  onCommandChange={setCurrentPlotCommand}
                  onRun={() => {
                    const cmd = currentPlotCommand || `qter.fitData({exp_num})`;
                    handlePlot(cmd);
                  }}
                  onSave={() => {
                    const cmd = currentPlotCommand || `qter.fitData({exp_num})`;
                    handleSavePlotCommand(selectedExp, cmd);
                  }}
                  disabled={running}
                  isRunning={isRunningPlot}
                  isSaving={isSavingPlot}
                  showRunButton={true}
                  showSaveButton={true}
                />

                {/* Analyze Command */}
                <CollapsibleCommand
                  type="analyze"
                  command={currentAnalyzeCommand || "qter.fitData({exp_num}, collect=True, do_plot=False)"}
                  onCommandChange={setCurrentAnalyzeCommand}
                  onRun={() => {
                    setIsRunningAnalyze(true);
                    const cmd = currentAnalyzeCommand || `qter.fitData({exp_num}, collect=True, do_plot=False)`;
                    api.runAnalysis(cmd, selectedExp).then((result) => {
                      if (result.success) {
                        setAnalysisResult({
                          success: true,
                          stdout: result.stdout,
                          metrics: result.metrics,
                        });
                        addLog("✅ Analysis completed");
                      } else {
                        setAnalysisResult({
                          success: false,
                          error: result.error || "Unknown error",
                        });
                        addLog("❌ Analysis failed: " + result.error, true);
                      }
                    }).finally(() => {
                      setIsRunningAnalyze(false);
                    });
                  }}
                  onSave={() => {
                    const cmd = currentAnalyzeCommand || `qter.fitData({exp_num}, collect=True, do_plot=False)`;
                    handleSaveAnalysisCommand(selectedExp, cmd, []);
                  }}
                  disabled={running}
                  isRunning={isRunningAnalyze}
                  isSaving={isSavingAnalyze}
                  showRunButton={true}
                  showSaveButton={true}
                />
                {/* Auto LLM Summary Checkbox — 语义归属 Analyze 区块 */}
                <label className="qmws-toggle" data-active={autoAnalyze} style={{ alignSelf: "flex-start" }}>
                  <input
                    type="checkbox"
                    checked={autoAnalyze}
                    onChange={(e) => setAutoAnalyze(e.target.checked)}
                  />
                  LLM 摘要
                </label>
              </div>
              )}

              {/* 实验运行进度条（方案 A：只展示状态，不承诺逐点数据/假百分比） */}
              {runPhase !== "idle" && (
                <div
                  className="qmws-run-progress"
                  data-run-phase={runPhase}
                  data-queue-pos={queuePosition ?? ""}
                  role="status"
                  aria-live="polite"
                >
                  <div className="qmws-run-progress-head">
                    <span className="qmws-run-progress-label">{runPhaseLabel(runPhase)}</span>
                    <span className="qmws-run-progress-meta">
                      {runPhase === "queued" && queuePosition !== null
                        ? `队列位置 #${queuePosition}`
                        : runPhase === "running"
                          ? (livePoints.length > 0 ? `逐点采集中 · 已收 ${livePoints.length} 点` : "运行中 · 等待首点")
                          : ""}
                    </span>
                  </div>
                  <div className="qmws-run-progress-track">
                    {runPhase === "queued" && <span className="qmws-run-progress-bar is-striped" />}
                    {runPhase === "running" && <span className="qmws-run-progress-bar is-indeterminate" />}
                    {(runPhase === "success" || runPhase === "abandoned" || runPhase === "error") && (
                      <span className="qmws-run-progress-bar is-complete" />
                    )}
                  </div>
                </div>
              )}

              {/* Action Buttons: 保留常驻组合主按钮 */}
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
                {/* Execute All Button */}
                <button
                  onClick={handleExecuteAll}
                  disabled={running}
                  className="qmws-btn qmws-btn-solid"
                  style={{
                    padding: "0.6rem 1.5rem",
                    fontWeight: 700,
                    fontSize: "0.85rem",
                    letterSpacing: "0.04em",
                    background: running ? "var(--qm-panel-3)" : "var(--qm-accent)",
                    color: running ? "var(--qm-text-mute)" : "#ffffff",
                    borderColor: running ? "var(--qm-border-strong)" : "var(--qm-accent)",
                    opacity: running ? 0.6 : 1,
                  }}
                >
                  <IconLqcsStack size={14} />
                  <span>运行→绘图→分析</span>
                </button>
                {/* Stop Current Button：仅 running && jobId 存在时启用；只 abandon 当前 jobId */}
                <button
                  onClick={handleStopCurrent}
                  disabled={!running || !currentJobId || stopRequested}
                  className="qmws-btn qmws-btn-stop"
                  title="只停止本次发起的这一个作业；running 中的真机实验可能仍会运行至当前序列结束，硬件状态请以仪器为准"
                  style={{
                    padding: "0.6rem 1rem",
                    fontWeight: 700,
                    fontSize: "0.85rem",
                    letterSpacing: "0.04em",
                    textTransform: "none",
                  }}
                >
                  <span style={{ fontSize: "0.9rem", lineHeight: 1 }}>■</span>
                  <span>{stopRequested ? "已请求停止" : "停止当前实验"}</span>
                </button>
                {/* t9：是否更新参数（默认关）；勾选后仅在 run 成功时经服务端既有端点尝试回写 */}
                <label
                  className="qmws-toggle"
                  data-active={autoWriteback}
                  title="默认关闭；勾选后实验成功时会尝试把拟合参数经服务端回写端点应用。写闸门仍由服务端控制，未开时只报告不真写。"
                >
                  <input
                    type="checkbox"
                    checked={autoWriteback}
                    onChange={(e) => setAutoWriteback(e.target.checked)}
                  />
                  是否更新参数
                </label>
              </div>

              {/* 逐点实时出图（能力声明式：supported=false → 完成后一次性出图） */}
              {currentJobId && (runPhase === "running" || livePoints.length > 0) && (
                <LivePointPlot
                  points={livePoints}
                  supported={liveSupported}
                  done={liveDone}
                  running={runPhase === "running"}
                  error={liveError}
                />
              )}

              {/* 指标展示增强 6 项 + 同比特同实验执行前/后对比 */}
              {analysisResult && (
                <EnhancedMetrics analysisResult={analysisResult} previous={comparePrevious} />
              )}

              {/* Unified Results Display */}
              <UnifiedResults
                plotUrl={plotUrl}
                plotLoading={plotLoading}
                analysisResult={analysisResult}
                llmSummary={llmSummary}
                isSummarizing={isSummarizing}
                onDownloadPlot={() => {
                  if (plotUrl && plotUrl.startsWith('data:')) {
                    const link = document.createElement('a');
                    link.href = plotUrl;
                    link.download = `plot_${Date.now()}.png`;
                    link.click();
                  }
                }}
                onAiSummary={handleAiSummary}
              />
            </div>
          )}

          {/* WORKFLOW TAB */}
          {activeTab === "workflow" && (
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", gap: "0.5rem", padding: "0.5rem" }}>
              {selectedRun && (
                <div style={{ flexShrink: 0 }}>
                  <div style={{
                    display: "flex", justifyContent: "space-between", alignItems: "center",
                    marginBottom: "0.3rem",
                  }}>
                    <span style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--qm-text-mute)", display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
                      <IconRunHistory size={12} />
                      历史运行图谱 · {selectedRunName}
                    </span>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                      <button
                        onClick={() => setTemplateDialogOpen(true)}
                        title="把本次成功且达标的运行收纳为新模板（自动抽 qubit 占位符）"
                        style={{
                          padding: "0.1rem 0.5rem", fontSize: "0.65rem",
                          background: "transparent", border: "1px solid #22c55e",
                          borderRadius: "0.2rem", color: "#22c55e", cursor: "pointer",
                        }}
                      >
                        📦 收纳为模板
                      </button>
                      <button
                        onClick={() => { setSelectedRun(null); setSelectedRunCanvas(null); setSelectedRunName(""); setSelectedRunId(""); setTemplateDialogOpen(false); }}
                        title="关闭历史运行图谱"
                        style={{
                          padding: "0.1rem 0.35rem", fontSize: "0.65rem",
                          background: "transparent", border: "1px solid var(--qm-border-strong)",
                          borderRadius: "0.2rem", color: "var(--qm-text-mute)", cursor: "pointer",
                        }}
                      >
                        ✕
                      </button>
                    </span>
                  </div>
                  <QwfRunFlow run={selectedRun} canvas={selectedRunCanvas} height={260} />
                </div>
              )}
              <div style={{ flex: 1, overflow: "hidden", minHeight: 0 }}>
                <WorkflowDesigner selectedQubit={selectedQubit} onLog={addLog} />
              </div>
              {templateDialogOpen && selectedRun && (
                <RunToTemplateDialog
                  run={selectedRun as unknown as Parameters<typeof RunToTemplateDialog>[0]["run"]}
                  runId={selectedRunId}
                  workflowId={String(selectedRun.workflowId ?? selectedRunId ?? "")}
                  onClose={() => setTemplateDialogOpen(false)}
                  onSaved={(name) => {
                    setTemplateDialogOpen(false);
                    addLog(`📦 已收纳为模板：${name}（来源 run ${selectedRunId}）`);
                  }}
                />
              )}
            </div>
          )}

          {/* SERVICES TAB */}
          {/* IMAGES TAB */}
          {activeTab === "images" && (
            <ImageClassificationPanel />
          )}

          {/* AGENT TAB */}
          {activeTab === "agent" && (
            <AgentChatPanel />
          )}

          {/* HERMES TAB */}
          {activeTab === "hermes" && (
            <div style={{ display: "flex", height: "100%", position: "relative" }}>
              {/* Hermes Chat Panel - fills left side */}
              <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
                <HermesChatPanel />
              </div>

              {/* Right side: Hermes Toolbar (top) + Log Panel (bottom, compact)
                  窄屏/紧凑屏：整块变成右侧抽屉（与左抽屉共用遮罩与 Esc 关闭） */}
              <div style={{
                ...(isCompact || isNarrow
                  ? drawerStyle("right", rightDrawerOpen)
                  : { width: "300px" }),
                display: "flex",
                flexDirection: "column",
                gap: "0.5rem",
                padding: "0.5rem",
                background: "var(--qm-bg-2)",
                borderLeft: "1px solid var(--qm-border)",
              }}>
                {/* 工具组：窄屏/紧凑屏从 header 移到这里 */}
                {drawerTools}

                {/* Hermes Toolbar - Top Right Sidebar */}
                <HermesToolbar />

                {/* Compact Log Panel - Bottom Right */}
                <div className="qmws-card" style={{
                  flex: 1,
                  padding: 0,
                  gap: 0,
                  overflow: "hidden",
                }}>
                  <div className="qmws-output-head">Output</div>
                  <div className="qmws-output-body">
                    {logs.slice(-30).map((line, i) => (
                      <div
                        key={i}
                        className="qmws-output-line"
                        data-tone={line.includes("❌") ? "err" : line.includes("▶") ? "run" : undefined}
                      >
                        {line}
                      </div>
                    ))}
                    <div ref={logsEndRef} />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* QCA TAB */}
          {activeTab === "qca" && (
            <QCATab />
          )}

          {/* IMAGE ANALYSIS TAB */}
          {activeTab === "image_analysis" && (
            <ImageAnalysisTab />
          )}

          {/* CHIP VIEW TAB */}
          {activeTab === "chips" && (
            <ChipViewTab />
          )}

        </main>

        {/* ── Log panel (only for non-hermes tabs) ── */}
        {activeTab !== "hermes" && (
        <aside className="qmws-aside qmws-aside-right" style={{
          ...(isCompact || isNarrow ? drawerStyle("right", rightDrawerOpen) : {}),
        }}>
          {/* 工具组：窄屏/紧凑屏从 header 移到这里 */}
          {drawerTools}
          <div className="qmws-output-head">
            <span>Output</span>
          </div>
          <div className="qmws-output-body">
            {logs.map((line, i) => (
              <div
                key={i}
                className="qmws-output-line"
                data-tone={line.includes("❌") ? "err" : line.includes("▶") ? "run" : undefined}
              >
                {line}
              </div>
            ))}
            <div ref={logsEndRef} />
          </div>
        </aside>
        )}
      </div>

      {settingsPopover}

      {/* 抽屉遮罩：窄屏/紧凑屏下点击遮罩关闭抽屉 */}
      {(isCompact || isNarrow) && (leftDrawerOpen || rightDrawerOpen) && (
        <div
          className="qm-drawer-mask"
          onClick={() => { setLeftDrawerOpen(false); setRightDrawerOpen(false); }}
          aria-hidden
        />
      )}

      {/* Qubit Parameters Panel Modal */}
      {paramsQubit && (
        <QubitParamsPanel
          qubitName={paramsQubit}
          onClose={() => setParamsQubit(null)}
          onSaved={() => {
            addLog(`Saved parameters for ${paramsQubit}`);
            setParamsQubit(null);
          }}
        />
      )}

      {/* Model Registry Modal */}
      {showModelRegistry && (
        <ModelRegistry onClose={() => setShowModelRegistry(false)} />
      )}

      {/* Qiskit 模拟后端 Modal */}
      {showQiskit && (
        <QiskitBackendPanel onClose={() => setShowQiskit(false)} />
      )}

      {/* Experiment Configs Modal */}
      {showExperimentConfigs && (
        <ExperimentConfigs onClose={() => setShowExperimentConfigs(false)} />
      )}

      {/* Variant Generator Modal */}
      {variantSourceDataset && (
        <VariantGenerator
          sourceDataset={variantSourceDataset}
          onClose={() => setVariantSourceDataset(null)}
          onPlotVariant={(variantId) => {
            addLog(`📊 Plotted variant: ${variantId}`);
          }}
        />
      )}
    </div>
  );
}