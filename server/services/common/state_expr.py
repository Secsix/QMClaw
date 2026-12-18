# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""声明式状态判定：把「什么证据算达到某个状态」写成配置。

状态图原本硬编码在 `services/common/qubit_state.py`（红线文件）。为了让状态图
跟着芯片的调控难点变化，这里提供一套**声明式**表达 + 求值器，配置侧写在
`config/state_machine.json` 的 `states[*].when` 里，由 `machine_profile` 的能力
档案决定哪个 scope 启用、哪些边存在。

表达式只支持下面这些叶子（其余键一律报错，宁可写错就炸，不要静默放过）::

    {"all_of": [...]}                    全部成立
    {"any_of": [...]}                    任一成立
    {"none_of": [...]}                   全都不成立
    {"flag": "freq_locked"}              走 qubit_state 的 _flag 语义（bool 真 / 数字非零 / "1"|"true"|"yes"|"ok"|"locked"|"done"）
    {"evidence": "contrast", "is": true}                    按 flag 语义与给定布尔比较
    {"evidence": "contrast", "verdict_in": ["good"]}        判据 verdict 在名单内
    {"evidence": "contrast", "verdict_not_in": ["unusable"]} 判据 verdict 不在名单内
    {"evidence": "t1_us", "ge": 20, "le": 100}              原始数值比较（不换算单位）
    {"evidence": "contrast", "ok": true}                    判据 ok（阈值来自 lab_criteria.json）
    {"metric": "xeb", "ok": true}                           对 evidence["xeb"] 取判据
    {"prerequisite": "qubit>=state_discriminated"}          前置 scope 至少到某状态

设计约束：

* **纯函数**：不读文件、不连服务；criteria 由调用方传入（缺省才 `load_criteria()`）。
* **判据单一真源**：所有"过不过门槛"一律走 `services.common.metrics.evaluate`，
  本模块只做组合逻辑，不复制阈值。
* **与 legacy 对齐**：`derive_state_declarative` 的结果必须与
  `qubit_state.derive_state` 逐条一致（`tests/test_state_expr_parity.py` 守着这条），
  对齐之后才允许把 scope 的 `engine` 从 `legacy` 改成 `config`。
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from services.common.metrics import evaluate, load_criteria
TRUE_STRINGS = ('1', 'true', 'yes', 'ok', 'locked', 'done')
EVIDENCE_METRICS: Dict[str, str] = {'contrast': 'contrast', 'dmu_sig': 'dmu_sig', 't1_us': 't1', 't2_star_us': 't2_star', 'xeb_p': 'xeb', 'xeb_gate_fidelity': 'xeb', 'cphase': 'cphase', 'cz_leakage': 'cz_leakage', 'cz_gate_fidelity': 'cz_gate_fidelity', 'frame_residual_rad': 'frame_residual', 'cz_parity': 'cz_parity', 'bell_fidelity': 'bell_fidelity', 'cz_fidelity': 'cz_fidelity', 'cz_refsub': 'cz_refsub', 's21_dip': 's21_dip', 'drag_delta': 'drag_delta', 'single_qubit_fidelity': 'single_qubit_fidelity', 'zpa_curve': 'zpa_curve', 't1_by_zpa': 't1_by_zpa'}
METRIC_INPUTS: Dict[str, Tuple[str, ...]] = {'contrast': ('contrast',), 'dmu_sig': ('dmu_sig',), 't1': ('t1_us',), 't2_star': ('t2_star_us',), 'xeb': ('xeb_p', 'xeb_gate_fidelity'), 'cphase': ('cphase',), 'cz_leakage': ('cz_leakage',), 'cz_gate_fidelity': ('cz_gate_fidelity',), 'frame_residual': ('frame_residual_rad',), 'cz_parity': ('cz_parity',), 'bell_fidelity': ('bell_fidelity',), 'cz_fidelity': ('cz_fidelity',), 'cz_refsub': ('cz_refsub',), 's21_dip': ('s21_dip',), 'drag_delta': ('drag_delta',), 'single_qubit_fidelity': ('single_qubit_fidelity',), 'zpa_curve': ('zpa_curve',), 't1_by_zpa': ('t1_by_zpa',)}
GROUP_KEYS = ('all_of', 'any_of', 'none_of')
LEAF_KEYS = ('flag', 'evidence', 'metric', 'prerequisite', 'is', 'verdict_in', 'verdict_not_in', 'ge', 'le', 'gt', 'lt', 'ok')
PREREQUISITE_STATES = ('unknown', 'freq_locked', 'amp_calibrated', 'state_discriminated', 'coherence_measured', 'characterized')

