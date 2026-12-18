/**
 * src/services/criteriaService.ts - 判据阈值只读透传
 *
 * 判据真源：`server/config/lab_criteria.json`（由人维护，agent 不改）。
 * 这个模块只做**读取 + 原样透传**：
 *   - 不裁剪字段、不改字段名、不重排 —— 响应体与文件内容逐字节等价；
 *   - 不落缓存（阈值随时可能被人改），一律 `Cache-Control: no-store`；
 *   - **纯只读**：不接受任何写入，方法不对一律 405。
 *
 * 文件缺失或解析失败时返回明确错误（500 + error 文案），
 * 绝不返回空对象、也绝不返回 200 —— 前端要能一眼看出"判据没拿到"。
 */

import * as fs from "fs";
import path from "path";
import type { Request, Response } from "express";

/**
 * 模块所在目录。
 *
 * `__dirname` 是 CJS 语义，本仓 `server/tsconfig.json` 是 `"module": "CommonJS"`，
 * 现在能用；但**将来若把 server 改成 ESM**，`__dirname` 会在 import 时直接抛
 * `__dirname is not defined`。所以这里用 `typeof` 守卫（不会抛），ESM 下退到
 * `process.cwd()`（本仓服务从 `server/` 启动，`<cwd>/config/lab_criteria.json`
 * 就是判据文件）。
 *
 * 不用 `import.meta.url`：本仓 tsconfig 编译目标是 CommonJS，写 `import.meta`
 * 会在编译期报 TS1343；等真的切到 ESM 时再换实现即可。
 */
function moduleDir(): string {
  if (typeof __dirname !== "undefined") return __dirname;
  return process.cwd();
}

/**
 * 判据文件路径（相对仓库推导，不写死本机绝对路径）。
 * `__dirname` 在 tsx 下是 `server/src/services`，编译后是 `server/dist/services`，
 * 两者上溯两级都到 `server/`，所以 `../../config` 指向 `server/config`。
 * 再往上做一层兜底搜索：从模块目录逐级上溯，找**最近的**含
 * `config/lab_criteria.json` 的目录，避免换构建目录后就找错位置。
 */
function resolveCriteriaFile(): string {
  const dir = moduleDir();
  const fallback =
    typeof __dirname !== "undefined"
      ? path.resolve(__dirname, "..", "..", "config", "lab_criteria.json")
      : path.resolve(process.cwd(), "config", "lab_criteria.json");
  let cur = dir;
  for (let i = 0; i < 6; i++) {
    const candidate = path.resolve(cur, "config", "lab_criteria.json");
    if (fs.existsSync(candidate)) return candidate;
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  return fallback;
}

export const LAB_CRITERIA_FILE = resolveCriteriaFile();

export type CriteriaReadResult =
  | { ok: true; bytes: Buffer; error?: undefined }
  | { ok: false; bytes?: undefined; error: string };

/**
 * 读判据文件。
 * 成功时返回**原始字节**（保证与文件逐字节等价）；
 * 失败时返回明确原因（缺失 / 解析失败），由调用方决定怎么回码。
 */
export function readLabCriteria(): CriteriaReadResult {
  let bytes: Buffer;
  try {
    bytes = fs.readFileSync(LAB_CRITERIA_FILE);
  } catch (err: any) {
    const reason = err?.code || err?.message || "unknown error";
    return { ok: false, error: `lab_criteria.json 读取失败: ${reason}` };
  }
  try {
    JSON.parse(bytes.toString("utf-8"));
  } catch (err: any) {
    return { ok: false, error: `lab_criteria.json 解析失败: ${err?.message || err}` };
  }
  return { ok: true, bytes };
}

/**
 * GET /api/quantum/criteria —— 只读透传判据阈值。
 * 200 + 原始字节 + `Cache-Control: no-store`。
 */
export function handleCriteriaGet(_req: Request, res: Response): void {
  res.setHeader("Cache-Control", "no-store");
  const result = readLabCriteria();
  if (result.ok) {
    res.setHeader("Content-Type", "application/json; charset=utf-8");
    res.status(200).send(result.bytes);
    return;
  }
  res.status(500).json({ error: result.error });
}

/**
 * 非 GET 方法（POST / PUT / DELETE / PATCH）→ 405 Method Not Allowed。
 * 端点是纯只读的，写方法必须被明确拒绝，而不是被悄悄忽略。
 */
export function handleCriteriaMethodNotAllowed(req: Request, res: Response): void {
  res.setHeader("Allow", "GET");
  res.status(405).json({
    error: `方法 ${req.method} 不被支持: /api/quantum/criteria 是只读端点，只允许 GET`,
  });
}
