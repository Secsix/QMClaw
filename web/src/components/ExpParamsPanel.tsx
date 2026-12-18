"use client";

/**
 * 单比特测控实验参数面板。
 * 每个参数一个文本框，下方一排小按钮（默认值 + 常用值）；点击即填入文本框。
 * 当前值与常用值都由 expParams.ts 落在 localStorage。
 */
import { useEffect, useMemo, useState } from "react";
import {
  EXP_PARAM_SPECS,
  type ParamSpec,
  chipValuesFor,
  loadCurrentValues,
  loadFreqValues,
  saveCurrentValue,
  validateExpParams,
} from "../lib/expParams";

interface ExpParamsPanelProps {
  /** 当前选中的实验 key */
  exp: string;
  /** 当前比特名（用于 {qubit} 占位符提示） */
  qubit: string;
  /** 参数值变化回调（值对象：param name → Python 表达式文本） */
  onChange: (values: Record<string, string>, error: string | null) => void;
  /** 是否禁用（运行中） */
  disabled?: boolean;
  /** 递增时重新从 localStorage 读取常用值（每次运行后刷新小按钮） */
  refreshKey?: number;
}

export default function ExpParamsPanel({
  exp,
  qubit,
  onChange,
  disabled = false,
  refreshKey = 0,
}: ExpParamsPanelProps) {
  const spec = EXP_PARAM_SPECS[exp];
  const [values, setValues] = useState<Record<string, string>>({});
  const [freq, setFreq] = useState<Record<string, string[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  // 实验切换 / 运行后刷新：从 localStorage 水合当前值与常用值（只在客户端挂载后读，避开 SSR mismatch）
  useEffect(() => {
    if (!spec) {
      setValues({});
      setFreq({});
      setLoaded(false);
      return;
    }
    const cur = loadCurrentValues(exp);
    const f: Record<string, string[]> = {};
    for (const p of spec.params) f[p.name] = loadFreqValues(exp, p.name);
    setValues(cur);
    setFreq(f);
    const err = validateExpParams(exp, cur);
    setError(err);
    setLoaded(true);
    onChange(cur, err);
    // onChange 是父组件用 useCallback 包好的稳定引用；不列入依赖避免水合循环
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [exp, refreshKey]);

  const chipFor = useMemo(() => {
    const map: Record<string, string[]> = {};
    if (!spec) return map;
    for (const p of spec.params) map[p.name] = chipValuesFor(exp, p, freq[p.name] || []);
    return map;
  }, [exp, spec, freq]);

  if (!spec || !loaded) return null;

  const updateValue = (name: string, val: string) => {
    const next = { ...values, [name]: val };
    setValues(next);
    saveCurrentValue(exp, name, val);
    const err = validateExpParams(exp, next);
    setError(err);
    onChange(next, err);
  };

  return (
    <div className="qmws-exp-params" data-exp={exp}>
      <div className="qmws-exp-params-head">
        <span className="qmws-exp-params-title">参数</span>
        <span className="qmws-exp-params-sub">
          {spec.fn}({qubit || "‹比特›"}, ...)
        </span>
      </div>
      {spec.params.map((p: ParamSpec) => (
        <div key={p.name} className="qmws-exp-param-row">
          <label className="qmws-exp-param-label">
            <span>{p.label}</span>
            <code>{p.name}</code>
            {p.required && <span className="qmws-exp-param-req" title="必填">*</span>}
          </label>
          <input
            className="qmws-exp-param-input"
            type="text"
            value={values[p.name] ?? ""}
            onChange={(e) => updateValue(p.name, e.target.value)}
            disabled={disabled}
            placeholder={p.default ? `默认: ${p.default}` : "(留空走厂商默认)"}
            spellCheck={false}
            aria-label={`${exp} ${p.label} (${p.name})`}
          />
          <div className="qmws-exp-param-chips">
            {(chipFor[p.name] || []).map((chip, i) => (
              <button
                key={`${chip}-${i}`}
                type="button"
                className="qmws-exp-param-chip"
                data-active={(values[p.name] ?? "").trim() === chip.trim()}
                onClick={() => updateValue(p.name, chip)}
                disabled={disabled}
                title={chip}
              >
                {chip.length > 24 ? chip.slice(0, 22) + "…" : chip}
              </button>
            ))}
          </div>
          {p.hint && <div className="qmws-exp-param-hint">{p.hint}</div>}
        </div>
      ))}
      {error && (
        <div className="qmws-exp-param-error" role="alert">
          ⛔ {error}
        </div>
      )}
    </div>
  );
}
