"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/**
 * 微服务管理卡（serviceManager）：查看 10 个业务微服务的存活状态，
 * 并对普通服务做 start / stop / restart。
 *
 * 数据链：本组件 → Express /api/services/health + /api/services/:name/*
 *   → server/scripts/service_control.py（进程探测 / 净启停）。
 *
 * 边界：
 *   - lqcs_gateway 与其他微服务一样有启动/停止/重启三按钮，统一走
 *     service_control.py；start 用 system.local.json 里的 lqcs conda 解释器，
 *     stop/restart 额外校验解释器绝对路径 + 模块 token。仅操作 :3013 网关
 *     控制面，不影响 LabRAD/Ray 测控栈或正在运行的实验。
 *   - 重启 quantum/analysis 或停止/重启 lqcs_gateway 需二次确认。
 *   - 探测端点只读，4s 轮询；操作完成后 1.2s 立即刷新一次。
 */

type ProcessInfo = {
  ok?: boolean;
  name?: string;
  running?: boolean;
  pid?: number | null;
  health?: string;
  error?: string;
};

type HealthInfo = {
  services?: Record<string, { reachable: boolean; latency_ms?: number; error?: string }>;
  error?: string;
};

type Action = "start" | "stop" | "restart";

/** SERVICES 白名单的展示名（与 serviceProxy.ts SERVICES 表一致，顺序即显示顺序）。 */
const SERVICE_LABELS: Record<string, string> = {
  llm: "LLM 网关",
  quantum: "测控后端",
  analysis: "数据分析",
  agent: "Agent",
  image: "图像服务",
  workflow: "工作流",
  task_queue: "任务队列",
  qubitclient: "比特客户端",
  qca: "QCA 标定",
  lqcs_gateway: "LQCS 网关",
};

const SERVICE_NAMES = Object.keys(SERVICE_LABELS);

function tone(reachable: boolean | undefined): "ok" | "bad" | "idle" {
  if (reachable === true) return "ok";
  if (reachable === false) return "bad";
  return "idle";
}

