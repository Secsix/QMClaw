"use client";

import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

import {
  CONTROL_API_BASE,
  DemoJob,
  LegacyJob,
  QuantumJob,
  WorkflowRun,
  controlApi,
} from "@/lib/controlApi";
import type { TuneupJob } from "@/hooks/useTuneupJob";
import DataVaultDirectory, { type DataVaultPick } from "./DataVaultDirectory";
import TuneupProgress from "./TuneupPanel";
import ParamRecoveryButtons from "./ParamRecoveryButtons";
import AutoWritebackToggle from "./AutoWritebackToggle";

/**
 * 「本次运行图 + 当前运行的实验进度条 + DATA 历史数据集目录」（合并卡）。
 *
 * 用户要求：
 *   - 有实验正在跑 → 显示该实验的图并实时刷新（跟随现有 2-4s 轮询节奏）；
 *   - 运行结束后没有新实验 → 回落到最后一次实验的图（不再空白 NO PLOTS）；
 *   - 目录里点历史数据集 → 绘图区切到那次实验的图（下次新运行时让位）。
 *
 * 三路数据在这里汇合：
 *   - 全流程调控作业（tuneupJob）：有真实的逐阶段进度 → 真进度条
 *   - 演示作业（demoJob）：逐阶段进度
 *   - 单条实验（老队列 / 量子作业台账）：没有扫描点位信息 → 不定态进度条 +
 *     从作业代码里解析出的扫描描述，并在跑的时候用 cache-busting 定时刷新图像
 *     （图像落盘后立刻能看到，不谎称"逐点"）
 */

interface Props {
  quantumJobs: QuantumJob[];
  legacyJobs: LegacyJob[];
  run?: WorkflowRun | null;
  /** 运行记录全量（用于「没有运行中」时回落最近一次有图的作业）。 */
  runs?: WorkflowRun[];
  tuneupJob?: TuneupJob | null;
  tuneupError?: string | null;
  tuneupRunning?: boolean;
  tuneupDoneCount?: number;
  tuneupFailedCount?: number;
  tuneupProgress?: number | null;
  tuneupStageTitle?: string | null;
  demoJob?: DemoJob | null;
  demoError?: string | null;
  /** 当前跟随的比特名（参数恢复按钮用；由 ControlDashboard 透传）。 */
  qubit?: string | null;
}

interface PlotItem {
  key: string;
  nodeId: string;
  nodeType: string;
  status: string;
  path: string;
  src: string;
}

/** 从 run 里抽出的一次实验出图请求（数据集 + 会话路径 + 实验类型）。 */
interface DatasetPlotRequest {
  key: string;
  datasetNum: number;
  sessionPath: string[];
  expType?: string;
  nodeId: string;
}

/** fitdata 现场出图返回（只用得到这些字段）。 */
interface FitdataResponse {
  success?: boolean;
  image_url?: string;
  dataset_name?: string;
  source?: string;
  error?: string;
}

/** 已经出过的图：run id + dataset 为键，避免轮询反复触发同一数据集。 */
interface LivePlotCache {
  key: string;
  jobKey: string;
  status: "loading" | "done" | "error";
  src?: string;
  path?: string;
  datasetName?: string;
  source?: string;
  error?: string;
}

const RUNNING = ["running", "started", "pending", "queued", "submitted"];

function isRunning(status?: string): boolean {
  return RUNNING.includes(String(status || "").toLowerCase());
}

function ts(v?: string | number): string {
  if (v === undefined || v === null || v === "") return "";
  const n = typeof v === "number" ? (v > 1e12 ? v : v * 1000) : Date.parse(v);
  if (!Number.isFinite(n)) return String(v);
  return new Date(n).toLocaleTimeString("zh-CN", { hour12: false });
}

