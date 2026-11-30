"use client";

import {
  PairState,
  PairStateTable,
} from "@/lib/controlApi";

/**
 * 双比特 CZ 状态图（pair scope）。
 *
 * 口径全部来自后端，前端不硬编码状态机：
 *   - 六态序列 / 说明 / 下一步 / 证据来源 / 缺哪些证据
 *       → GET  /api/quantum/qubit/pair/state-table
 *   - 当前这一对处于哪一态、前置条件是否满足、证据
 *       → POST /api/quantum/qubit/pair/state
 *
 * 单比特图用 SVG 画前向/自环/回退三类边；pair 这条链是单向的
 * （pair_ready → cz_point_found → phase_locked → frame_corrected
 *   → leakage_bounded → gate_verified），所以这里用一排节点 + 箭头，
 * 不复用 SVG 组件，避免把单比特的回退/自环语义套到 CZ 上。
 */

interface Props {
  table: PairStateTable | null;
  state: PairState | null;
  pairLabel: string;
}

const STATE_SHORT: Record<string, string> = {
  pair_ready: "前置齐备",
  cz_point_found: "找到工作点",
  phase_locked: "相位锁定",
  frame_corrected: "帧补偿",
  leakage_bounded: "泄漏受控",
  gate_verified: "门已验证",
};

export function PairStateGraph({ table, state, pairLabel }: Props) {
  const states = table?.states ?? [];
  // 后端返回的 state 是对象（{ state, description, next_action, … }），
  // 早先按字符串读，所以 states.indexOf 永远是 -1，状态图不亮。
  const detail = state?.state;
  const current =
    typeof detail === "string" ? detail : (detail?.state ?? null);
  const currentIndex = current ? states.indexOf(current) : -1;
  const prereq = state?.prerequisites;

  if (!states.length) {
    return <p className="qm-empty-inline">CZ 状态表还没拿到。</p>;
  }

  return (
    <div className="qm-pair">
      <header className="qm-pair-head">
        <span className="qm-pair-name">{pairLabel}</span>
        <span className="qm-pair-current" data-tone={currentIndex >= 0 ? "ok" : "mute"}>
          {current ? (STATE_SHORT[current] ?? current) : "状态未知"}
        </span>
      </header>

      <ol className="qm-pair-chain">
        {states.map((name, idx) => {
          const done = currentIndex >= 0 && idx < currentIndex;
          const active = idx === currentIndex;
          return (
            <li
              key={name}
              className="qm-pair-node"
              data-state={active ? "active" : done ? "done" : "todo"}
              title={table?.descriptions?.[name] ?? name}
            >
              <span className="qm-pair-node-idx">{idx + 1}</span>
              <span className="qm-pair-node-label">{STATE_SHORT[name] ?? name}</span>
              <span className="qm-pair-node-code">{name}</span>
            </li>
          );
        })}
      </ol>

      <dl className="qm-pair-meta">
        <div className="qm-pair-meta-row">
          <dt>前置条件</dt>
          <dd>
            {prereq?.satisfied ? (
              <span className="qm-pair-ok">已满足（两比特 ≥ {prereq.required_state ?? "amp_calibrated"}）</span>
            ) : (
              <span className="qm-pair-warn">
                {prereq?.reason ?? "前置未满足"}
                {prereq?.shortfall?.length
                  ? `：${prereq.shortfall.join("、")}`
                  : ""}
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
          <dd>
            {(typeof detail === "string" ? undefined : detail?.next_action) ??
              state?.next_action ??
              table?.next_action?.[current ?? ""] ??
              "—"}
          </dd>
        </div>
      </dl>

      {state?.error ? <p className="qm-pair-error">{state.error}</p> : null}
    </div>
  );
}

export default PairStateGraph;
