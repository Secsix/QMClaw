"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  type Node,
  type Edge,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { formatDurationMs, nodeMeta, resolveNodeStyle } from "../../lib/workflowNodeStyle";
import { controlApi } from "../../lib/controlApi";
import WorkflowNodeDetailCard, { type RunNodeLike } from "./WorkflowNodeDetailCard";

/**
 * 工作台（workflow tab）里的「历史 run 流程图」——只读 DAG。
 *
 * 数据来源（按优先级）：
 *   1. `canvas` —— GET /api/workflows/:id 的画布（后端 ir_to_canvas 生成，有真实拓扑与坐标）
 *   2. `run.nodes` —— run 记录里的运行节点（按顺序回退成链）
 *   3. `run.ir.pipeline` —— IR 步骤（只有步骤没有节点时用）
 *   4. 都没有 → 展示 QWF 文本（run.ir.qwf / run.qwf / IR JSON），不空屏
 *
 * 视觉口径与「Node Details 列表」共用 `@/lib/workflowNodeStyle`：
 * 类型 = 底色 + 图标，状态 = 2px 描边 + 角标；点节点在底部抽屉出同一张详情卡。
 *
 * 样式全部内联（不依赖 control 页的 control-swiss.css，避免跨页污染）。
 */

interface Props {
  /** /api/workflow-runs 里那条 run 的原始记录 */
  run: Record<string, unknown> | null;
  /** 可选的 QWF 画布（GET /api/workflows/:id 的 canvas） */
  canvas?: Record<string, unknown> | null;
  height?: number | string;
}

interface FlowData extends Record<string, unknown> {
  label: string;
  status: string;
  nodeType: string;
  running: boolean;
  duration?: number | null;
  runNode?: Record<string, unknown> | null;
}

/** 历史运行图谱的排布方向：横向=从左到右分层，纵向=从上到下分层。 */
type DagOrientation = "horizontal" | "vertical";

/** 用户选择持久化键（默认横向） */
const DAG_ORIENTATION_KEY = "qmclaw-workflow-dag-orientation";

const DAG_LAYOUT = { gapX: 190, gapY: 96 };

function readOrientation(): DagOrientation {
  try {
    if (typeof window === "undefined") return "horizontal";
    const raw = window.localStorage.getItem(DAG_ORIENTATION_KEY);
    return raw === "vertical" ? "vertical" : "horizontal";
  } catch {
    return "horizontal";
  }
}

function writeOrientation(value: DagOrientation): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(DAG_ORIENTATION_KEY, value);
  } catch {
    /* 隐私模式 / 存储不可用时忽略 */
  }
}

/**
 * 按 DAG 分层重排节点坐标。
 * 分层规则：无入边为第 0 层，其余取最长路径深度（带环保护）；
 * 同层内保持原有顺序。横向时 x=层号、y=层内序号；纵向时反过来。
 * 只改坐标，不动节点语义 / 状态色 / 详情数据。
 */
function layoutDag(
  nodes: Node[],
  edges: Edge[],
  orientation: DagOrientation,
): { nodes: Node[]; edges: Edge[] } {
  if (nodes.length === 0) return { nodes, edges };
  const idSet = new Set(nodes.map((n) => n.id));
  const parents = new Map<string, string[]>();
  edges.forEach((e) => {
    if (!idSet.has(e.source) || !idSet.has(e.target)) return;
    const arr = parents.get(e.target) ?? [];
    arr.push(e.source);
    parents.set(e.target, arr);
  });
  const depth = new Map<string, number>();
  const visiting = new Set<string>();
  const depthOf = (id: string): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) return 0; // 环保护
    visiting.add(id);
    let d = 0;
    for (const p of parents.get(id) ?? []) d = Math.max(d, depthOf(p) + 1);
    visiting.delete(id);
    depth.set(id, d);
    return d;
  };
  nodes.forEach((n) => depthOf(n.id));

  const layers = new Map<number, Node[]>();
  nodes.forEach((n) => {
    const d = depth.get(n.id) ?? 0;
    const arr = layers.get(d) ?? [];
    arr.push(n);
    layers.set(d, arr);
  });

  const horizontal = orientation === "horizontal";
  const out = nodes.map((n) => {
    const d = depth.get(n.id) ?? 0;
    const same = layers.get(d) ?? [];
    const idx = Math.max(0, same.findIndex((x) => x.id === n.id));
    return {
      ...n,
      position: horizontal
        ? { x: d * DAG_LAYOUT.gapX, y: idx * DAG_LAYOUT.gapY }
        : { x: idx * DAG_LAYOUT.gapX, y: d * DAG_LAYOUT.gapY },
    } as Node;
  });
  return { nodes: out, edges };
}