def flag(evidence: Dict[str, Any], key: str) -> bool:
    """与 qubit_state._flag 完全一致的布尔语义（parity 测试守着）。"""
    pass

def has_evidence(evidence: Dict[str, Any], key: str) -> bool:
    pass

def _metric_value(metric: str, evidence: Dict[str, Any]) -> Any:
    """按判据名从证据里攒出 evaluate 需要的入参。"""
    pass

def evaluate_metric(metric: str, evidence: Dict[str, Any], criteria: Optional[Dict[str, Any]]=None) -> Optional[Dict[str, Any]]:
    """对一条判据求值；证据缺失或判据未知时返回 None（而不是 False）。"""
    pass

def evidence_metric(evidence: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    pass

def _parse_prerequisite(text: str) -> Tuple[str, str, str]:
    pass

def _check_prerequisite(text: str, prerequisites: Optional[Dict[str, str]], order: Optional[Dict[str, Sequence[str]]], scope: Optional[str]) -> bool:
    """前置 scope 是否至少到某状态。

    没有 `prerequisites` 信息时按"满足"处理（等价于老行为：单比特 scope 不关心
    别的 scope 在哪个状态），这样没配前置的调用方不会被新检查意外拦住。
    """
    pass

def eval_when(when: Any, evidence: Optional[Dict[str, Any]]=None, criteria: Optional[Dict[str, Any]]=None, *, prerequisites: Optional[Dict[str, str]]=None, order: Optional[Dict[str, Sequence[str]]]=None, scope: Optional[str]=None, trace: Optional[List[Dict[str, Any]]]=None) -> bool:
    """对一条 `when` 表达式求值。空表达式视为 True（"总是满足"）。"""

    def note(ok: bool, detail: Dict[str, Any]) -> bool:
        pass
    pass

def compile_states(states: Any, order: Optional[Sequence[str]]=None) -> List[Dict[str, Any]]:
    """把结构表的 states 段整理成有序列表。

    `states` 既可以是 `{name: {...}}`（按 index 排序，缺 index 按 order / 原顺序），
    也可以是 `[{name, ...}]`（已带 name 的列表）。
    """
    pass

def derive_state_declarative(states: Any, evidence: Optional[Dict[str, Any]]=None, criteria: Optional[Dict[str, Any]]=None, *, prerequisites: Optional[Dict[str, str]]=None, order: Optional[Dict[str, Sequence[str]]]=None, scope: Optional[str]='qubit', require_when: bool=False) -> Dict[str, Any]:
    """按声明式 `when` 推导状态：取满足的最深一个。

    返回 `{state, state_index, matched, missing_when, trace}`。
    `require_when=True` 时，除第一个状态外没有 `when` 的状态视为"永不满足"并记进
    `missing_when`（默认 False 是为了兼容 pair/tunable 还没写表达式的阶段）。
    """
    pass

def explain_when(when: Any, evidence: Optional[Dict[str, Any]]=None, criteria: Optional[Dict[str, Any]]=None, **kwargs: Any) -> Dict[str, Any]:
    """给前端/自检用：返回求值结果与逐叶子的判断过程。"""
    pass
