/**
 * 单比特测控实验的可编辑参数面板定义与 localStorage 持久化。
 *
 * 来源（t10 只读探索结论，实施时以代码为准）：
 *   - server/config/experiment_configs.json 的 defaultCommand
 *   - vendor/OpenQWF/adapters/lqcs.py:66-90  DEFAULT_SCAN_AXES（None 展开点数）
 *   - _local/docs/TUNEUP_FLOW.md:30-49 厂商 sq_nodes 权威签名
 *
 * 设计约定：
 *   - 每个参数文本框里放的是**Python 表达式字符串**（如 `np.arange(0, 60001, 4000)`）。
 *   - `{qubit}` 是占位符，buildExpCommand 会替换成当前比特的裸标识符。
 *   - 空字符串 = 不传该参数（走厂商默认）；required 参数为空则前端拦截（t1 防 3216 点展开）。
 *   - 不设数值上下限校验（用户拍板：范围留空）。
 *   - 常用值按参数独立保存，最多 5 个，新的替换最旧的（FIFO）。
 */

export interface ParamSpec {
  /** Python 关键字参数名 */
  name: string;
  /** UI 标签（中文） */
  label: string;
  /** 默认 Python 表达式文本 */
  default: string;
  /** 除默认值外的常用小按钮候选 */
  presets: string[];
  /** 留空是否拦截（t1 的 delay/zpa） */
  required?: boolean;
  /** 提示文字 */
  hint?: string;
}

export interface ExpParamSpec {
  /** sq 函数名 */
  fn: string;
  params: ParamSpec[];
}

