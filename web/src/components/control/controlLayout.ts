"use client";

/**
 * /control 控制台卡片的可配置布局模型。
 *
 * 只存在浏览器 localStorage，不走后端：换浏览器/清缓存就回到默认布局。
 * 卡片本身由 ControlDashboard 注册（id → 标题 + 内容），这里只管"放哪儿、多大、显示不显示"。
 */

export type ControlCardId = "stateGraph" | "qwfFlow" | "liveExperiment";

export interface ControlCardMeta {
  id: ControlCardId;
  /** 卡片标题（也出现在"隐藏的卡片"胶囊里） */
  title: string;
  /** 编辑模式下的短名 */
  short: string;
  /** 卡片头部的两位编号（瑞士风的网格坐标感） */
  index: string;
  /** 卡片头部的小标题（英文大写标签，作为标题之上的一层） */
  kicker: string;
  /** 缩放下限（栅格单位） */
  minW: number;
  minH: number;
}

/**
 * /control 只保留三张卡（用户 2026-12-07 定稿）：
 *   ① 测控状态转移图（跟随运行中的比特）
 *   ② QWF 流程图 + 近期作业（点某条运行看那次 run 的流程/源码）
 *   ③ 本次运行图 + 当前运行的实验进度条
 * 微服务管理 / 比特寄存器 / 历史证据 / 测控栈 全部收进顶栏图标按钮的浮层。
 */
export const CONTROL_CARDS: ControlCardMeta[] = [
  {
    id: "stateGraph",
    title: "测控状态转移图",
    short: "状态转移图",
    index: "01",
    kicker: "State Machine",
    minW: 3,
    minH: 6,
  },
  {
    id: "qwfFlow",
    title: "QWF 流程图 · 近期作业",
    short: "QWF 流程",
    index: "02",
    kicker: "QWF Flow & Runs",
    minW: 3,
    minH: 8,
  },
  {
    id: "liveExperiment",
    title: "本次运行图 · 进度",
    short: "本次运行",
    index: "03",
    kicker: "Live Run",
    minW: 4,
    minH: 8,
  },
];

export const CONTROL_CARD_IDS: ControlCardId[] = CONTROL_CARDS.map((c) => c.id);

/** 断点（沿用 react-grid-layout 的约定：取比当前宽度小的最大断点）。 */
export const CONTROL_BREAKPOINTS = { lg: 1200, md: 900, sm: 640, xs: 0 } as const;
export type ControlBreakpoint = keyof typeof CONTROL_BREAKPOINTS;
export const CONTROL_BREAKPOINT_KEYS: ControlBreakpoint[] = ["lg", "md", "sm", "xs"];

export const CONTROL_COLS: Record<ControlBreakpoint, number> = {
  lg: 12,
  md: 12,
  sm: 6,
  xs: 4,
};

/** 栅格行高与间距（像素）。卡片高度 = h * (rowHeight + marginY) - marginY。 */
export const GRID_ROW_HEIGHT = 28;
export const GRID_MARGIN: [number, number] = [10, 10];

export interface ControlLayoutItem {
  i: ControlCardId;
  x: number;
  y: number;
  w: number;
  h: number;
}

export type ControlLayouts = Record<ControlBreakpoint, ControlLayoutItem[]>;

export interface ControlLayoutState {
  version: 1;
  layouts: ControlLayouts;
  /** 被隐藏的卡片：位置仍保留在 layouts 里，重新显示时回到原处 */
  hidden: ControlCardId[];
}

export const DEFAULT_LAYOUTS: ControlLayouts = {
  lg: [
    { i: "stateGraph", x: 0, y: 0, w: 7, h: 16 },
    { i: "qwfFlow", x: 7, y: 0, w: 5, h: 16 },
    { i: "liveExperiment", x: 0, y: 16, w: 12, h: 14 },
  ],
  md: [
    { i: "stateGraph", x: 0, y: 0, w: 7, h: 16 },
    { i: "qwfFlow", x: 7, y: 0, w: 5, h: 16 },
    { i: "liveExperiment", x: 0, y: 16, w: 12, h: 14 },
  ],
  sm: [
    { i: "stateGraph", x: 0, y: 0, w: 6, h: 16 },
    { i: "qwfFlow", x: 0, y: 16, w: 6, h: 16 },
    { i: "liveExperiment", x: 0, y: 32, w: 6, h: 14 },
  ],
  xs: [
    { i: "stateGraph", x: 0, y: 0, w: 4, h: 16 },
    { i: "qwfFlow", x: 0, y: 16, w: 4, h: 16 },
    { i: "liveExperiment", x: 0, y: 32, w: 4, h: 16 },
  ],
};

