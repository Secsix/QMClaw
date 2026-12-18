"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  QubitState,
  QubitStateTable,
  StateMachineEdge,
} from "@/lib/controlApi";

import { IconStateMachine } from "./icons/ControlIcons";

/**
 * 测控状态转移图（BACKLOG O6）。
 *
 * 口径全部来自后端，前端不硬编码状态机：
 *   - 状态序列 / 说明 / 三类边 / 每态 TTL
 *       → GET  /api/quantum/qubit/state-table   （services/common/state_machine.py）
 *   - 当前比特实际处于哪一态、A(s)、过期时间
 *       → POST /api/quantum/qubit/state
 *
 * 图例（设计稿 §5）：
 *   - 前向 `forward` —— 实线箭头，横向时从左到右推进，纵向时从上到下推进；
 *   - 自环 `self`    —— 节点上方的灰虚线弧（重扫 / 重扫脉幅 / 重定位，有 max_attempts 上限）；
 *   - 回退 `back`    —— 节点下方的红虚线弧（证据失效时退回去重做）。
 * 当前态高亮；当前态的合法边 A(s) 用强调色加粗，其余边降透明度。
 *
 * 卡片只保留「图 + 最小标识」：比特名 / 当前态 / 短图例 / 时效横幅。
 * 解释性长文（状态说明长句、下一步、还缺证据清单、闸门清单、边明细表、
 * 状态→缺失证据→产出实验表）已按用户要求删除；这些信息在
 * /qubit/state 与后端状态机表里仍可查。
 */

interface Props {
  table: QubitStateTable | null;
  state: QubitState | null;
  qubitName: string;
  /**
   * 状态名 → 中文短标签（可选）。
   *
   * pair（双比特 CZ）的状态名是 `cz_point_found` 这种长串，132px 的节点放不下；
   * 传了这张表就用中文当主标签，原始状态名仍留在节点 title 里。
   * 单比特图不传，行为不变。
   */
  labels?: Record<string, string>;
}

const NODE_W = 132;
const NODE_H = 54;
const GAP = 28;
/** 顶部留给自环弧和前向跳转弧 */
const TOP_PAD = 56;
/** 底部留给回退弧 */
const BOTTOM_PAD = 26;
const BACK_DEPTH = 26;
const BACK_STEP = 17;

/**
 * 视图排布（横向 / 纵向）。
 *
 * 横向是默认排布（节点从左到右）；纵向时节点竖排（从上到下），
 * 跳态前向弧挪到左侧，自环与回退弧挪到右侧，箭头方向随之调整。
 * 选择存 localStorage（网页与 DSH 插件各自独立保存）。
 */
type Orient = "row" | "column";
const LAYOUT_KEY = "qmclaw-scope-layout";
/** 纵向排布左侧留白（跳态前向弧）。 */
const LEFT_PAD = 46;
/** 纵向排布自环弧的横向凸出量（比回退弧浅，两类弧不打架）。 */
const SELF_BULGE = 26;
/** 纵向排布：起始纵坐标 / 节点纵向间距。 */
const COL_TOP = 30;
const VERT_GAP = 30;

/**
 * 可调整画布：拖拽平移 / 滚轮缩放 / 节点重排。
 * 视图变换统一走 SVG viewBox（`min-x min-y w/scale h/scale`），
 * 节点与边端点都从 geometry 的 left()/top() 覆盖钩子取坐标，
 * 因此拖动节点后相连边的端点会同步移动。
 */
const VIEW_KEY = "qmclaw-state-graph-view-v1";
const MIN_SCALE = 0.5;
const MAX_SCALE = 3;

type NodePos = Record<string, { x: number; y: number }>;
interface ViewState {
  scale: number;
  tx: number;
  ty: number;
  nodePos: NodePos;
}
const DEFAULT_VIEW: ViewState = { scale: 1, tx: 0, ty: 0, nodePos: {} };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const finite = (v: unknown): v is number =>
  typeof v === "number" && Number.isFinite(v);

