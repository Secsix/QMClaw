"use client";

import {
  PairState,
  PairStateTable,
} from "@/lib/controlApi";

import QubitStateGraph from "./QubitStateGraph";

/**
 * 双比特 CZ 状态图（pair scope）。
 *
 * 口径全部来自后端，前端不硬编码状态机：
 *   - 六态序列 / 说明 / 下一步 / 证据来源 / 缺哪些证据 / 合法边 A(s)
 *       → GET  /api/quantum/qubit/pair/state-table
 *   - 当前这一对处于哪一态、前置条件是否满足、证据
 *       → POST /api/quantum/qubit/pair/state
 *
 * 2026-12-01 之前这里画的是一排 chips（节点 + 箭头），看起来像标签列表而不是
 * 状态转移图；pair 表其实与单比特表同形（`states` + `edges`，13 条边里带
 * 自环/回退），所以直接复用 `QubitStateGraph` 的 SVG：前向 / 自环 / 回退三类边、
 * 当前态高亮、合法边加粗，与「单比特六态」那张图保持一致。
 *
 * 这里额外保留 pair 独有的两件事：两比特前置条件（各比特到没到 amp_calibrated）
 * 和下一步动作 —— 单比特图没有「前置」这个概念。
 */

interface Props {
  table: PairStateTable | null;
  state: PairState | null;
  pairLabel: string;
}

/** 状态名 → 中文短标签（节点里放不下 `cz_point_found` 这种长串）。 */
const STATE_SHORT: Record<string, string> = {
  pair_ready: "前置齐备",
  cz_point_found: "找到工作点",
  phase_locked: "相位锁定",
  frame_corrected: "帧补偿",
  leakage_bounded: "泄漏受控",
  gate_verified: "门已验证",
};

export function PairStateGraph({ table, state, pairLabel }: Props) {
  const prereq = state?.prerequisites;
  const detail = state?.state;
  const current = detail?.state ?? "";
  const nextAction =
    detail?.next_action ?? table?.next_action?.[current] ?? "—";

  return (
    <div className="qm-pair">
      <QubitStateGraph
        table={table}
        state={state}
        qubitName={pairLabel}
        labels={STATE_SHORT}
      />

      <dl className="qm-pair-meta">
        <div className="qm-pair-meta-row">
          <dt>前置条件</dt>
          <dd>
            {prereq?.satisfied ? (
              <span className="qm-pair-ok">
                已满足（两比特 ≥ {prereq.required_state ?? "amp_calibrated"}）
              </span>
            ) : (
              <span className="qm-pair-warn">
                {prereq?.reason ?? "前置未满足"}
                {prereq?.shortfall?.length ? `：${prereq.shortfall.join("、")}` : ""}
              </span>
            )}
          </dd>
        </div>
        {prereq?.per_qubit?.map((q) => (
          <div className="qm-pair-meta-row" key={q.qubit}>
            <dt>{q.qubit}</dt>
            <dd>
              {q.state ?? "—"}
              {q.ok ? "" : "（未到前置态）"}
            </dd>
          </div>
        ))}
        <div className="qm-pair-meta-row">
          <dt>下一步</dt>
          <dd>{nextAction}</dd>
        </div>
      </dl>

      {state?.error ? <p className="qm-pair-error">{state.error}</p> : null}
    </div>
  );
}

export default PairStateGraph;
