"use client";

/**
 * 指标展示增强 6 项 + 指标对比（执行前/执行后）
 *
 * 1) R² 与 pi 幅度   2) F0/F1/区分度   3) IQ 原始量
 * 4) 可见衰减与置信度 5) 有真值才显示的 C 档 6) 参数 diff 折叠区
 *
 * 原则：没有真实测量值就不显示（不写假值、不推断状态）。所有键从
 * analysisResult.metrics / stdout 里的 QMCLAW_ANALYSIS JSON 提取。
 */
import { useMemo, useState } from "react";

export interface AnalysisMetricsLike {
  success: boolean;
  stdout?: string;
  stderr?: string;
  metrics?: Record<string, number | string>;
  error?: string;
}

export interface EnhancedMetricsProps {
  analysisResult: AnalysisMetricsLike | null;
  /** 同比特、同实验 fn 的最近一次更早 run（用于执行前/执行后对比） */
  previous?: {
    label?: string;
    metrics?: Record<string, number | string>;
  } | null;
}

const R2_WARN = 0.5;

/** 从 stdout 的 QMCLAW_ANALYSIS JSON 与 metrics 字段汇总成一个扁平指标字典。 */
function collectMetrics(result: AnalysisMetricsLike | null): Record<string, number | string> {
  if (!result) return {};
  const merged: Record<string, number | string> = {};
  if (result.metrics) {
    for (const [k, v] of Object.entries(result.metrics)) {
      if (v !== undefined && v !== null) merged[k] = v;
    }
  }
  const text = result.stdout || "";
  const re = /QMCLAW_ANALYSIS:(.+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    try {
      const parsed = JSON.parse(m[1]) as Record<string, unknown>;
      if (parsed && typeof parsed === "object") {
        for (const [k, v] of Object.entries(parsed)) {
          if (typeof v === "number" || typeof v === "string") {
            if (merged[k] === undefined) merged[k] = v;
          } else if (v && typeof v === "object") {
            // fitting.py 返回 {r2, params:{pi_amplitude...}, metrics:{contrast...}, warnings:[]}
            for (const [k2, v2] of Object.entries(v as Record<string, unknown>)) {
              if (typeof v2 === "number" || typeof v2 === "string") {
                if (merged[k2] === undefined) merged[k2] = v2;
              }
            }
          }
        }
      }
    } catch { /* 非 JSON 的 stdout 忽略 */ }
  }
  // stdout 里独立的键值对行（如 "F0 = 0.123"）作为兜底
  const kv = /(?:^|\n)\s*(R2|r2|R²|F0|F1|separation|contrast|pi_amplitude|pi_amp|dmu_sig|SNR|T1|T2)\s*[:=]\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g;
  while ((m = kv.exec(text)) !== null) {
    const k = m[1].toLowerCase() === "r2" ? "r2" : m[1];
    if (merged[k] === undefined) merged[k] = Number(m[2]);
  }
  return merged;
}