/** 从 localStorage 读视图状态；数值做有限性 / clamp 校验，坏数据一律回默认。 */
function loadView(): ViewState {
  try {
    const raw = window.localStorage.getItem(VIEW_KEY);
    if (!raw) return { ...DEFAULT_VIEW, nodePos: {} };
    const v = JSON.parse(raw);
    if (!v || typeof v !== "object") return { ...DEFAULT_VIEW, nodePos: {} };
    const scale = finite(v.scale) ? clamp(v.scale, MIN_SCALE, MAX_SCALE) : 1;
    const tx = finite(v.tx) ? v.tx : 0;
    const ty = finite(v.ty) ? v.ty : 0;
    const nodePos: NodePos = {};
    if (v.nodePos && typeof v.nodePos === "object") {
      for (const [name, p] of Object.entries(v.nodePos as Record<string, unknown>)) {
        if (p && typeof p === "object") {
          const q = p as { x?: unknown; y?: unknown };
          if (finite(q.x) && finite(q.y)) nodePos[name] = { x: q.x, y: q.y };
        }
      }
    }
    return { scale, tx, ty, nodePos };
  } catch {
    return { ...DEFAULT_VIEW, nodePos: {} };
  }
}

const KIND_LABEL: Record<string, string> = {
  forward: "前向",
  self: "自环",
  back: "回退",
};

const KIND_COLOR: Record<string, string> = {
  forward: "var(--qm-border-strong)",
  self: "var(--qm-text-mute)",
  back: "var(--qm-err)",
};

const KIND_DASH: Record<string, string | undefined> = {
  forward: undefined,
  self: "4 3",
  back: "5 3",
};

function shortFn(fn?: string): string {
  if (!fn) return "";
  return fn.replace(/^sq\./, "");
}

function fmtTime(ts?: number | null): string {
  if (ts === null || ts === undefined) return "—";
  const ms = ts > 1e12 ? ts : ts * 1000;
  return new Date(ms).toLocaleString();
}

/** 「还剩多久」——只用来看个大概，真正判定在后端 GATE-TTL。 */
function fmtRemaining(expiresAt?: number | null): string {
  if (!expiresAt) return "永不过期";
  const ms = (expiresAt > 1e12 ? expiresAt : expiresAt * 1000) - Date.now();
  if (ms <= 0) return "已过期";
  const hours = Math.floor(ms / 3600000);
  if (hours >= 48) return `约 ${Math.floor(hours / 24)} 天`;
  if (hours >= 1) return `约 ${hours} 小时`;
  return `约 ${Math.max(1, Math.floor(ms / 60000))} 分钟`;
}

