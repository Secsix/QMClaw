"use client";

import { DemoJob } from "@/lib/controlApi";

/**
 * 「单比特 → CZ」演示进度。
 *
 * 数据来自 GET /api/quantum/demo/scenario/status（作业对象），
 * 前端只负责把阶段状态画出来，不自己判断哪一阶段算完成。
 *
 * 证据来源要如实显示：单比特演练证据 source=demo/script，CZ 模拟指标
 * source=sim —— 演示值不是台账实测，界面上必须标出来。
 *
 * 这里只画「阶段状态 + 缺什么证据」。实验图像统一由「实验动态」卡里的
 * 演示阶段图区块渲染（见 LiveExperimentPanel），不在这儿重复渲染 ——
 * 状态转移图卡里出现实验图像是布局错误，不是数据问题。
 */

interface Props {
  job: DemoJob | null;
  error?: string | null;
  /** 点击某阶段：把流程图切到这一段（`workflow_id` 为空就传 null 回到自动跟随）。 */
  onSelectStage?: (workflowId: string | null) => void;
  /** 当前聚焦的阶段工作流 id（高亮用）。 */
  selectedWorkflowId?: string | null;
}

const STATUS_LABEL: Record<string, string> = {
  pending: "待跑",
  running: "进行中",
  done: "完成",
  failed: "失败",
  skipped: "跳过",
};

export function DemoProgress({
  job,
  error,
  onSelectStage,
  selectedWorkflowId,
}: Props) {
  if (error) {
    return <p className="qm-pair-error">演示启动失败：{error}</p>;
  }
  if (!job) {
    return <p className="qm-empty-inline">还没跑过演示。点右上角「演示：单比特→CZ」开始。</p>;
  }

  const stages = job.stages ?? [];
  const done = stages.filter((s) => s.status === "done").length;
  const failed = stages.filter((s) => s.status === "failed").length;

  return (
    <div className="qm-demo">
      <header className="qm-demo-head">
        <span className="qm-demo-title">
          演示 {job.job_id}
        </span>
        <span className="qm-demo-status" data-status={job.status}>
          {job.status}
        </span>
        <span className="qm-mono-note">
          {done}/{stages.length}
          {failed ? ` · 失败 ${failed}` : ""}
        </span>
      </header>

      {job.params ? (
        <p className="qm-demo-params">
          {(job.params.qubits ?? []).join(" + ")} · 耦合器 {job.params.coupler ?? "—"} ·{" "}
          {job.params.mode === "script"
            ? "脚本口径"
            : "工作流编排（backend=qiskit 真跑）"}
          {job.params.reset_before_run === false ? " · 未重置演练证据" : " · 已重置演练证据"}
        </p>
      ) : null}

      <ol className="qm-demo-stages">
        {stages.map((s, i) => (
          <li
            key={`${s.index ?? i}`}
            className="qm-demo-stage"
            data-status={s.status ?? "pending"}
            data-selected={
              selectedWorkflowId && s.workflow_id === selectedWorkflowId ? "true" : "false"
            }
            data-clickable={onSelectStage && s.workflow_id ? "true" : "false"}
            onClick={() => {
              if (!onSelectStage || !s.workflow_id) return;
              onSelectStage(
                s.workflow_id === selectedWorkflowId ? null : (s.workflow_id as string)
              );
            }}
            title={
              s.workflow_id
                ? `点击查看这一段的 QWF 流程图（${s.workflow_id}）`
                : "这一阶段没有 workflow 记录，画布无法单独聚焦"
            }
          >
            <span className="qm-demo-stage-idx">{s.index ?? i + 1}</span>
            <span className="qm-demo-stage-title">{s.title ?? s.scope ?? "阶段"}</span>
            <span className="qm-demo-stage-status">
              {STATUS_LABEL[s.status ?? "pending"] ?? s.status}
            </span>
            {s.evidence_source ? (
              <span className="qm-demo-stage-src" title="证据来源（模拟/脚本值不是台账实测）">
                {s.evidence_source}
              </span>
            ) : null}
            {s.degraded ? (
              <span className="qm-demo-degraded" title="本阶段缺证据键或指标没出来：状态会停在真实位置，不补值">
                降级
              </span>
            ) : null}
            {s.evidence_missing && s.evidence_missing.length > 0 ? (
              <span className="qm-demo-missing" title="缺就是缺：这些键没有换算出来，不补值">
                缺 {s.evidence_missing.join(" / ")}
              </span>
            ) : null}
            {s.workflow_metrics && Object.keys(s.workflow_metrics).length > 0 ? (
              <span
                className="qm-demo-workflow-note"
                title="这一段工作流实跑拿到的指标（qiskit 模拟）：作流程图/运行记录，不是台账实测"
              >
                本次指标 {Object.entries(s.workflow_metrics).map(([k, v]) => `${k}=${v}`).join(" ")}
              </span>
            ) : null}
            {s.state_after ? (
              <span className="qm-demo-state-after" title="本阶段跑完后的状态快照">
                {s.state_after.qubits
                  ? Object.entries(s.state_after.qubits)
                      .map(([q, v]) => `${q}→${v.state ?? "—"}`)
                      .join(" ")
                  : null}
                {s.state_after.pair ? ` · pair→${s.state_after.pair.state ?? "—"}` : null}
              </span>
            ) : null}
            {s.node_digest ? (
              <span className="qm-demo-stage-nodes" title="这一段实际执行了哪些节点">
                {s.node_digest}
              </span>
            ) : null}
            {s.metrics && Object.keys(s.metrics).length > 0 ? (
              <span className="qm-demo-stage-metrics" title="本次实跑拿到的指标（qiskit 模拟，不是台账实测）">
                {Object.entries(s.metrics)
                  .slice(0, 4)
                  .map(([k, v]) => `${k}=${v}`)
                  .join(" ")}
              </span>
            ) : null}
            {Array.isArray(s.plot_paths) && s.plot_paths.length > 0 ? (
              <span className="qm-demo-stage-plots" title="这一段的实验图像（见「演示阶段图」）">
                {s.plot_paths.length} 张图
              </span>
            ) : null}
            {s.workflow_id ? (
              <span className="qm-demo-stage-wf" title="点这一行可把流程图切到这一段">
                {s.workflow_id}
              </span>
            ) : null}
            {s.run_error && s.run_status !== "needs_human" ? (
              <span className="qm-demo-stage-error" title={`运行失败原因：${s.run_error}`}>
                失败：{s.run_error.length > 80 ? `${s.run_error.slice(0, 80)}…` : s.run_error}
              </span>
            ) : null}
            {s.error ? <span className="qm-demo-stage-err">{s.error}</span> : null}
          </li>
        ))}
      </ol>

      {job.states ? (
        <footer className="qm-demo-final">
          {Object.entries(job.states.qubits ?? {}).map(([q, v]) => (
            <span key={q} className="qm-demo-final-chip" data-ok={v.ok ? "true" : "false"}>
              {q}：{v.state ?? "—"}
            </span>
          ))}
          {job.states.pair ? (
            <span className="qm-demo-final-chip" data-ok={job.states.pair.ok ? "true" : "false"}>
              pair：{job.states.pair.state ?? "—"}
            </span>
          ) : null}
        </footer>
      ) : null}
    </div>
  );
}

export default DemoProgress;
