/**
 * 工作流「节点类型 / 运行状态」的**唯一视觉权威源**（方案 A 共享模块）。
 *
 * 两个视图（designer runs tab 的 WorkflowRunHistory、工作台 workflow tab 的 QwfRunFlow）
 * 以及编辑器（WorkflowListView / WorkflowDesigner / NodeConfigPanel / useNodeExecutionStyle）
 * 都从这里取色与图标，不要再在组件里各写一份。
 *
 * 编码约定（用户 m12113 拍板）：
 *   - 类型 = 身份：底色（类型色 6~10% 透明）+ 图标（emoji）+ 形状（DAG）
 *   - 状态 = 结果：2px 描边（状态色）+ 角标（mark）
 *   - running 统一蓝色 #38bdf8（曾经 useNodeExecutionStyle 里是绿色）
 *
 * 类型词表与上游对齐（改这里之前先看）：
 *   vendor/OpenQWF/qwf/const.py       → OP_TO_NODE
 *   vendor/OpenQWF/qwf/compile.py     → node_type_for（read{mode:fit}→analyze、say/notify 按 channel）
 *   vendor/OpenQWF/qwf/canvas_ir.py   → ir_to_canvas（未支持 op → dsl_unknown）
 * 上游新增类型时只改本文件（其余组件自动跟随）。
 *
 * 本文件是纯数据 + 纯函数：不引 React、不依赖 CSS 文件，可在任何端复用。
 */

export type NodeShape = "rect" | "diamond" | "hex";
export type NodeGroup = "measure" | "analyze" | "judge" | "act" | "io";

export interface NodeTypeMeta {
  /** 画布/运行记录的 type 值（与上游 OP_TO_NODE 一致） */
  type: string;
  /** 中文短名（卡片/图例） */
  label: string;
  /** 英文名（编辑器下拉/表单，沿用改造前文案） */
  enLabel: string;
  icon: string;
  /** 类型色：底色 + 图标 */
  color: string;
  shape: NodeShape;
  group: NodeGroup;
}

/** 节点类型色板（16 类，全部互不相同；相近色由形状/图标二次区分）。 */
export const NODE_TYPE_META: Record<string, NodeTypeMeta> = {
  experiment: { type: "experiment", label: "实验", enLabel: "Experiment", icon: "🔬", color: "#38bdf8", shape: "rect", group: "measure" },
  contrast: { type: "contrast", label: "对比度读出", enLabel: "Contrast", icon: "🎯", color: "#22d3ee", shape: "rect", group: "measure" },
  analyze: { type: "analyze", label: "分析", enLabel: "Analyze", icon: "📊", color: "#06b6d4", shape: "rect", group: "analyze" },
  quality_gate: { type: "quality_gate", label: "判据门", enLabel: "Quality Gate", icon: "✅", color: "#f59e0b", shape: "diamond", group: "judge" },
  decision: { type: "decision", label: "决策", enLabel: "LLM Decision", icon: "🧠", color: "#ec4899", shape: "diamond", group: "judge" },
  llm: { type: "llm", label: "LLM 调用", enLabel: "LLM Call", icon: "💬", color: "#a78bfa", shape: "rect", group: "judge" },
  adjust_params: { type: "adjust_params", label: "参数调整", enLabel: "Adjust Params", icon: "⚙️", color: "#f97316", shape: "rect", group: "act" },
  image_analysis: { type: "image_analysis", label: "图像分析", enLabel: "Image Analysis", icon: "🖼", color: "#14b8a6", shape: "rect", group: "analyze" },
  image_classification: { type: "image_classification", label: "图像分类", enLabel: "Image Classification", icon: "🏷", color: "#f43f5e", shape: "rect", group: "analyze" },
  notify: { type: "notify", label: "通知", enLabel: "Notify", icon: "📢", color: "#34d399", shape: "rect", group: "io" },
  print: { type: "print", label: "打印", enLabel: "Print", icon: "📝", color: "#94a3b8", shape: "rect", group: "io" },
  code: { type: "code", label: "代码", enLabel: "Code", icon: "🐍", color: "#eab308", shape: "rect", group: "act" },
  while: { type: "while", label: "循环", enLabel: "While Loop", icon: "🔄", color: "#8b5cf6", shape: "rect", group: "act" },
  parallel: { type: "parallel", label: "并行", enLabel: "Parallel", icon: "⚡", color: "#facc15", shape: "hex", group: "act" },
  context: { type: "context", label: "上下文", enLabel: "Context", icon: "📦", color: "#64748b", shape: "hex", group: "io" },
  dsl_unknown: { type: "dsl_unknown", label: "未支持 DSL", enLabel: "DSL（画布暂不支持）", icon: "🧱", color: "#ef4444", shape: "hex", group: "io" },
};

/** 图例/面板排序（粗到细：测量 → 分析 → 判据 → 动作 → IO）。 */
export const NODE_TYPE_ORDER: string[] = [
  "experiment", "contrast", "analyze", "quality_gate", "decision", "llm",
  "adjust_params", "image_analysis", "image_classification", "notify", "print",
  "code", "while", "parallel", "context", "dsl_unknown",
];

export interface StatusMeta {
  label: string;
  /** 状态色：2px 描边 + 角标 */
  color: string;
  mark: string;
}

