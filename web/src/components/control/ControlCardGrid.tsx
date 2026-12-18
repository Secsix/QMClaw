"use client";

import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import { Responsive, WidthProvider, type Layout, type Layouts } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";

import "./control-grid.css";
import "./control-swiss.css";

import ControlCardFrame from "./ControlCardFrame";
import { IconLiveLab, IconQwfFlow, IconRunHistory, IconStateMachine } from "./icons/ControlIcons";
import {
  CONTROL_BREAKPOINTS,
  CONTROL_BREAKPOINT_KEYS,
  CONTROL_CARDS,
  CONTROL_COLS,
  GRID_MARGIN,
  GRID_ROW_HEIGHT,
  applyInverseResize,
  resizeAxisFromTarget,
  type ControlBreakpoint,
  type ControlCardId,
  type ControlGridItem,
  type ControlResizeAxis,
} from "./controlLayout";
import type { ControlLayoutApi } from "./useControlLayout";

const ResponsiveGrid = WidthProvider(Responsive);

export interface ControlCardContent {
  id: ControlCardId;
  subtitle?: ReactNode;
  right?: ReactNode;
  body: ReactNode;
}

interface Props {
  layout: ControlLayoutApi;
  /** 4 张卡片的内容（顺序无关，按 id 对应布局） */
  cards: ControlCardContent[];
}

const META = new Map(CONTROL_CARDS.map((c) => [c.id, c]));

/** 卡片 → 图标（与图标卡片组同一套几何语言） */
const CARD_ICONS: Record<ControlCardId, ReactNode> = {
  stateGraph: <IconStateMachine size={22} />,
  qwfFlow: <IconQwfFlow size={22} />,
  liveExperiment: <IconLiveLab size={22} />,
};

/**
 * /control 的可配置栅格。
 *
 * 默认只读：只有点「编辑布局」之后才允许拖动/缩放/隐藏，避免看数据时误拖。
 * 布局按断点（lg/md/sm/xs）分别记忆，存在 localStorage（见 controlLayout.ts）。
 */
