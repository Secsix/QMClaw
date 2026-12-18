/**
 * src/services/serviceProxy.ts - Express 服务代理
 *
 * 统一代理请求到各微服务
 * 设计原则：简单、可靠、易维护
 */

import { Router, Request, Response } from 'express';
import { AsyncLocalStorage } from 'async_hooks';
import { execFile } from 'child_process';
import * as path from 'path';

// ─────────────────────────────────────────────────────────────────────────────
// traceId 贯穿（阶段 3）
// 每个进入 /api 的请求生成或透传 X-Trace-Id，代理到微服务时带上同一 trace，
// 并在响应头回写，便于把 Express → workflow → task_queue → quantum 串起来。
// ─────────────────────────────────────────────────────────────────────────────

const TRACE_HEADER = 'X-Trace-Id';
const TRACE_MAX_LEN = 64;

const traceStorage = new AsyncLocalStorage<string>();

/** 清洗 trace id：只保留字母数字与 -_.:，最长 64 */
export function normalizeTraceId(value: unknown): string {
  if (typeof value !== 'string') return '';
  const raw = value.trim();
  if (!raw) return '';
  const safe = raw.replace(/[^A-Za-z0-9\-_.:]/g, '');
  return safe.slice(0, TRACE_MAX_LEN);
}

/** 生成新的 trace id */
export function newTraceId(): string {
  const hex = Array.from({ length: 12 }, () =>
    Math.floor(Math.random() * 16).toString(16)).join('');
  return `t-${hex}`;
}

/** 从请求头取 trace id（数组取首个） */
export function traceIdFromRequest(req: Request): string {
  const raw = req.headers['x-trace-id'];
  const first = Array.isArray(raw) ? raw[0] : raw;
  return normalizeTraceId(first);
}

// ─────────────────────────────────────────────────────────────────────────────
// 类型定义
// ─────────────────────────────────────────────────────────────────────────────

interface ServiceConfig {
  host: string;
  port: number;
  /** 默认超时时间 (毫秒) */
  defaultTimeout?: number;
}

// ─────────────────────────────────────────────────────────────────────────────
// 配置
// ─────────────────────────────────────────────────────────────────────────────

const SERVICES: Record<string, ServiceConfig> = {
  llm: { host: 'localhost', port: 3006, defaultTimeout: 60000 },
  quantum: { host: 'localhost', port: 3003, defaultTimeout: 120000 },
  analysis: { host: 'localhost', port: 3004, defaultTimeout: 60000 },
  agent: { host: 'localhost', port: 3005, defaultTimeout: 300000 },
  image: { host: 'localhost', port: 3007, defaultTimeout: 300000 },
  workflow: { host: 'localhost', port: 3008, defaultTimeout: 300000 },
  task_queue: { host: 'localhost', port: 3009, defaultTimeout: 30000 },
  qubitclient: { host: 'localhost', port: 3010, defaultTimeout: 120000 },
  qca: { host: 'localhost', port: 3011, defaultTimeout: 300000 },
  lqcs_gateway: { host: 'localhost', port: 3013, defaultTimeout: 60000 },
};

// ─────────────────────────────────────────────────────────────────────────────
// 熔断器 - 防止级联故障
// ─────────────────────────────────────────────────────────────────────────────

interface CircuitBreaker {
  failures: number;
  lastFailure: number;
  state: 'closed' | 'open' | 'half-open';
}

const CIRCUIT_BREAKER_THRESHOLD = 5;           // 失败 5 次后断路
const CIRCUIT_BREAKER_TIMEOUT = 30000;         // 30 秒后尝试半开
const circuitBreakers: Record<string, CircuitBreaker> = {};

// 获取熔断器状态
function getCircuitBreaker(name: string): CircuitBreaker {
  if (!circuitBreakers[name]) {
    circuitBreakers[name] = { failures: 0, lastFailure: 0, state: 'closed' };
  }
  return circuitBreakers[name];
}

// 记录失败
function recordFailure(name: string): void {
  const cb = getCircuitBreaker(name);
  cb.failures++;
  cb.lastFailure = Date.now();
  if (cb.failures >= CIRCUIT_BREAKER_THRESHOLD) {
    cb.state = 'open';
    console.log(`[CircuitBreaker] ${name}: OPEN (failures=${cb.failures})`);
  }
}

// 记录成功
function recordSuccess(name: string): void {
  const cb = getCircuitBreaker(name);
  cb.failures = 0;
  cb.state = 'closed';
}

// 检查是否可以请求
function canRequest(name: string): { allowed: boolean; reason?: string } {
  const cb = getCircuitBreaker(name);

  if (cb.state === 'closed') {
    return { allowed: true };
  }

  if (cb.state === 'open') {
    const elapsed = Date.now() - cb.lastFailure;
    if (elapsed >= CIRCUIT_BREAKER_TIMEOUT) {
      cb.state = 'half-open';
      console.log(`[CircuitBreaker] ${name}: HALF-OPEN (trying...)`);
      return { allowed: true };
    }
    return { allowed: false, reason: `Circuit open, retry in ${Math.ceil((CIRCUIT_BREAKER_TIMEOUT - elapsed) / 1000)}s` };
  }

  // half-open: allow one request to test
  return { allowed: true };
}

