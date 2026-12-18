/**
 * 测控控制台「恢复运行前参数 / 应用运行后参数」按钮专用 API 客户端。
 *
 * 为什么不写进 `src/lib/api.ts`：那个文件正在并行修改（t9），这里单开一个
 * 最小模块，只覆盖这两个按钮需要的三个只读/写端点。全部走微服务代理，
 * 前端不 import 厂商库、不直接写 registry。
 *
 *   POST /api/quantum/qwf/snap      {name[,dataset]} 现场快照 / DataVault 历史快照
 *   POST /api/quantum/qwf/rollback  {name,before,after?,actor,confirm} 六闸写回
 *   POST /api/quantum/qubit/runs    {qubit,limit,...} 该比特历史运行记录
 *
 * 真源：quantum_service :3003。
 */

import { CONTROL_API_BASE } from "@/lib/controlApi";

/** /qwf/snap 返回（只列按钮用到字段）。 */
export interface QwfSnapResponse {
  success?: boolean;
  name?: string;
  dataset?: number;
  session_path?: string[] | string | null;
  source?: string;
  /** 摊平后的 registry：{"f10":..., "PiGate.amp":...}。 */
  registry?: Record<string, unknown>;
  keys?: string[];
  error?: string;
  dataset_keys?: string[];
}

/** /qwf/rollback 返回（只列报告展示字段）。 */
export interface QwfRollbackResponse {
  success?: boolean;
  name?: string;
  mode?: string;
  dry_run?: boolean;
  changes?: Array<{ key: string; from: unknown; to: unknown; kind?: string }>;
  restored?: Array<{ key: string; from?: unknown; to?: unknown; ok?: boolean }>;
  skipped?: Array<{ key: string; reason?: string }>;
  needs_confirmation?: Array<{ key: string; reason?: string }>;
  notes?: string[];
  errors?: string[];
  error?: string;
  [k: string]: unknown;
}

/** /qubit/runs 返回（只列找数据集编号用到字段）。 */
export interface QubitRunsResponse {
  success?: boolean;
  runs?: Array<{
    run_id?: string;
    dataset_ids?: number[];
    started_at?: number;
    status?: string;
    [k: string]: unknown;
  }>;
  error?: string;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${CONTROL_API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
    cache: "no-store",
  });
  const data = (await res.json().catch(() => ({}))) as T & { error?: string };
  if (!res.ok) {
    throw new Error(data?.error || `${path} → HTTP ${res.status}`);
  }
  return data;
}

export const paramRecoveryApi = {
  /** 现场快照（不传 dataset）。 */
  snapNow: (name: string) =>
    postJson<QwfSnapResponse>("/api/quantum/qwf/snap", { name }),

  /**
   * 从 DataVault dataset.parameters 反查该比特的历史 registry 快照。
   * 服务端去 `{name}.` 前缀后摊平；零配置、不碰硬件。
   */
  snapFromDataset: (name: string, dataset: number) =>
    postJson<QwfSnapResponse>("/api/quantum/qwf/snap", { name, dataset }),

  /**
   * 六闸写回：把 `before` 的值写回现场。
   * after 省略 → 服务端自动拍现场快照做 diff；
   * 不传 policy → 用后端完整默认策略（discriminator.* 永不回滚、timing.* 只报告）。
   */
  rollback: (payload: {
    name: string;
    before: Record<string, unknown>;
    actor: string;
    confirm?: boolean;
    dry_run?: boolean;
  }) =>
    postJson<QwfRollbackResponse>("/api/quantum/qwf/rollback", {
      confirm: true,
      ...payload,
    }),

  /** 该比特历史运行记录（按时间新→旧），用于找数据集编号。 */
  runs: (name: string, limit = 50) =>
    postJson<QubitRunsResponse>("/api/quantum/qubit/runs", {
      qubit: name,
      limit,
    }),
};
