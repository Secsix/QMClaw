"use client";

import { useCallback, useMemo, useState } from "react";

import {
  paramRecoveryApi,
  type QwfRollbackResponse,
} from "@/lib/paramRecoveryApi";

/**
 * 「恢复该比特运行前参数 / 应用运行后参数」按钮（复用现有留痕端点，零配置）。
 *
 * 参数来源：DataVault 历史数据集 `dataset.parameters`（实验写入的整份 registry
 * 快照，键形如 `q7ld3.f10`），通过只读 `/api/quantum/qwf/snap` 传 `dataset` 反查。
 * 写回：一律经 `/api/quantum/qwf/rollback`（before=历史快照，after 省略自动现场拍），
 * 内部复用六闸端点逐键写回并把 actor 写进 registry_writes.jsonl。前端不 import
 * 厂商库、不直接写 registry。
 *
 * 审计：actor 固定为按钮名 `web-console:recover-before` / `web-console:apply-after`，
 * 不扩端点结构。默认策略下是影子模式（只报告不写）；真写需服务端
 * registry_rollback_policy.json mode=auto + 写闸门 allow_set_params=true（人手工开）。
 */

interface Props {
  /** 目标比特名（如 q2ld3）；为空时按钮禁用并提示。 */
  qubit?: string | null;
  /**
   * 当前运行（或选中实验）关联的数据集编号集合。
   * before 取最小编号（实验开始时拍的快照），after 取最大编号（结束时）。
   */
  datasets?: number[];
  /** 兜底：从运行记录里按 run_id 找 dataset_ids（可选）。 */
  runs?: Array<{ run_id?: string; dataset_ids?: number[] }>;
  /** 紧凑模式（本次运行图下方用），默认 false。 */
  compact?: boolean;
}

type Kind = "before" | "after";

const ACTOR: Record<Kind, string> = {
  before: "web-console:recover-before",
  after: "web-console:apply-after",
};
const LABEL: Record<Kind, string> = {
  before: "恢复该比特运行前参数",
  after: "应用运行后参数",
};

function parseDatasetIds(raw: unknown): number[] {
  if (Array.isArray(raw)) {
    return raw
      .map((v) => Number(v))
      .filter((n) => Number.isFinite(n) && n > 0);
  }
  if (typeof raw === "number" && Number.isFinite(raw) && raw > 0) return [raw];
  if (typeof raw === "string") {
    return raw
      .split(/[,;\s]+/)
      .map((s) => Number(s))
      .filter((n) => Number.isFinite(n) && n > 0);
  }
  return [];
}

