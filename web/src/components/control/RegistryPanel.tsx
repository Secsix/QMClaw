"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { fmtSize, type RegistryInfo, type StackInfo } from "./StackPanel";

/**
 * 测控操作台 · Registry 管理（四段单栏布局的「段 4」）。
 *
 * 2026-12-09 单栏四段改造：从 StackPanel 三列版中拆出的写控件。
 * 与只读的 InstrumentPrepPanel（段 2）同级，不塞进只读组件内部。
 *
 * 写闸门：allow_registry_write（服务端强制）；红线：live registry 永远只读，
 * 写操作只落副本。前端只置灰 + 人工二次确认。
 * 数据链：本组件 → Express /api/lqcs/registry/* → lqcs_gateway(:3013)。
 */
export default function RegistryPanel() {
  const [registry, setRegistry] = useState<RegistryInfo | null>(null);
  const [gateReg, setGateReg] = useState(false);
  const [busy, setBusy] = useState<string>("");
  const refreshTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, s] = await Promise.all([
        api.lqcsRegistryStatus() as Promise<RegistryInfo>,
        api.lqcsStack() as Promise<StackInfo>,
      ]);
      setRegistry(r);
      setGateReg(s?.actuation?.allow_registry_write ?? false);
    } catch {
      setRegistry({ error: "registry 状态读取失败" });
      setGateReg(false);
    }
  }, []);

  useEffect(() => {
    void load();
    refreshTimer.current = setInterval(() => void load(), 20000);
    return () => {
      if (refreshTimer.current) clearInterval(refreshTimer.current);
    };
  }, [load]);

  const doRegistrySwitch = useCallback(
    async (target: string) => {
      const label = target === "sandbox" ? "切到副本（LABRADREGISTRY 指向副本）" : target === "live" ? "切回 live" : "从 live 恢复副本键值";
      if (!window.confirm(`确认 ${label}？\n红线：live registry 永远只读，写操作只落副本。`)) return;
      setBusy(`registry:${target}`);
      try {
        const res = await api.lqcsRegistrySwitch(target);
        if (res?.error) window.alert(`registry switch 失败: ${res.error}`);
      } catch (e) {
        window.alert(`registry switch 失败: ${String(e)}`);
      } finally {
        setBusy("");
        void load();
      }
    },
    [load]
  );

  return (
    <div className="qm-stack-root qm-stack-root--single">
      <section className="qm-stack-col">
        <header className="qm-stack-col-h">
          <span>Registry 管理</span>
        </header>
        <div className="qm-stack-list">
          <div className="qm-stack-row qm-stack-row--plain">
            <span className="qm-stack-name">live</span>
            <span className="qm-stack-state qm-mono-note" title={registry?.live?.path}>
              {registry?.live?.exists ? `存在 · ${fmtSize(registry.live.size)}` : "不可达"}
            </span>
            <span className="qm-stack-act qm-mono-note">只读红线</span>
          </div>
          <div className="qm-stack-row qm-stack-row--plain">
            <span className="qm-stack-name">副本</span>
            <span className="qm-stack-state qm-mono-note" title={registry?.sandbox?.path}>
              {registry?.sandbox?.exists ? `存在 · ${fmtSize(registry.sandbox.size)}` : "不可达"}
            </span>
            <span className="qm-stack-act">
              <button
                type="button"
                className="qm-btn"
                disabled={!gateReg || busy !== ""}
                onClick={() => void doRegistrySwitch("restore")}
                title={gateReg ? "从 live 恢复副本 Setup 键值（独立闸门）" : "registry 闸门关闭：allow_registry_write"}
              >
                恢复
              </button>
            </span>
          </div>
          <div className="qm-stack-row qm-stack-row--plain">
            <span className="qm-stack-name">指向</span>
            <span className="qm-stack-state qm-mono-note">
              {registry?.env_LABRADREGISTRY
                ? registry.env_LABRADREGISTRY.includes("sandbox")
                  ? "副本（LABRADREGISTRY 已设）"
                  : "live（环境变量已设，非副本）"
                : "默认 live"}
            </span>
            <span className="qm-stack-act">
              <button
                type="button"
                className="qm-btn"
                disabled={!gateReg || busy !== ""}
                onClick={() => void doRegistrySwitch("sandbox")}
                title={gateReg ? "LABRADREGISTRY 指向副本" : "registry 闸门关闭"}
              >
                切副本
              </button>
            </span>
          </div>
          {registry?.error ? <span className="qm-empty-inline">{registry.error}</span> : null}
        </div>
        <footer className="qm-mono-note">
          闸门 {gateReg ? "已开启" : "关闭（只读）"} · live 永远只读，写只落副本
        </footer>
      </section>
    </div>
  );
}
