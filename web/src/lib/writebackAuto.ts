/**
 * 「是否更新参数」勾选框的公共回写执行器（t9）。
 *
 * 只在用户勾选且实验成功后调用；只走方案 C 两个既有端点（preview / apply），
 * 服务端闸门 allow_set_params 与高风险人工确认仍由人控制，前端不绕过。
 * 未真写时如实返回 note/错误，不伪造成功；管不到厂商函数自身的 update=True
 * 静默回写（那需改 defaultCommand，不在本次范围）。
 */
import { api } from "./api";

export interface AutoWritebackRequest {
  qubit?: string | null;
  datasets?: number[];
  runId?: string;
}

export interface AutoWritebackResult {
  /** 是否确实写入了至少一个键 */
  wrote: boolean;
  /** 给用户看的一句话结果（未真写会明说） */
  message: string;
  /** 是否应以警告色展示 */
  warn: boolean;
}

interface Candidate {
  key?: string;
  high_risk_pending?: boolean;
}

interface WritebackAnswer {
  success?: boolean;
  error?: string;
  note?: string;
  error_code?: string;
  reasonCode?: string;
  actuation_allowed?: boolean;
  errors?: string[] | null;
  candidates?: Candidate[] | null;
  writable?: Candidate[] | null;
  applied?: Array<{ key?: string; ok?: boolean }> | null;
  gate?: { allow_set_params?: boolean; note?: string } | null;
}

function fail(message: string, warn = true): AutoWritebackResult {
  return { wrote: false, warn, message };
}

export async function runAutoWriteback(
  request: AutoWritebackRequest
): Promise<AutoWritebackResult> {
  const name = (request.qubit ?? "").trim();
  const datasets = (request.datasets ?? []).filter(
    (n) => Number.isFinite(n) && n > 0
  );
  if (!name) return fail("自动参数回写：未选中比特，跳过");
  if (!datasets.length) return fail("自动参数回写：本次无数据集编号，跳过", false);

  const common = {
    name,
    datasets,
    source_kind: "dataset" as const,
    suggested_by: "agent" as const,
    run_id: request.runId || undefined,
  };

  try {
    const preview = (await api.registryWritebackPreview(common)) as WritebackAnswer;
    const previewErrors = preview.errors ?? [];
    if (!preview.success || previewErrors.length) {
      return fail(
        "自动参数回写：预览未通过（" +
          (previewErrors.join("；") || preview.error || "未知原因") +
          "），本次未写"
      );
    }
    if ((preview.candidates ?? []).some((c) => c.high_risk_pending)) {
      return fail(
        "自动参数回写：存在高风险候选（timing/discriminator），需人工确认后手动应用；本次未写"
      );
    }
    if (!(preview.writable ?? []).length) {
      return fail("自动参数回写：无可自动写入的候选，仅报告未真写", false);
    }
    if (preview.gate && preview.gate.allow_set_params === false) {
      return fail("闸门未开，本次仅报告未真写（allow_set_params=false）");
    }

    const applied = (await api.registryWritebackApply({
      ...common,
      dry_run: false,
      confirm: true,
    })) as WritebackAnswer;
    const code = applied.error_code || applied.reasonCode || "";
    if (code === "read_only" || applied.actuation_allowed === false) {
      return fail("闸门未开，本次仅报告未真写（服务端 read_only）");
    }
    if (applied.success !== true) {
      const detail = applied.errors?.length ? "（" + applied.errors.join("；") + "）" : "";
      return fail("自动参数回写失败：" + (applied.error || code || "未知错误") + detail);
    }
    const count = (applied.applied ?? []).filter((a) => a && a.ok !== false).length;
    if (!count) {
      return fail(
        "自动参数回写：本次未真写（" + (applied.note || "服务端未应用任何改动") + "）",
        false
      );
    }
    return { wrote: true, warn: false, message: "自动参数回写成功：已写入 " + count + " 项到 " + name };
  } catch (err) {
    return fail("自动参数回写异常：" + (err instanceof Error ? err.message : String(err)));
  }
}
