"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ControlCardGrid, { type ControlCardContent } from "@/components/control/ControlCardGrid";
import ControlHeader from "@/components/control/ControlHeader";
import LiveExperimentPanel from "@/components/control/LiveExperimentPanel";
import LogDock from "@/components/control/LogDock";
import PairStateGraph from "@/components/control/PairStateGraph";
import QubitStateGraph from "@/components/control/QubitStateGraph";
import QwfRunsPanel from "@/components/control/QwfRunsPanel";
import { useControlLayout } from "@/components/control/useControlLayout";
import useControlData from "@/hooks/useControlData";
import { useTuneupJob } from "@/hooks/useTuneupJob";
import type { ScopeSummary } from "@/lib/controlApi";

/**
 * /control 控制台（收敛后只剩三张卡，用户 2026-12-07 定稿）：
 *   ① 测控状态转移图 —— 跟随当前运行（真机全流程 / 工作流）的比特自动切换
 *   ② QWF 流程图 + 近期作业 —— 点某条作业看那次 run 的流程图，再切「代码」看 QWF 原文
 *   ③ 本次运行图 + 当前运行的实验进度条 —— 全流程调控进度 / 演示进度 / 单条实验 / 图
 *
 * 其余能力（微服务管理、比特寄存器、历史证据、测控栈）收进顶栏图标按钮的浮层，
 * 见 ControlHeader。位置/大小/显隐由用户自己拖，见 controlLayout.ts。
 */

/** 这张图为什么被启用（一句话，给卡片副标题用）。 */
function scopeBasis(info: ScopeSummary | undefined): string {
  if (!info) return "";
  if (info.source === "override") return "人工启用";
  if (info.enabled_by && info.enabled_by.length > 0) {
    return info.source === "capabilities" ? `按能力启用：${info.enabled_by.join(" / ")}` : "";
  }
  return info.source === "structure" ? "结构表默认" : "";
}

/** 鼠标悬停时看完整依据。 */
function scopeTitle(info: ScopeSummary): string {
  const parts = [info.label ?? info.scope];
  if (info.prerequisite?.state) {
    parts.push(`前置：${info.prerequisite.scope ?? "qubit"} 到 ${info.prerequisite.state}`);
  }
  if (info.engine) parts.push(`判据引擎：${info.engine}`);
  if (info.enabled_by?.length) parts.push(`能力标签：${info.enabled_by.join(", ")}`);
  parts.push(info.enabled ? `已启用（${info.reason ?? "结构表"}）` : `未启用（${info.reason ?? "缺能力"}）`);
  return parts.join("\n");
}

/** 从运行记录里抠出这次跑的是哪只比特（节点 config > 上下文 > 名字兜底）。 */
function qubitOfRun(run: { nodes?: unknown[]; context?: unknown } | null): string | null {
  if (!run) return null;
  const nodes = Array.isArray(run.nodes) ? run.nodes : [];
  for (const raw of nodes) {
    const node = raw as { input?: { config?: Record<string, unknown> } };
    const cfg = node?.input?.config;
    if (!cfg) continue;
    for (const key of ["qubit", "qubit_name", "qubitName"]) {
      const v = cfg[key];
      if (typeof v === "string" && v.trim()) return v.trim();
    }
  }
  const ctx = run.context as Record<string, unknown> | undefined;
  if (ctx) {
    for (const key of ["qubit", "qubit_name"]) {
      const v = ctx[key];
      if (typeof v === "string" && v.trim()) return v.trim();
    }
  }
  return null;
}

