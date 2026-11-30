"use client";

import ThemeToggle from "@/components/ThemeToggle";
import { IconQmclawMark } from "./icons/ControlIcons";

interface Props {
  qubits: string[];
  selectedQubit: string;
  onSelectQubit: (name: string) => void;
  onRefresh: () => void;
  status: string;
  lastUpdated: number | null;
  error: string | null;
  /** 部分端点失败（页面仍可用），提示但不遮蔽状态。 */
  partialErrors?: string[];
  /** CZ 图的第二只比特（与 selectedQubit 组成一对）。 */
  secondQubit?: string;
  onSelectSecondQubit?: (name: string) => void;
  /** 演示用的耦合器名。 */
  coupler?: string;
  onChangeCoupler?: (name: string) => void;
  /** 启动「单比特 → CZ」演示。 */
  onStartDemo?: () => void;
  demoRunning?: boolean;
  /** 演练前是否重置演练证据（默认开）：状态图从 unknown 重新演一遍。 */
  demoResetBeforeRun?: boolean;
  onChangeDemoResetBeforeRun?: (value: boolean) => void;
}

/**
 * 控制台顶栏（瑞士风）。
 *
 * 信息分三层：品牌块（识别）→ 状态元信息（这一轮的数据新鲜度）→ 操作区。
 * 状态用「方点 + 大写标签」的药丸，一眼能区分 running / idle / 后端异常。
 */
export default function ControlHeader({
  qubits,
  selectedQubit,
  onSelectQubit,
  onRefresh,
  status,
  lastUpdated,
  error,
  partialErrors = [],
  secondQubit,
  onSelectSecondQubit,
  coupler,
  onChangeCoupler,
  onStartDemo,
  demoRunning = false,
  demoResetBeforeRun = true,
  onChangeDemoResetBeforeRun,
}: Props) {
  const state = error ? "error" : status === "running" ? "running" : "idle";
  const stateColor =
    state === "error"
      ? "var(--qm-err)"
      : state === "running"
        ? "var(--qm-accent)"
        : "var(--qm-ok)";
  const stateLabel = error ? "后端异常" : status;

  return (
    <header className="qm-control-header">
      <div className="qm-brand">
        <span className="qm-brand-mark" aria-hidden="true">
          <IconQmclawMark size={30} />
        </span>
        <div className="qm-brand-text">
          <span className="qm-kicker">Quantum Measurement &amp; Control</span>
          <h1 className="qm-brand-title">qmclaw · 测控控制台</h1>
        </div>
      </div>

      <div className="qm-header-meta">
        <span className="qm-status-pill" data-state={state} style={{ color: stateColor }}>
          <span className="qm-status-dot" />
          {stateLabel}
        </span>

        {lastUpdated ? (
          <span className="qm-meta-text">
            更新 {new Date(lastUpdated).toLocaleTimeString("zh-CN", { hour12: false })}
          </span>
        ) : null}

        {partialErrors.length > 0 ? (
          <span className="qm-degrade-chip" title={partialErrors.join("\n")}>
            部分降级 · {partialErrors.length}
          </span>
        ) : null}
      </div>

      <div className="qm-header-actions">
        {qubits.length > 0 ? (
          <label className="qm-field">
            <span className="qm-field-label">Qubit</span>
            <select
              className="qm-select"
              value={selectedQubit}
              onChange={(e) => onSelectQubit(e.target.value)}
            >
              {qubits.map((q) => (
                <option key={q} value={q}>
                  {q}
                </option>
              ))}
            </select>
          </label>
        ) : null}

        {qubits.length > 1 && secondQubit !== undefined ? (
          <label className="qm-field">
            <span className="qm-field-label">Pair</span>
            <select
              className="qm-select"
              value={secondQubit}
              onChange={(e) => onSelectSecondQubit?.(e.target.value)}
            >
              {qubits
                .filter((q) => q !== selectedQubit)
                .map((q) => (
                  <option key={q} value={q}>
                    {q}
                  </option>
                ))}
            </select>
          </label>
        ) : null}

        {coupler !== undefined ? (
          <label className="qm-field">
            <span className="qm-field-label">Coupler</span>
            <input
              className="qm-select qm-input"
              value={coupler}
              size={4}
              onChange={(e) => onChangeCoupler?.(e.target.value)}
            />
          </label>
        ) : null}

        {onStartDemo ? (
          <label className="qm-field qm-field-check" title="演练前清空演练通道的证据（不碰台账），让状态图从 unknown 重新演一遍">
            <input
              type="checkbox"
              className="qm-checkbox"
              checked={demoResetBeforeRun}
              onChange={(e) => onChangeDemoResetBeforeRun?.(e.target.checked)}
            />
            <span className="qm-field-label">演练前重置</span>
          </label>
        ) : null}

        {onStartDemo ? (
          <button
            type="button"
            className="qm-btn"
            data-active={demoRunning ? "true" : undefined}
            onClick={onStartDemo}
            disabled={demoRunning}
            title="跑一遍单比特六态 → 双比特 CZ 全流程（模拟后端，不打真机）"
          >
            {demoRunning ? "演示中…" : "演示：单比特→CZ"}
          </button>
        ) : null}

        <button type="button" className="qm-btn" onClick={onRefresh} title="立即刷新">
          ⟳ 刷新
        </button>

        <ThemeToggle compact />

        <a className="qm-btn" href="/">
          工作台 →
        </a>
      </div>
    </header>
  );
}
