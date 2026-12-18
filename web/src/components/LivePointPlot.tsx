"use client";

/**
 * 逐点实时出图（能力声明式）
 *
 * 数据来自 GET /api/quantum/jobs/:id?since=<ts>：{ok,points:[{seq,t,label,value}],done,supported}。
 * 组件本身是纯展示：外部轮询把增量点喂进来，这里负责：
 *  - 增量 SVG 折线 + 点，最多保留 MAX_POINTS=2000 个采样点（超出按等距降采样）；
 *  - 三态文案：已收 N 点 / 等待首点 / 不支持 → “完成后一次性出图”。
 * 绝不伪造点；supported=false 时不画任何曲线。
 */
import { useMemo } from "react";
import type { QuantumJobPoint } from "../lib/api";

export interface LivePointPlotProps {
  points: QuantumJobPoint[];
  /** null = 尚未得知能力；true = 后端声明有点数据；false = 不支持逐点 */
  supported: boolean | null;
  done?: boolean;
  running?: boolean;
  error?: string | null;
  title?: string;
  height?: number;
}

const MAX_POINTS = 2000;
const W = 640;
const H = 220;
const PAD = { left: 52, right: 16, top: 16, bottom: 34 };

/** 等距降采样：保留首尾，中间按步长抽取。 */
export function downsamplePoints(points: QuantumJobPoint[], limit = MAX_POINTS): QuantumJobPoint[] {
  if (points.length <= limit) return points;
  const out: QuantumJobPoint[] = [];
  const step = (points.length - 1) / (limit - 1);
  for (let i = 0; i < limit; i += 1) {
    out.push(points[Math.round(i * step)]);
  }
  return out;
}

function fmt(v: number): string {
  if (!Number.isFinite(v)) return "—";
  if (Math.abs(v) >= 1e6 || (Math.abs(v) > 0 && Math.abs(v) < 1e-4)) return v.toExponential(2);
  return String(Math.round(v * 10000) / 10000);
}

export default function LivePointPlot({
  points,
  supported,
  done = false,
  running = false,
  error = null,
  title = "逐点实时曲线",
  height = 220,
}: LivePointPlotProps) {
  const stats = useMemo(() => {
    const vals = points.map((p) => p.value).filter((v) => Number.isFinite(v));
    if (vals.length === 0) return { min: 0, max: 1, first: 0, last: 0 };
    let min = vals[0];
    let max = vals[0];
    for (const v of vals) {
      if (v < min) min = v;
      if (v > max) max = v;
    }
    if (max === min) {
      const pad = Math.max(Math.abs(max) * 0.05, 0.5);
      min -= pad;
      max += pad;
    }
    return { min, max, first: vals[0], last: vals[vals.length - 1] };
  }, [points]);

  const sampled = useMemo(() => downsamplePoints(points), [points]);
  const geom = useMemo(() => {
    if (sampled.length === 0) return { poly: "", dots: [] as { x: number; y: number; p: QuantumJobPoint }[] };
    const x0 = PAD.left;
    const x1 = W - PAD.right;
    const y0 = PAD.top;
    const y1 = height - PAD.bottom;
    const spanX = sampled.length > 1 ? sampled.length - 1 : 1;
    const spanY = stats.max - stats.min || 1;
    const xy = sampled.map((p, i) => ({
      x: x0 + (i / spanX) * (x1 - x0),
      y: y1 - ((p.value - stats.min) / spanY) * (y1 - y0),
      p,
    }));
    return {
      poly: xy.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(" "),
      dots: xy,
    };
  }, [sampled, stats, height]);

  const gridY = [0, 0.5, 1].map((f) => {
    const y = PAD.top + f * (height - PAD.top - PAD.bottom);
    const value = stats.max - f * (stats.max - stats.min);
    return { y, value };
  });

  const state: "unsupported" | "waiting" | "live" =
    supported === false
      ? "unsupported"
      : points.length === 0
        ? "waiting"
        : "live";

  const statusText =
    state === "unsupported"
      ? "不支持逐点输出，完成后一次性出图"
      : state === "waiting"
        ? running
          ? "等待首点…（实验已启动，尚未收到数据点）"
          : done
            ? "本实验未产出逐点数据，请查看完成后一次性出图"
            : "等待首点…"
        : `已收 ${points.length} 点${points.length > MAX_POINTS ? `（图上降采样至 ${MAX_POINTS} 点）` : ""}${done ? " · 已完成" : ""}`;

  return (
    <div className={`qmws-liveplot qmws-liveplot--${state}`}>
      <div className="qmws-liveplot__header">
        <span className="qmws-liveplot__title">{title}</span>
        <span className="qmws-liveplot__status" data-testid="liveplot-status">
          {statusText}
        </span>
      </div>
      {error ? <div className="qmws-liveplot__error">逐点拉取失败：{error}</div> : null}
      {state === "live" ? (
        <svg
          className="qmws-liveplot__svg"
          viewBox={`0 0 ${W} ${height}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={statusText}
        >
          {gridY.map((g, i) => (
            <g key={i}>
              <line className="qmws-liveplot__grid" x1={PAD.left} x2={W - PAD.right} y1={g.y} y2={g.y} />
              <text className="qmws-liveplot__axis" x={PAD.left - 8} y={g.y + 4} textAnchor="end">
                {fmt(g.value)}
              </text>
            </g>
          ))}
          <polyline className="qmws-liveplot__line" points={geom.poly} />
          {geom.dots.map((pt, i) => (
            <circle key={i} className="qmws-liveplot__dot" cx={pt.x} cy={pt.y} r={2.5}>
              <title>{`#${pt.p.seq} ${pt.p.label}: ${fmt(pt.p.value)} (t=${pt.p.t})`}</title>
            </circle>
          ))}
          <text className="qmws-liveplot__axis" x={PAD.left} y={height - 8}>
            seq {sampled[0]?.seq ?? 0}
          </text>
          <text className="qmws-liveplot__axis" x={W - PAD.right} y={height - 8} textAnchor="end">
            seq {sampled[sampled.length - 1]?.seq ?? 0}
          </text>
        </svg>
      ) : (
        <div className="qmws-liveplot__placeholder">
          {state === "unsupported"
            ? "完成后一次性出图"
            : "等待首点…"}
        </div>
      )}
      {state === "live" ? (
        <div className="qmws-liveplot__footer">
          <span>当前值：{fmt(stats.last)}</span>
          <span>范围：{fmt(stats.min)} ~ {fmt(stats.max)}</span>
          <span>起点值：{fmt(stats.first)}</span>
        </div>
      ) : null}
    </div>
  );
}