export const STATUS_META: Record<string, StatusMeta> = {
  pending: { label: "待执行", color: "#64748b", mark: "" },
  queued: { label: "排队中", color: "#64748b", mark: "" },
  running: { label: "执行中", color: "#38bdf8", mark: "●" },
  completed: { label: "完成", color: "#22c55e", mark: "✓" },
  passed: { label: "通过", color: "#22c55e", mark: "✓" },
  success: { label: "成功", color: "#22c55e", mark: "✓" },
  failed: { label: "失败", color: "#f87171", mark: "✕" },
  error: { label: "异常", color: "#f87171", mark: "!" },
  skipped: { label: "跳过", color: "#f59e0b", mark: "⊘" },
  cancelled: { label: "取消", color: "#a78bfa", mark: "○" },
  blocked: { label: "阻塞", color: "#ef4444", mark: "⛔" },
  timeout: { label: "超时", color: "#f97316", mark: "⏱" },
};

const UNKNOWN_TYPE: NodeTypeMeta = NODE_TYPE_META.dsl_unknown;
const UNKNOWN_STATUS: StatusMeta = STATUS_META.pending;

/** type → 元数据（未知类型兜底 dsl_unknown，不要抛错）。 */
export function nodeMeta(type?: string | null): NodeTypeMeta {
  const key = (type || "").trim();
  return NODE_TYPE_META[key] || UNKNOWN_TYPE;
}

/** status → 元数据（大小写/同义词容错）。 */
export function statusMeta(status?: string | null): StatusMeta {
  const key = (status || "").trim().toLowerCase();
  if (!key) return UNKNOWN_STATUS;
  if (STATUS_META[key]) return STATUS_META[key];
  if (key.includes("fail") || key.includes("error")) return STATUS_META.failed;
  if (key.includes("run")) return STATUS_META.running;
  if (key.includes("complete") || key.includes("pass") || key.includes("success") || key.includes("done")) {
    return STATUS_META.completed;
  }
  if (key.includes("skip")) return STATUS_META.skipped;
  if (key.includes("cancel")) return STATUS_META.cancelled;
  if (key.includes("block")) return STATUS_META.blocked;
  return UNKNOWN_STATUS;
}

export interface ResolvedNodeStyle {
  icon: string;
  /** 类型色（底色/图标） */
  typeColor: string;
  /** 状态色（2px 描边/角标） */
  statusColor: string;
  typeLabel: string;
  statusLabel: string;
  statusMark: string;
  /** 类型色 10% 透明，作为节点底色 */
  tint: string;
  shape: NodeShape;
  nodeType: NodeTypeMeta;
  status: StatusMeta;
}

/** 类型 10% 透明底色（hex → rgba）。 */
export function tintOf(hex: string, alpha = 0.1): string {
  const m = /^#([0-9a-fA-F]{6})$/.exec(hex.trim());
  if (!m) return "rgba(100,116,139,0.1)";
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return `rgba(${r},${g},${b},${alpha})`;
}

/** 一次拿到「图标 + 类型色 + 状态色 + 文案」——渲染节点的唯一入口。 */
export function resolveNodeStyle(type?: string | null, status?: string | null): ResolvedNodeStyle {
  const t = nodeMeta(type);
  const s = statusMeta(status);
  return {
    icon: t.icon,
    typeColor: t.color,
    statusColor: s.color,
    typeLabel: t.label,
    statusLabel: s.label,
    statusMark: s.mark,
    tint: tintOf(t.color, 0.1),
    shape: t.shape,
    nodeType: t,
    status: s,
  };
}

/** `.qwf` 的 op → 画布节点类型（列表页只拿到 op 种类时用它出图标）。 */
export const OP_TO_NODE_TYPE: Record<string, string> = {
  measure: "experiment",
  run: "experiment",
  read: "contrast",
  analyze: "analyze",
  assert: "quality_gate",
  decide: "decision",
  ask: "llm",
  classify: "image_classification",
  vlm: "image_analysis",
  let: "context",
  apply: "adjust_params",
  say: "print",
  notify: "notify",
  code: "code",
  repeat: "while",
  if: "decision",
};

export function nodeTypeFromOp(op?: string | null): string {
  const key = (op || "").trim();
  return OP_TO_NODE_TYPE[key] || key || "dsl_unknown";
}

// ── 时间/时长：run 记录的 completedAt / startedAt / failedAt 都可能缺失 ──────────

/** 任意时间字段 → 毫秒；无效返回 null（不要让它把渲染打崩）。 */
export function safeMs(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  const ms = new Date(value as string).getTime();
  return Number.isFinite(ms) ? ms : null;
}

/** 时间显示：缺字段显示「—」，绝不抛 `Invalid time value`。 */
export function formatRunTime(value: unknown, opts?: { withSeconds?: boolean }): string {
  const ms = safeMs(value);
  if (ms === null) return "—";
  return new Date(ms).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    ...(opts?.withSeconds ? { second: "2-digit" as const } : {}),
  });
}

/** 时长显示：`850ms` / `12.3s` / `2m 5s`；无效显示「—」。 */
export function formatDurationMs(ms: unknown): string {
  const v = typeof ms === "number" ? ms : safeMs(ms);
  if (v === null || !Number.isFinite(v) || v < 0) return "—";
  if (v < 1000) return `${Math.round(v)}ms`;
  if (v < 60000) return `${(v / 1000).toFixed(1)}s`;
  return `${Math.floor(v / 60000)}m ${Math.round((v % 60000) / 1000)}s`;
}
