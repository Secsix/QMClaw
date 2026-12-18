"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";

import ThemeToggle from "@/components/ThemeToggle";
import { IconLayoutTune, IconQmclawMark, IconStationRack, IconStateMachine } from "./icons/ControlIcons";
import InstrumentPrepPanel from "./InstrumentPrepPanel";
import RegisterPanel from "./RegisterPanel";
import RegistryPanel from "./RegistryPanel";
import ServicePanel from "./ServicePanel";
import StackPanel from "./StackPanel";
import TemplateLibraryPanel from "./TemplateLibraryPanel";
import UwaveControlPanel from "./UwaveControlPanel";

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
  /** 真机全流程调控（原 TuneupPanel 的启动按钮，卡片分解后上移到这里）。 */
  onStartTuneup?: () => void;
  tuneupRunning?: boolean;
  tuneupBusy?: boolean;
  tuneupSummary?: string;
  /** 编辑布局模式（按钮从卡片行上移到顶栏，和刷新/主题同排）。 */
  editing?: boolean;
  onToggleEditing?: () => void;
}

/**
 * 控制台顶栏（瑞士风）。
 *
 * 用户原则：页面只留最直观的信息，其余全部收进按钮 —— 所以微服务管理、
 * 比特寄存器、测控站组件这三块都从卡片收成了顶栏图标按钮，点开是浮层
 * （浮层里才是完整内容）；历史数据入口由第三卡的 DataVault 目录承担，
 * 顶栏不再单列「历史证据」按钮。
 *
 * 按钮分三级视觉：主操作实心（调控 / 演示，二者合一个按钮，点开选模式）、
 * 次操作描边（刷新）、信息类纯图标（浮层 + 主题）。
 */

interface PanelButtonProps {
  label: string;
  icon: ReactNode;
  title: string;
  width?: number;
  /** 紧凑浮层：压缩内边距与分区间距（测控站组件用）。 */
  compact?: boolean;
  children: ReactNode;
  onOpenChange?: (open: boolean) => void;
}

/** 顶栏图标按钮 + 浮层（fixed 定位，避开栅格 overflow 裁剪）。 */
function PanelButton({ label, icon, title, width = 720, compact = false, children, onOpenChange }: PanelButtonProps) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    onOpenChange?.(open);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (panelRef.current?.contains(t)) return;
      if (anchorRef.current?.contains(t)) return;
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const rect = anchorRef.current?.getBoundingClientRect();
  const top = rect ? Math.min(rect.bottom + 6, Math.max(0, window.innerHeight - 120)) : 64;
  const right = rect ? Math.max(8, window.innerWidth - rect.right) : 16;

  return (
    <>
      <button
        ref={anchorRef}
        type="button"
        className="qm-btn qm-btn-icon"
        data-active={open ? "true" : undefined}
        onClick={() => setOpen((v) => !v)}
        title={title}
        aria-label={label}
        aria-expanded={open}
      >
        {icon}
      </button>
      {open ? (
        <div
          ref={panelRef}
          className="qm-header-pop"
          role="dialog"
          aria-label={label}
          data-compact={compact ? "true" : undefined}
          style={{ top, right, width: `min(${width}px, calc(100vw - 24px))` }}
        >
          <div className="qm-header-pop-head">
            <span className="qm-kicker">{label}</span>
            <button type="button" className="qm-btn qm-btn-sm" onClick={() => setOpen(false)}>
              关闭
            </button>
          </div>
          <div className="qm-header-pop-body">{children}</div>
        </div>
      ) : null}
    </>
  );
}

interface RunModeDialogProps {
  open: boolean;
  onClose: () => void;
  coupler?: string;
  onChangeCoupler?: (name: string) => void;
  demoResetBeforeRun: boolean;
  onChangeDemoResetBeforeRun?: (value: boolean) => void;
  onStartTuneup?: () => void;
  tuneupRunning?: boolean;
  tuneupBusy?: boolean;
  onStartDemo?: () => void;
  demoRunning?: boolean;
}

