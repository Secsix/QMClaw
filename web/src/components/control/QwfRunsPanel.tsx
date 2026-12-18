"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from "react";

import { controlApi, type WorkflowCanvas, type WorkflowRun } from "@/lib/controlApi";
import QwfRunFlow from "@/components/workflows/QwfRunFlow";
import RunConclusionPanel from "./RunConclusionPanel";
import ParamRecoveryButtons from "./ParamRecoveryButtons";
import AutoWritebackToggle from "./AutoWritebackToggle";

/**
 * QWF 流程 + 近期作业（合并卡）。
 *
 * 用户要求：流程卡片和近期作业卡片融合成一张 —— 点近期作业里的某一条，
 * 上面这块就显示那次 run 的流程图；再点「代码」看这次 run 的 QWF 原文。
 *
 * 代码形态的数据来源（按可靠性降级）：
 *   ① RunRecord.source —— 真机编排器写的 QWF 原文（常为 null）
 *   ② RunRecord.statements —— 结构化语句
 *   ③ RunRecord.ir —— IR
 *   ④ 都没有就明说"该次运行未记录源码"
 *
 * 近期作业列表：按运行时间**从新到旧**排（用 run 自带时间戳，不依赖接口顺序），
 * 分页 + 每页条数可在 5/10/20/50 之间切换（默认 10，选择存 localStorage）——
 * 与 DSH 插件端「运行记录 / QWF」卡保持同一形态。
 */

/** 每页条数候选与默认值。 */
const PAGE_SIZES = [5, 10, 20, 50];
const DEFAULT_PAGE_SIZE = 10;
const PAGE_SIZE_KEY = "qmclaw-qwf-page-size";

/** 编辑布局时卡内子区比例（QWF 卡试点）：main/side 左右 + side 内上下。 */
const SUBLAYOUT_KEY = "qmclaw-qwf-sublayout";
type Sublayout = { mainRatio: number; sideSplitRatio: number };
const DEFAULT_SUBLAYOUT: Sublayout = { mainRatio: 0.72, sideSplitRatio: 0.55 };
const MAIN_RANGE: readonly [number, number] = [0.35, 0.85];
const SPLIT_RANGE: readonly [number, number] = [0.2, 0.85];

function clampRatio(v: number, range: readonly [number, number]): number {
  return Math.min(range[1], Math.max(range[0], v));
}

function loadSublayout(): Sublayout {
  try {
    const raw = window.localStorage.getItem(SUBLAYOUT_KEY);
    if (!raw) return DEFAULT_SUBLAYOUT;
    const parsed = JSON.parse(raw) as Partial<Sublayout>;
    return {
      mainRatio:
        typeof parsed.mainRatio === "number" && Number.isFinite(parsed.mainRatio)
          ? clampRatio(parsed.mainRatio, MAIN_RANGE)
          : DEFAULT_SUBLAYOUT.mainRatio,
      sideSplitRatio:
        typeof parsed.sideSplitRatio === "number" && Number.isFinite(parsed.sideSplitRatio)
          ? clampRatio(parsed.sideSplitRatio, SPLIT_RANGE)
          : DEFAULT_SUBLAYOUT.sideSplitRatio,
    };
  } catch {
    return DEFAULT_SUBLAYOUT;
  }
}

/**
 * 取一条 run 的排序时间（毫秒）。
 * 优先完成时间，其次开始时间；都缺就返回 NaN（排到最后，保持接口原顺序）。
 */
function runTimestamp(run: WorkflowRun): number {
  const raw = run.completedAt ?? run.startedAt;
  if (raw === undefined || raw === null || raw === "") return NaN;
  const n = typeof raw === "number" ? (raw > 1e12 ? raw : raw * 1000) : Date.parse(String(raw));
  return Number.isFinite(n) ? n : NaN;
}

interface Props {
  runs: WorkflowRun[];
  /** 当前使用中的画布（ControlDashboard 按 activeRun 取好的）。 */
  canvas: WorkflowCanvas | null;
  /** 当前使用中的 run（决定流程图节点状态）。 */
  run: WorkflowRun | null;
  /** 选中某条历史 run（null = 跟随最新）。 */
  selectedRunId: string | null;
  onSelectRun: (runId: string | null) => void;
  /** 按 workflowId 查已缓存画布（历史作业用；由 useControlData 提供）。 */
  canvasForWorkflow?: (workflowId: string) => WorkflowCanvas | null;
  /** 当前跟随的比特名（参数恢复按钮用；由 ControlDashboard 透传）。 */
  qubit?: string | null;
}