export default function ControlCardGrid({ layout, cards }: Props) {
  const { state, editing, ready } = layout;

  // 当前断点：RGL 的 resize 回调只带当前断点的布局，得知道往哪写回
  const [bp, setBp] = useState<ControlBreakpoint>("lg");
  // resize 之前的布局快照，用来算「公共边两侧反向缩放」的增量
  const resizeSnapshot = useRef<ControlGridItem[] | null>(null);
  // 这一次拖的是哪个手柄（e/w = 公共边，两侧联动；se/sw = 自己的角，只改自己）
  const resizeAxis = useRef<ControlResizeAxis | null>(null);
  // 这一次被拖的是哪张卡（RGL 回调里给的被拖条目，比 diff 猜可靠）
  const resizeTarget = useRef<string | null>(null);
  // onResizeStop 之后 RGL 还会再回调一次 onLayoutChange，这一次也要按快照修正
  const pendingFinalAdjust = useRef(false);

  const visible = useMemo(
    () => cards.filter((c) => !state.hidden.includes(c.id)),
    [cards, state.hidden]
  );
  const hiddenCards = useMemo(
    () => CONTROL_CARDS.filter((c) => state.hidden.includes(c.id)),
    [state.hidden]
  );

  // 交给 RGL 的布局里去掉隐藏卡片（它们的位置仍留在 state 里，重新显示会回到原处）
  const gridLayouts = useMemo(() => {
    const out: Layouts = {};
    for (const bp of CONTROL_BREAKPOINT_KEYS) {
      out[bp] = state.layouts[bp]
        .filter((it) => !state.hidden.includes(it.i))
        .map((it) => {
          const meta = META.get(it.i);
          return {
            i: it.i,
            x: it.x,
            y: it.y,
            w: it.w,
            h: it.h,
            minW: meta?.minW ?? 2,
            minH: meta?.minH ?? 2,
          } as Layout;
        });
    }
    return out;
  }, [state.layouts, state.hidden]);

  // ── 缩放：公共边两侧反向缩放；自己的边角只改自己 ──────────────────────
  const handleResizeStart = useCallback(
    (nextLayout: Layout[], _oldItem?: Layout, _newItem?: Layout, _placeholder?: Layout | null, e?: Event) => {
      resizeSnapshot.current = nextLayout.map((it) => ({
        i: it.i,
        x: it.x,
        y: it.y,
        w: it.w,
        h: it.h,
        minW: it.minW,
        minH: it.minH,
      }));
      // 从 mousedown 目标认出拖的是哪个手柄（react-resizable-handle-e 之类）
      resizeAxis.current = resizeAxisFromTarget(e?.target ?? null);
      // RGL 回调的第 2 个参数就是被拖的那张卡
      resizeTarget.current = _oldItem?.i ?? null;
      pendingFinalAdjust.current = false;
    },
    []
  );

  const handleResize = useCallback(
    (nextLayout: Layout[], _oldItem?: Layout, newItem?: Layout) => {
      const snapshot = resizeSnapshot.current;
      if (!snapshot) return;
      if (newItem?.i) resizeTarget.current = newItem.i;
      const adjusted = applyInverseResize(
        snapshot,
        nextLayout as unknown as ControlGridItem[],
        CONTROL_COLS[bp],
        resizeAxis.current,
        resizeTarget.current
      );
      pendingFinalAdjust.current = true;
      layout.handleLayoutChange(adjusted as unknown as Layout[], {
        ...gridLayouts,
        [bp]: adjusted as unknown as Layout[],
      });
    },
    [bp, gridLayouts, layout]
  );

  const handleResizeStop = useCallback(() => {
    // 松手后 RGL 还会再给一次 onLayoutChange，标记一下让那次也按快照修正
    pendingFinalAdjust.current = resizeSnapshot.current !== null;
  }, []);

  const handleLayoutChange = useCallback(
    (nextLayout: Layout[], allLayouts: Layouts) => {
      const snapshot = resizeSnapshot.current;
      if (pendingFinalAdjust.current && snapshot) {
        const adjusted = applyInverseResize(
          snapshot,
          nextLayout as unknown as ControlGridItem[],
          CONTROL_COLS[bp],
          resizeAxis.current,
          resizeTarget.current
        );
        pendingFinalAdjust.current = false;
        resizeSnapshot.current = null;
        resizeAxis.current = null;
        resizeTarget.current = null;
        layout.handleLayoutChange(adjusted as unknown as Layout[], {
          ...allLayouts,
          [bp]: adjusted as unknown as Layout[],
        });
        return;
      }
      layout.handleLayoutChange(nextLayout, allLayouts);
    },
    [bp, layout]
  );

  const handleBreakpointChange = useCallback((next: string) => {
    if ((CONTROL_BREAKPOINT_KEYS as readonly string[]).includes(next)) {
      setBp(next as ControlBreakpoint);
    }
  }, []);

  return (
    <div className="qm-layout-wrap" data-editing={editing ? "true" : "false"}>
      {/* 编辑布局开关已上移到顶栏（与刷新/主题同排），这里只保留编辑提示与恢复操作。 */}

      {editing ? (
        <div className="qm-layout-fab-panel" data-qm-layout-panel="editing">
          <div className="qm-layout-fab-actions">
            <button type="button" className="qm-btn" onClick={layout.reset}>
              ↺ 恢复默认布局
            </button>
            {hiddenCards.length > 0 ? (
              <span className="qm-layout-chips">
                <span className="qm-layout-hint">已隐藏：</span>
                {hiddenCards.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className="qm-btn"
                    onClick={() => layout.show(c.id)}
                    title={`显示「${c.title}」`}
                  >
                    ＋ {c.short}
                  </button>
                ))}
              </span>
            ) : null}
          </div>
        </div>
      ) : state.hidden.length > 0 ? (
        <div className="qm-layout-fab-panel" data-qm-layout-panel="hidden">
          <span className="qm-layout-hint">
            已隐藏 {state.hidden.length} 张卡片（点顶栏「编辑布局」可恢复）
          </span>
        </div>
      ) : null}

      {!ready ? null : visible.length === 0 ? (
        <div className="qm-empty">
          <span className="qm-empty-icon">
            <IconRunHistory size={30} />
          </span>
          <span className="qm-kicker">No cards</span>
          所有卡片都已隐藏 —— 点顶栏「编辑布局」→「＋ …」把它们加回来，或「恢复默认布局」。
        </div>
      ) : (
        <div className="qm-control-grid" data-editing={editing ? "true" : "false"}>
          <ResponsiveGrid
            layouts={gridLayouts}
            breakpoints={{ ...CONTROL_BREAKPOINTS }}
            cols={{ ...CONTROL_COLS }}
            rowHeight={GRID_ROW_HEIGHT}
            margin={GRID_MARGIN}
            containerPadding={[0, 0]}
            isDraggable={editing}
            isResizable={editing}
            draggableHandle=".qm-card-handle"
            draggableCancel=".qm-card-nodrag"
            compactType="vertical"
            preventCollision={false}
            useCSSTransforms
            resizeHandles={["se", "sw", "e", "w"]}
            onBreakpointChange={handleBreakpointChange}
            onResizeStart={handleResizeStart}
            onResize={handleResize}
            onResizeStop={handleResizeStop}
            onLayoutChange={handleLayoutChange}
          >
            {visible.map((card) => {
              const meta = META.get(card.id);
              return (
                <div key={card.id} className="qm-grid-item">
                  <ControlCardFrame
                    title={meta?.title ?? card.id}
                    index={meta?.index}
                    kicker={meta?.kicker}
                    icon={CARD_ICONS[card.id]}
                    subtitle={card.subtitle}
                    right={card.right}
                    editing={editing}
                    onHide={() => layout.hide(card.id)}
                  >
                    {card.body}
                  </ControlCardFrame>
                </div>
              );
            })}
          </ResponsiveGrid>
        </div>
      )}
    </div>
  );
}
