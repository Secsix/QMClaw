"use client";

/**
 * 节点详情卡（共享）——从 WorkflowRunHistory 内联的 NodeDetailCard 抽出，
 * 供两个视图共用，保证「列表里的节点详情」与「DAG 点出来的节点详情」长得一样：
 *
 *   - WorkflowRunHistory（designer runs tab）→ Node Details 列表
 *   - QwfRunFlow（工作台 workflow tab）→ 点击 DAG 节点后底部抽屉
 *
 * 配色/图标全部来自 `@/lib/workflowNodeStyle`（类型=图标+类型色、状态=描边+角标）。
 */

import { useEffect, useState } from "react";
import { formatDurationMs, resolveNodeStyle } from "../../lib/workflowNodeStyle";

export interface RunNodeLike {
  nodeId?: string;
  nodeType?: string;
  status?: string;
  duration?: number | null;
  startedAt?: string;
  completedAt?: string;
  /** 该节点上次运行所属的运行编号（用户要求：节点上次结果展示 run.id）。 */
  run_id?: string;
  input?: { config?: Record<string, unknown>; resolvedContext?: Record<string, unknown> };
  output?: {
    stdout?: string;
    stderr?: string;
    error?: string;
    metrics?: Record<string, unknown>;
    plotPath?: string;
    reasoning?: string;
    symptom?: string;
    /** 文字结论：notify / print 两者都展示（厂商节点可能写到任一字段）。 */
    notify?: string;
    print?: string;
    recommendations?: unknown;
    conversation?: unknown;
    /** dataset_id → fitdata 现场出图时前端补进来的最终图片地址。 */
    imageUrl?: string;
  };
  metrics?: Record<string, unknown>;
}

export interface NodeDetailCardProps {
  node: RunNodeLike;
  /** 默认展开（DAG 抽屉里用 true） */
  defaultExpanded?: boolean;
  /** 高亮（图→列表回链） */
  highlight?: boolean;
  /** 紧凑模式：DAG 抽屉里用，隐藏部分空块 */
  compact?: boolean;
}

function Box({ title, children, tone }: { title: string; children: React.ReactNode; tone?: string }) {
  return (
    <div style={{ marginBottom: "12px" }}>
      <div style={{ fontSize: "10px", color: "#475569", marginBottom: "6px", letterSpacing: "0.04em" }}>{title}</div>
      <div
        style={{
          padding: "8px",
          background: tone === "err" ? "#2d1e1e" : "#1e293b",
          borderRadius: "6px",
          fontSize: "10px",
          fontFamily: "monospace",
          color: tone === "err" ? "#f87171" : "#94a3b8",
          overflow: "auto",
          maxHeight: "150px",
          whiteSpace: "pre-wrap",
          wordBreak: "break-all",
        }}
      >
        {children}
      </div>
    </div>
  );
}

