"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { controlApi } from "@/lib/controlApi";

/**
 * 真机单比特「全流程调控」作业状态（goal-20ab41c9）。
 *
 * 从前这套状态只活在 TuneupPanel 卡里：卡片同时画状态机、QWF 流程、每步图。
 * 现在控制台收敛成三张卡（状态转移图 / QWF 流程及近期作业 / 本次运行图），
 * 启动按钮上移到顶栏，进度条落进「本次运行图」卡 —— 两处都要看同一份作业状态，
 * 所以把轮询提到 hook 里，由 ControlDashboard 持有、按需下发给两个消费者。
 *
 * 后端编排器：services/quantum_service/real_tuneup_runner.py
 *   POST /api/quantum/tuneup/start  {qubit, stages, dry_run}
 *   POST /api/quantum/tuneup/status {job_id?}
 */

export interface TuneupStage {
  key: string;
  title: string;
  fn: string;
  wanted: string[];
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  workflow_id?: string;
  run_status?: string;
  metrics?: Record<string, unknown>;
  fit_metrics?: Record<string, unknown>;
  fit_source?: string;
  dataset_ids?: number[];
  plot_path?: string | null;
  evidence_missing?: string[];
  error?: string;
  notes?: string[];
  state_after?: Record<string, unknown>;
}

export interface TuneupJob {
  job_id: string;
  status: string;
  created_at: string;
  updated_at: string;
  params: {
    qubit: string;
    stage_keys: string[];
    stage_timeout: number;
    dry_run: boolean;
  };
  stages: TuneupStage[];
  states?: Record<string, unknown>;
  failed_steps?: number;
  report_path?: string | null;
}

export interface TuneupJobApi {
  job: TuneupJob | null;
  /** 作业在跑（2s 轮询），否则 6s 低频（保持状态图跟随台账）。 */
  running: boolean;
  busy: boolean;
  error: string | null;
  /** 完成/失败的阶段数。 */
  doneCount: number;
  failedCount: number;
  /** 0..1；没有阶段信息时为 null（前端画不确定态进度条）。 */
  progress: number | null;
  /** 正在跑的那一步（没有就 null）。 */
  currentStage: TuneupStage | null;
  start: (options?: { qubit?: string; dryRun?: boolean; stages?: string }) => Promise<boolean>;
  refresh: () => Promise<void>;
}

export function useTuneupJob(defaultQubit: string): TuneupJobApi {
  const [job, setJob] = useState<TuneupJob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);
  // 轮询回调里要读最新默认比特，又不想每次换比特都重建 interval。
  const qubitRef = useRef(defaultQubit);
  qubitRef.current = defaultQubit;

  const refresh = useCallback(async () => {
    try {
      const res = await controlApi.tuneupStatus();
      if (res.success !== false) {
        setJob((res.job as TuneupJob | null) ?? null);
        setError(null);
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const running = String(job?.status || "").toLowerCase().includes("run");

  useEffect(() => {
    if (pollRef.current !== null) window.clearInterval(pollRef.current);
    pollRef.current = window.setInterval(() => void refresh(), running ? 2000 : 6000);
    return () => {
      if (pollRef.current !== null) window.clearInterval(pollRef.current);
    };
  }, [running, refresh]);

  const start = useCallback(
    async (options?: { qubit?: string; dryRun?: boolean; stages?: string }) => {
      const qubit = options?.qubit || qubitRef.current || "";
      const dryRun = options?.dryRun ?? false;
      const label = qubit || "q2ld3";
      const msg = dryRun
        ? "启动全流程【软件验证】（qiskit/合成指标，不碰真机）？"
        : `启动真机全流程调控：${label} 串跑单比特 10 步？\n\n开发阶段已授权真机采集（仅约定测试比特）；每步出图 + 审计留痕。`;
      if (typeof window !== "undefined" && !window.confirm(msg)) return false;
      setBusy(true);
      setError(null);
      try {
        const res = await controlApi.tuneupStart({
          qubit: label,
          stages: options?.stages ?? "all",
          dry_run: dryRun,
        });
        if (res.success === false) throw new Error(res.error || "启动失败");
        await refresh();
        return true;
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : String(exc));
        return false;
      } finally {
        setBusy(false);
      }
    },
    [refresh]
  );

  const stages = job?.stages ?? [];
  const doneCount = stages.filter((s) => s.status === "done").length;
  const failedCount = stages.filter((s) => s.status === "failed").length;
  const settled = doneCount + failedCount;
  const progress = stages.length > 0 ? settled / stages.length : null;
  const currentStage =
    stages.find((s) => String(s.status || "").toLowerCase().includes("run")) ?? null;

  return {
    job,
    running,
    busy,
    error,
    doneCount,
    failedCount,
    progress,
    currentStage,
    start,
    refresh,
  };
}

export default useTuneupJob;