/** 存 v2：卡片集合从 9 张收敛到 3 张，旧存档的位置信息已经无意义。 */
const STORAGE_KEY = "qmclaw.control.layout.v2";

function cloneLayouts(src: ControlLayouts): ControlLayouts {
  const out = {} as ControlLayouts;
  for (const bp of CONTROL_BREAKPOINT_KEYS) {
    out[bp] = src[bp].map((it) => ({ ...it }));
  }
  return out;
}

export function defaultLayoutState(): ControlLayoutState {
  return { version: 1, layouts: cloneLayouts(DEFAULT_LAYOUTS), hidden: [] };
}

function clampItem(item: ControlLayoutItem, cols: number): ControlLayoutItem {
  const meta = CONTROL_CARDS.find((c) => c.id === item.i);
  const minW = meta?.minW ?? 2;
  const minH = meta?.minH ?? 2;
  const w = Math.min(cols, Math.max(minW, Math.round(item.w)));
  const h = Math.max(minH, Math.round(item.h));
  const x = Math.min(Math.max(0, Math.round(item.x)), Math.max(0, cols - w));
  const y = Math.max(0, Math.round(item.y));
  return { i: item.i, x, y, w, h };
}

/**
 * 把本地存档与当前卡片集合对齐：
 * - 存档里已不存在的卡片 → 丢弃
 * - 新加的卡片（存档里没有）→ 追加到该断点最下方
 * - 尺寸/坐标越界 → 夹回合法范围
 */
export function normalizeLayoutState(input: Partial<ControlLayoutState> | null | undefined): ControlLayoutState {
  const base = defaultLayoutState();
  if (!input || typeof input !== "object") return base;

  const layouts = {} as ControlLayouts;
  for (const bp of CONTROL_BREAKPOINT_KEYS) {
    const cols = CONTROL_COLS[bp];
    const stored = Array.isArray(input.layouts?.[bp]) ? input.layouts![bp]! : [];
    // 这个断点没有存档（第一次用、或旧版本没存过）→ 直接用默认布局
    if (stored.length === 0) {
      layouts[bp] = base.layouts[bp].map((it) => clampItem(it, cols));
      continue;
    }
    const byId = new Map<ControlCardId, ControlLayoutItem>();
    for (const raw of stored) {
      if (!raw || !CONTROL_CARD_IDS.includes(raw.i)) continue;
      byId.set(raw.i, clampItem(raw, cols));
    }
    // 缺失的卡片：按默认布局补到下方，避免重叠
    let cursor = byId.size
      ? Math.max(...Array.from(byId.values()).map((it) => it.y + it.h))
      : 0;
    for (const id of CONTROL_CARD_IDS) {
      if (byId.has(id)) continue;
      const fallback = base.layouts[bp].find((it) => it.i === id)!;
      byId.set(id, clampItem({ ...fallback, y: cursor }, cols));
      cursor += fallback.h;
    }
    layouts[bp] = CONTROL_CARD_IDS.map((id) => byId.get(id)!);
  }

  const hidden = Array.isArray(input.hidden)
    ? input.hidden.filter((id): id is ControlCardId => CONTROL_CARD_IDS.includes(id))
    : [];
  return { version: 1, layouts, hidden: Array.from(new Set(hidden)) };
}

export function loadLayoutState(): ControlLayoutState {
  if (typeof window === "undefined") return defaultLayoutState();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaultLayoutState();
    return normalizeLayoutState(JSON.parse(raw) as Partial<ControlLayoutState>);
  } catch {
    // 坏数据（手改、旧版本）直接回到默认布局，不阻塞页面
    return defaultLayoutState();
  }
}

export function saveLayoutState(state: ControlLayoutState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // 存储被禁用/写满：布局只在本次会话生效
  }
}

export function layoutIsDefault(state: ControlLayoutState): boolean {  if (state.hidden.length > 0) return false;
  return CONTROL_BREAKPOINT_KEYS.every((bp) => {
    const cur = state.layouts[bp];
    const def = DEFAULT_LAYOUTS[bp];
    if (cur.length !== def.length) return false;
    return def.every((d) => {
      const c = cur.find((it) => it.i === d.i);
      return !!c && c.x === d.x && c.y === d.y && c.w === d.w && c.h === d.h;
    });
  });
}