export default function ControlDashboard() {
  const data = useControlData();
  const layout = useControlLayout();
  // 演练前是否重置演练证据（默认开）：状态图从 unknown 重新演一遍。
  const [demoResetBeforeRun, setDemoResetBeforeRun] = useState(true);
  // 在「近期作业」里点选了某条历史 run（null = 跟随最新运行）。
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const tuneup = useTuneupJob(data.selectedQubit || "q2ld3");

  const runStatus = useMemo(() => {
    const s = String(data.activeRun?.status ?? "").toLowerCase();
    if (!data.activeRun) return "idle";
    if (s.includes("run") || s.includes("pending") || s.includes("queued")) return "running";
    return s || "idle";
  }, [data.activeRun]);

  const handleSelect = useCallback((name: string) => data.setSelectedQubit(name), [data]);

  const handleStartDemo = useCallback(() => {
    void data.startDemo({ reset_before_run: demoResetBeforeRun });
  }, [data, demoResetBeforeRun]);

  /**
   * 状态转移图跟随「当前运行的比特」：
   * 真机全流程作业 > 工作流运行记录 > 手动选择。
   */
  const followedQubit = useMemo(() => {
    const fromTuneup = tuneup.job?.params?.qubit;
    if (fromTuneup) return fromTuneup;
    const fromRun = qubitOfRun(data.activeRun);
    if (fromRun) return fromRun;
    return data.selectedQubit;
  }, [tuneup.job, data.activeRun, data.selectedQubit]);

  useEffect(() => {
    if (!followedQubit) return;
    if (followedQubit === data.selectedQubit) return;
    if (data.qubits.length > 0 && !data.qubits.includes(followedQubit)) return;
    data.setSelectedQubit(followedQubit);
  }, [followedQubit, data]);

  const enabledScopes = useMemo(() => data.scopes.filter((s) => s.enabled), [data.scopes]);
  const hiddenScopes = useMemo(() => data.scopes.filter((s) => !s.enabled), [data.scopes]);

  // 副标题：看的是哪张图、依据是什么、当前比特是谁
  const scopeSubtitle = useMemo(() => {
    const info = data.scopes.find((s) => s.scope === data.currentScope);
    const label = info?.label ?? data.currentScope;
    const basis = scopeBasis(info);
    const qubit = followedQubit ? `比特 ${followedQubit}` : "未选择比特";
    return [label, basis, qubit].filter(Boolean).join(" · ");
  }, [data.scopes, data.currentScope, followedQubit]);

  const tuneupSummary = useMemo(() => {
    if (!tuneup.job) return "";
    const total = tuneup.job.stages?.length ?? 0;
    if (!total) return "";
    return `全流程 ${tuneup.doneCount}/${total}`;
  }, [tuneup.job, tuneup.doneCount]);

  const cards: ControlCardContent[] = [
    {
      id: "stateGraph",
      subtitle: scopeSubtitle,
      right: (
        <div className="qm-scope-switch">
          {enabledScopes.map((info) => (
            <button
              key={info.scope}
              type="button"
              className="qm-btn qm-btn-sm"
              data-active={info.scope === data.currentScope}
              title={scopeTitle(info)}
              onClick={() => data.setCurrentScope(info.scope)}
            >
              {info.label ?? info.scope}
            </button>
          ))}
          {hiddenScopes.length > 0 ? (
            <span
              className="qm-layout-hint"
              title={hiddenScopes.map((s) => `${s.label ?? s.scope}：${s.reason ?? "未启用"}`).join("\n")}
            >
              未启用 {hiddenScopes.length}
            </span>
          ) : null}
        </div>
      ),
      body:
        data.currentScope === "pair" ? (
          <div className="qm-pair-wrap">
            <PairStateGraph
              table={data.pairStateTable}
              state={data.pairState}
              pairLabel={`${followedQubit} + ${data.secondQubit}`}
            />
          </div>
        ) : (
          <QubitStateGraph
            table={data.stateTable}
            state={data.qubitState}
            qubitName={followedQubit || "—"}
          />
        ),
    },
    {
      id: "qwfFlow",
      subtitle: data.canvasRun
        ? `${data.canvasRun.workflowName || data.canvasRun.workflowId} · ${data.canvasRun.status}`
        : "暂无运行记录",
      body: (
        <QwfRunsPanel
          runs={data.runs}
          canvas={data.canvas}
          run={data.canvasRun}
          selectedRunId={selectedRunId}
          onSelectRun={setSelectedRunId}
          canvasForWorkflow={data.canvasForWorkflow}
          qubit={followedQubit}
        />
      ),
    },
    {
      id: "liveExperiment",
      subtitle: "当前运行的实验 · 进度 · 图",
      body: (
        <LiveExperimentPanel
          quantumJobs={data.quantumJobs}
          legacyJobs={data.legacyJobs}
          run={data.activeRun}
          runs={data.runs}
          tuneupJob={tuneup.job}
          tuneupError={tuneup.error}
          tuneupRunning={tuneup.running}
          tuneupDoneCount={tuneup.doneCount}
          tuneupFailedCount={tuneup.failedCount}
          tuneupProgress={tuneup.progress}
          tuneupStageTitle={tuneup.currentStage?.title ?? null}
          demoJob={data.demoJob}
          demoError={data.demoError}
          qubit={followedQubit}
        />
      ),
    },
  ];

  return (
    <div className="qm-control-root">
      <ControlHeader
        qubits={data.qubits}
        selectedQubit={followedQubit || data.selectedQubit}
        onSelectQubit={handleSelect}
        onRefresh={data.refresh}
        status={runStatus}
        lastUpdated={data.lastUpdated}
        error={data.error}
        partialErrors={data.partialErrors}
        secondQubit={data.secondQubit}
        onSelectSecondQubit={data.setSecondQubit}
        coupler={data.coupler}
        onChangeCoupler={data.setCoupler}
        onStartDemo={handleStartDemo}
        demoRunning={data.demoJob?.status === "running"}
        demoResetBeforeRun={demoResetBeforeRun}
        onChangeDemoResetBeforeRun={setDemoResetBeforeRun}
        onStartTuneup={() => void tuneup.start()}
        tuneupRunning={tuneup.running}
        tuneupBusy={tuneup.busy}
        tuneupSummary={tuneupSummary}
        editing={layout.editing}
        onToggleEditing={layout.toggleEditing}
      />

      <main className="qm-control-main">
        <ControlCardGrid layout={layout} cards={cards} />
      </main>

      {/* 整页右下角可折叠日志浮窗（纯只读；微服务日志暂无端点时如实显示） */}
      <LogDock />
    </div>
  );
}