// ─────────────────────────────────────────────────────────────────────────────
// 核心代理
// ─────────────────────────────────────────────────────────────────────────────

/**
 * 代理请求到指定服务（带熔断保护和超时）
 */
async function proxyToService(
  serviceName: string,
  path: string,
  method: 'GET' | 'POST' | 'DELETE',
  body?: unknown,
  timeoutMs?: number,
  // 下发给微服务的查询串（不含 '?'）。传 '?' 或空串都会被忽略。
  // 之所以显式传：本函数只拼 path，不会自动带上浏览器的 search，
  // 像 /qubit/state_table?scope=pulse 这种按 scope 取表就会悄悄退化成单比特。
  query?: string
): Promise<{ ok: boolean; data?: unknown; error?: string }> {
  const service = SERVICES[serviceName];

  if (!service) {
    return { ok: false, error: `Unknown service: ${serviceName}` };
  }

  // 检查熔断器
  const { allowed, reason } = canRequest(serviceName);
  if (!allowed) {
    return { ok: false, error: `Service unavailable: ${reason}` };
  }

  const search = (query ?? '').replace(/^\?/, '');
  const url = `http://${service.host}:${service.port}${path}${search ? `?${search}` : ''}`;
  const timeout = timeoutMs ?? service.defaultTimeout ?? 30000;
  const traceId = traceStorage.getStore();

  try {
    const controller = new AbortController();
    const timeoutHandle = setTimeout(() => controller.abort(), timeout);

    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (traceId) headers[TRACE_HEADER] = traceId;

    const response = await fetch(url, {
      method,
      headers,
      body: body != null ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    clearTimeout(timeoutHandle);

    // 任何 HTTP 错误都记录为失败
    if (!response.ok) {
      recordFailure(serviceName);
      const data = await response.json().catch(() => ({}));
      return { ok: false, error: data.error || `HTTP ${response.status}` };
    }

    recordSuccess(serviceName);
    const data = await response.json();
    return { ok: true, data };
  } catch (err: unknown) {
    const error = err instanceof Error ? err : new Error(String(err));

    recordFailure(serviceName);

    if (error.name === 'AbortError') {
      return { ok: false, error: `Timeout after ${timeout}ms` };
    }

    return { ok: false, error: error.message };
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// 路由
// ─────────────────────────────────────────────────────────────────────────────

export function createServiceProxy() {
  const proxy = Router();

  // ── traceId 中间件（必须最先注册，包裹全部 81 个路由）────────────────────
  proxy.use((req: Request, res: Response, next: (err?: unknown) => void) => {
    const traceId = traceIdFromRequest(req) || newTraceId();
    res.setHeader(TRACE_HEADER, traceId);
    traceStorage.run(traceId, () => next());
  });

  // ── LLM 服务 ───────────────────────────────────────────────────────────────

  proxy.post('/llm/chat', async (req, res) => {
    const result = await proxyToService('llm', '/chat', 'POST', req.body, 60000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/llm/models', async (_req, res) => {
    const result = await proxyToService('llm', '/models', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/llm/stats', async (_req, res) => {
    const result = await proxyToService('llm', '/stats', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 量子测控服务 ───────────────────────────────────────────────────────────

  proxy.post('/quantum/connect', async (req, res) => {
    const result = await proxyToService('quantum', '/connect', 'POST', req.body, 120000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/status', async (_req, res) => {
    const result = await proxyToService('quantum', '/status', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/qubits', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubits', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 芯片视图（只读）：四片网格拓扑从 registry.sqlite 推导，人工校正在
  // config/chip_topology.json；状态区分从 run-records/workflow-runs 聚合。
  // 两条都只转发 GET；state 端点的 window/since/until 用 URLSearchParams 透传。
  proxy.get('/quantum/qubit/chips', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/chips', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/qubit/chips/state', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService('quantum', '/qubit/chips/state', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 标定批次列表（B′）：批次由 workflow-runs 实时派生，不落盘；只转发 GET。
  proxy.get('/quantum/qubit/chips/batches', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService('quantum', '/qubit/chips/batches', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 人工标注台账（B1）：与实测真值分层存放，绝不覆盖 run 真值。
  // GET 只读；写入端点默认干跑（dry_run=true），落盘需 confirm=true。
  proxy.get('/quantum/qubit/chips/manual', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/chips/manual', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/chips/manual/write', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/chips/manual/write', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/chips/manual/rollback', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/chips/manual/rollback', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 导出对照表：程序结论（verdict）与人工标注（manual_status）列名分开。
  proxy.get('/quantum/qubit/chips/manual/export', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService('quantum', '/qubit/chips/manual/export', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/experiments', async (_req, res) => {
    const result = await proxyToService('quantum', '/experiments', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/execute', async (req, res) => {
    const result = await proxyToService('quantum', '/execute', 'POST', req.body, 300000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 作业轮询（阶段 19：/execute 默认 producer 化后，结果从这里取）──────
  // 后端默认返回 { status: "queued", job_id, run_id }，前端拿到 job_id 后轮询这里，
  // 完成态的 result 已带上 dataset_ids / trace_id / execute_mode（见 OPERATIONS §3.19）。
  proxy.get('/quantum/jobs/:id', async (req, res) => {
    const id = encodeURIComponent(req.params.id);
    // 逐点增量查询（?since=ISO8601 或毫秒时间戳）必须透传，否则后端恒返回全量/不支持
    const search = req.originalUrl.includes('?') ? req.originalUrl.split('?')[1] : '';
    const result = await proxyToService('quantum', `/jobs/${id}`, 'GET', undefined, undefined, search);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/jobs/:id/stop', async (req, res) => {
    const id = encodeURIComponent(req.params.id);
    const result = await proxyToService('quantum', `/jobs/${id}/stop`, 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/jobs/:id/abandon', async (req, res) => {
    const id = encodeURIComponent(req.params.id);
    const result = await proxyToService('quantum', `/jobs/${id}/abandon`, 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 作业列表（测控总览页用：当前在跑 / 刚跑完的实验）──────────────────
  // 只读，不含 result 明细（明细走 /quantum/jobs/:id）。
  proxy.get('/quantum/jobs', async (_req, res) => {
    const result = await proxyToService('quantum', '/jobs', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 比特状态机（测控总览页的状态转移图）──────────────────────────────
  // 状态机口径唯一真源在 services/common/qubit_state.py，前端只读不改。
  // ?scope=qubit|pair|pulse|tunable：状态图有几张随芯片能力变化，前端按 scope 取表。
  proxy.get('/quantum/qubit/state-table', async (req, res) => {
    const query = req.originalUrl.split('?')[1] ?? '';
    const result = await proxyToService('quantum', '/qubit/state_table', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 实验语义层（2026-11-26 收口）：调用方只认 kind，不再自己拼 vendor 代码
  proxy.get('/quantum/experiments/catalog', async (req, res) => {
    const query = req.originalUrl.split('?')[1] ?? '';
    const result = await proxyToService('quantum', '/experiments/catalog', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/experiments/run', async (req, res) => {
    const result = await proxyToService('quantum', '/experiments/run', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/qubit/scopes', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/scopes', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/state', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/state', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 只读：摊平某个 qubit 的完整 registry 树（含 timing.* 等 /qubit/params 拿不到的键）。
  // 真源在 quantum_service :3003 的 _handle_qubit_registry，后端只读、不碰硬件、
  // 不受写闸门约束；前端拿到的是副本，编辑只在本地预览，不写回真机。
  proxy.post('/quantum/qubit/registry', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/registry', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // QWF 外快照：传 {name} 读现场 registry；传 {name, dataset} 从 DataVault
  // dataset.parameters 反查该比特的历史快照（去掉 `{name}.` 前缀）。只读，
  // 供控制台「恢复运行前参数 / 应用运行后参数」按钮构造 rollback 的 before。
  proxy.post('/quantum/qwf/snap', async (req, res) => {
    const result = await proxyToService('quantum', '/qwf/snap', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // QWF 外回滚：before(历史快照) + after(省略则现场拍) → diff → plan_rollback →
  // 复用六闸端点逐键写回，actor 写进 registry_writes.jsonl。真写需服务端
  // mode=auto + allow_set_params=true（人手工开闸）；默认 shadow 只报告。
  proxy.post('/quantum/qwf/rollback', async (req, res) => {
    const result = await proxyToService('quantum', '/qwf/rollback', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 白名单写回真机：只放行 registry_bounds.json 白名单内的键，且服务端再校验
  // 单次改动幅度 + 写闸门（allow_set_params，默认 false）。真源在
  // quantum_service :3003 的 _handle_qubit_registry_write。
  proxy.post('/quantum/qubit/registry/write', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/registry/write', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 参数回写方案 C（仅 q2ld3）：候选扫描只读；apply 复用上面同一条服务端
  // 白名单写回闸门路径（registry/writes 六道闸门 + 独立审计），不绕过 allow_set_params。
  // agent / 前端 / 插件只准调这两个端点，不得直接 import 厂商库或写 registry。
  proxy.post('/quantum/qubit/registry/writeback/preview', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/registry/writeback/preview', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/registry/writeback/apply', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/registry/writeback/apply', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // A4 审计列表：A3 的只读查询端点（quantum_service :3003）经网关暴露。
  // 只转发 GET；审计记录只由 apply 端点内部产生，不开放 POST 写入口。
  // name/qubit/since/until/result/limit 原样透传，前端才能按比特/时间/结果筛选。
  proxy.get('/quantum/qubit/registry/writeback/records', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService(
      'quantum', '/qubit/registry/writeback/records', 'GET', undefined, undefined, query
    );
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 演练证据（manual evidence）：控制台演示用的可持久化证据通道（BACKLOG O8）。
  // 合流时真实证据优先，演练证据只补缺；前端据此标注「这条不是实测」。
  proxy.get('/quantum/qubit/evidence', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/evidence', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/evidence', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/evidence', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/evidence/reset', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/evidence/reset', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 状态机路由判定（纯计算不执行）：候选动作 → 闸门 → 剪枝 → G0–G4 决策。
  // 真源在 services/common/router.py；workflow_service 的 state_route 节点也调它。
  proxy.post('/quantum/qubit/route', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/route', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // pair（双比特 CZ）scope（BACKLOG O5 / 设计稿 §8）：结构与判据可跑，
  // 执行层 HOLD —— dsl_support=false，DSL 表达不了「2 比特 + 1 耦合器」。
  proxy.get('/quantum/qubit/pair/state-table', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/pair/state_table', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/pair/state', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/pair/state', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // pair 路由判定：非 reject 一律改判 hold/G4 + dsl_gap（不假装可执行）
  proxy.post('/quantum/qubit/pair/route', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/pair/route', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 控制台演示剧本（单比特 → CZ）：起作业 + 读进度。
  // 剧本定义在 services/common/demo_scenario.py，编排器在 services/quantum_service/demo_runner.py。
  // 这条路径只写「演练证据」通道，CZ 指标 source=sim，不冒充台账实测。
  proxy.post('/quantum/demo/scenario', async (req, res) => {
    const result = await proxyToService('quantum', '/demo/scenario', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/demo/scenario/status', async (req, res) => {
    // query 必须是字符串（proxyToService 只拼 path，不会自动带浏览器的 search）。
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService(
      'quantum',
      '/demo/scenario/status',
      'GET',
      undefined,
      undefined,
      query
    );
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 真机单比特全流程调控：起作业 + 读实时进度（编排器 real_tuneup_runner.py）。
  // 与 demo 的区别：不传 backend（走 :3003 /execute 真机）、不写演练通道、
  // 证据由 RunRecord 台账推导；写闸门仍由 quantum_service /execute 自己守。
  proxy.post('/quantum/tuneup/start', async (req, res) => {
    const result = await proxyToService('quantum', '/tuneup/start', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/tuneup/status', async (req, res) => {
    const result = await proxyToService('quantum', '/tuneup/status', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 模板库（BACKLOG O4 / 设计稿 §9）：出厂模板在 config/state_machine.json，
  // 实测成功率与晋退状态在 data/state_ledger/templates.json。这些端点是运维/前端用的，
  // 执行链路里 state_route 节点直接打 :3003，不经这里。
  proxy.get('/quantum/qubit/templates', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 统一模板目录（只读）：workflow .qwf 序列 + Tier2 单步模板聚合入口。
  // 筛选 kind/chip/qubit/scope/keyword，分页 limit<=200；不写盘、不解析步骤、不触发执行。
  proxy.get('/quantum/qubit/templates/catalog', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService('quantum', '/qubit/templates/catalog', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/outcome', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/outcome', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 模板回写（驾驭层跑完一轮就把「边 + 动作 + 成败」记进来）：
  // 连续成功攒够次数 → 模板 promoted → Router 的 G1 自动命中，不必再问人挑写法。
  proxy.post('/quantum/qubit/templates/write', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/write', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/refresh', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/refresh', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/retire', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/retire', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/reset', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/reset', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // Tier2 模板库管理写端点（与真机写闸门无关，但三步都写审计账本）：
  // enable=重新启用 retired 模板（幂等）/ update_scope=白名单内改适用范围与参数 / delete=二次确认硬删除。
  proxy.post('/quantum/qubit/templates/enable', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/enable', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/update_scope', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/update_scope', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/templates/delete', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/templates/delete', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // Tier3（大模型生成）→ Tier2（模板库）证据账本：本轮只记录不自动入库。
  // 证据明细 + 指纹聚合 + 建议提醒，供前端管理界面展示；record 只写账本，不碰模板库。
  proxy.get('/quantum/tier3/evidence', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const result = await proxyToService('quantum', '/qubit/tier3/evidence', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/tier3/evidence/record', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/tier3/evidence/record', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/tier3/suggestions/mark', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/tier3/suggestions/mark', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/assess', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/assess', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/runs', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/runs', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/qubit/capabilities', async (_req, res) => {
    const result = await proxyToService('quantum', '/qubit/capabilities', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/profile', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/profile', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/switch_session', async (req, res) => {
    const result = await proxyToService('quantum', '/switch_session', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/sessions', async (_req, res) => {
    const result = await proxyToService('quantum', '/sessions', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/session_tree', async (req, res) => {
    const maxDepth = parseInt((req.query.max_depth as string) ?? '5', 10);
    const result = await proxyToService('quantum', '/session_tree', 'POST', { max_depth: maxDepth });
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/qubit/params', async (req, res) => {
    const name = req.query.name as string;
    if (!name) {
      return res.status(400).json({ error: 'Missing parameter: name' });
    }
    const result = await proxyToService('quantum', '/qubit/params', 'POST', { name });
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/quantum/qubit/set_params', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/set_params', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  /** 把数据集里记录的寄存器快照写回量子比特（实验后对齐现场 / 回滚） */
  proxy.post('/quantum/qubit/apply_dataset', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/apply_dataset', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  /** 只读：算某个比特的读出对比度（contrast）。口径在 quantum_service 内部。 */
  proxy.post('/quantum/qubit/contrast', async (req, res) => {
    const result = await proxyToService('quantum', '/qubit/contrast', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/quantum/datasets', async (req, res) => {
    const path = req.query.path as string | undefined;
    const result = await proxyToService('quantum', '/datasets', 'POST', { path: path ?? null });
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 分析服务 ───────────────────────────────────────────────────────────────

  proxy.post('/analysis/plot', async (req, res) => {
    const result = await proxyToService('analysis', '/plot', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/plot/historical', async (req, res) => {
    const result = await proxyToService('analysis', '/plot/historical', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/plot/experiments', async (req, res) => {
    const result = await proxyToService('analysis', '/plot/experiments', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/stats', async (req, res) => {
    const result = await proxyToService('analysis', '/stats', 'POST', req.query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 语义拟合 / 指标换算 / 离线复现（阶段2 收口）
  proxy.post('/analysis/fit', async (req, res) => {
    const result = await proxyToService('analysis', '/fit', 'POST', req.body ?? {}, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/fit/kinds', async (_req, res) => {
    const result = await proxyToService('analysis', '/fit/kinds', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/metrics/convert', async (req, res) => {
    const result = await proxyToService('analysis', '/metrics/convert', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/metrics/schema', async (_req, res) => {
    const result = await proxyToService('analysis', '/metrics/schema', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/replay/datasets', async (req, res) => {
    const query = req.originalUrl.split('?')[1] ?? '';
    const result = await proxyToService('analysis', '/replay/datasets', 'GET', undefined, undefined, query);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/replay/plot', async (req, res) => {
    const result = await proxyToService('analysis', '/replay/plot', 'POST', req.body ?? {}, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/datasets', async (_req, res) => {
    const result = await proxyToService('analysis', '/datasets', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  /** 只读：单比特体检（离线读 DataVault 实测数据）。口径在 analysis_service 内部。 */
  proxy.post('/analysis/health/report', async (req, res) => {
    const result = await proxyToService('analysis', '/health/report', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 离线数据绘图 (新版 - 支持 qter.fitData 风格) ───────────────────────────

  proxy.post('/analysis/plot/offline/v2', async (req, res) => {
    const result = await proxyToService('analysis', '/plot/offline/v2', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 真 qter.fitData：lqcs env 子进程出图（analysis_service 本身在 base 环境）
  proxy.post('/analysis/plot/vendor/fitdata', async (req, res) => {
    const result = await proxyToService('analysis', '/plot/vendor/fitdata', 'POST', req.body ?? {}, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 变体生成 API ───────────────────────────────────────────────────────────────

  proxy.get('/analysis/variants/types', async (_req, res) => {
    const result = await proxyToService('analysis', '/variants/types', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/variants/generate', async (req, res) => {
    const result = await proxyToService('analysis', '/variants/generate', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/analysis/variants/list', async (req, res) => {
    const query = req.query;
    const sourceId = query.source_id as string | undefined;
    const path = sourceId ? `/variants/list?source_id=${encodeURIComponent(sourceId)}` : '/variants/list';
    const result = await proxyToService('analysis', path, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/analysis/variants/plot', async (req, res) => {
    const result = await proxyToService('analysis', '/variants/plot', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── Agent 服务 ─────────────────────────────────────────────────────────────

  proxy.post('/agent/chat', async (req, res) => {
    const result = await proxyToService('agent', '/chat', 'POST', req.body, 300000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/agent/tasks', async (_req, res) => {
    const result = await proxyToService('agent', '/tasks', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/agent/tools', async (_req, res) => {
    const result = await proxyToService('agent', '/tools', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 图像服务 ───────────────────────────────────────────────────────────────

  proxy.post('/image/classify/single', async (req, res) => {
    const result = await proxyToService('image', '/classify/single', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/image/classify/folder', async (req, res) => {
    const result = await proxyToService('image', '/classify/folder', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/image/train', async (req, res) => {
    const result = await proxyToService('image', '/train', 'POST', req.body, 600000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/image/model/info', async (_req, res) => {
    const result = await proxyToService('image', '/model/info', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 工作流服务 ─────────────────────────────────────────────────────────────

  proxy.get('/workflow/list', async (_req, res) => {
    const result = await proxyToService('workflow', '/workflows', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/create', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/create', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/run', async (req, res) => {
    const body = req.body || {};
    let workflowId = body.workflow_id || body.workflowId;
    // 前端直接提交 nodes（无 workflow_id）时，先自动创建工作流再运行
    if (!workflowId && Array.isArray(body.nodes)) {
      const created = await proxyToService('workflow', '/workflows/create', 'POST', {
        name: body.name || 'Untitled Workflow',
        nodes: body.nodes,
      });
      if (!created.ok || !created.data?.workflow_id) {
        res.status(502).json(created.data ?? { error: created.error || 'Failed to create workflow' });
        return;
      }
      workflowId = created.data.workflow_id;
    }
    if (!workflowId) {
      res.status(400).json({ error: 'workflow_id is required' });
      return;
    }
    const result = await proxyToService('workflow', '/workflows/run', 'POST', {
      workflow_id: workflowId,
      context: body.context || {},
    }, 300000);
    // 前端读取 workflowId（驼峰），后端返回 workflow_id（下划线）——补上驼峰字段
    if (result.ok) {
      const data: any = result.data || {};
      if (data.workflow_id && !data.workflowId) data.workflowId = data.workflow_id;
      res.status(200).json(data);
    } else {
      res.status(502).json(result.data ?? { error: result.error });
    }
  });

  proxy.post('/workflow/status', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/status', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/cancel', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/cancel', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── DSL（IR 层）────────────────────────────────────────────────────────────
  // validate / parse_qwf / ir_from_canvas 是纯计算，不碰硬件；
  // run_ir 只有显式传 dryRun:true 才安全，所以这里原样透传、不替调用方改默认值。

  proxy.post('/workflow/validate', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/validate', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/parse_qwf', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/parse_qwf', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/ir_from_canvas', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/ir_from_canvas', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── `.qwf` ⇄ 画布 ─────────────────────────────────────────────────────────
  // qwf_examples   列出服务端示例 .qwf（运行期 data/workflows/examples/，
  //                回落到仓库根 qwf_scripts/examples/——产品范例真正入库的地方）
  // qwf_to_canvas  .qwf 文本 → 画布节点图（IR 是中表示）
  // canvas_to_qwf  画布节点图 → .qwf 文本（带语义等价判定）

  proxy.get('/workflow/qwf_examples', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const path = `/workflows/qwf_examples${query ? `?${query}` : ''}`;
    const result = await proxyToService('workflow', path, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/qwf_examples', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/qwf_examples', 'POST', req.body || {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/qwf_to_canvas', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/qwf_to_canvas', 'POST', req.body || {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/canvas_to_qwf', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/canvas_to_qwf', 'POST', req.body || {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/stmt_to_qwf', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/stmt_to_qwf', 'POST', req.body || {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 工作流存档（`.qwf`）──────────────────────────────────────────────────
  // 存档统一是 `.qwf` 文本（服务端 data/workflows/*.qwf），
  // 画布快照 JSON 不再作为存档格式。

  proxy.get('/workflows', async (_req, res) => {
    const result = await proxyToService('workflow', '/workflows/saved', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/workflows/:id', async (req, res) => {
    const result = await proxyToService('workflow', `/workflows/saved/${encodeURIComponent(req.params.id)}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflows', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/saved', 'POST', req.body || {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.put('/workflows/:id', async (req, res) => {
    const body = { ...(req.body || {}), id: req.params.id };
    const result = await proxyToService('workflow', '/workflows/saved', 'POST', body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.delete('/workflows/:id', async (req, res) => {
    const result = await proxyToService('workflow', `/workflows/saved/${encodeURIComponent(req.params.id)}`, 'DELETE');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/workflow/run_ir', async (req, res) => {
    const result = await proxyToService('workflow', '/workflows/run_ir', 'POST', req.body);
    if (result.ok) {
      const data: any = result.data || {};
      // 与 /workflow/run 保持一致：前端读驼峰，后端给下划线
      if (data.workflow_id && !data.workflowId) data.workflowId = data.workflow_id;
      res.status(200).json(data);
    } else {
      res.status(502).json(result.data ?? { error: result.error });
    }
  });

  // ── 工作流历史记录 ─────────────────────────────────────────────────────────

  proxy.get('/workflow-runs', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const path = `/runs${query ? `?${query}` : ''}`;
    const result = await proxyToService('workflow', path, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/workflow-runs/stats/:workflowId', async (req, res) => {
    const result = await proxyToService('workflow', `/runs/stats/${req.params.workflowId}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.delete('/workflow-runs/workflow/:workflowId', async (req, res) => {
    const result = await proxyToService('workflow', `/runs/workflow/${req.params.workflowId}`, 'DELETE');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/workflow-runs/:runId', async (req, res) => {
    const result = await proxyToService('workflow', `/runs/${req.params.runId}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.delete('/workflow-runs/:runId', async (req, res) => {
    const result = await proxyToService('workflow', '/runs/delete', 'POST', { runId: req.params.runId });
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 任务队列服务 ───────────────────────────────────────────────────────────

  proxy.post('/tasks/submit', async (req, res) => {
    const result = await proxyToService('task_queue', '/submit', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/tasks/status', async (req, res) => {
    const result = await proxyToService('task_queue', '/status', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/tasks/list', async (req, res) => {
    const query = new URLSearchParams(req.query as Record<string, string>).toString();
    const path = `/list${query ? `?${query}` : ''}`;
    const result = await proxyToService('task_queue', path, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/tasks/cancel', async (req, res) => {
    const result = await proxyToService('task_queue', '/cancel', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/tasks/stats', async (_req, res) => {
    const result = await proxyToService('task_queue', '/stats', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 硬件通道（lane）：谁占着通道、谁在排队、租约还剩多久
  proxy.get('/tasks/lane', async (_req, res) => {
    const result = await proxyToService('task_queue', '/lane', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 强制释放租约：只在确认持有者已死/卡住时用
  proxy.post('/tasks/lease/release', async (req, res) => {
    const result = await proxyToService('task_queue', '/lease/release', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── QubitClient 服务 (VLM 图像分析) ──────────────────────────────────────────

  proxy.get('/qubitclient/health', async (_req, res) => {
    const result = await proxyToService('qubitclient', '/health', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/qubitclient/families', async (_req, res) => {
    const result = await proxyToService('qubitclient', '/families', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/describe', async (req, res) => {
    const result = await proxyToService('qubitclient', '/describe', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/classify', async (req, res) => {
    const result = await proxyToService('qubitclient', '/classify', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/reasoning', async (req, res) => {
    const result = await proxyToService('qubitclient', '/reasoning', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/assess_fit', async (req, res) => {
    const result = await proxyToService('qubitclient', '/assess_fit', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/extract_params', async (req, res) => {
    const result = await proxyToService('qubitclient', '/extract_params', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/evaluate', async (req, res) => {
    const result = await proxyToService('qubitclient', '/evaluate', 'POST', req.body, 180000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qubitclient/analyze_full', async (req, res) => {
    const result = await proxyToService('qubitclient', '/analyze_full', 'POST', req.body, 300000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── QCA 服务 ───────────────────────────────────────────────────────────────

  proxy.get('/qca/capabilities', async (_req, res) => {
    const result = await proxyToService('qca', '/capabilities', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/qca/schema/:name', async (req, res) => {
    const result = await proxyToService('qca', `/schema/${req.params.name}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qca/run', async (req, res) => {
    const result = await proxyToService('qca', '/run', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qca/lab', async (req, res) => {
    const result = await proxyToService('qca', '/lab', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/qca/history', async (req, res) => {
    const last = req.query.last ? `?last=${req.query.last}` : '';
    const type = req.query.type ? `?type=${req.query.type}` : '';
    const query = last || type ? (last + type) : '';
    const result = await proxyToService('qca', `/history${query}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/qca/history/:id', async (req, res) => {
    const result = await proxyToService('qca', `/history/${req.params.id}`, 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/qca/workflows', async (_req, res) => {
    const result = await proxyToService('qca', '/workflows', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/qca/chat', async (req, res) => {
    const result = await proxyToService('qca', '/chat', 'POST', req.body);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── lqcs_gateway :3012 —— 厂商测控栈接管（栈启停/微波源遥控/registry/历史数据直读）──
  // 写端点（/stack/* /uwave/set* /registry/switch）由 gateway 服务端闸门强制，
  // 这里只做转发，不做第二道闸门。

  proxy.get('/lqcs/stack', async (req, res) => {
    const logQ = typeof req.query.log === 'string' ? `log=${encodeURIComponent(req.query.log)}` : '';
    const result = await proxyToService('lqcs_gateway', '/stack', 'GET', undefined, undefined, logQ);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/stack/start', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/stack/start', 'POST', req.body ?? {}, 300000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/stack/stop', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/stack/stop', 'POST', req.body ?? {}, 300000);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/lqcs/uwave/channels', async (_req, res) => {
    const result = await proxyToService('lqcs_gateway', '/uwave/channels', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/uwave/set_freq', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/uwave/set_freq', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/uwave/set_power', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/uwave/set_power', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/uwave/set_output', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/uwave/set_output', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/lqcs/registry/status', async (_req, res) => {
    const result = await proxyToService('lqcs_gateway', '/registry/status', 'GET');
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.post('/lqcs/registry/switch', async (req, res) => {
    const result = await proxyToService('lqcs_gateway', '/registry/switch', 'POST', req.body ?? {});
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // 历史实验数据文件直读（无 LabRAD 依赖）
  proxy.get('/lqcs/data/sessions', async (req, res) => {
    const user = typeof req.query.user === 'string' ? `user=${encodeURIComponent(req.query.user)}` : '';
    const result = await proxyToService('lqcs_gateway', '/data/sessions', 'GET', undefined, undefined, user);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/lqcs/data/datasets', async (req, res) => {
    const p = typeof req.query.path === 'string' ? `path=${encodeURIComponent(req.query.path)}` : '';
    const result = await proxyToService('lqcs_gateway', '/data/datasets', 'GET', undefined, undefined, p);
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  proxy.get('/lqcs/data/dataset', async (req, res) => {
    const parts: string[] = [];
    if (typeof req.query.path === 'string') parts.push(`path=${encodeURIComponent(req.query.path)}`);
    if (typeof req.query.id === 'string') parts.push(`id=${encodeURIComponent(req.query.id)}`);
    if (typeof req.query.max_rows === 'string') parts.push(`max_rows=${encodeURIComponent(req.query.max_rows)}`);
    const result = await proxyToService('lqcs_gateway', '/data/dataset', 'GET', undefined, undefined, parts.join('&'));
    res.status(result.ok ? 200 : 502).json(result.data ?? { error: result.error });
  });

  // ── 健康检查 ───────────────────────────────────────────────────────────────

  proxy.get('/services/health', async (_req, res) => {
    const checks = await Promise.all(
      Object.keys(SERVICES).map(async (name) => {
        const result = await proxyToService(name, '/health', 'GET', undefined, 5000);
        return { name, reachable: result.ok };
      })
    );

    const services: Record<string, { reachable: boolean }> = {};
    for (const check of checks) {
      services[check.name] = { reachable: check.reachable };
    }

    res.json({ services });
  });

  // ── 微服务进程控制 ─────────────────────────────────────────────────────────
  // 重活交给 server/scripts/service_control.py：
  //   - start 用 DETACHED_PROCESS + stdout/stderr 重定向文件，避免孤儿 PIPE 进程
  //   - stop 校验命令行含 services.<name>.server，防 PID 复用误杀
  //   - lqcs_gateway 也走此统一路径：start 用 system.local.json 里配置的
  //     lqcs conda 解释器；stop/restart 额外校验该解释器绝对路径 + 模块 token
  // 名字只接受 SERVICES 白名单；不提供批量/通配操作。
  const PYTHON_BIN = process.env.PYTHON_BIN || 'python';
  // __dirname 在 tsx 下是 server/src/services，脚本在 server/scripts（上两级）
  const CONTROL_SCRIPT = path.resolve(__dirname, '../../scripts/service_control.py');

  function runControl(res: Response, args: string[], action: boolean) {
    execFile(PYTHON_BIN, [CONTROL_SCRIPT, ...args], { timeout: 30000 }, (err, stdout, stderr) => {
      if (err && !stdout) {
        return res.status(500).json({ error: stderr?.trim() || err.message });
      }
      let data: any;
      try {
        data = JSON.parse(stdout);
      } catch {
        return res.status(500).json({ error: 'invalid control-script output', raw: stdout });
      }
      return res.status(action && data.ok === false ? 409 : 200).json(data);
    });
  }

  proxy.get('/services/:name/process', (req, res) => {
    const name = req.params.name;
    if (!Object.prototype.hasOwnProperty.call(SERVICES, name)) {
      return res.status(404).json({ error: `unknown service: ${name}` });
    }
    return runControl(res, ['status', name], false);
  });

  for (const action of ['start', 'stop', 'restart']) {
    proxy.post(`/services/:name/${action}`, (req, res) => {
      const name = req.params.name;
      if (!Object.prototype.hasOwnProperty.call(SERVICES, name)) {
        return res.status(404).json({ error: `unknown service: ${name}` });
      }
      // 所有服务（含 lqcs_gateway）的 start/stop/restart 统一走
      // service_control.py：网关的解释器/模块校验在脚本层完成，这里不再
      // 保留 PS1 启动脚本的双路径。
      return runControl(res, [action, name], true);
    });
  }

  // ── 熔断器状态 ───────────────────────────────────────────────────────────────

  proxy.get('/services/circuit-breaker', (_req, res) => {
    const status: Record<string, { state: string; failures: number; lastFailure: number }> = {};
    for (const [name, cb] of Object.entries(circuitBreakers)) {
      status[name] = {
        state: cb.state,
        failures: cb.failures,
        lastFailure: cb.lastFailure,
      };
    }
    res.json({ circuitBreakers: status });
  });

  return proxy;
}

export { SERVICES };
export default createServiceProxy;