type ViewMode = "flow" | "code";

function statusTone(status?: string): string {
  const s = String(status || "").toLowerCase();
  if (s.includes("run")) return "run";
  if (s.includes("fail") || s.includes("error")) return "fail";
  if (s.includes("complete") || s.includes("success") || s.includes("done")) return "ok";
  return "idle";
}

function clock(v?: string | number): string {
  if (v === undefined || v === null || v === "") return "";
  const n = typeof v === "number" ? (v > 1e12 ? v : v * 1000) : Date.parse(v);
  if (!Number.isFinite(n)) return String(v);
  return new Date(n).toLocaleString("zh-CN", { hour12: false });
}

function codeOf(run: WorkflowRun | null): { text: string; from: string } | null {
  if (!run) return null;
  if (typeof run.source === "string" && run.source.trim()) {
    return { text: run.source, from: "QWF 原文" };
  }
  if (run.statements !== undefined && run.statements !== null) {
    return { text: JSON.stringify(run.statements, null, 2), from: "statements" };
  }
  if (run.ir !== undefined && run.ir !== null) {
    return { text: JSON.stringify(run.ir, null, 2), from: "IR" };
  }
  return null;
}

export default function QwfRunsPanel({
  runs,
  canvas,
  run,
  selectedRunId,
  onSelectRun,
  canvasForWorkflow,
  qubit,
}: Props) {
  const [mode, setMode] = useState<ViewMode>("flow");
  // 详情必须带归属 id：轮询时旧详情不能顶到新选中的作业上（曾导致流程图一闪即消失）。
  const [detail, setDetail] = useState<{ runId: string; run: WorkflowRun } | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  /** 每页条数：默认 10，选择存 localStorage（网页与插件各自独立）。 */
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  useEffect(() => {
    try {
      const n = Number(window.localStorage.getItem(PAGE_SIZE_KEY));
      if (PAGE_SIZES.includes(n)) setPageSize(n);
    } catch {
      /* localStorage 不可用 → 默认值 */
    }
  }, []);

  const changePageSize = useCallback((next: number) => {
    setPageSize(next);
    setPage(0);
    try {
      window.localStorage.setItem(PAGE_SIZE_KEY, String(next));
    } catch {
      /* 忽略写入失败 */
    }
  }, []);

  /* ---- 卡内子区分隔条（编辑布局模式 QWF 卡试点） ---- */
  const rootRef = useRef<HTMLDivElement>(null);
  const sideRef = useRef<HTMLElement>(null);
  const [sublayout, setSublayout] = useState<Sublayout>(DEFAULT_SUBLAYOUT);
  const sublayoutRef = useRef<Sublayout>(DEFAULT_SUBLAYOUT);
  /** 外层布局是否处于编辑态；从祖先 data-editing 推导，避免改动 t11 负责的文件。 */
  const [editing, setEditing] = useState(false);
  const dragRef = useRef<{
    axis: "col" | "row";
    key: keyof Sublayout;
    startCoord: number;
    startRatio: number;
    span: number;
  } | null>(null);

  useEffect(() => {
    setSublayout(loadSublayout());
  }, []);

  useEffect(() => {
    sublayoutRef.current = sublayout;
  }, [sublayout]);

  useEffect(() => {
    const sync = () => {
      // 从父节点往上找，避免 root 自身的 data-editing 把自己锁在 true
      const parent = rootRef.current?.parentElement ?? null;
      const editingNow = parent !== null && parent.closest('[data-editing="true"]') !== null;
      setEditing(editingNow);
    };
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(document.body, {
      attributes: true,
      subtree: true,
      attributeFilter: ["data-editing"],
    });
    return () => observer.disconnect();
  }, []);

  const commitSublayout = useCallback((next: Sublayout) => {
    sublayoutRef.current = next;
    setSublayout(next);
    try {
      window.localStorage.setItem(SUBLAYOUT_KEY, JSON.stringify(next));
    } catch {
      /* localStorage 不可用 → 仅本次生效 */
    }
  }, []);

  const onResizeDown = useCallback(
    (axis: "col" | "row", key: keyof Sublayout) =>
      (event: ReactPointerEvent<HTMLDivElement>) => {
        if (!editing) return;
        const host = axis === "col" ? rootRef.current : sideRef.current;
        if (!host) return;
        const rect = host.getBoundingClientRect();
        const span = axis === "col" ? rect.width : rect.height;
        if (!span) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        dragRef.current = {
          axis,
          key,
          startCoord: axis === "col" ? event.clientX : event.clientY,
          startRatio: sublayoutRef.current[key],
          span,
        };
      },
    [editing]
  );

  const onResizeMove = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (!drag) return;
      const coord = drag.axis === "col" ? event.clientX : event.clientY;
      const range = drag.key === "mainRatio" ? MAIN_RANGE : SPLIT_RANGE;
      const next = clampRatio(
        drag.startRatio + (coord - drag.startCoord) / drag.span,
        range
      );
      if (Math.abs(next - sublayoutRef.current[drag.key]) < 0.0005) return;
      commitSublayout({ ...sublayoutRef.current, [drag.key]: next });
    },
    [commitSublayout]
  );

  const onResizeUp = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (dragRef.current && event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    dragRef.current = null;
  }, []);

  // 已加载详情的 runId，避免同一 selectedRunId 重复 setDetail 触发重挂载
  const loadedDetailIdRef = useRef<string | null>(null);

  // 选中某条时补详情（列表接口按需给出的字段不全；source/statements 在详情里更全）。
  // 关键：detail 必须带归属 runId，渲染前校验归属，杜绝「上一帧旧详情顶到新选中项」
  // 造成的流程图一闪即消失；也不再用列表对象做 setDetail 占位（双重 setDetail）。
  useEffect(() => {
    if (!selectedRunId) {
      loadedDetailIdRef.current = null;
      setDetail(null);
      setDetailError(null);
      return;
    }
    if (loadedDetailIdRef.current === selectedRunId) return;
    // 切换选中项时先清掉旧详情并重置归属标记，这一帧用列表里同 id 的对象占位
    // （列表对象引用稳定，不触发 ReactFlow 重挂载）
    loadedDetailIdRef.current = null;
    setDetail(null);
    setDetailError(null);
    let cancelled = false;
    void (async () => {
      try {
        const res = await controlApi.workflowRunDetail(selectedRunId);
        // cancelled 由 cleanup 在切换选中项时置位，快速连点下旧请求结果会被丢弃
        if (cancelled || !(res as WorkflowRun).id) return;
        loadedDetailIdRef.current = selectedRunId;
        setDetail({ runId: selectedRunId, run: res as WorkflowRun });
      } catch (exc) {
        if (cancelled) return;
        // 失败也要落定 id 并清理无效详情，避免旧详情继续挂在界面上
        loadedDetailIdRef.current = selectedRunId;
        setDetail(null);
        setDetailError(exc instanceof Error ? exc.message : String(exc));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedRunId]);

  // 归属校验：只有 detail.runId === selectedRunId 才认，否则视为没有详情
  const activeDetail = detail && detail.runId === selectedRunId ? detail.run : null;
  const listRun = useMemo(
    () => (selectedRunId ? runs.find((r) => r.id === selectedRunId) ?? null : null),
    [runs, selectedRunId]
  );
  // 选中的那条：完整详情优先，未返回时用列表里同 id 的对象占位（引用稳定，不触发重挂载）
  const shownForId = activeDetail ?? listRun;
  const shown = useMemo(
    () => (selectedRunId ? shownForId ?? run : run),
    [selectedRunId, shownForId, run]
  );
  const code = useMemo(() => codeOf(shown), [shown]);

  // 参数恢复按钮的数据集候选：从当前 run 的 context / statements 里挖 dataset
  // 编号（执行层把结果数据集号写在这些地方）；找不到时按钮禁用并给出提示。
  const recoveryDatasets = useMemo(() => {
    const nums = new Set<number>();
    const ctx = (shown?.context ?? {}) as Record<string, unknown>;
    for (const v of Object.values(ctx)) {
      if (Array.isArray(v)) {
        for (const n of v) {
          const x = Number(n);
          if (Number.isFinite(x) && x > 0) nums.add(x);
        }
      } else {
        const x = Number(v);
        if (Number.isFinite(x) && x > 0) nums.add(x);
      }
    }
    const stmts = Array.isArray(shown?.statements) ? shown.statements : [];
    for (const raw of stmts) {
      const s = raw as Record<string, unknown>;
      if (!s || s.op !== "measure") continue;
      const n = Number(s.dataset);
      if (Number.isFinite(n) && n > 0) nums.add(n);
    }
    return Array.from(nums).sort((a, b) => a - b);
  }, [shown]);

  // 历史作业的画布：按 workflowId 取 useControlData 的缓存；拿不到且 run.nodes 为空时
  // 保留当前 canvas 兜底，避免 source 在 none/run-nodes 间横跳。
  const flowCanvas = useMemo<Record<string, unknown> | null>(() => {
    if (!selectedRunId) return (canvas as Record<string, unknown> | null) ?? null;
    const wfId = shownForId?.workflowId;
    const cached = wfId ? canvasForWorkflow?.(wfId) ?? null : null;
    if (cached) return cached as unknown as Record<string, unknown>;
    const nodeCount = Array.isArray(shownForId?.nodes) ? shownForId.nodes.length : 0;
    return nodeCount > 0 ? null : ((canvas as Record<string, unknown> | null) ?? null);
  }, [selectedRunId, shownForId, canvas, canvasForWorkflow]);

  /** 近期作业：按运行时间从新到旧排（没有时间戳的排最后，保持接口原相对顺序）。 */
  const ordered = useMemo(
    () =>
      runs
        .map((runItem, index) => ({ runItem, index, t: runTimestamp(runItem) }))
        .sort((a, b) => {
          const aBad = Number.isNaN(a.t);
          const bBad = Number.isNaN(b.t);
          if (aBad && bBad) return a.index - b.index;
          if (aBad) return 1;
          if (bBad) return -1;
          if (b.t !== a.t) return b.t - a.t;
          return a.index - b.index;
        })
        .map((x) => x.runItem),
    [runs]
  );

  const pageCount = Math.max(1, Math.ceil(ordered.length / pageSize));
  // 数据变少（比如刷新后旧 run 没了）时把页码夹回合法范围
  useEffect(() => {
    if (page > pageCount - 1) setPage(pageCount - 1);
  }, [page, pageCount]);

  const recent = useMemo(
    () => ordered.slice(page * pageSize, page * pageSize + pageSize),
    [ordered, page, pageSize]
  );

  const select = useCallback(
    (id: string) => {
      onSelectRun(selectedRunId === id ? null : id);
    },
    [onSelectRun, selectedRunId]
  );

  // 只暴露比例变量，具体轨道由 CSS 按 data-editing 决定（窄屏媒体查询可覆盖）
  const layoutVars = editing
    ? ({
        "--qm-qwf-main-ratio": `${sublayout.mainRatio}fr`,
        "--qm-qwf-side-ratio": `${(1 - sublayout.mainRatio).toFixed(4)}fr`,
        "--qm-qwf-split-top": `${sublayout.sideSplitRatio}fr`,
        "--qm-qwf-split-bottom": `${(1 - sublayout.sideSplitRatio).toFixed(4)}fr`,
      } as CSSProperties)
    : undefined;

  return (
    <div
      className="qm-qwf"
      ref={rootRef}
      data-editing={editing ? "true" : "false"}
      style={layoutVars}
    >
      <div className="qm-qwf-main">
        {mode === "flow" ? (
          <QwfRunFlow
            canvas={flowCanvas}
            run={shown as Record<string, unknown> | null}
            height="100%"
          />
        ) : code ? (
          <div className="qm-qwf-code" data-from={code.from}>
            <div className="qm-qwf-code-head">
              <span className="qm-kicker">{code.from}</span>
              <span className="qm-qwf-code-id">{shown?.id}</span>
            </div>
            <pre className="qm-pre qm-qwf-pre">{code.text}</pre>
          </div>
        ) : (
          <div className="qm-empty">
            <span className="qm-kicker">No source</span>
            该次运行没有记录 QWF 源码（RunRecord 的 source/statements/ir 都为空；只有节点级记录）
          </div>
        )}
      </div>

      <div
        className="qm-qwf-resizer qm-qwf-resizer-col"
        role="separator"
        aria-orientation="vertical"
        aria-label="调整流程图与近期作业的宽度"
        onPointerDown={onResizeDown("col", "mainRatio")}
        onPointerMove={onResizeMove}
        onPointerUp={onResizeUp}
      />

      <aside className="qm-qwf-side" ref={sideRef}>
          <div className="qm-qwf-side-main">
            <div className="qm-qwf-side-head">
              <span className="qm-kicker">近期作业</span>
              <span className="qm-qwf-toggle">
                <button
                  type="button"
                  className="qm-btn qm-btn-sm"
                  data-active={mode === "flow" ? "true" : undefined}
                  onClick={() => setMode("flow")}
                  title="流程图"
                >
                  图
                </button>
                <button
                  type="button"
                  className="qm-btn qm-btn-sm"
                  data-active={mode === "code" ? "true" : undefined}
                  onClick={() => setMode("code")}
                  title="QWF 源码"
                >
                  代码
                </button>
              </span>
            </div>

            <div className="qm-job-list">
              {recent.length === 0 ? (
                <span className="qm-empty-inline">暂无运行记录</span>
              ) : (
                recent.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    className="qm-job-row qm-job-row-btn"
                    data-active={selectedRunId === r.id ? "true" : undefined}
                    onClick={() => select(r.id)}
                    title={`${r.id}\n${r.workflowName || r.workflowId}\n${clock(r.completedAt || r.startedAt)}`}
                  >
                    <span className="qm-status-dot" data-tone={statusTone(r.status)} />
                    <span className="qm-job-id">{r.workflowName || r.workflowId || r.id}</span>
                    <span className="qm-job-time">{clock(r.completedAt || r.startedAt)}</span>
                  </button>
                ))
              )}
            </div>

            {ordered.length > 0 ? (
              <div className="qm-job-pager">
                <button
                  type="button"
                  className="qm-btn qm-btn-sm"
                  disabled={page <= 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  title="上一页"
                >
                  上一页
                </button>
                <span className="qm-job-pager-info" title="按运行时间从新到旧排列">
                  第 {page + 1}/{pageCount} 页 · 共 {ordered.length} 条
                </span>
                <label className="qm-page-size">
                  每页
                  <select
                    value={pageSize}
                    aria-label="近期作业每页条数"
                    onChange={(e) => changePageSize(Number(e.target.value))}
                  >
                    {PAGE_SIZES.map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="qm-btn qm-btn-sm"
                  disabled={page >= pageCount - 1}
                  onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
                  title="下一页"
                >
                  下一页
                </button>
              </div>
            ) : null}
          </div>

          <div
            className="qm-qwf-resizer qm-qwf-resizer-row"
            role="separator"
            aria-orientation="horizontal"
            aria-label="调整近期作业与运行结论的高度"
            onPointerDown={onResizeDown("row", "sideSplitRatio")}
            onPointerMove={onResizeMove}
            onPointerUp={onResizeUp}
          />

          <div className="qm-qwf-side-bottom">
            {selectedRunId ? (
              <button
                type="button"
                className="qm-btn qm-btn-sm qm-qwf-follow"
                onClick={() => onSelectRun(null)}
              >
                回到最新
              </button>
            ) : null}

            {detailError ? (
              <span className="qm-progress-error" title={detailError}>
                {detailError}
              </span>
            ) : null}

            {/* 运行结论（默认折叠，跟随当前 run；通知 + 指标表 + 上次对比） */}
            <RunConclusionPanel run={shown} runs={runs} />

            {/* 恢复该比特运行前参数 / 应用运行后参数（DataVault 反查 + 六闸留痕） */}
            <ParamRecoveryButtons qubit={qubit} datasets={recoveryDatasets} />
            <AutoWritebackToggle qubit={qubit} datasets={recoveryDatasets} />
          </div>
        </aside>
    </div>
  );
}
