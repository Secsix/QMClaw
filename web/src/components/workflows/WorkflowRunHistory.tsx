"use client";

import { useState, useEffect } from "react";
import { api, WorkflowRun } from "../../lib/api";
import { formatRunTime, statusMeta } from "../../lib/workflowNodeStyle";
import WorkflowNodeDetailCard from "./WorkflowNodeDetailCard";
import useViewport from "../../hooks/useViewport";

interface Props {
  workflowId: string;
  workflowName: string;
  onBack: () => void;
}

export default function WorkflowRunHistory({ workflowId, workflowName, onBack }: Props) {
  const { isNarrow } = useViewport();
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedRun, setSelectedRun] = useState<WorkflowRun | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadRuns();
  }, [workflowId, workflowName]);

  async function loadRuns() {
    setLoading(true);
    setError(null);
    try {
      // Pass both workflowId and workflowName for fallback matching
      // If workflowId doesn't match (job ID vs saved ID), workflowName will be used
      // 接口返回的是 { runs: [...], count } 包装对象（不是裸数组），
      // 归一化在 api 层的 normalizeWorkflowRunList 里做，这里只消费归一化结果。
      const data = await api.listWorkflowRuns(workflowId, workflowName);
      setRuns(data.runs);
      if (data.error) setError(data.error);
    } catch (err) {
      console.error("Failed to load runs:", err);
      setRuns([]);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteRun(e: React.MouseEvent, runId: string) {
    e.stopPropagation();
    if (!confirm("Delete this run record?")) return;
    setDeleting(runId);
    try {
      await api.deleteWorkflowRun(runId);
      setRuns(prev => prev.filter(r => r.id !== runId));
      if (selectedRun?.id === runId) {
        setSelectedRun(null);
      }
    } catch (err) {
      console.error("Failed to delete run:", err);
    } finally {
      setDeleting(null);
    }
  }

  function formatDuration(ms: number): string {
    if (ms < 1000) return `${ms}ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
    return `${Math.floor(ms / 60000)}m ${Math.round((ms % 60000) / 1000)}s`;
  }

  // 视觉口径全部来自共享模块（类型色/状态色/图标/时间格式化），这里只留薄包装。
  const formatTime = (value: unknown) => formatRunTime(value);
  const getStatusColor = (status: string) => statusMeta(status).color;
  const getNodeStatusColor = (status: string) => statusMeta(status).color;

  // 后端若给了非数组的 nodes，统一归一成空数组，避免 .map / .length 崩溃。
  const selectedNodes = Array.isArray(selectedRun?.nodes) ? selectedRun.nodes : [];

  if (loading) {
    return (
      <div style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        height: "200px",
        color: "#64748b",
      }}>
        Loading run history...
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "12px", height: "100%", overflow: "hidden" }}>
      {/* Header */}
      <div style={{
        display: "flex",
        gap: "12px",
        alignItems: "center",
        padding: "12px 16px",
        background: "#0f172a",
        borderRadius: "8px",
        border: "1px solid #1e293b",
      }}>
        <button
          onClick={onBack}
          style={{
            padding: "6px 12px",
            background: "#1e293b",
            border: "1px solid #334155",
            borderRadius: "6px",
            color: "#94a3b8",
            fontSize: "12px",
            cursor: "pointer",
          }}
        >
          ← Back
        </button>
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: "14px", fontWeight: 600, color: "#e2e8f0" }}>
            📊 {workflowName}
          </div>
          <div style={{ fontSize: "11px", color: "#64748b" }}>
            {runs.length} run{runs.length !== 1 ? "s" : ""} recorded
          </div>
        </div>
      </div>

      {/* Error banner：接口形状不对 / 后端报错时保留可诊断信息，而不是静默空列表 */}
      {error && (
        <div style={{
          display: "flex",
          alignItems: "center",
          gap: "8px",
          padding: "8px 12px",
          background: "#2a1215",
          border: "1px solid #7f1d1d",
          borderRadius: "6px",
          color: "#fca5a5",
          fontSize: "12px",
        }}>
          <span>⚠</span>
          <span>Failed to load run history: {error}</span>
          <button
            onClick={() => loadRuns()}
            style={{
              marginLeft: "auto",
              padding: "2px 8px",
              background: "transparent",
              border: "1px solid #7f1d1d",
              borderRadius: "4px",
              color: "#fca5a5",
              fontSize: "11px",
              cursor: "pointer",
            }}
          >
            Retry
          </button>
        </div>
      )}

      {/* Main content */}
      <div style={{
        display: "grid",
        gridTemplateColumns: selectedRun ? (isNarrow ? "1fr" : "300px 1fr") : "1fr",
        gap: "12px",
        flex: 1,
        minHeight: 0,
        overflow: "hidden",
      }}>
        {/* Run list */}
        <div style={{
          display: "flex",
          flexDirection: "column",
          gap: "8px",
          overflowY: "auto",
          padding: "8px",
          background: "#0a0f1a",
          borderRadius: "8px",
          border: "1px solid #1e293b",
          // Custom scrollbar styling
          scrollbarWidth: "thin",
          scrollbarColor: "#334155 #0a0f1a",
        }}>
          {runs.length === 0 ? (
            <div style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: "8px",
              padding: "32px",
              color: "#475569",
              fontSize: "12px",
            }}>
              <span style={{ fontSize: "24px" }}>📊</span>
              <span>No runs recorded yet</span>
              <span style={{ fontSize: "10px" }}>Run this workflow to see history</span>
            </div>
          ) : (
            runs.map(run => {
              const isSelected = selectedRun?.id === run.id;
              const nodes = Array.isArray(run.nodes) ? run.nodes : [];
              const successCount = nodes.filter(n => n.status === "completed" || n.status === "passed").length;

              return (
                <div
                  key={run.id}
                  onClick={() => setSelectedRun(isSelected ? null : run)}
                  style={{
                    padding: "12px",
                    background: isSelected ? "#1e293b" : "#0f172a",
                    border: `1px solid ${isSelected ? "#38bdf8" : "#1e293b"}`,
                    borderRadius: "6px",
                    cursor: "pointer",
                    transition: "all 0.15s ease",
                  }}
                >
                  {/* Time and status */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
                    <span style={{ fontSize: "12px", fontWeight: 600, color: "#e2e8f0" }}>
                      {formatTime(run.completedAt)}
                    </span>
                    <span style={{
                      padding: "2px 8px",
                      borderRadius: "4px",
                      fontSize: "10px",
                      fontWeight: 600,
                      background: `${getStatusColor(run.status)}20`,
                      color: getStatusColor(run.status),
                    }}>
                      {run.status.toUpperCase()}
                    </span>
                  </div>

                  {/* Duration and node count */}
                  <div style={{ display: "flex", gap: "12px", fontSize: "11px", color: "#64748b", marginBottom: "8px" }}>
                    <span>⏱ {formatDuration(run.totalDuration ?? 0)}</span>
                    <span>📦 {successCount}/{nodes.length} nodes</span>
                  </div>

                  {/* Mini node status bar */}
                  <div style={{ display: "flex", gap: "2px" }}>
                    {nodes.slice(0, 10).map((node, i) => (
                      <div
                        key={i}
                        style={{
                          flex: 1,
                          height: "4px",
                          borderRadius: "2px",
                          background: getNodeStatusColor(node.status),
                        }}
                      />
                    ))}
                    {nodes.length > 10 && (
                      <span style={{ fontSize: "9px", color: "#64748b", marginLeft: "4px" }}>
                        +{nodes.length - 10}
                      </span>
                    )}
                  </div>

                  {/* Delete button */}
                  {isSelected && (
                    <button
                      onClick={(e) => handleDeleteRun(e, run.id)}
                      disabled={deleting === run.id}
                      style={{
                        marginTop: "8px",
                        padding: "4px 8px",
                        background: "transparent",
                        border: "1px solid #334155",
                        borderRadius: "4px",
                        color: deleting === run.id ? "#f87171" : "#64748b",
                        fontSize: "10px",
                        cursor: "pointer",
                        width: "100%",
                      }}
                    >
                      {deleting === run.id ? "Deleting..." : "🗑 Delete Run"}
                    </button>
                  )}
                </div>
              );
            })
          )}
        </div>

        {/* Node details panel */}
        {selectedRun && (
          <div style={{
            display: "flex",
            flexDirection: "column",
            gap: "8px",
            overflowY: "auto",
            padding: "12px",
            background: "#0a0f1a",
            borderRadius: "8px",
            border: "1px solid #1e293b",
            // Custom scrollbar styling
            scrollbarWidth: "thin",
            scrollbarColor: "#334155 #0a0f1a",
          }}>
            <div style={{ fontSize: "12px", fontWeight: 600, color: "#475569", marginBottom: "8px" }}>
              Node Details ({selectedNodes.length} nodes)
            </div>

            {selectedNodes.map((node) => (
              <WorkflowNodeDetailCard key={node.nodeId} node={node} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