function elapsedText(from?: string | number): string {
  if (!from) return "";
  // 台账里的 started_at 是秒级 epoch，工作流 run 是 ISO 字符串/毫秒 —— 统一成毫秒
  let a = typeof from === "number" ? from : Date.parse(from);
  if (!Number.isFinite(a)) return "";
  if (typeof from === "number" && a < 1e12) a *= 1000;
  const s = Math.max(0, (Date.now() - a) / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h}h${String(m).padStart(2, "0")}m`;
  return s < 60 ? `${s.toFixed(0)}s` : `${m}m${String(Math.round(s % 60)).padStart(2, "0")}s`;
}

/** 运行记录的时间戳（结束时间优先，回退开始时间）。 */
function runTime(run: WorkflowRun): number {
  const raw = run.completedAt ?? run.startedAt;
  const n =
    typeof raw === "number"
      ? raw > 1e12
        ? raw
        : raw * 1000
      : Date.parse(String(raw ?? ""));
  return Number.isFinite(n) ? n : 0;
}

/** 从 sq.xxx(...) 代码里抠出扫描描述：函数名 + 数值区间 + 点数。 */
function sweepDescriptor(code?: string): string {
  if (!code) return "";
  const call = /sq\.([a-z_0-9]+)\s*\(([^)]*)\)/i.exec(code);
  if (!call) return "";
  const fn = call[1];
  const args = call[2]
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const nums = args.filter((a) => /^-?\d+(\.\d+)?e?-?\d*$/i.test(a));
  const qubit = args.find((a) => /^q\d+[a-z]*\d*$/i.test(a)) ?? "";
  const parts = [fn, qubit].filter(Boolean);
  if (nums.length >= 2) {
    parts.push(`${nums[0]} → ${nums[1]}`);
    const pts = nums.find((n) => /^\d+$/.test(n) && Number(n) > 2);
    if (pts) parts.push(`${pts} 点`);
  }
  return parts.join(" · ");
}

function sourceLine(status?: string, qubit?: string, experiment?: string): string {
  return [experiment, qubit, status].filter(Boolean).join(" · ");
}

/** 从实验 stdout 里抽 DataVault 会话路径（形如 `Current Session: ['', 'LQHL', ...]`）。 */
function sessionPathOf(...texts: unknown[]): string[] | null {
  for (const text of texts) {
    if (typeof text !== "string") continue;
    const m = /Current Session:\s*\[([^\]]*)\]/.exec(text);
    if (m) {
      const parts = m[1]
        .split(",")
        .map((p) => p.trim().replace(/^['"]|['"]$/g, ""))
        .filter(Boolean);
      if (parts.length) return parts;
    }
    const setitem = /in path\s*\[([^\]]*)\]/.exec(text);
    if (setitem) {
      const parts = setitem[1]
        .split(",")
        .map((p) => p.trim().replace(/^['"]|['"]$/g, ""))
        .filter(Boolean);
      if (parts.length >= 3) return parts.slice(0, 3);
    }
  }
  return null;
}

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : null;
}

/**
 * 从一次 run 的 statements + context 抽「本次实验的数据集」。
 *
 * run 节点本身没有 dataset_num 字段，但 statements[] 里每条 measure 都带
 * `as` / `dataset` / `status`，context[as] 带 dataset_id / stdout，
 * stdout 里写着 `Current Session` 和 `QMCLAW_DATASET`。这些都是同一次 run 的
 * 真实数据，不依赖任何外部台账。
 */
function datasetRequestsOf(run: WorkflowRun): DatasetPlotRequest[] {
  const ctx = (run.context ?? {}) as Record<string, unknown>;
  const stmts = Array.isArray(run.statements) ? run.statements : [];
  const nodes = run.nodes ?? [];
  const out: DatasetPlotRequest[] = [];
  const seen = new Set<number>();

  for (const raw of stmts) {
    const stmt = asRecord(raw);
    if (!stmt || stmt.op !== "measure") continue;
    const num = Number(stmt.dataset);
    if (!Number.isFinite(num) || num <= 0 || seen.has(num)) continue;
    const alias = String(stmt.as ?? "");
    const binding = asRecord(ctx[alias]) ?? {};
    const stdout = binding.stdout;
    const ctxId = Number(binding.dataset_id);
    const datasetNum = Number.isFinite(ctxId) && ctxId > 0 ? ctxId : num;
    if (seen.has(datasetNum)) continue;
    seen.add(datasetNum);

    const node = nodes.find((n) => n.nodeId === alias);
    const config = asRecord(asRecord(node?.input)?.config) ?? {};
    const fn = typeof config.fn === "string" ? config.fn : "";
    const expType = fn.replace(/^sq\./, "").replace(/^cz\./, "") || undefined;
    const sessionPath =
      sessionPathOf(stdout, node?.output?.stdout) ??
      (typeof binding.session_path === "string"
        ? sessionPathOf(binding.session_path)
        : Array.isArray(binding.session_path)
          ? (binding.session_path as unknown[]).map(String)
          : null);

    out.push({
      key: `${run.id}:${datasetNum}`,
      datasetNum,
      sessionPath: sessionPath ?? [],
      expType,
      nodeId: alias || node?.nodeId || `dataset ${datasetNum}`,
    });
  }
  return out;
}

/** 真机 run 标「实测」，演练 / 模拟 / dry-run 标「演练」，绝不混用。 */
function runProvenance(run: WorkflowRun): "实测" | "演练" {
  if (run.dryRun) return "演练";
  const backend = String(run.backend ?? "").toLowerCase();
  if (backend && backend !== "lqcs") return "演练";
  if (/dry.?run|\[模拟\]|\[DRY-RUN\]/i.test(String(run.workflowName ?? ""))) return "演练";
  return "实测";
}

export default function LiveExperimentPanel({
  quantumJobs,
  legacyJobs,
  run,
  runs,
  tuneupJob,
  tuneupError,
  tuneupRunning = false,
  tuneupDoneCount = 0,
  tuneupFailedCount = 0,
  tuneupProgress = null,
  tuneupStageTitle = null,
  demoJob,
  demoError,
  qubit,
}: Props) {
  const runningLegacy = useMemo(
    () => [...legacyJobs].filter((j) => isRunning(j.status)),
    [legacyJobs]
  );
  const runningQuantum = useMemo(
    () =>
      [...quantumJobs]
        .filter((j) => isRunning(j.status))
        .sort((a, b) => (b.created_at ?? 0) - (a.created_at ?? 0)),
    [quantumJobs]
  );
  const running = runningLegacy[0];
  const runningQ = runningQuantum[0];

  /** 工作流运行记录本身是不是在跑（activeRun 会优先给正在跑的那条）。 */
  const runRunning = Boolean(run && isRunning(run.status));
  const anyRunning = Boolean(
    running || runningQ || tuneupRunning || demoJob?.status === "running" || runRunning
  );

  // 跑着的时候每 4s 用新的 query 串刷一次图（后端把图写到 /plots 下），
  // 图没更新时浏览器也只是重新取同一份文件，开销可忽略。
  const [beat, setBeat] = useState(0);
  useEffect(() => {
    if (!anyRunning) return;
    const t = window.setInterval(() => setBeat((b) => b + 1), 4000);
    return () => window.clearInterval(t);
  }, [anyRunning]);

  const bust = (src: string): string => {
    // data: URL 不能加 query（会失效），只对 http(s) 图加 cache-busting。
    if (!anyRunning) return src;
    if (!/^https?:\/\//i.test(src)) return src;
    return `${src}${src.includes("?") ? "&" : "?"}v=${beat}`;
  };

  /**
   * 绘图区主对象：正在跑的 run 优先，否则取最新的 run（按时间倒序，不看有没有图）。
   * 用户明确要求「本次运行图跟最新 run」——旧图冒充本次是 bug，本末倒置的
   * 「找最近一次有图的 run」回落已经删掉。
   */
  const primaryRun = useMemo<WorkflowRun | null>(() => {
    if (runRunning && run) return run;
    if (!run) return null;
    const list = [...(runs ?? [])].sort((a, b) => runTime(b) - runTime(a));
    const latest = list[0];
    // activeRun 已经是最新就直接用，避免额外比较；否则只在最新 run 的 id 与
    // 当前 active 不一致时切到最新（比如 activeRun 因画布选择指向了老 run）。
    if (latest && latest.id !== run.id) return latest;
    return run;
  }, [run, runs, runRunning]);

  /** 最新 run 的数据集 → 现场出图请求（节点自带 plotPath 时不再重复出图）。 */
  const datasetRequests = useMemo<DatasetPlotRequest[]>(() => {
    if (!primaryRun) return [];
    const hasPath = (primaryRun.nodes ?? []).some((n) => Boolean(n.output?.plotPath));
    return hasPath ? [] : datasetRequestsOf(primaryRun);
  }, [primaryRun]);

  /**
   * 现场出图缓存：key = run id + dataset，值带请求签名（session/expType），
   * 数据变化时才重出。同一 dataset 在轮询里不会重复请求；in-flight 用 ref 去重。
   */
  const [liveCache, setLiveCache] = useState<Record<string, LivePlotCache>>({});
  const inflight = useMemo(() => new Set<string>(), []);
  const debounceRef = useMemo<{ timer: number | null; key: string | null }>(
    () => ({ timer: null, key: null }),
    []
  );
  useEffect(() => {
    const requests = datasetRequests.filter((req) => {
      const cached = liveCache[req.key];
      const jobKey = JSON.stringify([req.sessionPath, req.expType]);
      return !cached || (cached.jobKey !== jobKey && cached.status !== "loading");
    });
    if (!requests.length) return;

    // 60s 防抖：同一批请求在连续轮询里只排一次，首次立刻发。
    if (debounceRef.timer && debounceRef.key === requests[0].key) return;
    const fire = () => {
      debounceRef.timer = null;
      debounceRef.key = null;
      for (const req of requests) {
        const jobKey = JSON.stringify([req.sessionPath, req.expType]);
        if (inflight.has(jobKey)) continue;
        inflight.add(jobKey);
        setLiveCache((prev) => ({
          ...prev,
          [req.key]: { key: req.key, jobKey, status: "loading" },
        }));

        const body: Record<string, unknown> = { dataset_num: req.datasetNum };
        if (req.sessionPath.length) body.session_path = req.sessionPath;
        // XEB 的 fitter 不是 qter.fitData，得显式给 vendor 绘图命令。
        if (req.expType && /xeb/i.test(req.expType)) {
          body.plot_command = `from lqms.data_process.xeb import process_xeb as px\npx.XEB(data,[${req.datasetNum}],collect=True,do_plot=True)`;
        }

        fetch(`${CONTROL_API_BASE}/api/analysis/plot/vendor/fitdata`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        })
          .then((res) => res.json() as Promise<FitdataResponse>)
          .then((js) => {
            if (!js.success || !js.image_url) {
              throw new Error(js.error || "fitdata 未返回图像");
            }
            const imageUrl: string = js.image_url;
            setLiveCache((prev) => ({
              ...prev,
              [req.key]: {
                key: req.key,
                jobKey,
                status: "done",
                src: controlApi.plotUrl(imageUrl),
                path: imageUrl,
                datasetName: js.dataset_name,
                source: js.source,
              },
            }));
          })
          .catch((err: unknown) => {
            setLiveCache((prev) => ({
              ...prev,
              [req.key]: {
                key: req.key,
                jobKey,
                status: "error",
                error: err instanceof Error ? err.message : String(err),
              },
            }));
          })
          .finally(() => inflight.delete(jobKey));
      }
    };
    debounceRef.key = requests[0].key;
    debounceRef.timer = window.setTimeout(fire, 600);
    return () => {
      if (debounceRef.timer !== null) {
        window.clearTimeout(debounceRef.timer);
        debounceRef.timer = null;
        debounceRef.key = null;
      }
    };
  }, [datasetRequests, liveCache, inflight, debounceRef]);

  /**
   * 现场出图：只取当前 primaryRun 的一张成功结果作为「最后一次实验图」。
   * 一次 run 可能含多个 measure 节点，但本卡按用户要求只展示一张——按数据集编号
   * 降序取最大编号（与 DSH 插件端 Math.max 口径一致），避免多个 dataset 现场出图并列铺满绘图区。
   */
  const livePlot = useMemo<PlotItem | null>(() => {
    const req = [...datasetRequests].sort((a, b) => b.datasetNum - a.datasetNum).find(
      (r) => liveCache[r.key]?.status === "done" && Boolean(liveCache[r.key]?.src)
    );
    if (!req) return null;
    const cached = liveCache[req.key];
    return {
      key: `live-${req.key}`,
      nodeId: req.nodeId,
      nodeType: `数据集 ${req.datasetNum}${cached.datasetName ? ` · ${cached.datasetName}` : ""}`,
      status: "现场出图",
      path: cached.path ?? `/plots/${req.datasetNum}`,
      src: cached.src!,
    };
  }, [datasetRequests, liveCache]);

  const liveLoading = datasetRequests.some((r) => liveCache[r.key]?.status === "loading");
  const liveErrors = datasetRequests
    .map((r) => liveCache[r.key])
    .filter((c): c is LivePlotCache => Boolean(c && c.status === "error"));

  /**
   * 单一图状态：运行中显示当前运行图；结束后只显示最后一次实验的一张图。
   * 候选按优先级排列（现场出图 > run 节点图 > 调控阶段图 > 演示阶段图），
   * 只取第一张，彻底杜绝刷新后并列多张图。
   */
  const plots = useMemo<PlotItem[]>(() => {
    const candidates: PlotItem[] = [];
    if (livePlot) candidates.push(livePlot);
    for (const node of primaryRun?.nodes ?? []) {
      const path = node.output?.plotPath;
      if (!path) continue;
      candidates.push({
        key: `run-${node.nodeId}-${path}`,
        nodeId: node.nodeId,
        nodeType: node.nodeType,
        status: node.status,
        path,
        src: controlApi.plotUrl(path),
      });
    }
    for (const stage of tuneupJob?.stages ?? []) {
      if (!stage.plot_path) continue;
      candidates.push({
        key: `tuneup-${stage.key}-${stage.plot_path}`,
        nodeId: stage.key,
        nodeType: stage.fn || stage.title,
        status: stage.status === "done" ? "completed" : stage.status,
        path: stage.plot_path,
        src: controlApi.plotUrl(stage.plot_path),
      });
    }
    for (const stage of demoJob?.stages ?? []) {
      const paths = (stage.plot_paths?.length ? stage.plot_paths : [stage.plot_path]) ?? [];
      paths.forEach((path, idx) => {
        if (!path) return;
        candidates.push({
          key: `demo-${stage.index ?? "?"}-${idx}-${path}`,
          nodeId: `阶段 ${stage.index ?? "?"}${paths.length > 1 ? `.${idx + 1}` : ""}`,
          nodeType: stage.title ?? stage.scope ?? "演示阶段",
          status: stage.status ?? "done",
          path,
          src: controlApi.plotUrl(path),
        });
      });
    }
    return candidates.slice(0, 1);
  }, [primaryRun, tuneupJob, demoJob, livePlot]);

  /** 用户在 DATA 目录里点了某个历史数据集 → 覆盖绘图区（下次新运行让位）。 */
  const [picked, setPicked] = useState<DataVaultPick | null>(null);
  /** 图片缩放：适应画布（默认）/ 原始尺寸。 */
  const [fit, setFit] = useState<"contain" | "original">("contain");
  useEffect(() => {
    // 有新运行开始 → 手动挑的历史图让位给运行图
    if (runRunning) setPicked(null);
  }, [runRunning, run?.id]);

  const shownPlots: PlotItem[] = picked
    ? [
        {
          key: `picked-${picked.name}`,
          nodeId: picked.name,
          nodeType: "DataVault 历史数据集",
          status: "history",
          path: picked.name,
          src: picked.src,
        },
      ]
    : plots;

  const [zoom, setZoom] = useState<PlotItem | null>(null);
  useEffect(() => {
    if (!zoom) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoom(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoom]);

  const tuneupShown = Boolean(tuneupJob) || tuneupRunning;
  const demoRunning = demoJob?.status === "running";
  const liveLabel = running
    ? sourceLine(running.status, running.qubit, running.experiment)
    : runningQ
      ? `${runningQ.job_id ?? runningQ.task_id ?? "job"} · ${runningQ.status ?? "running"}`
      : runRunning
        ? `${run?.workflowName || run?.workflowId || "run"} · ${run?.status ?? "running"}`
        : "";
  const sweep = running?.experiment
    ? ""
    : sweepDescriptor(running?.stdout ?? runningQ?.code);

  /** 图来源标记：live（本次 run 现场出图）/ running / last / none。 */
  const hasLive = Boolean(livePlot) && !picked;
  const plotSource = picked
    ? "picked"
    : hasLive
      ? "live"
      : anyRunning
        ? "running"
        : plots.length > 0
          ? "last"
          : "none";

  /** 来源标注：run id + 时间 + dataset 编号，真机实测 / 模拟演练如实区分。 */
  const lastDataset = [...datasetRequests]
    .sort((a, b) => b.datasetNum - a.datasetNum)
    .find((r) => liveCache[r.key]?.status === "done");
  const provenance = primaryRun
    ? `${runProvenance(primaryRun)} · run ${primaryRun.id} · ${ts(primaryRun.completedAt ?? primaryRun.startedAt)}${lastDataset ? ` · 数据集 #${lastDataset.datasetNum}` : ""}`
    : "";

  return (
    <div className="qm-live">
      {/* 进度条：全流程调控（真进度）> 演示 > 单条实验（不定态 + 扫描描述） */}
      {tuneupShown ? (
        <TuneupProgress
          job={tuneupJob ?? null}
          running={tuneupRunning}
          doneCount={tuneupDoneCount}
          failedCount={tuneupFailedCount}
          progress={tuneupProgress}
          currentStageTitle={tuneupStageTitle}
          error={tuneupError}
        />
      ) : null}

      {demoJob || demoError ? (
        <div className="qm-live-strip" data-tone={demoError ? "fail" : demoRunning ? "run" : "ok"}>
          <span className="qm-kicker">演示</span>
          <span className="qm-live-label">
            {demoError
              ? demoError
              : `${demoJob?.params?.qubits?.join(" + ") ?? ""} · ${
                  demoJob?.stages?.filter((s) => s.status === "done").length ?? 0
                }/${demoJob?.stages?.length ?? 0}`}
          </span>
          <span className="qm-live-track" data-indeterminate={demoRunning ? "true" : "false"}>
            <span
              className="qm-live-bar"
              style={{
                width: `${
                  demoJob?.stages?.length
                    ? Math.round(
                        ((demoJob.stages.filter((s) => s.status === "done").length ?? 0) /
                          demoJob.stages.length) *
                          100
                      )
                    : 0
                }%`,
              }}
            />
          </span>
        </div>
      ) : null}

      {running || runningQ || runRunning ? (
        <div className="qm-live-strip" data-tone="run">
          <span className="qm-kicker">运行中</span>
          <span className="qm-live-label">
            {liveLabel}
            {sweep ? ` · ${sweep}` : ""}
            {running?.submittedAt || runningQ?.started_at
              ? ` · ${elapsedText(running?.submittedAt ?? (runningQ?.started_at ?? 0))}`
              : ""}
          </span>
          <span className="qm-live-track" data-indeterminate="true">
            <span className="qm-live-bar" />
          </span>
        </div>
      ) : null}

      {/* 本次运行图 */}
      {shownPlots.length > 0 ? (
        <div className="qm-plot-bar">
          <span className="qm-mono-note" data-plot-source-label={plotSource} title={provenance || picked?.caption || undefined}>
            {picked
              ? `手动 · ${picked.name}`
              : anyRunning
                ? "运行中 · 自动刷新"
                : "最近一次实验图"}
            {!picked && provenance ? ` · ${provenance}` : ""}
          </span>
          <span style={{ flex: 1 }} />
          <span className="qm-orient-switch" role="group" aria-label="图片缩放">
            <button
              type="button"
              className={`qm-orient-btn${fit === "contain" ? " is-active" : ""}`}
              aria-pressed={fit === "contain"}
              onClick={() => setFit("contain")}
              title="适应画布：等比缩放到卡片宽度、不溢出"
            >
              适应
            </button>
            <button
              type="button"
              className={`qm-orient-btn${fit === "original" ? " is-active" : ""}`}
              aria-pressed={fit === "original"}
              onClick={() => setFit("original")}
              title="原始尺寸：超出绘图区时滚动查看"
            >
              原始
            </button>
          </span>
        </div>
      ) : null}

      {/* 恢复该比特运行前参数 / 应用运行后参数（复用六闸留痕端点 + DataVault 反查） */}
      <ParamRecoveryButtons
        qubit={qubit}
        datasets={datasetRequests.map((r) => r.datasetNum)}
        compact
      />
      <AutoWritebackToggle qubit={qubit} datasets={datasetRequests.map((r) => r.datasetNum)} />

      {shownPlots.length > 0 ? (
        <div
          className="qm-plot-grid"
          data-single={shownPlots.length === 1 ? "true" : "false"}
          data-live={anyRunning ? "true" : "false"}
          data-plot-source={plotSource}
          data-fit={fit}
        >
          {shownPlots.map((plot) => (
            <button
              key={plot.key}
              type="button"
              className="qm-plot-cell"
              onClick={() => setZoom(plot)}
              title={`${plot.nodeId} · ${plot.nodeType} · ${plot.status}\n${plot.path}\n（点击放大）`}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={bust(plot.src)}
                alt={`${plot.nodeId} 实验结果图`}
                className="qm-plot-img"
                data-fit={fit}
              />
              <span className="qm-plot-cap">
                {plot.nodeId} · {plot.nodeType} · {plot.status}
              </span>
            </button>
          ))}
        </div>
      ) : (
        <div className="qm-empty" data-plot-source="none">
          <span className="qm-kicker">No plots</span>
          还没有任何实验产出图像（运行一次实验，或在下面 DATA 目录里点一条历史数据集）
        </div>
      )}

      {picked ? (
        <div className="qm-live-strip" data-tone="ok">
          <span className="qm-kicker">已选历史数据集</span>
          <span className="qm-live-label">{picked.caption}</span>
          <span className="qm-link-btn" onClick={() => setPicked(null)}>
            回到运行图
          </span>
        </div>
      ) : null}

      {/* DATA 目录：DataVault 历史数据集（按编号倒序，每页 10 条），点一条即出图 */}
      <DataVaultDirectory onPick={(pick) => setPicked(pick)} />

      {zoom
        ? createPortal(
            <div
              role="dialog"
              aria-modal="true"
              aria-label="实验结果图放大"
              className="qm-zoom"
              onClick={() => setZoom(null)}
            >
              <div className="qm-zoom-bar">
                <strong>{zoom.nodeId}</strong>
                <span className="qm-zoom-sub">
                  {zoom.nodeType} · {zoom.status}
                </span>
                <span className="qm-zoom-path">{zoom.path}</span>
                <button type="button" onClick={() => setZoom(null)} className="qm-zoom-close">
                  关闭（Esc）
                </button>
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={zoom.src}
                alt={`${zoom.nodeId} 实验结果图（放大）`}
                className="qm-zoom-img"
                title="点击图片退出全屏"
              />
            </div>,
            document.body
          )
        : null}
    </div>
  );
}
