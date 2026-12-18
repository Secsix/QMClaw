"use client";

import { useCallback, useEffect, useRef, useState } from "react";


import { api } from "@/lib/api";
import { fmtHz, type StackInfo, type UwaveChannel, type UwaveInfo } from "./StackPanel";

/**
 * 测控操作台 · LO 微波源控制（四段单栏布局的「段 3」）。
 *
 * 2026-12-09 单栏四段改造：从 StackPanel 三列版中拆出的写控件。
 * 与只读的 InstrumentPrepPanel（段 2）同级，不塞进只读组件内部。
 * 射频源「消防框」= LO 微波源状态/开关（本段），不是别的设备。
 *
 * 写闸门：allow_execute（服务端强制），前端只置灰 + 人工二次确认。
 * 数据链：本组件 → Express /api/lqcs/uwave/* → lqcs_gateway(:3013)。
 */
export default function UwaveControlPanel() {
  const [uwave, setUwave] = useState<UwaveInfo | null>(null);
  const [gateExec, setGateExec] = useState(false);
  const [busy, setBusy] = useState<string>("");
  const refreshTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async () => {
    try {
      const [u, s] = await Promise.all([
        api.lqcsUwaveChannels() as Promise<UwaveInfo>,
        api.lqcsStack() as Promise<StackInfo>,
      ]);
      setUwave(u);
      setGateExec(s?.actuation?.allow_execute ?? false);
    } catch {
      setUwave({ error: "Uwave 通道读取失败" });
      setGateExec(false);
    }
  }, []);

  useEffect(() => {
    void load();
    refreshTimer.current = setInterval(() => void load(), 20000);
    return () => {
      if (refreshTimer.current) clearInterval(refreshTimer.current);
    };
  }, [load]);

  const refresh = useCallback(() => {
    void load();
  }, [load]);

  const doSetFreq = useCallback(
    async (device: string, ch: number) => {
      const input = window.prompt(`设定 ${device} ch${ch} 频率（GHz，如 6.710000）`);
      if (!input) return;
      const hz = Math.round(parseFloat(input) * 1e9);
      if (!Number.isFinite(hz) || hz <= 0) {
        window.alert("频率无效");
        return;
      }
      setBusy(`uwave:${device}:${ch}`);
      try {
        const res = await api.lqcsUwaveSetFreq(device, ch, hz);
        if (res?.error) window.alert(`set_freq 失败: ${res.error}`);
      } catch (e) {
        window.alert(`set_freq 失败: ${String(e)}`);
      } finally {
        setBusy("");
        void load();
      }
    },
    [load]
  );

  const doSetOutput = useCallback(
    async (channel: UwaveChannel, on: boolean) => {
      const label = `${channel.device} ch${channel.ch}`;
      if (!window.confirm(`确认将 ${label} LO 微波源${on ? "打开" : "关闭"}？`)) return;
      setBusy(`uwave:output:${channel.device}:${channel.ch}`);
      try {
        const res = await api.lqcsUwaveSetOutput(channel.device, channel.ch, on);
        if (res?.error) window.alert(`set_output 失败: ${res.error}`);
      } catch (e) {
        window.alert(`set_output 失败: ${String(e)}`);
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
          <span>LO 微波源</span>
          <span className="qm-stack-col-act">
            <button type="button" className="qm-btn" disabled={busy !== ""} onClick={refresh} title="刷新通道状态">
              ↻
            </button>
          </span>
        </header>
        <div className="qm-stack-list">
          {(uwave?.channels ?? []).map((c) => (
            <div key={`${c.device}:${c.ch}`} className="qm-stack-row qm-stack-row--plain">
              <span className="qm-stack-name" title={c.device}>
                {c.device.replace(/_$/, "")} ch{c.ch}
              </span>
              <span className="qm-stack-state qm-mono-note">
                {fmtHz(c.freq_hz)} · {c.power_dbm != null ? `${c.power_dbm} dBm` : "—"} · {c.output ? "on" : "off"}
              </span>
              <span className="qm-stack-act">
                <button
                  type="button"
                  className="qm-btn"
                  data-danger={c.output ? true : undefined}
                  disabled={!gateExec || busy !== ""}
                  onClick={() => void doSetOutput(c, !c.output)}
                  title={gateExec ? `切换 LO 输出（当前 ${c.output ? "on" : "off"}）` : "写闸门关闭"}
                >
                  {c.output ? "关闭" : "打开"}
                </button>
                <button
                  type="button"
                  className="qm-btn"
                  disabled={!gateExec || busy !== ""}
                  onClick={() => void doSetFreq(c.device, c.ch)}
                  title={gateExec ? "设定频率（写闸门）" : "写闸门关闭"}
                >
                  设频
                </button>
              </span>
            </div>
          ))}
          {uwave?.error ? <span className="qm-empty-inline">{uwave.error}</span> : null}
          {!uwave?.error && (uwave?.channels?.length ?? 0) === 0 ? (
            <span className="qm-empty-inline">Uwave Server 未运行或无通道</span>
          ) : null}
        </div>
        <footer className="qm-mono-note">
          STX 逐通道 freq / power / output · 写闸门 {gateExec ? "已开启" : "关闭（只读）"}
        </footer>
      </section>
    </div>
  );
}