/** 栅格条目（与 react-grid-layout 的 Layout 取交集，够用即可）。 */
export interface ControlGridItem {
  i: string;
  x: number;
  y: number;
  w: number;
  h: number;
  minW?: number;
  minH?: number;
}

/** 两个条目在竖直方向是否重叠（同一行带才算邻居）。 */
function overlapsVertically(a: ControlGridItem, b: ControlGridItem): boolean {
  return a.y < b.y + b.h && b.y < a.y + a.h;
}

/**
 * 找「公共边另一侧」的邻居卡 —— 必须是**紧贴**的那张（不相邻就不算公共边）：
 * - east：左边界正好贴住 ref 的右边界
 * - west：右边界正好贴住 ref 的左边界
 * 竖直方向也必须重叠（同一行带）。
 */
function findNeighbor(
  items: ControlGridItem[],
  ref: ControlGridItem,
  side: "east" | "west"
): ControlGridItem | undefined {
  const candidates = items.filter((it) => {
    if (it.i === ref.i) return false;
    if (!overlapsVertically(it, ref)) return false;
    if (side === "east") return Math.abs(it.x - (ref.x + ref.w)) <= 0.5;
    return Math.abs(it.x + it.w - ref.x) <= 0.5;
  });
  if (candidates.length === 0) return undefined;
  candidates.sort((a, b) => a.y - b.y);
  return candidates[0];
}

function minWidthOf(item: ControlGridItem): number {
  return item.minW ?? 2;
}

/** resize 手柄的方向（react-resizable 的 axis 命名）。 */
export type ControlResizeAxis = "e" | "w" | "se" | "sw" | "ne" | "nw" | "n" | "s";

/** 只有左右两边的手柄算「公共边」；角落手柄（se/sw/ne/nw）只改自己那张卡。 */
function isSharedEdgeAxis(axis: ControlResizeAxis | null): axis is "e" | "w" {
  return axis === "e" || axis === "w";
}

/** 从 DOM 事件里认出拖的是哪个 resize 手柄（react-resizable 的类名）。 */
export function resizeAxisFromTarget(target: EventTarget | null): ControlResizeAxis | null {
  const el = target as HTMLElement | null;
  const cls = typeof el?.className === "string" ? el.className : "";
  const m = /react-resizable-handle-(nw|ne|sw|se|n|s|e|w)\b/.exec(cls);
  return (m ? (m[1] as ControlResizeAxis) : null);
}

/**
 * 布局缩放的两条语义（用户 2026-12-08 定稿）：
 *
 * ① 拖两张相邻卡片的**公共边**（左右边手柄 e / w）→ 两侧同时反向缩放：
 *    一侧变宽、另一侧等量变窄，外侧边界都不动（像拖分隔条）。
 * ② 拖某张卡片**自己的边角**（se / sw 等角手柄）→ 只改这一张，旁边卡片纹丝不动。
 *
 * react-grid-layout 默认只改被拖的那张卡，且会顺手压缩/顶开邻居；
 * 这里以 resize 前的快照为准重建布局：只有被拖卡（以及公共边语义下的那一张邻居）会变，
 * 其它卡片一律回到快照位置，避免互相干扰导致布局自己乱跳。
 *
 * 纯函数：输入 resize 前的快照、resize 后的布局、栅格列数与手柄方向，输出修正后的布局。
 */
