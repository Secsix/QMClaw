"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/**
 * 测控操作台 · 测控栈组件启停面板（四段单栏布局的「段 1」后半）。
 *
 * 2026-12-09 单栏四段改造：原三列（栈组件 / LO 微波源 / Registry）拆为
 *   段 1 栈组件启停 —— 本组件（只负责 6 个栈组件 + all 启停）；
 *   段 3 LO 微波源   —— UwaveControlPanel（写闸门 allow_execute）；
 *   段 4 Registry    —— RegistryPanel（写闸门 allow_registry_write）。
 * 写控件必须与只读的 InstrumentPrepPanel（段 2）同级，不塞进只读组件内部。
 *
 * 数据链：本组件 → Express /api/lqcs/* → lqcs_gateway(:3013)。
 * 写操作全部走服务端闸门：闸门关闭时按钮置灰并提示。
 */

// ─────────────────────────────────────────────────────────────────────────────
// 类型（与 lqcs_gateway 返回结构对齐）
// ─────────────────────────────────────────────────────────────────────────────

export type StackComponent = {
  name: string;
  alive: boolean;
  detail?: string;
  start_hint?: string;
};

export type StackInfo = {
  components: StackComponent[];
  actuation: { allow_execute: boolean; allow_registry_write: boolean };
  config_keys?: Record<string, string>;
  error?: string;
};

export type UwaveChannel = {
  device: string;
  ch: number;
  freq_hz?: number | null;
  power_dbm?: number | null;
  output?: boolean | null;
};

export type UwaveInfo = {
  ok?: boolean;
  channels?: UwaveChannel[];
  error?: string;
};

export type RegistryInfo = {
  live?: { configured: boolean; path: string; exists: boolean; size?: number };
  sandbox?: { configured: boolean; path: string; exists: boolean; size?: number };
  env_LABRADREGISTRY?: string;
  diff_summary?: Record<string, unknown>;
  error?: string;
};

// ─────────────────────────────────────────────────────────────────────────────
// 小工具
// ─────────────────────────────────────────────────────────────────────────────

export function fmtSize(bytes?: number): string {
  if (bytes == null) return "—";
  if (bytes > 1 << 20) return `${(bytes / (1 << 20)).toFixed(1)} MB`;
  if (bytes > 1 << 10) return `${(bytes / (1 << 10)).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function fmtHz(hz?: number | null): string {
  if (hz == null) return "—";
  return `${(hz / 1e9).toFixed(6)} GHz`;
}

export const COMPONENT_LABELS: Record<string, string> = {
  labrad_manager: "LabRAD Manager",
  data_vault: "Data Vault",
  ray_head: "Ray Head",
  data_store: "Data Store",
  device_manager: "Device Manager",
  uwave_server: "Uwave Server",
};

// ─────────────────────────────────────────────────────────────────────────────
// 栈组件启停（段 1 后半）
// ─────────────────────────────────────────────────────────────────────────────

export default function StackPanel() {
  const [stack, setStack] = useState<StackInfo | null>(null);
  const [busy, setBusy] = useState<string>("");
  const refreshTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadStack = useCallback(async () => {
    try {
      const res = (await api.lqcsStack()) as StackInfo;
      setStack(res);
    } catch {
      setStack({ components: [], actuation: { allow_execute: false, allow_registry_write: false }, error: "lqcs_gateway 未连接（:3013）" });
    }
  }, []);

  // 首次加载 + 栈状态 20s 轮询（只读轮询，不碰写端点）
  useEffect(() => {
    void loadStack();
    refreshTimer.current = setInterval(() => void loadStack(), 20000);
    return () => {
      if (refreshTimer.current) clearInterval(refreshTimer.current);
    };
  }, [loadStack]);

  const doStack = useCallback(
    async (action: "start" | "stop", component: string) => {
      // 人工点击 + 二次确认 = 显式授权；请求带 manual_confirm 让服务端审计放行。
      // 闸门防的是 agent/自动流程背着人下发写操作，不防人在控制台亲自点按钮。
      const prompt = action === "stop"
        ? `确认停止组件 ${component}？栈停止会影响正在运行的测控。`
        : `确认${component === "all" ? "按依赖序启动整个厂商测控栈（LabRAD → Ray → actors）" : `启动组件 ${component}`}？`;
      if (!window.confirm(prompt)) return;
      setBusy(`stack:${action}:${component}`);
      try {
        const res = action === "start" ? await api.lqcsStackStart(component) : await api.lqcsStackStop(component);
        if (res?.error) window.alert(`stack ${action} 失败: ${res.error}`);
      } catch (e) {
        window.alert(`stack ${action} 失败: ${String(e)}`);
      } finally {
        setBusy("");
        void loadStack();
      }
    },
    [loadStack]
  );

  return (
    <div className="qm-stack-root qm-stack-root--single">
      <section className="qm-stack-col">
        <header className="qm-stack-col-h">
          <span>测控栈组件</span>
          <span className="qm-stack-col-act">
            <button
              type="button"
              className="qm-btn"
              disabled={busy !== ""}
              title="按依赖序启动全部组件（人工确认后放行，服务端审计）"
              onClick={() => void doStack("start", "all")}
            >
              全部启动
            </button>
            <button
              type="button"
              className="qm-btn"
              data-danger
              disabled={busy !== ""}
              title="逆序停止全部组件（需二次确认）"
              onClick={() => void doStack("stop", "all")}
            >
              全部停止
            </button>
          </span>
        </header>
        <div className="qm-stack-list">
          {(stack?.components ?? []).map((c) => (
            <div key={c.name} className="qm-stack-row">
              <span className="qm-stack-dot" data-alive={c.alive} title={c.detail ?? ""} />
              <span className="qm-stack-name">{COMPONENT_LABELS[c.name] ?? c.name}</span>
              <span className="qm-stack-state">{c.alive ? "运行中" : "停止"}</span>
              <span className="qm-stack-act">
                <button
                  type="button"
                  className="qm-btn"
                  disabled={busy !== "" || c.alive}
                  onClick={() => void doStack("start", c.name)}
                  title={`启动 ${c.name}（人工确认后放行）`}
                >
                  启
                </button>
                <button
                  type="button"
                  className="qm-btn"
                  data-danger
                  disabled={busy !== "" || !c.alive}
                  onClick={() => void doStack("stop", c.name)}
                  title={`停止 ${c.name}（需二次确认）`}
                >
                  停
                </button>
              </span>
            </div>
          ))}
          {stack?.error ? <span className="qm-empty-inline">{stack.error}</span> : null}
          {!stack ? <span className="qm-empty-inline">加载中…</span> : null}
          {stack && !stack.error && (stack.components?.length ?? 0) === 0 ? (
            <span className="qm-empty-inline">无组件信息（gateway 返回为空）</span>
          ) : null}
        </div>
        <footer className="qm-mono-note">
          栈启停：人工点击 + 二次确认即放行（审计落 audit.jsonl）；LO 遥控写闸门 {stack?.actuation?.allow_execute ? "已开启" : "关闭（只读）"} ·{" "}
          <span className="qm-link-btn" onClick={() => void loadStack()}>
            刷新
          </span>
        </footer>
      </section>
    </div>
  );
}