function FlowNode({ data }: NodeProps) {
  const d = data as FlowData;
  const style = resolveNodeStyle(d.nodeType, d.status);
  const running = Boolean(d.running);

  return (
    <div
      data-node-type={d.nodeType}
      data-status={d.status}
      style={{
        minWidth: "150px",
        maxWidth: "240px",
        padding: "0.4rem 0.6rem",
        // 状态 = 2px 描边；类型 = 底色 + 图标（与 Node Details 卡一致）
        border: `2px solid ${style.statusColor}`,
        borderRadius: "0.45rem",
        background: style.tint,
        animation: running ? "qwf-run-pulse 1.1s ease-in-out infinite" : undefined,
      }}
    >
      {/* 自绘节点必须显式给把手，否则 React Flow 连不上边（error#008：连线整条消失） */}
      <Handle type="target" position={Position.Top} />
      <div style={{ display: "flex", alignItems: "center", gap: "0.3rem" }}>
        <span style={{ fontSize: "0.8rem" }} title={style.typeLabel}>
          {style.icon}
        </span>
        <span style={{ fontSize: "0.72rem", fontWeight: 600, color: "#e2e8f0" }}>
          {d.label || d.nodeType}
        </span>
      </div>
      <div style={{ fontSize: "0.6rem", color: style.typeColor, marginTop: "0.15rem" }}>
        {style.typeLabel}
        <span style={{ color: style.statusColor }}>
          {` · ${style.statusMark ? `${style.statusMark} ` : ""}${style.statusLabel}`}
        </span>
        {typeof d.duration === "number" && Number.isFinite(d.duration)
          ? ` · ${formatDurationMs(d.duration)}`
          : ""}
      </div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

const nodeTypes = { flowNode: FlowNode };

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" ? (v as Record<string, unknown>) : null;
}

function asArray(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

/** 取出 run 里的 QWF 文本（画不出来时兜底展示，别空屏）。 */
function qwfTextOf(run: Record<string, unknown> | null): string {
  if (!run) return "";
  const ir = asRecord(run.ir);
  const direct = run.qwf ?? run.qwfText ?? run.source ?? ir?.qwf ?? ir?.text;
  if (typeof direct === "string" && direct.trim()) return direct;
  if (ir && Object.keys(ir).length) {
    try {
      return JSON.stringify(ir, null, 2);
    } catch {
      return "";
    }
  }
  return "";
}

/** 归一化 id：canvas 用 DSL alias（ir_to_canvas 的 _safe_id 清洗过），run 用执行期 nodeId。 */
function normKey(v: unknown): string {
  return String(v ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fa5]+/g, "");
}

function nodeLabel(n: Record<string, unknown>): string {
  const config = asRecord(n.config);
  const dsl = asRecord(n.dsl);
  return (
    (typeof config?.fn === "string" && config.fn) ||
    (typeof n.label === "string" && n.label) ||
    (typeof dsl?.as === "string" && dsl.as) ||
    (typeof dsl?.op === "string" && dsl.op) ||
    (typeof n.type === "string" && n.type) ||
    (typeof n.nodeId === "string" && n.nodeId) ||
    ""
  );
}

function nodeTypeOf(n: Record<string, unknown>): string {
  const dsl = asRecord(n.dsl);
  return (
    (typeof n.nodeType === "string" && n.nodeType) ||
    (typeof n.type === "string" && n.type) ||
    (typeof dsl?.op === "string" && nodeTypeOf({ type: dsl.op })) ||
    "node"
  );
}

export default function QwfRunFlow({ run, canvas, height = 320 }: Props) {
  const [selected, setSelected] = useState<{ node: Node; runNode: Record<string, unknown> | null } | null>(
    null,
  );
  // 实验节点 dataset_id → fitdata 现场出图（只给 experiment 节点补图，走分析微服务，不碰厂商库）
  const [nodePlot, setNodePlot] = useState<{ key: string; src: string } | null>(null);
  const runId = typeof run?.id === "string" ? run.id : "";
  // 排布方向：默认横向，用户选择写 localStorage 记住
  const [orientation, setOrientation] = useState<DagOrientation>(() => readOrientation());
  useEffect(() => {
    writeOrientation(orientation);
  }, [orientation]);

  /**
   * 实验节点上次结果的图像：优先 output.plotPath；没有则用 dataset_id
   * 走分析微服务的 fitdata 现场出图（与 LiveExperimentPanel 同口径），
   * 只针对 nodeType==="experiment" 的节点，避免对决策/规则节点误触厂商库。
   */
  useEffect(() => {
    const rn = selected?.runNode as Record<string, unknown> | null | undefined;
    if (!rn) {
      setNodePlot(null);
      return;
    }
    const ntype = nodeTypeOf(rn);
    // S3 归一化：experiment 可能写成 "experiment" 或小写别名
    if (!/experiment/i.test(ntype)) {
      setNodePlot(null);
      return;
    }
    const out = (rn.output ?? {}) as Record<string, unknown>;
    const plotKey = runId + ":" + String(rn.nodeId ?? "");
    const plotPath = typeof out.plotPath === "string" ? out.plotPath : "";
    if (plotPath) {
      setNodePlot({ key: plotKey, src: controlApi.plotUrl(plotPath) });
      return;
    }
    const datasetNum = Number(out.dataset_id ?? out.dataset ?? rn.dataset_id);
    if (!Number.isFinite(datasetNum) || datasetNum <= 0) {
      setNodePlot(null);
      return;
    }
    const body: Record<string, unknown> = { dataset_num: datasetNum };
    const sessionPath = out.session_path ?? rn.session_path;
    if (Array.isArray(sessionPath) && sessionPath.length) body.session_path = sessionPath;
    let cancelled = false;
    setNodePlot(null);
    fetch(`${controlApi.plotUrl("/api/analysis/plot/vendor/fitdata")}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then((res) => res.json() as Promise<{ success?: boolean; image_url?: string; error?: string }>)
      .then((js) => {
        if (cancelled) return;
        if (js.success && js.image_url) {
          setNodePlot({ key: plotKey, src: controlApi.plotUrl(js.image_url) });
        }
      })
      .catch(() => {
        if (!cancelled) setNodePlot(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selected?.runNode, runId]);

  const { nodes, edges, source, matched, total } = useMemo(() => {
    const ns: Node[] = [];
    const es: Edge[] = [];

    const canvasNodes = asArray(asRecord(canvas)?.nodes);
    const canvasEdges = asArray(asRecord(canvas)?.edges);
    const runNodes = asArray(run?.nodes)
      .map(asRecord)
      .filter((n): n is Record<string, unknown> => !!n);
    const irPipeline = asArray(asRecord(run?.ir)?.pipeline)
      .map(asRecord)
      .filter((p): p is Record<string, unknown> => !!p);

    // 状态索引：run.nodeId 与 canvas 的 id / dsl.as / label 都可能对不上，
    // 用「原值 + 归一化值」双向登记，最后再用顺序兜底。
    const statusByKey = new Map<string, Record<string, unknown>>();
    runNodes.forEach((n) => {
      const keys = [n.nodeId, n.id, n.as, n.label, nodeLabel(n)].filter(
        (k): k is string => typeof k === "string" && !!k.trim(),
      );
      keys.forEach((k) => {
        statusByKey.set(k, n);
        const nk = normKey(k);
        if (nk && !statusByKey.has(nk)) statusByKey.set(nk, n);
      });
    });
    const matchRunNode = (candidates: (string | undefined)[]) => {
      for (const c of candidates) {
        if (!c) continue;
        const hit = statusByKey.get(c) ?? statusByKey.get(normKey(c));
        if (hit) return hit;
      }
      return null;
    };

    if (canvasNodes.length > 0) {
      const positionalOk = runNodes.length === canvasNodes.length;
      let hitCount = 0;

      canvasNodes.forEach((rawN, idx) => {
        const n = asRecord(rawN) ?? {};
        const id = typeof n.id === "string" ? n.id : `c-${idx}`;
        const dsl = asRecord(n.dsl);
        // S3：canvas 的 id 是 DSL alias，run 的 nodeId 是执行期 id —— 多口径匹配 + 顺序兜底
        const rn =
          matchRunNode([
            id,
            typeof dsl?.as === "string" ? dsl.as : undefined,
            nodeLabel(n),
            typeof n.label === "string" ? n.label : undefined,
          ]) ?? (positionalOk ? runNodes[idx] : null);
        if (rn && typeof rn.status === "string") hitCount += 1;

        const status = typeof rn?.status === "string" ? rn.status : "pending";
        const pos = asRecord(n.position);
        const position =
          pos && typeof pos.x === "number" && typeof pos.y === "number"
            ? { x: pos.x, y: pos.y }
            : { x: 0, y: idx * 90 };
        ns.push({
          id,
          type: "flowNode",
          position,
          data: {
            label: nodeLabel(n) || id,
            status,
            nodeType: nodeTypeOf(n),
            running: status.toLowerCase().includes("run"),
            duration: typeof rn?.duration === "number" ? rn.duration : null,
            runNode: rn,
          } satisfies FlowData,
        });
      });

      canvasEdges.forEach((rawE, idx) => {
        const e = asRecord(rawE) ?? {};
        const source = typeof e.source === "string" ? e.source : "";
        const target = typeof e.target === "string" ? e.target : "";
        if (!source || !target) return;
        es.push({
          id: (typeof e.id === "string" && e.id) || `ce-${idx}`,
          source,
          target,
          style: { stroke: "#38bdf8", strokeWidth: 2 },
          markerEnd: { type: MarkerType.ArrowClosed, color: "#38bdf8" },
        });
      });
      return {
        nodes: ns,
        edges: es,
        source: "canvas" as const,
        matched: hitCount,
        total: canvasNodes.length,
      };
    }

    if (runNodes.length > 0) {
      runNodes.forEach((rn, idx) => {
        const config = asRecord(asRecord(rn.input)?.config) ?? {};
        const fn = typeof config.fn === "string" ? config.fn : "";
        const qubit = typeof config.qubit === "string" ? config.qubit : "";
        const id = typeof rn.nodeId === "string" && rn.nodeId ? rn.nodeId : `run-node-${idx}`;
        const status = typeof rn.status === "string" ? rn.status : "pending";
        ns.push({
          id,
          type: "flowNode",
          position: { x: 0, y: idx * 90 },
          data: {
            label: fn ? `${fn}${qubit ? ` · ${qubit}` : ""}` : id,
            status,
            nodeType: nodeTypeOf(rn),
            running: status.toLowerCase().includes("run"),
            duration: typeof rn.duration === "number" ? rn.duration : null,
            runNode: rn,
          } satisfies FlowData,
        });
        if (idx > 0) {
          const prevId =
            typeof runNodes[idx - 1].nodeId === "string" && runNodes[idx - 1].nodeId
              ? (runNodes[idx - 1].nodeId as string)
              : `run-node-${idx - 1}`;
          es.push({
            id: `run-edge-${idx}`,
            source: prevId,
            target: id,
            style: { stroke: "#334155", strokeWidth: 1.4 },
            markerEnd: { type: MarkerType.ArrowClosed, color: "#334155" },
          });
        }
      });
      return {
        nodes: ns,
        edges: es,
        source: "run-nodes" as const,
        matched: runNodes.length,
        total: runNodes.length,
      };
    }

    if (irPipeline.length > 0) {
      irPipeline.forEach((step, idx) => {
        const id = typeof step.nodeId === "string" && step.nodeId ? step.nodeId : `ir-${idx}`;
        const fn = typeof step.fn === "string" ? step.fn : "";
        const qubit = typeof step.qubit === "string" ? step.qubit : "";
        const as = typeof step.as === "string" ? step.as : "";
        const op = typeof step.op === "string" ? step.op : "";
        ns.push({
          id,
          type: "flowNode",
          position: { x: 0, y: idx * 90 },
          data: {
            label: fn ? `${fn}${qubit ? ` · ${qubit}` : ""}` : as || op || id,
            status: "pending",
            nodeType: nodeTypeOf({ type: op }) || "step",
            running: false,
            duration: null,
            runNode: null,
          } satisfies FlowData,
        });
        if (idx > 0) {
          const prevId =
            typeof irPipeline[idx - 1].nodeId === "string" && irPipeline[idx - 1].nodeId
              ? (irPipeline[idx - 1].nodeId as string)
              : `ir-${idx - 1}`;
          es.push({
            id: `ir-edge-${idx}`,
            source: prevId,
            target: id,
            style: { stroke: "#334155", strokeWidth: 1.4 },
            markerEnd: { type: MarkerType.ArrowClosed, color: "#334155" },
          });
        }
      });
      return {
        nodes: ns,
        edges: es,
        source: "ir-pipeline" as const,
        matched: 0,
        total: irPipeline.length,
      };
    }

    return { nodes: ns, edges: es, source: "none" as const, matched: 0, total: 0 };
  }, [run, canvas]);

  const text = useMemo(() => qwfTextOf(run), [run]);

  // 按当前方向重排坐标（只改排布）
  const laidOut = useMemo(
    () => layoutDag(nodes, edges, orientation),
    [nodes, edges, orientation],
  );
  const dagNodes = laidOut.nodes;

  if (nodes.length === 0) {
    return (
      <div
        style={{
          height,
          border: "1px solid #1e293b",
          borderRadius: "0.5rem",
          background: "#0a0f1a",
          padding: "0.75rem",
          overflow: "auto",
        }}
      >
        <div style={{ fontSize: "0.7rem", color: "#64748b", marginBottom: "0.4rem" }}>
          这条运行没有可解析的节点/边，下面是它记录的 QWF（IR）文本
        </div>
        <pre
          style={{
            margin: 0,
            fontSize: "0.65rem",
            lineHeight: 1.45,
            color: "#94a3b8",
            whiteSpace: "pre-wrap",
            wordBreak: "break-all",
          }}
        >
          {text || "（这条运行没有记录任何节点、边或 IR 文本）"}
        </pre>
      </div>
    );
  }

  const selectedData = selected ? (selected.node.data as FlowData) : null;
  const selectedRunNode = (selectedData?.runNode ?? null) as RunNodeLike | null;

  return (
    <div
      style={{
        height,
        border: "1px solid #1e293b",
        borderRadius: "0.5rem",
        background: "#0a0f1a",
        position: "relative",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          top: "0.35rem",
          left: "0.5rem",
          zIndex: 5,
          fontSize: "0.6rem",
          color: "#475569",
          background: "rgba(10,15,26,0.85)",
          padding: "0.1rem 0.35rem",
          borderRadius: "0.2rem",
        }}
      >
        {source === "canvas"
          ? `QWF 画布拓扑${total > 0 ? ` · 状态已匹配 ${matched}/${total}` : ""}`
          : source === "run-nodes"
            ? "按运行节点回退绘制"
            : "按 IR 步骤回退绘制"}
      </div>
      <div
        style={{
          position: "absolute",
          top: "0.3rem",
          right: "0.5rem",
          zIndex: 5,
          display: "flex",
          gap: "0.2rem",
        }}
      >
        {(
          [
            ["horizontal", "⇄", "横向排布（左→右分层）"],
            ["vertical", "⇵", "纵向排布（上→下分层）"],
          ] as const
        ).map(([value, icon, tip]) => (
          <button
            key={value}
            type="button"
            data-testid={`qwf-dag-${value}`}
            data-active={orientation === value ? "true" : "false"}
            aria-pressed={orientation === value}
            title={tip}
            onClick={() => setOrientation(value)}
            style={{
              background: orientation === value ? "rgba(56,189,248,0.16)" : "rgba(10,15,26,0.85)",
              border: `1px solid ${orientation === value ? "#38bdf8" : "#1e293b"}`,
              color: orientation === value ? "#7dd3fc" : "#64748b",
              borderRadius: "0.2rem",
              fontSize: "0.65rem",
              lineHeight: 1.2,
              padding: "0.1rem 0.3rem",
              cursor: "pointer",
            }}
          >
            {icon}
            <span style={{ marginLeft: "0.2rem" }}>{value === "horizontal" ? "横" : "纵"}</span>
          </button>
        ))}
      </div>
      <ReactFlow
        // key 只含稳定身份（run id）+ 排布方向：
        // 不含 source/nodes.length/edges.length，避免详情到达 / 3s 轮询刷新引用时
        // 无谓重挂载导致历史流程图一闪即消失；切 run 或换排布时才重建并重新 fitView。
        key={`qwf-${String(run?.id ?? "none")}-${orientation}`}
        nodes={dagNodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        nodesDraggable={false}
        nodesConnectable={false}
        onNodeClick={(_, node) => {
          const data = node.data as FlowData;
          setSelected({ node, runNode: (data.runNode ?? null) as Record<string, unknown> | null });
        }}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={16} size={1} color="#1e293b" style={{ background: "#0a0f1a" }} />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>

      {selected && (
        <div
          data-testid="qwf-node-drawer"
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 0,
            maxHeight: "62%",
            overflow: "auto",
            background: "rgba(8,13,24,0.96)",
            borderTop: `2px solid ${resolveNodeStyle(selectedData?.nodeType, selectedData?.status).statusColor}`,
            padding: "0.6rem 0.75rem",
            zIndex: 6,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.5rem" }}>
            <span style={{ fontSize: "0.7rem", color: "#94a3b8" }}>
              节点详情 · {nodeMeta(selectedData?.nodeType).label}
            </span>
            <button
              onClick={() => setSelected(null)}
              style={{
                marginLeft: "auto",
                background: "transparent",
                border: "1px solid #334155",
                color: "#94a3b8",
                borderRadius: "0.25rem",
                fontSize: "0.65rem",
                padding: "0.05rem 0.35rem",
                cursor: "pointer",
              }}
            >
              ✕ 关闭
            </button>
          </div>
          {selectedRunNode ? (
            <WorkflowNodeDetailCard
              node={{
                ...selectedRunNode,
                run_id: runId,
                output: {
                  ...((selectedRunNode.output ?? {}) as Record<string, unknown>),
                  ...(nodePlot && nodePlot.key === runId + ":" + String(selectedRunNode.nodeId ?? "")
                    ? { imageUrl: nodePlot.src }
                    : {}),
                },
              } as RunNodeLike}
              defaultExpanded
              compact
            />
          ) : (
            <div style={{ fontSize: "0.65rem", color: "#64748b" }}>
              这条 run 没有记录该节点的执行详情（只有画布拓扑）。
            </div>
          )}
        </div>
      )}

      <style>{`
        @keyframes qwf-run-pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.45; }
        }
      `}</style>
    </div>
  );
}