/**
 * 调控模式选择弹窗（m12468：真机「全流程调控」与模拟「单比特→CZ 演示」合一个按钮）。
 *
 * 两条路径的闸门/确认语义完全沿用原实现（这里只负责发起，不改写闸门逻辑）：
 *   真机：串行完整单比特序列，每步出图 + 审计留痕；写闸门由服务端强制。
 *   模拟：模拟后端跑单比特六态 → 双比特 CZ，不打真机；产出只是演练证据。
 *
 * 硬性：两种模式各自的「真机 / 模拟」标注必须留在界面上，
 * 不允许把演示证据当成真机实测汇报。
 */
function RunModeDialog({
  open,
  onClose,
  coupler,
  onChangeCoupler,
  demoResetBeforeRun,
  onChangeDemoResetBeforeRun,
  onStartTuneup,
  tuneupRunning = false,
  tuneupBusy = false,
  onStartDemo,
  demoRunning = false,
}: RunModeDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="qm-modal-overlay"
      data-testid="qm-run-mode-dialog"
      onClick={onClose}
      role="presentation"
    >
      <div
        className="qm-modal"
        role="dialog"
        aria-modal="true"
        aria-label="选择调控模式"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="qm-modal-head">
          <span className="qm-kicker">选择调控模式</span>
          <button type="button" className="qm-btn qm-btn-sm" onClick={onClose} data-testid="qm-run-mode-close">
            关闭
          </button>
        </div>
        <div className="qm-modal-body">
          <section className="qm-mode-card" data-mode="real" data-testid="qm-run-mode-real">
            <header className="qm-mode-card-h">
              <span className="qm-mode-badge" data-mode="real">
                真机
              </span>
              <span className="qm-mode-title">全流程调控</span>
            </header>
            <p className="qm-mode-desc">
              串行跑完整单比特序列（每步出图 + 审计留痕）。写闸门与授权由服务端强制，
              开发阶段仅限约定测试比特。产出为<b>台账实测</b>证据。
            </p>
            <button
              type="button"
              className="qm-btn qm-btn-primary"
              data-testid="qm-run-mode-real-start"
              disabled={tuneupBusy || tuneupRunning}
              onClick={() => {
                onStartTuneup?.();
                onClose();
              }}
            >
              {tuneupBusy ? "启动中…" : tuneupRunning ? "调控中…" : "启动真机调控"}
            </button>
          </section>

          <section className="qm-mode-card" data-mode="demo" data-testid="qm-run-mode-demo">
            <header className="qm-mode-card-h">
              <span className="qm-mode-badge" data-mode="demo">
                模拟
              </span>
              <span className="qm-mode-title">单比特 → CZ 演示</span>
            </header>
            <p className="qm-mode-desc">
              模拟后端跑一遍单比特六态 → 双比特 CZ，<b>不打真机</b>。
              产出只是演练证据（source=loop），<b>不得当作台账实测</b>汇报。
            </p>
            <label className="qm-field" title="演示用的耦合器名">
              <span className="qm-field-label">Coupler</span>
              <input
                className="qm-select qm-input"
                value={coupler ?? ""}
                size={4}
                onChange={(e) => onChangeCoupler?.(e.target.value)}
              />
            </label>
            <label className="qm-check" title="演练前清空演练证据：状态图从 unknown 重新演一遍">
              <input
                type="checkbox"
                checked={demoResetBeforeRun}
                onChange={(e) => onChangeDemoResetBeforeRun?.(e.target.checked)}
              />
              <span>演练前重置演练证据</span>
            </label>
            <button
              type="button"
              className="qm-btn"
              data-testid="qm-run-mode-demo-start"
              disabled={demoRunning}
              onClick={() => {
                onStartDemo?.();
                onClose();
              }}
            >
              {demoRunning ? "演示中…" : "启动模拟演示"}
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}