/** 14 个有厂商签名的单比特实验（pulsed_spec / iqcenter 无签名，不在此列）。 */
export const EXP_PARAM_SPECS: Record<string, ExpParamSpec> = {
  spectroscopy: {
    fn: "sq.spectroscopy",
    params: [
      {
        name: "freq",
        label: "扫描频率",
        default: "np.arange(-0.1, 0.1, 0.002) + {qubit}.regs.f10",
        presets: [
          "np.arange(-0.2, 0.2, 0.002) + {qubit}.regs.f10",
          "np.arange(-0.05, 0.05, 0.001) + {qubit}.regs.f10",
        ],
        hint: "freq=None 在真机上会 IndexError，必须显式给区间",
      },
      { name: "zpa", label: "ZPA", default: "0", presets: ["-0.2", "0.2"] },
      { name: "spec_amp", label: "谱幅度", default: "0.0", presets: ["0.1", "0.3"] },
      { name: "sb_freq", label: "边带频率", default: "0", presets: ["-0.3"] },
    ],
  },
  s21: {
    fn: "sq.s21",
    params: [
      { name: "freq", label: "中心频率", default: "None", presets: [], hint: "None = 围绕读取腔自动扫（约 20 点）" },
      { name: "freq_span", label: "扫宽", default: "0.004", presets: ["0.002", "0.008"] },
      { name: "power", label: "功率", default: "None", presets: ["-30", "-20"] },
    ],
  },
  iqraw: {
    fn: "sq.iqraw",
    params: [
      { name: "states", label: "态列表", default: "None", presets: ["[0, 1]"], hint: "None = 自动 2 态" },
      { name: "auto", label: "自动判别", default: "True", presets: ["False"] },
    ],
  },
  t1: {
    fn: "sq.t1",
    params: [
      {
        name: "delay",
        label: "延迟序列",
        default: "np.arange(0, 60001, 4000)",
        presets: ["np.arange(0, 60001, 4000)", "np.arange(0, 30001, 2000)"],
        required: true,
        hint: "单位 ns；默认 16 点（0–60µs）。留空会展开成 3216 点导致超时 stuck。",
      },
      {
        name: "zpa",
        label: "ZPA 扫描",
        default: "np.arange(-0.3, 0.31, 0.15)",
        presets: ["np.arange(-0.3, 0.31, 0.15)", "0.1"],
        required: true,
        hint: "默认 5 点；给标量 0.1 变 1D（最快）。留空会展开成 201 点导致超时 stuck。",
      },
    ],
  },
  ramsey: {
    fn: "sq.ramsey_df",
    params: [
      { name: "delay", label: "延迟序列", default: "np.arange(0, 1001, 20)", presets: ["np.arange(0, 1001, 20)", "np.arange(0, 501, 10)"], hint: "单位 ns；对应默认约 51 点" },
      { name: "fringeFreq", label: "条纹频率", default: "None", presets: ["5e6"] },
    ],
  },
  piamp: {
    fn: "sq.piamp",
    params: [
      { name: "fc", label: "中心频率", default: "None", presets: [] },
      { name: "amp", label: "幅度", default: "2", presets: ["2", "3"], hint: "以 QWF 侧为准默认 2（非 experiments.py 的 3）" },
    ],
  },
  xeb: {
    fn: "sq.xeb",
    params: [
      { name: "m", label: "序列长度组", default: "None", presets: ["[1, 2, 4, 8, 16, 32]", "None"], hint: "None ≈ 9 点" },
      { name: "k", label: "重复次数", default: "30", presets: ["10", "50"] },
      { name: "gate", label: "参考门", default: "'reference'", presets: ["'X'", "'X/2'"] },
      { name: "stats", label: "统计数", default: "300", presets: ["100", "500"] },
    ],
  },
  s21_dis: {
    fn: "sq.s21_dis",
    params: [
      { name: "freq_span", label: "扫宽", default: "None", presets: ["0.004", "0.002"], hint: "None ≈ 40 点" },
    ],
  },
  pidf: {
    fn: "sq.pidf",
    params: [
      { name: "df", label: "失谐扫描", default: "0.03", presets: ["0.03", "0.01"], hint: "None ≈ 21 点" },
    ],
  },
  ramsey_t2: {
    fn: "sq.ramsey_t2",
    params: [
      { name: "delay", label: "延迟序列", default: "np.arange(0, 2000, 20)", presets: ["np.arange(0, 2000, 20)", "np.arange(0, 1000, 10)"], hint: "单位 ns；约 100 点" },
      { name: "fringeFreq", label: "条纹频率", default: "None", presets: ["5e6"] },
    ],
  },
  spinecho_t2: {
    fn: "sq.spinecho_t2",
    params: [
      { name: "delay", label: "延迟序列", default: "np.arange(0, 3000, 20)", presets: ["np.arange(0, 3000, 20)", "np.arange(0, 1500, 10)"], hint: "单位 ns；约 150 点" },
      { name: "fringeFreq", label: "条纹频率", default: "None", presets: ["5e6"] },
      { name: "ms", label: "脉冲数（>1 即 CPMG）", default: "None", presets: ["1", "2", "8"] },
    ],
  },
  s21_power2d: {
    fn: "sq.s21_power2d",
    params: [
      { name: "freq", label: "中心频率", default: "None", presets: [] },
      { name: "freq_span", label: "扫宽", default: "0.003", presets: ["0.002", "0.005"] },
      { name: "power", label: "功率扫描", default: "None", presets: ["np.arange(-40, -20, 2)", "-30"], hint: "None ≈ 13 点；与 freq(20 点) 合成 2D" },
    ],
  },
  s21_zpa2d: {
    fn: "sq.s21_zpa2d",
    params: [
      { name: "freq", label: "中心频率", default: "None", presets: [] },
      { name: "zpa", label: "ZPA 扫描", default: "None", presets: ["np.arange(-0.5, 0.51, 0.1)", "0"], hint: "None ≈ 16 点；与 freq(20 点) 合成 2D" },
      { name: "freq_span", label: "扫宽", default: "0.002", presets: ["0.001", "0.004"] },
    ],
  },
  pulse_shape: {
    fn: "sq.pulse_shape",
    params: [
      { name: "step_height", label: "阶跃高度", default: "-0.5", presets: ["-0.5", "0.2"], hint: "官方建议接近后续 CZ 幅度（如 0.2）" },
    ],
  },
};

/** 有参数面板的实验 key 列表（14 个）。 */
export const PARAM_EXPERIMENT_KEYS: string[] = Object.keys(EXP_PARAM_SPECS);

/** 判断某实验是否有参数面板。 */
export function isParamExperiment(exp: string): boolean {
  return Object.prototype.hasOwnProperty.call(EXP_PARAM_SPECS, exp);
}

/** 某实验的默认参数值（key=param name, value=表达式文本）。 */
export function defaultValuesFor(exp: string): Record<string, string> {
  const spec = EXP_PARAM_SPECS[exp];
  if (!spec) return {};
  return Object.fromEntries(spec.params.map((p) => [p.name, p.default]));
}

/** 全部实验的默认参数值（SSR 确定性初始 state）。 */
export function allDefaultValues(): Record<string, Record<string, string>> {
  return Object.fromEntries(PARAM_EXPERIMENT_KEYS.map((exp) => [exp, defaultValuesFor(exp)]));
}

/**
 * 把参数值拼成实际下发的 sq.xxx(...) 代码字符串。
 * 空值（非 required）跳过；{qubit} 替换成当前比特裸标识符。
 */
