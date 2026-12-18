# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""运行指标 → 状态机证据键的统一换算。

为什么要有这一层
----------------
一次测控运行回来的是「厂商/模拟后端各自习惯的键名」（``T1`` 秒、``separation``、
``SNR``、``gate_fidelity`` …），而状态机只认一小撮证据键（``t1_us``、``contrast``、
``xeb_gate_fidelity`` …）。这个换算以前散落在演示脚本、循环脚本、workflow 节点里，
每处口径略有不同 —— 同一份数据在两处能得出两个结论。

现在只有这一份实现：

- 微服务 ``POST /metrics/convert`` 直接调它；
- ``server/tools/demo_control_console.py``、``measurement_loop.py`` 复用它；
- 技能文档只描述物理口径，不再抄公式。

约定
----
1. **不改入参**，返回新的 ``(evidence, notes)``；``notes`` 逐条写「原值 → 证据值（口径）」，
   评审能顺着核对，不做隐式换算。
2. **缺就是缺**：换算不出来的键不出现，绝不用默认值补齐（补值属于剧本层的事）。
3. 状态机侧的白名单是 ``services/common/qubit_state.py`` 的 ``EVIDENCE_SOURCES``
   （另有 pulse / tunable scope 的 ``drag_delta``、``single_qubit_fidelity``、``zpa_curve``、
   ``t1_by_zpa``，由 state_machine.json 的 scope 声明）。本模块只负责数值口径，
   不判断「这个键属于哪个 scope」。
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple
CONTRAST_FROM_SEPARATION = 2.0
CONTRAST_FROM_SNR = 20.0
SECOND_TO_MICRO = 1000000.0
PASSTHROUGH_NUMERIC: Tuple[str, ...] = ('contrast', 'dmu_sig', 't1_us', 't2_star_us', 't2_echo_us', 'xeb_p', 'xeb_gate_fidelity', 'drag_delta', 'single_qubit_fidelity', 'cphase', 'cphase_residual_rad', 'cz_leakage', 'cz_gate_fidelity', 'frame_residual_rad', 'zpa_curve', 't1_by_zpa', 'zpa_offset', 'zpa_point')
UNIT_CONVERSIONS: Tuple[Tuple[str, Tuple[str, ...], float, str], ...]
ALIASES: Tuple[Tuple[str, str], ...] = (('gate_fidelity', 'xeb_gate_fidelity'), ('p_xeb', 'xeb_p'), ('xeb_gate_fid', 'xeb_gate_fidelity'), ('f10_hz', 'freq_locked'), ('f10', 'freq_locked'), ('pi_amplitude', 'amp_calibrated'), ('cz_gate_fidelity_avg', 'cz_gate_fidelity'), ('cz_fidelity_refsub', 'cz_gate_fidelity'), ('cz_fidelity', 'cz_gate_fidelity'))
FLAG_EVIDENCE: Tuple[str, ...] = ('freq_locked', 'amp_calibrated', 'zpa_point')

def _num(value: Any) -> Optional[float]:
    """把指标值转成 float；bool 不算数值（``True`` 不是一伏特的幅度）。"""
    pass

def _round(value: float) -> float:
    pass

def _clip01(value: float) -> float:
    pass

def to_evidence(metrics: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """把一次运行的 ``metrics`` 换算成状态机证据键。

    返回 ``(evidence, notes)``；``evidence`` 只含换算成功的键。
    """
    pass

def describe() -> Dict[str, Any]:
    """自描述：哪些键能换算、口径是什么（``GET /metrics/schema`` 和技能文档共用）。"""
    pass