export default function WorkflowNodeDetailCard({
  node,
  defaultExpanded = false,
  highlight = false,
  compact = false,
}: NodeDetailCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);

  useEffect(() => {
    if (defaultExpanded) setExpanded(true);
  }, [defaultExpanded, node?.nodeId]);

  const style = resolveNodeStyle(node?.nodeType, node?.status);
  const metrics = (node?.output?.metrics || node?.metrics || {}) as Record<string, unknown>;
  const hasMetrics = Object.keys(metrics).length > 0;
  const config = node?.input?.config;
  const hasConfig = !!config && Object.keys(config).length > 0;
  const resolved = node?.input?.resolvedContext;
  const hasResolved = !!resolved && Object.keys(resolved).length > 0;
  const out = node?.output || {};
  // 节点上次结果：文字结论的 notify / print 两者都展示
  const notify = out.notify != null ? String(out.notify) : "";
  const printed = out.print != null ? String(out.print) : "";
  const resultImage = out.imageUrl || (typeof out.plotPath === "string" ? out.plotPath : "");

  return (
    <div
      data-node-id={node?.nodeId}
      data-node-type={node?.nodeType}
      style={{
        background: "#0f172a",
        // 状态 = 2px 描边；类型 = 底色 + 图标
        border: `2px solid ${style.statusColor}`,
        boxShadow: highlight ? `0 0 0 3px ${style.typeColor}40` : "none",
        borderRadius: "8px",
        overflow: "hidden",
        transition: "box-shadow 0.2s ease",
      }}
    >
      {/* Header */}
      <div
        onClick={() => setExpanded(!expanded)}
        style={{
          display: "flex",
          alignItems: "center",
          gap: "8px",
          padding: "10px 12px",
          cursor: "pointer",
          background: expanded ? "#1e293b" : style.tint,
        }}
      >
        <span
          style={{
            fontSize: "9px",
            padding: "2px 6px",
            borderRadius: "999px",
            border: `1px solid ${style.statusColor}`,
            color: style.statusColor,
            fontWeight: 600,
            whiteSpace: "nowrap",
          }}
        >
          {style.statusMark ? `${style.statusMark} ` : ""}
          {(node?.status || "pending").toUpperCase()}
        </span>
        <span style={{ fontSize: "14px" }} title={style.typeLabel}>
          {style.icon}
        </span>
        <span style={{ fontSize: "12px", fontWeight: 600, color: "#e2e8f0" }}>
          {node?.nodeId || "（未命名节点）"}
        </span>
        <span style={{ fontSize: "10px", color: style.typeColor }}>{style.typeLabel}</span>
        {node?.run_id ? (
          <span style={{ fontSize: "9px", color: "#64748b", fontFamily: "monospace" }}
            title="该节点上次运行编号 (run.id)">{node.run_id}</span>
        ) : null}
        {typeof node?.duration === "number" && (
          <span style={{ fontSize: "10px", color: "#64748b", marginLeft: "auto" }}>
            {formatDurationMs(node.duration)}
          </span>
        )}
        <span style={{ fontSize: "10px", color: "#475569" }}>{expanded ? "▼" : "▶"}</span>
      </div>

      {/* Expanded content */}
      {expanded && (
        <div style={{ padding: "12px", borderTop: "1px solid #1e293b" }}>
          {hasMetrics && (
            <div style={{ marginBottom: "12px" }}>
              <div style={{ fontSize: "10px", color: "#475569", marginBottom: "6px" }}>METRICS</div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
                {Object.entries(metrics).map(([key, value]) => (
                  <span
                    key={key}
                    style={{
                      padding: "2px 8px",
                      background: "#1e293b",
                      borderRadius: "4px",
                      fontSize: "10px",
                      fontFamily: "monospace",
                      color: "#94a3b8",
                    }}
                  >
                    {key}: {typeof value === "number" ? value.toFixed(4) : String(value)}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* 实验节点上次运行：文字结论（notify + print 两者都显示） */}
          {(notify || printed) ? (
            <div style={{ marginBottom: "12px" }}>
              {notify ? <Box title="NOTIFY">{notify}</Box> : null}
              {printed ? <Box title="PRINT">{printed}</Box> : null}
            </div>
          ) : null}

          {/* 实验节点上次运行：图像（plotPath 或 dataset_id→fitdata 现场出图的 imageUrl） */}
          {resultImage ? (
            <div style={{ marginBottom: "12px" }}>
              <div style={{ fontSize: "10px", color: "#475569", marginBottom: "6px" }}>RESULT PLOT</div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={resultImage}
                alt={`${node?.nodeId || "节点"} 上次运行结果图`}
                style={{ maxWidth: "100%", maxHeight: "220px", borderRadius: "6px", display: "block" }}
              />
            </div>
          ) : null}

          {hasConfig && (
            <Box title="INPUT CONFIG">
              <pre style={{ margin: 0, whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
                {JSON.stringify(config, null, 2)}
              </pre>
            </Box>
          )}

          {hasResolved && (
            <Box title="RESOLVED VALUES">
              <pre style={{ margin: 0, whiteSpace: "pre-wrap", wordBreak: "break-all", color: "#38bdf8" }}>
                {JSON.stringify(resolved, null, 2)}
              </pre>
            </Box>
          )}

          {out.stdout && !compact && <Box title="OUTPUT">{out.stdout}</Box>}
          {out.error && <Box title="ERROR" tone="err">{out.error}</Box>}
          {out.reasoning && (
            <Box title="REASONING">
              {String(out.reasoning).slice(0, 500)}
              {String(out.reasoning).length > 500 ? "..." : ""}
            </Box>
          )}
          {out.symptom && (
            <div style={{ marginBottom: "12px" }}>
              <div style={{ fontSize: "10px", color: "#475569", marginBottom: "6px" }}>SYMPTOM</div>
              <div style={{ padding: "8px", background: "#4c0519", borderRadius: "6px", fontSize: "10px", color: "#f472b6" }}>
                {String(out.symptom)}
              </div>
            </div>
          )}

          {!hasMetrics && !hasConfig && !hasResolved && !out.stdout && !out.error && !out.reasoning && !out.symptom && (
            <div style={{ fontSize: "10px", color: "#475569" }}>该节点没有记录指标、配置或输出。</div>
          )}
        </div>
      )}
    </div>
  );
}