const NUMBER = (v: number | string | undefined): number | null => {
  if (v === undefined || v === null) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

function fmt(v: number | string | undefined | null, digits = 4): string {
  const n = NUMBER(v as number | string | undefined);
  if (n === null) return "—";
  if (Math.abs(n) >= 1e6 || (Math.abs(n) > 0 && Math.abs(n) < 1e-4)) return n.toExponential(2);
  return String(Math.round(n * 10 ** digits) / 10 ** digits);
}

/** 有真值才显示：只有键存在且数值有效才进入列表。 */
function entry(rows: { label: string; value: string; warn?: boolean }[], label: string, v: number | string | undefined, digits = 4, warn = false) {
  if (v === undefined || v === null) return;
  const n = NUMBER(v as number | string);
  if (typeof v === "number" && n === null) return;
  rows.push({ label, value: fmt(v, digits), warn });
}

function diffRows(current: Record<string, number | string>, previous: Record<string, number | string>) {
  const keys = [
    ["r2", "R²"], ["pi_amplitude", "π 幅度"], ["pi_amp", "π 幅度(原始)"],
    ["F0", "F0"], ["F1", "F1"], ["separation", "区分度"], ["contrast", "区分度(归一)"],
    ["dmu_sig", "IQ 峰间距/σ"], ["SNR", "SNR"], ["T1", "T1"], ["T2", "T2"],
  ] as const;
  const out: { key: string; label: string; before: string; after: string; delta: string; up: boolean }[] = [];
  for (const [k, label] of keys) {
    const a = NUMBER(previous[k]);
    const b = NUMBER(current[k]);
    if (a === null && b === null) continue;
    const delta = a !== null && b !== null ? b - a : null;
    out.push({
      key: k,
      label,
      before: a === null ? "—" : fmt(a),
      after: b === null ? "—" : fmt(b),
      delta: delta === null ? "—" : `${delta >= 0 ? "+" : ""}${fmt(delta)}`,
      up: delta !== null && delta >= 0,
    });
  }
  return out;
}

export default function EnhancedMetrics({ analysisResult, previous }: EnhancedMetricsProps) {
  const [diffOpen, setDiffOpen] = useState(false);
  const m = useMemo(() => collectMetrics(analysisResult), [analysisResult]);

  const r2 = NUMBER(m.r2);
  const hasAnything = Object.keys(m).length > 0;

  const fitRows: { label: string; value: string; warn?: boolean }[] = [];
  entry(fitRows, "R² 拟合优度", m.r2, 4, r2 !== null && r2 < R2_WARN);
  entry(fitRows, "π 脉冲幅度", m.pi_amplitude ?? m.pi_amp, 6);
  entry(fitRows, "频率 freq_Hz", m.freq_Hz, 4);

  const readoutRows: { label: string; value: string; warn?: boolean }[] = [];
  entry(readoutRows, "F0", m.F0, 4);
  entry(readoutRows, "F1", m.F1, 4);
  entry(readoutRows, "区分度 separation", m.separation, 4);
  entry(readoutRows, "对比度 contrast", m.contrast, 4);
  entry(readoutRows, "SNR", m.SNR, 4);

  const iqRows: { label: string; value: string; warn?: boolean }[] = [];
  entry(iqRows, "IQ 峰间距 dmu_sig", m.dmu_sig, 4);
  // IQ 原始量：两簇中心 I/Q（若后端给了原始量字段）
  for (const key of ["I0", "Q0", "I1", "Q1", "iq_mean_I", "iq_mean_Q", "iq_raw_I", "iq_raw_Q"]) {
    entry(iqRows, key, m[key], 6);
  }

  const decayRows: { label: string; value: string; warn?: boolean }[] = [];
  // 可见衰减：指数拟合 tau / decay_per_cycle；置信度：confidence / fit_confidence
  for (const key of ["tau", "T1", "T2", "T2_star", "t1_us", "t2_star_us", "decay_per_cycle", "amplitude", "offset"]) {
    entry(decayRows, key, m[key], 6);
  }
  for (const key of ["confidence", "fit_confidence", "margin"]) {
    entry(decayRows, key, m[key], 4);
  }

  // C 档：有真值才显示的键（真值/锁定证据类），没有就不渲染整块
  const truthRows: { label: string; value: string; warn?: boolean }[] = [];
  for (const key of ["freq_locked", "gate_fidelity", "readout_fidelity", "xeb_gate_fidelity", "xeb_p"]) {
    const v = m[key];
    if (v === undefined || v === null) continue;
    // 布尔真值只在明确为 true 时显示；数值类必须可解析
    if (typeof v === "boolean") {
      if (v === true) truthRows.push({ label: key, value: "✓ 已锁定" });
    } else {
      entry(truthRows, key, v, 6);
    }
  }

  const diffs = diffRows(m, collectMetrics(previous ? { success: true, metrics: previous.metrics } : null));
  const hasDiff = diffs.length > 0 && !!previous;

  if (!hasAnything && !hasDiff) return null;

  const grid = (rows: { label: string; value: string; warn?: boolean }[]) => (
    <div className="qmws-metric-enhanced__grid">
      {rows.map((r, i) => (
        <div className="qmws-metric-enhanced__item" key={i}>
          <span className="qmws-metric-enhanced__label">{r.label}</span>
          <span className={`qmws-metric-enhanced__value${r.warn ? " qmws-metric-enhanced__value--warn" : ""}`}>{r.value}</span>
        </div>
      ))}
    </div>
  );

  return (
    <div className="qmws-metric-enhanced">
      <div className="qmws-metric-enhanced__title">指标详情</div>
      {fitRows.length ? <div>拟合质量 / π 幅度{grid(fitRows)}</div> : null}
      {readoutRows.length ? <div style={{ marginTop: "0.4rem" }}>读出 / 区分度{grid(readoutRows)}</div> : null}
      {iqRows.length ? <div style={{ marginTop: "0.4rem" }}>IQ 原始量{grid(iqRows)}</div> : null}
      {decayRows.length ? <div style={{ marginTop: "0.4rem" }}>可见衰减 / 置信度{grid(decayRows)}</div> : null}
      {truthRows.length ? <div style={{ marginTop: "0.4rem" }}>真值证据（C 档）{grid(truthRows)}</div> : null}
      {r2 !== null && r2 < R2_WARN ? (
        <div className="qmws-metric-enhanced__note">⚠ R² 低于 0.5，拟合质量差，请检查数据或重复实验。</div>
      ) : null}
      {hasDiff ? (
        <details open={diffOpen} onToggle={(e) => setDiffOpen((e.currentTarget as HTMLDetailsElement).open)}>
          <summary>参数 diff（执行前 → 执行后，共 {diffs.length} 项）</summary>
          <div className="qmws-metric-enhanced__diff">
            <span>指标</span><span>执行前</span><span>执行后</span><span>变化</span>
            {diffs.map((d) => (
              <div key={d.key} style={{ display: "contents" }}>
                <span>{d.label}</span>
                <span>{d.before}</span>
                <span>{d.after}</span>
                <span className={d.up ? "qmws-metric-enhanced__delta-up" : "qmws-metric-enhanced__delta-down"}>{d.delta}</span>
              </div>
            ))}
          </div>
          <div className="qmws-metric-enhanced__note">对比对象：{previous?.label || "同比特同实验最近一次更早执行"}</div>
        </details>
      ) : (
        <div className="qmws-metric-enhanced__note">未找到同比特同实验的更早执行记录，暂无执行前/后对比。</div>
      )}
    </div>
  );
}
