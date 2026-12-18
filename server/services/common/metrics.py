# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""指标判定的唯一入口（QMClaw Architecture Roadmap §2.5 Metric Registry）。

设计原则：
* **阈值不在本模块写死** —— 全部来自 `config/lab_criteria.json`（指标唯一真源）。
* 本模块只做三件事：取阈值 → 判 verdict → 给下一步建议。
* 纯函数、无 IO 副作用（除了读 json），可离线单测。

用法：
    from services.common.metrics import evaluate, evaluate_contrast
    evaluate("contrast", 0.765)
    evaluate_contrast(0.28)          # -> {"verdict": "weak_but_usable", ...}
"""
from __future__ import annotations
import json
import os
from typing import Any, Dict, List, Optional
_CACHE: Dict[str, Dict[str, Any]] = {}

def load_criteria(path: Optional[str]=None) -> Dict[str, Any]:
    """读取 lab_criteria.json（带进程内缓存，path 不同则分开缓存）。"""
    pass

def metric_def(criteria: Dict[str, Any], name: str) -> Dict[str, Any]:
    pass

def _result(metric: str, value: Any, verdict: str, thresholds: Dict[str, Any], ok: bool, next_step: str, criteria: Dict[str, Any]) -> Dict[str, Any]:
    pass

def contrast_from_p1(p1_i: float, p1_x: float) -> float:
    """contrast = |P(1|prep X) - P(1|prep I)|（lab_criteria.metrics.contrast.definition）。"""
    pass

def evaluate_contrast(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def evaluate_snr_readout(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """读出 SNR（sep/sigma）单列判据 —— 与 contrast **分开**判定，不参与 contrast 判级。

    口径与阈值全部来自 ``lab_criteria.json`` 的 ``metrics.snr_readout``（唯一真源），
    本函数不写死任何数值。分界依据见该条目的 ``calibration_basis``。
    """
    pass

def evaluate_dmu_sig(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def evaluate_t1(value_us: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def evaluate_t2_star(value_us: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def evaluate_xeb(p: Optional[float]=None, gate_fidelity: Optional[float]=None, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def evaluate_cphase(value_rad: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """条件相位与 π 的偏差是否在容差内（pair scope 用）。"""
    pass

def frame_tolerance_rad(criteria: Optional[Dict[str, Any]]=None) -> float:
    """动力学相位残差的容差口径（rad）。

    frame 与 cphase **共用同一容差**（pair scope 的口径约定）。
    读取顺序：``metrics.cphase.thresholds.tolerance_rad``（现行写法）→
    ``metrics.cphase.tolerance_rad``（旧写法）→ 0.05 兜底。
    """
    pass

def evaluate_frame_residual(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """补偿后的动力学相位残差是否达标（pair scope）。

    残差是「相对 0 的偏移」，不是「离 π 多远」：``|残差| <= tolerance_rad`` 才算已补偿。
    返回字段与 legacy 判定逐字一致（``ok`` / ``verdict`` / ``residual_rad`` / ``tolerance_rad``），
    保证声明式引擎与 legacy 的 metrics 输出可逐条比对。
    """
    pass

def evaluate_cz_leakage(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """漏到 |2> 能级的占比是否在上界内（上界越小越好）。"""
    pass

def evaluate_cz_gate_fidelity(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """CZ 门保真度是否达下界（与单比特 xeb.gate_fidelity 是两个口径）。"""
    pass

def evaluate_bell_fidelity(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """Bell 态保真度是否达下界（pair scope：|Φ+⟩ 的 P00+P11）。"""
    pass

def evaluate_cz_fidelity(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """CZ 门保真度（裸口径，未扣 reference）是否达下界。"""
    pass

def evaluate_cz_parity(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """两比特 parity（理想 ±1，取绝对值）是否在下界之上。"""
    pass

def evaluate_cz_refsub(pauli_error: Optional[float]=None, gate_fidelity: Optional[float]=None, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """CZ 同轮 reference 扣减口径：e_CZ = (e_cycle - e_ref) / (1 - e_ref)。

    value 可以是标量（当作 pauli_error），也可以是 {"pauli_error":..., "gate_fidelity":...}。
    """
    pass

def evaluate_drag_delta(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """DRAG 系数偏差是否在容差内（pulse scope 的第一级判据）。"""
    pass

def evaluate_single_qubit_fidelity(value: float, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """单比特门保真度是否达下界（pulse scope 的第二级判据）。"""
    pass

def evaluate_s21_dip(value: Any, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """读出腔 S21 谷判据：谷够深（<= min_depth_db）且频偏不超（<= max_offset_from_fread_mhz）。

    value 可以是标量（当作 depth_db），也可以是 dict：
    ``{"depth_db":..., "offset_from_fread_mhz":...}``，或分析服务的原始键
    ``{"amp_amp0_min":..., "fread_meas_amp0":..., "fread_ref":...}``（此时按 argmin 幅度当深度、
    测量频率与参考频率之差当频偏）。阈值全部来自 lab_criteria.json，本模块不写死。
    """

    def _f(v: Any) -> Optional[float]:
        pass
    pass

def evaluate_curve_points(metric: str, value: Any, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """曲线类证据（zpa_curve / t1_by_zpa）的有效点数是否够。value 可为数字或 {"points": n}。"""
    pass

def evaluate(metric: str, value: Any, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """按指标名分发。value 语义：标量（contrast/dmu_sig/t1/t2_star）或 xeb 的 dict。"""
    pass
THRESHOLD_ALIASES: Dict[str, Dict[str, str]] = {'contrast': {'min': 'unusable', 'usable': 'unusable', 'unusable': 'unusable', 'weak': 'weak_but_usable', 'weak_but_usable': 'weak_but_usable', 'target': 'good', 'good': 'good'}, 'dmu_sig': {'min': 'ambiguous', 'ambiguous': 'ambiguous', 'target': 'alive', 'alive': 'alive'}, 'snr_readout': {'min': 'unusable', 'unusable': 'unusable', 'weak': 'weak_but_usable', 'weak_but_usable': 'weak_but_usable', 'target': 'good', 'good': 'good'}, 't1': {'min': 'min_us', 'min_us': 'min_us'}, 't2_star': {'min': 'min_us', 'min_us': 'min_us'}, 'xeb': {'min': 'min_p', 'min_p': 'min_p', 'gate': 'min_gate_fidelity', 'min_gate_fidelity': 'min_gate_fidelity'}, 's21_dip': {'min': 'min_depth_db', 'min_depth_db': 'min_depth_db', 'offset': 'max_offset_from_fread_mhz', 'max_offset_from_fread_mhz': 'max_offset_from_fread_mhz'}, 'cphase': {'target': 'target', 'tolerance': 'tolerance_rad', 'tolerance_rad': 'tolerance_rad'}, 'cz_leakage': {'max': 'max_leakage', 'max_leakage': 'max_leakage'}, 'cz_gate_fidelity': {'min': 'min_fidelity', 'min_fidelity': 'min_fidelity'}, 'bell_fidelity': {'min': 'min_fidelity', 'min_fidelity': 'min_fidelity'}, 'cz_fidelity': {'min': 'min_fidelity', 'min_fidelity': 'min_fidelity'}, 'cz_parity': {'min': 'parity_min', 'parity_min': 'parity_min'}, 'cz_refsub': {'max': 'max_pauli_error_refsub', 'max_pauli_error_refsub': 'max_pauli_error_refsub', 'target': 'target_gate_fidelity', 'target_gate_fidelity': 'target_gate_fidelity'}, 'drag_delta': {'max': 'max_abs', 'max_abs': 'max_abs', 'min': 'max_abs'}, 'single_qubit_fidelity': {'min': 'min_fidelity', 'min_fidelity': 'min_fidelity'}, 'zpa_curve': {'min': 'min_points', 'min_points': 'min_points'}, 't1_by_zpa': {'min': 'min_points', 'min_points': 'min_points'}}
CRITERIA_NAME_ALIASES: Dict[str, str] = {'contrast': 'contrast', 'dmu_sig': 'dmu_sig', 'snr': 'dmu_sig', 'snr_readout': 'snr_readout', 'readout_snr': 'snr_readout', 't1': 't1', 't1_us': 't1', 't2': 't2_star', 't2_us': 't2_star', 't2_star': 't2_star', 'xeb': 'xeb', 'xeb_p': 'xeb', 'p': 'xeb', 'gate_fidelity': 'xeb', 's21_dip': 's21_dip', 'depth_db': 's21_dip', 'cphase': 'cphase', 'cz_leakage': 'cz_leakage', 'cz_gate_fidelity': 'cz_gate_fidelity', 'bell_fidelity': 'bell_fidelity', 'bell_parity': 'cz_parity', 'parity_z': 'cz_parity', 'parity_x': 'cz_parity', 'cz_parity': 'cz_parity', 'cz_parity_ref': 'cz_parity', 'cz_parity_refsub': 'cz_parity', 'cz_fidelity': 'cz_fidelity', 'cz_fidelity_refsub': 'cz_gate_fidelity', 'cz_gate_fidelity_avg': 'cz_gate_fidelity', 'cz_refsub': 'cz_refsub', 'cz_error_refsub': 'cz_refsub', 'leakage': 'cz_leakage', 'drag_delta': 'drag_delta', 'alpha': 'drag_delta', 'single_qubit_fidelity': 'single_qubit_fidelity', 'one_qubit_fidelity': 'single_qubit_fidelity', 'zpa_curve': 'zpa_curve', 'zpa_points': 'zpa_curve', 't1_by_zpa': 't1_by_zpa', 't1_zpa': 't1_by_zpa'}

def metric_lookup_candidates(name: Any) -> List[str]:
    """给定一个请求的指标名，返回在上游结果里可能对应的原始键（按优先级）。

    工作流里写的是 registry 名（如 `cz_gate_fidelity`），但后端产出的可能是
    同义的原始名（如宿主 qiskit CZ 的 `cz_gate_fidelity_avg` / `cz_fidelity_refsub`）。
    """
    pass

def criteria_metric_name(ref: Any) -> str:
    """`$c1.contrast` / `T1_us` → registry 里的指标名（`contrast` / `t1`）。"""
    pass

def available_levels(metric: str, criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """某个指标在 registry 里有哪些档位（人可读）。"""
    pass

def resolve_threshold(metric: str, level: str='min', criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """按指标名 + 档位取出 registry 里的阈值。

    返回 {metric, level, threshold_key, value, ref, source, error}；
    取不到时 value=None 且 error 说明原因（不抛异常——goal 校验要的是诊断不是崩）。
    """
    pass

def evaluate_all(evidence: Dict[str, Any], criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """批量判定一批证据里的所有已知指标（缺项跳过）。"""
    pass