export default function ServicePanel() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [processes, setProcesses] = useState<Record<string, ProcessInfo>>({});
  const [busy, setBusy] = useState<string>("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showDetail, setShowDetail] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async () => {
    try {
      const h = (await api.serviceHealth()) as HealthInfo;
      setHealth(h);
      setError(h.error ?? "");
    } catch (e) {
      setHealth(null);
      setError(`健康检查失败: ${String(e)}`);
    }
    if (showDetail) {
      const next: Record<string, ProcessInfo> = {};
      await Promise.all(
        SERVICE_NAMES.map(async (name) => {
          try {
            next[name] = (await api.serviceProcess(name)) as ProcessInfo;
          } catch (e) {
            next[name] = { error: String(e) };
          }
        })
      );
      setProcesses(next);
    }
  }, [showDetail]);

  useEffect(() => {
    void load();
    timer.current = setInterval(() => void load(), 4000);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, [load]);

  const act = useCallback(
    async (name: string, action: Action) => {
      const label = SERVICE_LABELS[name] ?? name;
      // 普通服务只有 stop / restart 需确认，start 直接执行；
      // lqcs_gateway 的 start 和其他服务一致，不额外要求二次确认。
      const needsConfirm = action !== "start";
      if (needsConfirm && !window.confirm(`确认 ${action} 服务「${label}」？\n${name === "lqcs_gateway" ? "仅操作 :3013 网关控制面，不影响 LabRAD/Ray 测控栈；重启/停止可能中断正在运行的实验。\n" : "重启/停止可能中断正在运行的实验。\n"}`)) return;
      setBusy(`${name}:${action}`);
      setError("");
      try {
        const res = await api.serviceControl(name, action);
        if (res?.error) setError(`${action} ${label} 失败: ${res.error}`);
      } catch (e) {
        setError(`${action} ${label} 失败: ${String(e)}`);
      } finally {
        setBusy("");
        setTimeout(() => void load(), 1200);
      }
    },
    [load]
  );

  /** 一键启动：循环拉起当前未在线的微服务（含 lqcs_gateway，统一走 service_control.py）。 */
  const startAll = useCallback(async () => {
    const offline = SERVICE_NAMES.filter((name) => health?.services?.[name]?.reachable !== true);
    if (offline.length === 0) {
      setNotice("所有微服务已在线，无需启动");
      return;
    }
    const list = offline.map((n) => `${n} (${SERVICE_LABELS[n] ?? n})`).join("\n");
    if (!window.confirm(`确认一键启动以下 ${offline.length} 个微服务？\n\n${list}\n\nlqcs_gateway 用 lqcs 专用解释器启动 :3013 网关控制面，不会启动 LabRAD/Ray 测控栈。`)) return;
    setBusy("__all__");
    setError("");
    setNotice("");
    const done: string[] = [];
    const failed: string[] = [];
    for (const name of offline) {
      try {
        const res = await api.serviceControl(name, "start");
        if (res?.ok === false) failed.push(`${name}: ${res.error ?? " rejected"}`);
        else done.push(name);
      } catch (e) {
        failed.push(`${name}: ${String(e)}`);
      }
    }
    setBusy("");
    setNotice(`一键启动完成：成功 ${done.length}${done.length ? ` (${done.join(", ")})` : ""}，失败 ${failed.length}${failed.length ? ` — ${failed.join("; ")}` : ""}`);
    setTimeout(() => void load(), 1500);
  }, [health, load]);

  const entries = SERVICE_NAMES.map((name) => {
    const reachable = health?.services?.[name]?.reachable;
    const proc = processes[name];
    return { name, label: SERVICE_LABELS[name] ?? name, reachable, proc };
  });
  const onlineCount = entries.filter((e) => e.reachable === true).length;
  const overall = onlineCount === entries.length ? "ok" : onlineCount === 0 ? "bad" : "idle";

  return (
    <div className="qm-svc-root">
      <div className="qm-svc-head">
        <span className={`qm-svc-dot qm-svc-dot--${overall}`} />
        <span className="qm-svc-summary">
          微服务 <b>{onlineCount}/{entries.length}</b> 在线
        </span>
        <button type="button" className="qm-btn" onClick={() => setShowDetail((v) => !v)}>
          {showDetail ? "收起详情" : "展开详情"}
        </button>
        <button type="button" className="qm-btn" onClick={() => void load()} disabled={busy !== ""}>
          刷新
        </button>
        <button
          type="button"
          className="qm-btn"
          data-testid="qm-svc-start-all"
          onClick={() => void startAll()}
          disabled={busy !== ""}
          title="一键拉起当前未在线的微服务（含 lqcs_gateway），需二次确认"
        >
          {busy === "__all__" ? "启动中…" : "一键启动"}
        </button>
      </div>

      {error ? <div className="qm-svc-error">{error}</div> : null}
      {notice ? <div className="qm-svc-notice" role="status">{notice}</div> : null}

      <div className="qm-svc-grid">
        {entries.map(({ name, label, reachable, proc }) => (
          <div key={name} className="qm-svc-row">
            <span className={`qm-svc-dot qm-svc-dot--${tone(reachable)}`} />
            <span className="qm-svc-name" title={name}>
              {label}
            </span>
            <span className="qm-svc-port">{name}</span>
            {showDetail ? (
              <span className="qm-svc-proc">
                {proc?.running
                  ? `PID ${proc.pid ?? "—"}`
                  : proc?.error
                    ? "探测失败"
                    : "未运行"}
              </span>
            ) : null}
            {showDetail ? (
              <span className="qm-svc-acts">
                <button type="button" className="qm-btn" disabled={busy !== ""} onClick={() => void act(name, "start")}>
                  启动
                </button>
                <button type="button" className="qm-btn" data-danger disabled={busy !== ""} onClick={() => void act(name, "restart")}>
                  重启
                </button>
                <button type="button" className="qm-btn" data-danger disabled={busy !== ""} onClick={() => void act(name, "stop")}>
                  停止
                </button>
              </span>
            ) : null}
          </div>
        ))}
      </div>

      <p className="qm-svc-foot">
        只读探测 /api/services/health；启停走 service_control.py（净启停 + 命令行校验，防误杀）。
        lqcs_gateway 用 lqcs 专用解释器启停 :3013 网关控制面，仅操作网关控制面、不影响 LabRAD/Ray 测控栈；重启测控/分析服务会中断实验，请谨慎。
      </p>
    </div>
  );
}