export default function QubitStateGraph({ table, state, qubitName, labels }: Props) {
  const states = table?.states ?? [];
  const descriptions = table?.descriptions ?? {};
  const allEdges = table?.edges ?? [];
  const stateTtl = table?.state_ttl ?? {};

  // 后端把派生结果放在 `state` 对象里（见 controlApi.ts 的 QubitState 注释）
  const detail = state?.state ?? null;
  const current = detail?.state ?? "";
  const currentIndex = useMemo(() => states.indexOf(current), [states, current]);

  /** 状态说明（短描述）——只在 hover 提示里用，不铺成长段落。 */
  const currentDescription = detail?.description ?? descriptions[current] ?? "";

  /** A(s)：当前态下允许的边（后端 edges_for 的直接输出，前端不推算）。 */
  const legalEdges = state?.edges ?? [];
  const legalIds = useMemo(
    () => new Set(legalEdges.map((edge) => edge.id)),
    [legalEdges]
  );

  const expired = state?.valid === false;
  const validityReason = state?.validity?.reason ?? "";

  // ── 视图排布：横向（默认）/ 纵向，选择记在 localStorage ──────────────
  const [orient, setOrient] = useState<Orient>("row");
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(LAYOUT_KEY);
      if (saved === "row" || saved === "column") setOrient(saved);
    } catch {
      /* localStorage 不可用时保持默认横向 */
    }
  }, []);

  const isRow = orient === "row";

  // ── 可调整画布：平移 / 缩放 / 节点重排 ─────────────────────────────────
  const [view, setView] = useState<ViewState>(DEFAULT_VIEW);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const viewRef = useRef<ViewState>(view);

  const switchOrient = useCallback((next: Orient) => {
    setOrient(next);
    try {
      window.localStorage.setItem(LAYOUT_KEY, next);
    } catch {
      /* 忽略写入失败 */
    }
    // 横 / 纵坐标系不同，切方向时清掉节点坐标覆盖，避免坐标系混用。
    const cleared = { ...viewRef.current, nodePos: {} };
    viewRef.current = cleared;
    setView(cleared);
    try {
      window.localStorage.setItem(VIEW_KEY, JSON.stringify(cleared));
    } catch {
      /* 忽略写入失败 */
    }
  }, []);
  // 拖拽会话：pan 记录起点；node 记录被拖节点名与原始坐标。
  const dragRef = useRef<
    | { kind: "pan"; startX: number; startY: number; tx: number; ty: number }
    | { kind: "node"; name: string; startX: number; startY: number; x: number; y: number }
    | null
  >(null);

  useEffect(() => {
    const loaded = loadView();
    viewRef.current = loaded;
    setView(loaded);
  }, []);

  const persistView = useCallback(() => {
    try {
      window.localStorage.setItem(VIEW_KEY, JSON.stringify(viewRef.current));
    } catch {
      /* localStorage 不可用时忽略写入失败 */
    }
  }, []);

  const applyView = useCallback(
    (next: ViewState) => {
      viewRef.current = next;
      setView(next);
    },
    []
  );

  /** 把屏幕坐标换算成 SVG 用户坐标（用于节点拖动 / 缩放锚点）。
   *  画布铺满后 SVG 尺寸与 viewBox 不再 1:1（且可能留边），必须用
   *  getScreenCTM 的逆矩阵求解，不能按 rect 像素直接除以 scale。 */
  const clientToUser = useCallback((clientX: number, clientY: number) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const ctm = svg.getScreenCTM();
    if (!ctm) return { x: 0, y: 0 };
    const pt = svg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const user = pt.matrixTransform(ctm.inverse());
    return { x: user.x, y: user.y };
  }, []);

  const zoomAt = useCallback(
    (factor: number, cx?: number, cy?: number) => {
      const v = viewRef.current;
      const nextScale = clamp(v.scale * factor, MIN_SCALE, MAX_SCALE);
      if (nextScale === v.scale) return;
      // 以视口内某点 (cx, cy) 为缩放锚：保持该点在 SVG 用户坐标下不变。
      // 画布铺满后 SVG 尺寸与 viewBox 不再 1:1（且可能留边），
      // 因此用 getScreenCTM 反解真实用户坐标，而非按像素 / scale 估算。
      const rect = svgRef.current?.getBoundingClientRect();
      if (!rect) return;
      const ax = cx ?? rect.left + rect.width / 2;
      const ay = cy ?? rect.top + rect.height / 2;
      const anchor = clientToUser(ax, ay);
      const ratio = v.scale / nextScale;
      const next: ViewState = {
        scale: nextScale,
        tx: anchor.x - (anchor.x - v.tx) * ratio,
        ty: anchor.y - (anchor.y - v.ty) * ratio,
        nodePos: v.nodePos,
      };
      applyView(next);
      persistView();
    },
    [applyView, clientToUser, persistView]
  );

  const resetView = useCallback(() => {
    applyView({ ...DEFAULT_VIEW, nodePos: {} });
    try {
      window.localStorage.removeItem(VIEW_KEY);
    } catch {
      /* 忽略清理失败 */
    }
  }, [applyView]);

  // React 的 onWheel 监听器带 passive 标记，preventDefault 不生效；这里改用
  // DOM 原生非 passive 监听，既阻止页面滚动也让缩放始终锚定鼠标位置。
  // React 的 onWheel 监听器带 passive 标记，preventDefault 不生效；这里改用
  // DOM 原生非 passive 监听。依赖 states.length：首次挂载时后端状态表尚未加载，
  // SVG 会被空态提前 return 跳过，此时 svgRef.current 为 null；状态表到达后
  // 必须重新绑定监听器。依赖数组长度固定为 2，避免 React 的 deps size 警告。
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const handler = (e: WheelEvent) => {
      e.preventDefault();
      zoomAt(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX, e.clientY);
    };
    el.addEventListener("wheel", handler, { passive: false });
    return () => el.removeEventListener("wheel", handler);
  }, [zoomAt, states.length]);

  const beginPan = useCallback(
    (e: React.PointerEvent<SVGSVGElement>) => {
      // 只从空白（SVG 根或 <g> 容器）按下开始平移；节点拖拽单独处理并 stopPropagation。
      if (!svgRef.current || e.button !== 0) return;
      const target = e.target as Element;
      if (target.closest("[data-node]")) return;
      const v = viewRef.current;
      dragRef.current = {
        kind: "pan",
        startX: e.clientX,
        startY: e.clientY,
        tx: v.tx,
        ty: v.ty,
      };
      svgRef.current.setPointerCapture(e.pointerId);
    },
    []
  );

  const beginNode = useCallback(
    (e: React.PointerEvent<SVGGElement>, name: string, x: number, y: number) => {
      if (e.button !== 0) return;
      e.stopPropagation();
      dragRef.current = {
        kind: "node",
        name,
        startX: e.clientX,
        startY: e.clientY,
        x,
        y,
      };
      svgRef.current?.setPointerCapture(e.pointerId);
    },
    []
  );

  const onPointerMove = useCallback(
    (e: React.PointerEvent<SVGSVGElement>) => {
      const d = dragRef.current;
      if (!d) return;
      const v = viewRef.current;
      if (d.kind === "pan") {
        const start = clientToUser(d.startX, d.startY);
        const now = clientToUser(e.clientX, e.clientY);
        const next: ViewState = {
          ...v,
          tx: d.tx + (start.x - now.x),
          ty: d.ty + (start.y - now.y),
        };
        applyView(next);
      } else {
        const start = clientToUser(d.startX, d.startY);
        const now = clientToUser(e.clientX, e.clientY);
        const next: ViewState = {
          ...v,
          nodePos: {
            ...v.nodePos,
            [d.name]: {
              x: d.x + (now.x - start.x),
              y: d.y + (now.y - start.y),
            },
          },
        };
        applyView(next);
      }
    },
    [applyView, clientToUser, view]
  );

  const endDrag = useCallback(
    (e: React.PointerEvent<SVGSVGElement>) => {
      if (!dragRef.current) return;
      dragRef.current = null;
      if (svgRef.current?.hasPointerCapture(e.pointerId)) {
        svgRef.current.releasePointerCapture(e.pointerId);
      }
      persistView();
    },
    [persistView]
  );

  const geometry = useMemo(() => {
    const index = (name?: string) => (name ? states.indexOf(name) : -1);

    const backEdges = allEdges.filter((edge) => edge.kind === "back");
    const backDepth = new Map<string, number>();
    backEdges.forEach((edge, i) => backDepth.set(edge.id, BACK_DEPTH + i * BACK_STEP));

    const maxBack =
      backEdges.length > 0 ? BACK_DEPTH + (backEdges.length - 1) * BACK_STEP : 0;

    // 节点坐标覆盖：left(i) / top(i) 是边与节点共用的唯一取坐标入口，
    // 因此拖动节点后所有相连边的端点会同步跟着走。
    const override = (i: number): { x: number; y: number } | undefined => {
      const name = states[i];
      const p = name ? view.nodePos[name] : undefined;
      return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? p : undefined;
    };

    let baseLeft: (i: number) => number;
    let baseTop: (i: number) => number;
    let w: number;
    let h: number;
    if (isRow) {
      baseLeft = (i: number) => i * (NODE_W + GAP);
      baseTop = () => TOP_PAD;
      w = Math.max(states.length * NODE_W + (states.length - 1) * GAP, 320);
      h = TOP_PAD + NODE_H + maxBack + BOTTOM_PAD;
    } else {
      // 纵向：节点竖排，左侧留给跳态前向弧，右侧留给自环 / 回退弧
      baseLeft = () => LEFT_PAD;
      baseTop = (i: number) => COL_TOP + i * (NODE_H + VERT_GAP);
      const rightNeed = Math.max(SELF_BULGE + 24, maxBack + 24);
      w = LEFT_PAD + NODE_W + rightNeed;
      h = COL_TOP + states.length * NODE_H + Math.max(0, states.length - 1) * VERT_GAP + 40;
    }
    const left = (i: number) => override(i)?.x ?? baseLeft(i);
    const top = (i: number) => override(i)?.y ?? baseTop(i);

    // 节点被拖出原画幅时扩展 viewBox 的逻辑尺寸，保证可见。
    for (let i = 0; i < states.length; i++) {
      const p = override(i);
      if (!p) continue;
      w = Math.max(w, p.x + NODE_W + 20);
      h = Math.max(h, p.y + NODE_H + 20);
      // 允许节点拖到负坐标，用平移分量把它们纳入可见范围。
      if (p.x < 0) w += -p.x;
      if (p.y < 0) h += -p.y;
    }
    return { index, left, top, backDepth, width: w, height: h };
  }, [allEdges, states, isRow, view.nodePos]);

  if (states.length === 0) {
    return (
      <div className="qm-empty">
        <span className="qm-empty-icon">
          <IconStateMachine size={30} />
        </span>
        <span className="qm-kicker">State table</span>
        状态机表尚未加载（后端 /api/quantum/qubit/state-table 未响应）
      </div>
    );
  }

  const { index, left, top, backDepth, width, height } = geometry;

  const edgeStroke = (edge: StateMachineEdge) => {
    const legal = legalIds.has(edge.id);
    if (legal && current) return "var(--qm-accent)";
    return KIND_COLOR[edge.kind ?? "forward"] ?? KIND_COLOR.forward;
  };

  const edgeOpacity = (edge: StateMachineEdge) => {
    if (!current) return 1;
    return legalIds.has(edge.id) ? 1 : 0.32;
  };

  const markerFor = (edge: StateMachineEdge) => {
    if (legalIds.has(edge.id) && current) return "url(#qm-edge-arrow-active)";
    if (edge.kind === "back") return "url(#qm-edge-arrow-back)";
    if (edge.kind === "self") return "url(#qm-edge-arrow-mute)";
    return "url(#qm-edge-arrow)";
  };

  /** 边上的小标签（自环 / 回退 / 跳跃前向才画，相邻前向不标）。 */
  const renderLabel = (text: string, lx: number, ly: number, fill: string) => (
    <text x={lx} y={ly} textAnchor="middle" fontSize={9} fill={fill}>
      {text}
    </text>
  );

  /** 纵向排布时标签靠右外侧（避免压到节点）。 */
  const renderLabelRight = (text: string, lx: number, ly: number, fill: string) => (
    <text x={lx} y={ly} textAnchor="start" fontSize={9} fill={fill}>
      {text}
    </text>
  );

  // 演练证据（BACKLOG O8）：数量 / 来源，全部来自后端，前端不推断
  const drillCount = state?.drill_evidence?.count ?? 0;
  const drillKeys = state?.drill_evidence?.keys ?? [];
  const drillSources = Array.from(
    new Set(
      Object.values(state?.drill_evidence?.entries ?? {})
        .map((e) => e?.source ?? "manual")
        .filter((s): s is string => !!s)
    )
  );

  return (
    <div
      className="qm-state-graph"
      style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}
    >
      {/* 时效横幅：过期是 GATE-TTL 会拦动作的唯一信号，放最上面 */}
      {state && (
        <div
          style={{
            display: "flex",
            gap: "0.5rem",
            alignItems: "center",
            flexWrap: "wrap",
            padding: "0.4rem 0.6rem",
            borderRadius: "0.4rem",
            fontSize: "0.78rem",
            background: expired ? "var(--qm-err-soft)" : "var(--qm-ok-soft)",
            border: `1px solid ${expired ? "var(--qm-err)" : "var(--qm-ok)"}`,
            color: expired ? "var(--qm-err)" : "var(--qm-ok)",
          }}
        >
          <strong>{expired ? "状态已过期" : "状态有效"}</strong>
          <span style={{ color: "var(--qm-text-dim)" }}>
            有效期至 {fmtTime(state.expires_at)}（{fmtRemaining(state.expires_at)}）
          </span>
          {expired && (
            <span style={{ color: "var(--qm-err)" }}>
              GATE-TTL 会拦截动作：先重判状态再下发
              {validityReason ? ` · ${validityReason}` : ""}
            </span>
          )}
          {drillCount > 0 && (
            <span
              title={`演练证据（非实测）：${drillKeys.join("、")}${
                drillSources.length ? `\n来源：${drillSources.join("、")}` : ""
              }\n真实台账证据优先；这些只在 data/state_ledger/evidence.json 里，可用 /qubit/evidence/reset 清空。`}
              style={{
                padding: "0 0.4rem",
                borderRadius: "0.3rem",
                fontSize: "0.7rem",
                color: "var(--qm-warn)",
                border: "1px solid var(--qm-warn)",
                background: "transparent",
                cursor: "help",
              }}
            >
              演练证据 {drillCount} 条（{drillSources[0] ?? "manual"}）
            </span>
          )}
        </div>
      )}

      {/* 最小标识：比特名 · 当前态（当前态的说明放在 hover 提示里）+ 排布切换 */}
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          gap: "0.35rem",
          fontSize: "0.82rem",
          flexWrap: "wrap",
        }}
      >
        <span style={{ color: "var(--qm-text)", fontWeight: 600 }}>{qubitName}</span>
        <span style={{ color: "var(--qm-text-mute)" }}>·</span>
        <span
          title={currentDescription}
          style={{ color: "var(--qm-accent)", fontWeight: 600 }}
        >
          {current || "—"}
        </span>
        <span style={{ flex: 1 }} />
        <span
          className="qm-orient-switch qm-graph-zoom-switch"
          role="group"
          aria-label="画布缩放"
        >
          <button
            type="button"
            className="qm-orient-btn qm-graph-zoom-btn"
            aria-label="缩小"
            title="缩小"
            onClick={() => zoomAt(1 / 1.2)}
          >
            −
          </button>
          <span className="qm-graph-zoom-value" data-testid="zoom-value">
            {Math.round(view.scale * 100)}%
          </span>
          <button
            type="button"
            className="qm-orient-btn qm-graph-zoom-btn"
            aria-label="放大"
            title="放大"
            onClick={() => zoomAt(1.2)}
          >
            ＋
          </button>
          <button
            type="button"
            className="qm-orient-btn qm-graph-zoom-btn"
            aria-label="重置画布"
            title="重置画布（清除平移 / 缩放 / 节点位置）"
            onClick={resetView}
          >
            ↺
          </button>
        </span>
        <span
          className="qm-orient-switch"
          role="group"
          aria-label="状态图排布"
          data-orient={orient}
        >
          <button
            type="button"
            className={`qm-orient-btn${isRow ? " is-active" : ""}`}
            aria-pressed={isRow}
            onClick={() => switchOrient("row")}
            title="横向排布：状态从左到右"
          >
            横向
          </button>
          <button
            type="button"
            className={`qm-orient-btn${!isRow ? " is-active" : ""}`}
            aria-pressed={!isRow}
            onClick={() => switchOrient("column")}
            title="纵向排布：状态从上到下"
          >
            纵向
          </button>
        </span>
      </div>

      <div
        className="qm-graph-canvas"
        data-testid="state-graph-canvas"
        style={{ overflowX: "auto", paddingBottom: "0.25rem" }}
      >
        <svg
          ref={svgRef}
          viewBox={`${view.tx} ${view.ty} ${width / view.scale} ${height / view.scale}`}
          role="img"
          aria-label="测控状态转移图（含前向 / 自环 / 回退三类边）"
          style={{ display: "block", touchAction: "none", cursor: "grab" }}
          data-orient={orient}
          onPointerDown={beginPan}
          onPointerMove={onPointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
        >
          <defs>
            {[
              ["qm-edge-arrow", "var(--qm-border-strong)"],
              ["qm-edge-arrow-active", "var(--qm-accent)"],
              ["qm-edge-arrow-mute", "var(--qm-text-mute)"],
              ["qm-edge-arrow-back", "var(--qm-err)"],
            ].map(([id, fill]) => (
              <marker
                key={id}
                id={id}
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 0 L 10 5 L 0 10 z" fill={fill} />
              </marker>
            ))}
          </defs>

          {/* ① 回退边：横向在节点下方、纵向在节点右侧弯弧，跨多态时深度递增避免重叠 */}
          {allEdges
            .filter((edge) => edge.kind === "back")
            .map((edge) => {
              const fi = index(edge.from);
              const ti = index(edge.to);
              if (fi < 0 || ti < 0) return null;
              const depth = backDepth.get(edge.id) ?? BACK_DEPTH;
              const stroke = edgeStroke(edge);
              const bold = legalIds.has(edge.id) && current;
              if (isRow) {
                const sx = left(fi) + NODE_W / 2;
                const tx = left(ti) + NODE_W / 2;
                const baseY = top(fi) + NODE_H;
                const cx = (sx + tx) / 2;
                return (
                  <g key={edge.id} opacity={edgeOpacity(edge)}>
                    <title>
                      {`${edge.id}｜${edge.kind}｜${shortFn(edge.action?.fn)}${
                        edge.note ? `｜${edge.note}` : ""
                      }`}
                    </title>
                    <path
                      d={`M ${sx} ${baseY} Q ${cx} ${baseY + depth * 2} ${tx} ${baseY + 2}`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={bold ? 2.2 : 1.3}
                      strokeDasharray={KIND_DASH.back}
                      markerEnd={markerFor(edge)}
                    />
                    {renderLabel(
                      shortFn(edge.action?.fn),
                      cx,
                      baseY + depth + 12,
                      bold ? "var(--qm-accent)" : "var(--qm-err)"
                    )}
                  </g>
                );
              }
              // 纵向：右侧外弧，从下方节点右侧回到上方节点右侧
              const sx = left(fi) + NODE_W;
              const tx = left(ti) + NODE_W;
              const sy = top(fi) + NODE_H / 2;
              const ty = top(ti) + NODE_H / 2;
              const cy = (sy + ty) / 2;
              return (
                <g key={edge.id} opacity={edgeOpacity(edge)}>
                  <title>
                    {`${edge.id}｜${edge.kind}｜${shortFn(edge.action?.fn)}${
                      edge.note ? `｜${edge.note}` : ""
                    }`}
                  </title>
                  <path
                    d={`M ${sx} ${sy} Q ${sx + depth * 2} ${cy} ${tx} ${ty}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={bold ? 2.2 : 1.3}
                    strokeDasharray={KIND_DASH.back}
                    markerEnd={markerFor(edge)}
                  />
                  {renderLabelRight(
                    shortFn(edge.action?.fn),
                    sx + depth + 6,
                    cy + 3,
                    bold ? "var(--qm-accent)" : "var(--qm-err)"
                  )}
                </g>
              );
            })}

          {/* ② 前向边：相邻两态画直线，跳态画弧线（横向走上方、纵向走左侧） */}
          {allEdges
            .filter((edge) => (edge.kind ?? "forward") === "forward")
            .map((edge) => {
              const fi = index(edge.from);
              const ti = index(edge.to);
              if (fi < 0 || ti < 0) return null;
              const legal = legalIds.has(edge.id) && !!current;
              const stroke = edgeStroke(edge);
              const width2 = legal ? 2.4 : 1.4;
              const opacity = edgeOpacity(edge);
              if (ti === fi + 1) {
                if (isRow) {
                  const x1 = left(fi) + NODE_W;
                  const x2 = left(ti);
                  const midY = top(fi) + NODE_H / 2;
                  return (
                    <g key={edge.id} opacity={opacity}>
                      <title>{`${edge.id}｜forward｜${shortFn(edge.action?.fn)}`}</title>
                      <line
                        x1={x1}
                        y1={midY}
                        x2={x2 - 4}
                        y2={midY}
                        stroke={stroke}
                        strokeWidth={width2}
                        markerEnd={markerFor(edge)}
                      />
                    </g>
                  );
                }
                const cx = left(fi) + NODE_W / 2;
                const y1 = top(fi) + NODE_H;
                const y2 = top(ti) - 4;
                return (
                  <g key={edge.id} opacity={opacity}>
                    <title>{`${edge.id}｜forward｜${shortFn(edge.action?.fn)}`}</title>
                    <line
                      x1={cx}
                      y1={y1}
                      x2={cx}
                      y2={y2}
                      stroke={stroke}
                      strokeWidth={width2}
                      markerEnd={markerFor(edge)}
                    />
                  </g>
                );
              }
              // 跳态前向（如 unknown → 后面某态）
              if (isRow) {
                const sx = left(fi) + NODE_W / 2;
                const tx = left(ti) + NODE_W / 2;
                const cx = (sx + tx) / 2;
                const cy = top(fi) - 30;
                return (
                  <g key={edge.id} opacity={opacity}>
                    <title>{`${edge.id}｜forward｜${shortFn(edge.action?.fn)}`}</title>
                    <path
                      d={`M ${sx} ${top(fi)} Q ${cx} ${cy} ${tx} ${top(fi) - 4}`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={width2}
                      markerEnd={markerFor(edge)}
                    />
                    {renderLabel(shortFn(edge.action?.fn), cx, cy + 2, stroke)}
                  </g>
                );
              }
              // 纵向：跳态弧走左侧
              const sx = left(fi);
              const tx = left(ti);
              const sy = top(fi) + NODE_H / 2;
              const ty = top(ti) + NODE_H / 2;
              const cy = (sy + ty) / 2;
              const bulge = 30;
              return (
                <g key={edge.id} opacity={opacity}>
                  <title>{`${edge.id}｜forward｜${shortFn(edge.action?.fn)}`}</title>
                  <path
                    d={`M ${sx} ${sy} Q ${sx - bulge} ${cy} ${tx} ${ty}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={width2}
                    markerEnd={markerFor(edge)}
                  />
                  {renderLabelRight(
                    shortFn(edge.action?.fn),
                    sx - bulge - 4,
                    cy + 3,
                    stroke
                  )}
                </g>
              );
            })}

          {/* ③ 自环：横向在节点上方、纵向在节点右侧，灰虚线 */}
          {allEdges
            .filter((edge) => edge.kind === "self")
            .map((edge) => {
              const fi = index(edge.from);
              if (fi < 0) return null;
              const legal = legalIds.has(edge.id) && !!current;
              const stroke = legal ? "var(--qm-accent)" : KIND_COLOR.self;
              if (isRow) {
                const sx = left(fi) + NODE_W * 0.3;
                const tx = left(fi) + NODE_W * 0.7;
                const cy = top(fi) - 34;
                return (
                  <g key={edge.id} opacity={edgeOpacity(edge)}>
                    <title>
                      {`${edge.id}｜self｜${shortFn(edge.action?.fn)}${
                        edge.max_attempts ? `｜最多 ${edge.max_attempts} 次` : ""
                      }${edge.note ? `｜${edge.note}` : ""}`}
                    </title>
                    <path
                      d={`M ${sx} ${top(fi) - 2} Q ${left(fi) + NODE_W / 2} ${cy} ${tx} ${top(fi) - 2}`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={legal ? 2.2 : 1.2}
                      strokeDasharray={KIND_DASH.self}
                      markerEnd={markerFor(edge)}
                    />
                    {renderLabel(
                      shortFn(edge.action?.fn),
                      left(fi) + NODE_W / 2,
                      cy - 2,
                      legal ? "var(--qm-accent)" : KIND_COLOR.self
                    )}
                  </g>
                );
              }
              // 纵向：自环弧凸向右侧
              const sx = left(fi) + NODE_W;
              const cy = top(fi) + NODE_H / 2;
              return (
                <g key={edge.id} opacity={edgeOpacity(edge)}>
                  <title>
                    {`${edge.id}｜self｜${shortFn(edge.action?.fn)}${
                      edge.max_attempts ? `｜最多 ${edge.max_attempts} 次` : ""
                    }${edge.note ? `｜${edge.note}` : ""}`}
                  </title>
                  <path
                    d={`M ${sx} ${cy - NODE_H * 0.22} Q ${sx + SELF_BULGE} ${cy} ${sx} ${cy + NODE_H * 0.22}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={legal ? 2.2 : 1.2}
                    strokeDasharray={KIND_DASH.self}
                    markerEnd={markerFor(edge)}
                  />
                  {renderLabelRight(
                    shortFn(edge.action?.fn),
                    sx + SELF_BULGE + 4,
                    cy + 3,
                    legal ? "var(--qm-accent)" : KIND_COLOR.self
                  )}
                </g>
              );
            })}

          {/* ④ 状态节点 */}
          {states.map((s, i) => {
            const nodeX = left(i);
            const nodeY = top(i);
            const isCurrent = s === current;
            const reached = currentIndex >= 0 && i < currentIndex;
            const fill = isCurrent
              ? "var(--qm-accent-soft)"
              : reached
                ? "var(--qm-panel-2)"
                : "var(--qm-panel)";
            const stroke = isCurrent
              ? "var(--qm-accent)"
              : reached
                ? "var(--qm-border-strong)"
                : "var(--qm-border)";
            const opacity = currentIndex >= 0 && i > currentIndex ? 0.45 : 1;
            const ttl = stateTtl[s];
            return (
              <g
                key={s}
                opacity={opacity}
                data-node={s}
                data-node-name={s}
                style={{ cursor: "move" }}
                onPointerDown={(e) => beginNode(e, s, nodeX, nodeY)}
              >
                <title>{`${s}｜${descriptions[s] ?? ""}${
                  ttl ? `｜有效期 ${Math.round(ttl / 3600)} 小时` : "｜永不过期"
                }`}</title>
                <rect
                  x={nodeX}
                  y={nodeY}
                  width={NODE_W}
                  height={NODE_H}
                  rx={2}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={isCurrent ? 2 : 1}
                  strokeDasharray={reached || isCurrent ? undefined : "4 3"}
                />
                <text
                  x={nodeX + NODE_W / 2}
                  y={nodeY + NODE_H / 2 - 4}
                  textAnchor="middle"
                  fontSize={isCurrent ? 12 : 11}
                  fontWeight={isCurrent ? 700 : 500}
                  fill={isCurrent ? "var(--qm-accent)" : "var(--qm-text)"}
                >
                  {labels?.[s] ?? s}
                </text>
                <text
                  x={nodeX + NODE_W / 2}
                  y={nodeY + NODE_H / 2 + 13}
                  textAnchor="middle"
                  fontSize={9}
                  fill="var(--qm-text-mute)"
                >
                  {isCurrent ? "当前状态" : reached ? "已达成" : "未达到"}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* 图例：三类边的线型说明（短） */}
      <div
        style={{
          display: "flex",
          gap: "0.9rem",
          flexWrap: "wrap",
          fontSize: "0.76rem",
          color: "var(--qm-text-dim)",
        }}
      >
        {(["forward", "self", "back"] as const).map((kind) => (
          <span
            key={kind}
            style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem" }}
          >
            <svg width={26} height={8} aria-hidden="true">
              <line
                x1={0}
                y1={4}
                x2={24}
                y2={4}
                stroke={KIND_COLOR[kind]}
                strokeWidth={kind === "forward" ? 2 : 1.6}
                strokeDasharray={KIND_DASH[kind]}
              />
            </svg>
            {KIND_LABEL[kind]}
            <span style={{ color: "var(--qm-text-mute)" }}>
              {allEdges.filter((e) => (e.kind ?? "forward") === kind).length} 条
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
