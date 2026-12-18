import { CSSProperties } from 'react';
import { statusMeta } from '../lib/workflowNodeStyle';

export type NodeStatus = 'idle' | 'running' | 'completed' | 'failed' | 'passed' | 'skipped';

export function useNodeExecutionStyle(status?: NodeStatus, selected?: boolean) {
  // 状态色统一来自共享模块（running 统一蓝 #38bdf8，skipped 统一琥珀 #f59e0b）
  const statusColor =
    status && status !== 'idle'
      ? statusMeta(status).color
      : selected
        ? '#38bdf8'
        : '#475569';

  const statusClass = status ? `node-status-${status}` : '';

  const containerStyle: CSSProperties = {
    background: '#0f172a',
    border: `2px solid ${statusColor}`,
    borderRadius: '8px',
    transition: 'all 0.3s ease',
  };

  return { statusColor, statusClass, containerStyle };
}