export default function ParamRecoveryButtons({
  qubit,
  datasets,
  runs,
  compact = false,
}: Props) {
  const [busy, setBusy] = useState<Kind | null>(null);
  const [report, setReport] = useState<string>("");
  const [reportTone, setReportTone] = useState<"ok" | "warn">("ok");

  // 数据集候选：显式传入优先；否则从运行记录里挖。
  const candidates = useMemo(() => {
    const set = new Set<number>();
    for (const n of parseDatasetIds(datasets)) set.add(n);
    if (set.size === 0) {
      for (const r of runs ?? []) {
        for (const n of parseDatasetIds(r?.dataset_ids)) set.add(n);
      }
    }
    return Array.from(set).sort((a, b) => a - b);
  }, [datasets, runs]);

  const beforeDataset = candidates[0] ?? null;
  const afterDataset = candidates.length ? candidates[candidates.length - 1] : null;
  const datasetFor = (kind: Kind) => (kind === "before" ? beforeDataset : afterDataset);

  const run = useCallback(
    async (kind: Kind) => {
      const name = (qubit ?? "").trim();
      const dataset = datasetFor(kind);
      if (!name) {
        setReportTone("warn");
        setReport("未选中比特，无法恢复参数。请先选择目标比特。");
        return;
      }
      if (dataset == null) {
        setReportTone("warn");
        setReport(
          `本次运行没有可反查的数据集编号，无法${LABEL[kind]}。请在「DATA 历史数据集」里选一个数据集，或先跑一次实验。`
        );
        return;
      }

      setBusy(kind);
      setReport("");
      try {
        // 1) 只读反查 DataVault 历史快照（去 {name}. 前缀摊平）。
        const snap = await paramRecoveryApi.snapFromDataset(name, dataset);
        if (!snap?.success || !snap.registry || Object.keys(snap.registry).length === 0) {
          throw new Error(snap?.error || `数据集 #${dataset} 没有 ${name}.* 参数快照`);
        }
        // 2) 复用六闸留痕端点写回：before=历史快照，after 省略自动现场拍。
        //    不传 policy → 后端完整默认策略（discriminator.* 永不回滚、timing.* 只报告）。
        const result: QwfRollbackResponse = await paramRecoveryApi.rollback({
          name,
          before: snap.registry,
          actor: ACTOR[kind],
          confirm: true,
        });

        const restored = result.restored ?? [];
        const skipped = result.skipped ?? [];
        const needsConfirm = result.needs_confirmation ?? [];
        const notes = result.notes ?? [];
        const errors = result.errors ?? [];
        const shadow =
          typeof result.mode === "string" && result.mode !== "auto"
            ? "影子模式（只报告未写回）：需服务端把 registry_rollback_policy.json 的 mode 改为 auto，并打开写闸门 allow_set_params=true 后由人重启服务才会真正写回。"
            : "";

        const ok =
          result.success === true &&
          errors.length === 0 &&
          restored.length > 0 &&
          !shadow;
        setReportTone(ok ? "ok" : "warn");
        const lines: string[] = [];
        lines.push(
          `${LABEL[kind]} · 数据集 #${dataset} · 来源 ${snap.source ?? "dataset.parameters"} · actor ${ACTOR[kind]}`
        );
        lines.push(
          `恢复键 ${restored.length} 个${skipped.length ? ` · 跳过 ${skipped.length} 个` : ""}${needsConfirm.length ? ` · 待确认 ${needsConfirm.length} 个` : ""}`
        );
        if (restored.length) {
          lines.push(
            restored
              .slice(0, 12)
              .map((c) => `  ${String(c.key)}: ${fmt(c.from)} → ${fmt(c.to)}${c.ok === false ? " (失败)" : ""}`)
              .join("\n")
          );
        }
        if (notes.length) lines.push(notes.join("；"));
        if (shadow) lines.push(shadow);
        if (errors.length) lines.push(`错误：${errors.join("；")}`);
        if (result.error) lines.push(`端点返回：${result.error}`);
        setReport(lines.join("\n"));
      } catch (err) {
        setReportTone("warn");
        setReport(`${LABEL[kind]}失败：${err instanceof Error ? err.message : String(err)}`);
      } finally {
        setBusy(null);
      }
    },
    [qubit, datasetFor]
  );

  return (
    <div className="qm-param-recovery" data-compact={compact ? "true" : undefined}>
      <div className="qm-param-recovery-head">
        <span className="qm-param-recovery-title">参数恢复</span>
        <span>
          {qubit ? `比特 ${qubit}` : "未选比特"}
          {beforeDataset != null ? ` · 运行前 #${beforeDataset}` : ""}
          {afterDataset != null && afterDataset !== beforeDataset
            ? ` · 运行后 #${afterDataset}`
            : ""}
        </span>
      </div>
      <div className="qm-param-recovery-buttons">
        <button
          type="button"
          className="qm-btn qm-btn-sm"
          disabled={busy !== null || !qubit || beforeDataset == null}
          onClick={() => run("before")}
          title="把该比特参数恢复到本次运行开始前的快照（DataVault 最早数据集）"
        >
          {busy === "before" ? "恢复中…" : LABEL.before}
        </button>
        <button
          type="button"
          className="qm-btn qm-btn-sm"
          disabled={busy !== null || !qubit || afterDataset == null}
          onClick={() => run("after")}
          title="把该比特参数应用到本次运行结束后的快照（DataVault 最新数据集）"
        >
          {busy === "after" ? "应用中…" : LABEL.after}
        </button>
      </div>
      {report ? (
        <pre
          className={
            reportTone === "ok"
              ? "qm-param-recovery-ok"
              : "qm-param-recovery-warn"
          }
        >
          {report}
        </pre>
      ) : null}
    </div>
  );
}

function fmt(v: unknown): string {
  if (v === undefined || v === null) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