export function applyInverseResize(
  prev: ControlGridItem[],
  next: ControlGridItem[],
  cols: number,
  axis: ControlResizeAxis | null = null,
  draggedId?: string | null
): ControlGridItem[] {
  const prevById = new Map(prev.map((p) => [p.i, p]));

  // 找出这一次真正被拖的那张卡。
  // 优先用 RGL 回调里给出的被拖条目（oldItem/newItem）——因为拖 w 手柄时
  // RGL 会用 moveElement 把西侧邻居顶到下一行，邻居也跟着"变了"，
  // 靠 diff 猜会把邻居误认成被拖的那张。
  const draggedItem = draggedId
    ? next.find((it) => it.i === draggedId) ?? null
    : next.find((it) => {
        const before = prevById.get(it.i);
        if (!before) return false;
        return before.w !== it.w || before.h !== it.h || before.x !== it.x || before.y !== it.y;
      });
  if (!draggedItem) return next;
  const draggedBefore = prevById.get(draggedItem.i);
  if (!draggedBefore) return next;

  // 以快照为底板：其它卡片一律回到原处（不让 RGL 的压缩/顶开留下副作用）
  const out = prev.map((it) => ({ ...it }));
  const dragged = out.find((it) => it.i === draggedItem.i)!;
  dragged.w = draggedItem.w;
  dragged.h = draggedItem.h;
  dragged.x = draggedItem.x;
  dragged.y = draggedItem.y;

  // ② 角手柄：只改这一张的**尺寸**（邻居的宽高一律不变）。
  //    位置让 RGL 自己重排（它会把被挤到的卡往下挪），这样拖角不会出现叠在一起。
  if (!isSharedEdgeAxis(axis)) {
    const outNext = next.map((it) => ({ ...it }));
    const d = outNext.find((it) => it.i === draggedItem.i);
    if (d) {
      const maxW = cols - d.x;
      d.w = Math.max(minWidthOf(draggedBefore), Math.min(d.w, maxW));
      d.h = Math.max(draggedBefore.minH ?? 2, d.h);
    }
    // 别人的尺寸回到快照：角拖动不改变邻居大小
    for (const it of outNext) {
      if (it.i === draggedItem.i) continue;
      const before = prevById.get(it.i);
      if (!before) continue;
      it.w = before.w;
      it.h = before.h;
    }
    return outNext;
  }

  const draggedMinW = minWidthOf(draggedBefore);

  if (axis === "e") {
    // ① 右边界（公共边）被拖 → 东邻的左边界跟着走，右边界不动（外侧不动）
    const east = findNeighbor(prev, draggedBefore, "east");
    if (!east) return out;
    const eastRight = east.x + east.w;
    const eastMinW = minWidthOf(east);
    // 东邻不能被压到 minW 以下：先把被拖卡的宽度夹回来
    dragged.w = Math.min(dragged.w, Math.max(draggedMinW, eastRight - eastMinW - dragged.x));
    const eastOut = out.find((it) => it.i === east.i)!;
    eastOut.x = dragged.x + dragged.w;
    eastOut.w = Math.max(eastMinW, eastRight - eastOut.x);
    return out;
  }

  // axis === "w"：左边界（公共边）被拖 → 西邻的右边界跟着走，西邻左边界不动
  const west = findNeighbor(prev, draggedBefore, "west");
  if (!west) return out;
  const westMinW = minWidthOf(west);
  const westOut = out.find((it) => it.i === west.i)!;
  // 右边界保持不动（RGL 对 w 手柄的约束就是右边界固定）
  const draggedRight = draggedBefore.x + draggedBefore.w;
  // 左边界可移动范围：西邻不能窄于 minW，被拖卡也不能窄于 minW
  const minX = westOut.x + westMinW;
  const maxX = draggedRight - draggedMinW;
  const x = Math.min(Math.max(dragged.x, minX), maxX);
  dragged.x = x;
  dragged.w = Math.max(draggedMinW, draggedRight - x);
  westOut.w = Math.max(westMinW, x - westOut.x);
  return out;
}

/**
 * 把 react-grid-layout 回调里的布局并回存档（纯函数，方便单独验证）。
 *
 * - 只看可见卡片：栅格里没有隐藏卡片，它们的位置从 prev 原样搬过来
 * - 没有任何实际变化时返回同一个对象引用，避免多一次落盘与重渲染
 */
export function mergeGridLayouts(
  prev: ControlLayoutState,
  allLayouts: Partial<Record<string, ControlLayoutItem[]>>
): ControlLayoutState {
  let changed = false;
  const nextLayouts = {} as ControlLayouts;

  for (const bp of CONTROL_BREAKPOINT_KEYS) {
    const visible = (allLayouts?.[bp] ?? [])
      .filter((it) => it && CONTROL_CARD_IDS.includes(it.i))
      .map((it) => ({ i: it.i, x: it.x, y: it.y, w: it.w, h: it.h }));
    // 回调里没给这个断点（或被隐藏）时，保留原样
    const hiddenItems = prev.layouts[bp].filter((it) => prev.hidden.includes(it.i));
    const fromGrid = visible.length > 0 ? visible : prev.layouts[bp].filter((it) => !prev.hidden.includes(it.i));
    const merged = [...fromGrid, ...hiddenItems];
    nextLayouts[bp] = merged;

    const before = prev.layouts[bp];
    if (
      before.length !== merged.length ||
      merged.some((it) => {
        const old = before.find((b) => b.i === it.i);
        return !old || old.x !== it.x || old.y !== it.y || old.w !== it.w || old.h !== it.h;
      })
    ) {
      changed = true;
    }
  }

  return changed ? { ...prev, layouts: nextLayouts } : prev;
}
