"use client";

import { useState } from "react";

import { runAutoWriteback } from "@/lib/writebackAuto";

/**
 * t9：「是否更新参数」勾选框（默认关；勾选后仍需点按钮确认，不碰写闸门）。
 * 挂在原「恢复运行前参数 / 应用运行后参数」按钮旁，语义与根页一致。
 */
interface Props {
  qubit?: string | null;
  datasets?: number[];
}

export default function AutoWritebackToggle({ qubit, datasets }: Props) {
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState("");
  const [warn, setWarn] = useState(false);

  const apply = async () => {
    if (!enabled || busy) return;
    setBusy(true);
    setReport("");
    try {
      const result = await runAutoWriteback({ qubit, datasets });
      setWarn(result.warn);
      setReport(result.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="qm-param-recovery qm-autowrite">
      <div className="qm-param-recovery-head">
        <label
          className="qm-autowrite-check"
          title="默认关闭；勾选后仍需点击右侧按钮才会发起回写。写闸门由服务端控制，未开时只报告不真写。"
        >
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => {
              setEnabled(e.target.checked);
              setReport("");
            }}
          />
          是否更新参数
        </label>
        <span>
          {qubit ? `比特 ${qubit}` : "未选比特"}
          {datasets?.length ? ` · ${datasets.length} 个数据集` : ""}
        </span>
      </div>
      <div className="qm-param-recovery-buttons">
        <button
          type="button"
          className="qm-btn qm-btn-sm"
          disabled={!enabled || busy || !qubit || !datasets?.length}
          title={enabled ? "经服务端回写端点应用运行后参数（闸门未开时只报告）" : "先勾选“是否更新参数”"}
          onClick={() => void apply()}
        >
          {busy ? "回写中…" : "应用运行后参数（回写）"}
        </button>
      </div>
      {report ? (
        <div className={warn ? "qm-param-recovery-warn" : "qm-param-recovery-ok"}>{report}</div>
      ) : null}
    </div>
  );
}
