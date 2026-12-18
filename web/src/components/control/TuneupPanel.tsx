"use client";

import type { TuneupJob } from "@/hooks/useTuneupJob";

/**
 * 「全流程调控」进度条（原 TuneupPanel 卡片的残体）。
 *
 * 用户要求：控制台只留最直观的信息，其余收进按钮；卡片收敛成三张。
 * 所以这里不再画状态机、不再画 QWF 流程、也不再按步铺图 ——
 * 只留一条进度条 + 一排阶段刻度（颜色表达状态，不写长文案），
 * 图像统一由「本次运行图」卡展示。启动按钮在顶栏（ControlHeader）。
 */

interface Props {
  job: TuneupJob | null;
  running: boolean;
  doneCount: number;
  failedCount: number;
  progress: number | null;
  currentStageTitle?: string | null;
  error?: string | null;
}

function tone(status: string): string {
  const s = String(status || "pending").toLowerCase();
  if (s.includes("run")) return "run";
  if (s.includes("fail") || s.includes("error")) return "fail";
  if (s.includes("done") || s.includes("complete")) return "ok";
  return "idle";
}

export default function TuneupPanel({
  job,
  running,
  doneCount,
  failedCount,
  progress,
  currentStageTitle,
  error,
}: Props) {
  const stages = job?.stages ?? [];
  const total = stages.length;
  const pct = progress === null ? null : Math.round(progress * 100);

  return (
    <div className="qm-progress" data-state={running ? "running" : job ? "done" : "idle"}>
      <div className="qm-progress-head">
        <span className="qm-kicker">全流程调控</span>
        {job ? (
          <span className="qm-progress-meta">
            {job.params?.dry_run ? "软件验证" : "真机"} · {doneCount}/{total || "?"}
            {failedCount ? ` · ${failedCount} 失败` : ""}
            {currentStageTitle && running ? ` · 正在 ${currentStageTitle}` : ""}
          </span>
        ) : (
          <span className="qm-progress-meta">尚未启动（顶栏 ▶ 全流程调控）</span>
        )}
        <span className="qm-progress-pct">{pct === null ? "" : `${pct}%`}</span>
      </div>

      <div
        className="qm-progress-track"
        data-indeterminate={pct === null && running ? "true" : "false"}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
      >
        <span className="qm-progress-bar" style={{ width: `${pct ?? 0}%` }} />
      </div>

      {total > 0 ? (
        <div className="qm-progress-ticks" aria-hidden="true">
          {stages.map((s) => (
            <span
              key={s.key}
              className="qm-progress-tick"
              data-tone={tone(s.status)}
              title={`${s.title} · ${s.fn} · ${s.status}`}
            />
          ))}
        </div>
      ) : null}

      {error ? (
        <span className="qm-progress-error" title={error}>
          {error}
        </span>
      ) : null}
    </div>
  );
}
