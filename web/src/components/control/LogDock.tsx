"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";
import { COMPONENT_LABELS } from "./StackPanel";

/**
 * 整页右下角日志浮窗（2026-12-09 单栏四段改造同批需求）。
 *
 * 后端零新增端点：
 *   - 测控栈组件日志：api.lqcsStack(component) → GET /api/lqcs/stack?log=<component>
 *     → Express 转给 gateway ?log=<component> → _actor_logs() 读 stack_logs_dir 尾部。
 *     Express 只接受单个 log 字符串，故逐组件单独请求。
 *   - 微服务日志（logs/<name>.log）目前无只读端点：如实显示「暂无端点」，不伪造内容。
 *
 * 默认折叠成一个角标按钮，展开后可切组件 / 刷新；不启停服务，纯只读。
 */

const STACK_COMPONENTS = [
  "labrad_manager",
  "data_vault",
  "ray_head",
  "data_store",
  "device_manager",
  "uwave_server",
];

const MICRO_SERVICES = [
  "llm",
  "quantum",
  "analysis",
  "agent",
  "image",
  "workflow",
  "task_queue",
  "qubitclient",
  "qca",
  "lqcs_gateway",
];

type Source = { kind: "stack" | "service"; name: string };

function sourceLabel(s: Source): string {
  if (s.kind === "service") return `微服务 · ${s.name}`;
  return `测控栈 · ${COMPONENT_LABELS[s.name] ?? s.name}`;
}

export default function LogDock() {
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState<Source>({ kind: "stack", name: "labrad_manager" });
  const [lines, setLines] = useState<string[]>([]);
  const [note, setNote] = useState<string>("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (source.kind === "service") {
      // 后端暂无 logs/<name>.log 的只读端点，如实告知，绝不伪造日志内容。
      setLines([]);
      setNote(`微服务 ${source.name} 的日志文件 logs/${source.name}.log 暂无只读端点，当前无法在页面查看；请到服务端日志目录查看。`);
      return;
    }
    setLoading(true);
    setNote("");
    try {
      const res = (await api.lqcsStack(source.name)) as { logs?: Record<string, string[]>; error?: string };
      const got = res?.logs?.[source.name];
      if (Array.isArray(got)) {
        setLines(got);
        setNote(got.length === 0 ? "该组件暂无日志输出。" : "");
      } else {
        setLines([]);
        setNote(res?.error ? `读取失败：${res.error}` : "后端未返回该组件日志（可能 stack_logs_dir 未配置）。");
      }
    } catch (e) {
      setLines([]);
      setNote(`读取失败：${String(e)}`);
    } finally {
      setLoading(false);
    }
  }, [source]);

  useEffect(() => {
    if (!open) return;
    void load();
  }, [open, load]);

  return (
    <div className="qm-log-dock" data-open={open ? "true" : undefined}>
      {open ? (
        <div className="qm-log-dock-panel" role="dialog" aria-label="日志输出">
          <div className="qm-log-dock-head">
            <span className="qm-kicker">日志输出</span>
            <button type="button" className="qm-btn qm-btn-sm" onClick={() => setOpen(false)} title="折叠日志浮窗">
              收起
            </button>
          </div>
          <div className="qm-log-dock-bar">
            <select
              className="qm-log-dock-select"
              value={`${source.kind}:${source.name}`}
              onChange={(e) => {
                const [kind, ...rest] = e.target.value.split(":");
                setSource({ kind: kind as Source["kind"], name: rest.join(":") });
              }}
              aria-label="选择日志来源"
            >
              <optgroup label="测控栈组件">
                {STACK_COMPONENTS.map((name) => (
                  <option key={name} value={`stack:${name}`}>
                    {COMPONENT_LABELS[name] ?? name}
                  </option>
                ))}
              </optgroup>
              <optgroup label="微服务（暂无端点）">
                {MICRO_SERVICES.map((name) => (
                  <option key={name} value={`service:${name}`}>
                    {name}
                  </option>
                ))}
              </optgroup>
            </select>
            <button type="button" className="qm-btn qm-btn-sm" onClick={() => void load()} disabled={loading}>
              {loading ? "读取中…" : "刷新"}
            </button>
            <span className="qm-mono-note">{sourceLabel(source)}</span>
          </div>
          {note ? <div className="qm-log-dock-note">{note}</div> : null}
          <pre className="qm-log-dock-body">
            {lines.length ? lines.join("\n") : note ? "" : "（暂无日志）"}
          </pre>
        </div>
      ) : null}
      <button
        type="button"
        className="qm-log-dock-toggle"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        title={open ? "收起日志" : "展开日志（测控栈组件 / 微服务）"}
      >
        {open ? "×" : "日志"}
      </button>
    </div>
  );
}