export function buildExpCommand(
  exp: string,
  values: Record<string, string>,
  qubit: string
): string {
  const spec = EXP_PARAM_SPECS[exp];
  if (!spec) return "";
  const args: string[] = [];
  for (const p of spec.params) {
    const raw = (values[p.name] ?? p.default ?? "").trim();
    if (!raw) continue;
    args.push(`${p.name}=${raw.replaceAll("{qubit}", qubit)}`);
  }
  return `${spec.fn}(${qubit}${args.length ? ", " + args.join(", ") : ""})`;
}

/** 参数校验：返回错误信息或 null（当前只拦 required 留空）。 */
export function validateExpParams(
  exp: string,
  values: Record<string, string>
): string | null {
  const spec = EXP_PARAM_SPECS[exp];
  if (!spec) return null;
  for (const p of spec.params) {
    if (p.required && !(values[p.name] ?? "").trim()) {
      return (
        `${exp} 的「${p.label}」(${p.name}) 不能为空：` +
        `留空会隐式展开成数千采样点（16×201=3216）导致超时卡死，请显式给出扫描范围。`
      );
    }
  }
  return null;
}

// ── localStorage 持久化 ──────────────────────────────────────────────────────
// key 设计（每个实验 / 参数独立）：
//   当前值：qmclaw.expParam.current.<exp>.<param>  → 字符串
//   常用值：qmclaw.expParam.freq.<exp>.<param>     → JSON 字符串数组（最多 5）

const PREFIX = "qmclaw.expParam.";
const FREQ_LIMIT = 5;

function currentKey(exp: string, param: string): string {
  return `${PREFIX}current.${exp}.${param}`;
}
function freqKey(exp: string, param: string): string {
  return `${PREFIX}freq.${exp}.${param}`;
}

export function loadCurrentValue(exp: string, param: string): string | null {
  try {
    return localStorage.getItem(currentKey(exp, param));
  } catch {
    return null;
  }
}

export function saveCurrentValue(exp: string, param: string, value: string): void {
  try {
    localStorage.setItem(currentKey(exp, param), value);
  } catch {
    /* ignore */
  }
}

/** 读取某实验全部参数的当前值：保存值优先，缺失回退默认值。 */
export function loadCurrentValues(exp: string): Record<string, string> {
  const merged = defaultValuesFor(exp);
  const spec = EXP_PARAM_SPECS[exp];
  if (!spec) return merged;
  for (const p of spec.params) {
    const saved = loadCurrentValue(exp, p.name);
    if (saved !== null) merged[p.name] = saved;
  }
  return merged;
}

export function loadFreqValues(exp: string, param: string): string[] {
  try {
    const raw = localStorage.getItem(freqKey(exp, param));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return parsed.filter((x): x is string => typeof x === "string").slice(0, FREQ_LIMIT);
    }
  } catch {
    /* ignore */
  }
  return [];
}

export function saveFreqValues(exp: string, param: string, values: string[]): void {
  try {
    localStorage.setItem(freqKey(exp, param), JSON.stringify(values.slice(0, FREQ_LIMIT)));
  } catch {
    /* ignore */
  }
}

/** 读取某实验全部参数的常用值（用于运行后累加，从 localStorage 取最新）。 */
export function loadAllFreqValues(exp: string): Record<string, string[]> {
  const spec = EXP_PARAM_SPECS[exp];
  const out: Record<string, string[]> = {};
  if (!spec) return out;
  for (const p of spec.params) out[p.name] = loadFreqValues(exp, p.name);
  return out;
}

/**
 * 运行该实验后记一次参数使用：每个参数的当前值加入常用值列表（去重、最多 5、新的在最前）。
 * 返回更新后的整组 {param → string[]}。
 */
export function recordFreqValues(
  exp: string,
  current: Record<string, string>,
  previous: Record<string, string[]>
): Record<string, string[]> {
  const spec = EXP_PARAM_SPECS[exp];
  const out: Record<string, string[]> = { ...previous };
  if (!spec) return out;
  for (const p of spec.params) {
    const val = (current[p.name] ?? "").trim();
    if (!val) continue;
    const list = [val, ...(previous[p.name] || []).filter((v) => v !== val)].slice(0, FREQ_LIMIT);
    out[p.name] = list;
    saveFreqValues(exp, p.name, list);
  }
  return out;
}

/** 某参数的小按钮候选：默认值 + 内置 presets + 常用值，去重，默认永远排第一。 */
export function chipValuesFor(
  exp: string,
  param: ParamSpec,
  freq: string[]
): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const v of [param.default, ...param.presets, ...freq]) {
    if (!v) continue;
    if (seen.has(v)) continue;
    seen.add(v);
    out.push(v);
  }
  return out;
}