/** 四个浮层的图标（细线几何，跟卡片图标同一套语言）。 */
const ICON = {  services: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
      <rect x="3" y="4" width="18" height="6" />
      <rect x="3" y="14" width="18" height="6" />
      <circle cx="6.5" cy="7" r="1" fill="currentColor" stroke="none" />
      <circle cx="6.5" cy="17" r="1" fill="currentColor" stroke="none" />
    </svg>
  ),
  register: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
      <rect x="3" y="3" width="18" height="18" />
      <path d="M3 9h18M3 15h18M9 3v18M15 3v18" />
    </svg>
  ),
  stack: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
      <path d="M12 3 21 8l-9 5-9-5 9-5Z" />
      <path d="M3 13l9 5 9-5" />
    </svg>
  ),
};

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
  onStartTuneup,
  tuneupRunning = false,
  tuneupBusy = false,
  tuneupSummary,
  editing = false,
  onToggleEditing,
}: Props) {
  const state = error ? "error" : status === "running" ? "running" : "idle";
  const stateColor =
    state === "error"
      ? "var(--qm-err)"
      : state === "running"
        ? "var(--qm-accent)"
        : "var(--qm-ok)";
  const stateLabel = error ? "后端异常" : status;
  const [modeOpen, setModeOpen] = useState(false);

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

        {tuneupSummary ? (
          <span className="qm-meta-text" title={tuneupSummary}>
            {tuneupSummary}
          </span>
        ) : null}

        {partialErrors.length > 0 ? (
          <span className="qm-degrade-chip" title={partialErrors.join("\n")}>
            部分降级 · {partialErrors.length}
          </span>
        ) : null}

        {/* 运行模式标注：真机调控 / 模拟演示必须可分辨（演示证据 ≠ 台账实测） */}
        {tuneupRunning || tuneupBusy ? (
          <span className="qm-mode-chip" data-mode="real" data-testid="qm-header-mode-chip">
            真机 · 调控中
          </span>
        ) : demoRunning ? (
          <span className="qm-mode-chip" data-mode="demo" data-testid="qm-header-mode-chip">
            模拟 · 演示中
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
              title="运行中会自动跟随该次运行的比特"
            >
              {qubits.map((q) => (
                <option key={q} value={q}>
                  {q}
                </option>
              ))}
            </select>
          </label>
        ) : null}

        {/* 真机「全流程调控」+ 模拟「单比特→CZ 演示」合成一个主按钮，点击后选模式 */}
        {onStartTuneup || onStartDemo ? (
          <button
            type="button"
            className="qm-btn qm-btn-primary"
            data-testid="qm-run-mode-btn"
            onClick={() => setModeOpen(true)}
            disabled={tuneupBusy || tuneupRunning || demoRunning}
            title="真机全流程调控 或 模拟演示（点击选择模式）"
          >
            {tuneupBusy ? "启动中…" : tuneupRunning ? "调控中…" : demoRunning ? "演示中…" : "▶ 调控 / 演示"}
          </button>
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

        <button type="button" className="qm-btn" onClick={onRefresh} title="立即刷新">
          ⟳ 刷新
        </button>

        {onToggleEditing ? (
          <button
            type="button"
            className="qm-btn qm-layout-toggle"
            data-testid="qm-layout-toggle"
            data-active={editing ? "true" : undefined}
            aria-pressed={editing ? true : false}
            onClick={onToggleEditing}
            title={editing ? "完成编辑布局" : "编辑布局（排序 / 缩放卡片）"}
          >
            <IconLayoutTune size={16} />
            <span>{editing ? "完成" : "编辑布局"}</span>
          </button>
        ) : null}

        {/* 教程索引（/lessons → 各讲义承载页）—— 顶栏常驻入口，
            与「工作台 →」同级的次级描边按钮，不影响调控主按钮的视觉层级 */}
        <Link
          className="qm-btn"
          href="/lessons"
          data-testid="qm-lesson-link"
          title="打开教程列表"
          aria-label="打开教程列表"
        >
          📘 教程
        </Link>

        <span className="qm-header-sep" aria-hidden="true" />

        {/* 测控站组件 = 单栏四段纵向排（2026-12-09 语音需求定稿）：
            ① 服务与测控栈启停  ② 设备清单（纯只读）  ③ LO 微波源控制  ④ Registry 管理。
            写控件（③④）与只读的 InstrumentPrepPanel（②）同级，绝不塞进只读组件内部。 */}
        <PanelButton
          label="测控站组件"
          icon={<IconStationRack size={18} />}
          title="测控站组件（服务启停 / 只读设备清单 / LO 微波源 / Registry）"
          width={720}
          compact
        >
          <div className="qm-station qm-station--single">
            <section className="qm-station-sec">
              <header className="qm-station-sec-h">
                <span className="qm-station-sec-icon" aria-hidden="true">
                  {ICON.services}
                </span>
                <span className="qm-kicker">① 服务与测控栈启停</span>
                <span className="qm-mono-note">6 个微服务 + 测控栈（停 / 重启需二次确认）</span>
              </header>
              <ServicePanel />
              <StackPanel />
            </section>
            <section className="qm-station-sec">
              <header className="qm-station-sec-h">
                <span className="qm-station-sec-icon" aria-hidden="true">
                  {ICON.stack}
                </span>
                <span className="qm-kicker">② 设备清单（纯只读）</span>
                <span className="qm-mono-note">IP / 状态 / 设备名称·型号 + 射频源状态（不改真机）</span>
              </header>
              <InstrumentPrepPanel />
            </section>
            <section className="qm-station-sec">
              <header className="qm-station-sec-h">
                <span className="qm-station-sec-icon" aria-hidden="true">
                  {ICON.stack}
                </span>
                <span className="qm-kicker">③ 微波源控制</span>
                <span className="qm-mono-note">LO 微波源开关 + 设频（写闸门 allow_execute）</span>
              </header>
              <UwaveControlPanel />
            </section>
            <section className="qm-station-sec">
              <header className="qm-station-sec-h">
                <span className="qm-station-sec-icon" aria-hidden="true">
                  {ICON.stack}
                </span>
                <span className="qm-kicker">④ Registry 管理</span>
                <span className="qm-mono-note">恢复 / 切副本（写闸门 allow_registry_write，live 只读）</span>
              </header>
              <RegistryPanel />
            </section>
          </div>
        </PanelButton>

        <PanelButton
          label={`比特寄存器 · ${selectedQubit || "—"}`}
          icon={ICON.register}
          title="比特寄存器（白名单内可写回真机）"
          width={780}
        >
          <RegisterPanel qubit={selectedQubit} qubits={qubits} />
        </PanelButton>

        {/* B4：Tier2 单步动作模板库管理 + Tier3 建议入库/淘汰审核。
            与 workflow 页「收纳为模板」（整条 QWF 序列）粒度不同，面板内已作说明。 */}
        <PanelButton
          label="Tier2 模板库"
          icon={<IconStateMachine size={18} />}
          title="模板库管理与审核（单步动作模板 / 建议入库提醒）"
          width={960}
        >
          <TemplateLibraryPanel />
        </PanelButton>

        {/* 历史证据浮层已删除（m12496）：功能由第三卡 DataVault 目录承担，顶栏不再单列 */}

        <ThemeToggle compact />

        <a className="qm-btn" href="/">
          工作台 →
        </a>
      </div>

      <RunModeDialog
        open={modeOpen}
        onClose={() => setModeOpen(false)}
        coupler={coupler}
        onChangeCoupler={onChangeCoupler}
        demoResetBeforeRun={demoResetBeforeRun}
        onChangeDemoResetBeforeRun={onChangeDemoResetBeforeRun}
        onStartTuneup={onStartTuneup}
        tuneupRunning={tuneupRunning}
        tuneupBusy={tuneupBusy}
        onStartDemo={onStartDemo}
        demoRunning={demoRunning}
      />
    </header>
  );
}
