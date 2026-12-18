# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""双比特 CZ 状态机（pair scope，设计稿 §8）。

载体是「两个比特 + 一条耦合边」，**不是单个比特**：核心证据是两比特间的条件相位
（``cphase``）与漏到 |2⟩ 能级的比例（``cz_leakage``），而不是把单比特指标再报一遍。
所以本模块与 ``qubit_state.py`` 是两套并列的 scope —— 共享同一套判据引擎
（``services.common.metrics``，阈值唯一真源 ``config/lab_criteria.json``）与同一套
证据契约（结论记录带凭据 / 判据版本 / 时效），但状态集与边表独立
（结构在 ``config/state_machine.json`` 的 ``pair_states`` / ``pair_edges``）。

阶段定位（BACKLOG O5 / 设计稿 §13 P4）：

* **结构与判据层：可跑** —— 本模块 + pair 结构表 + 三条 pair 判据；
* **执行层：已解锁** —— DSL 侧已有耦合器表达（词表项 ``cz.dcz``，
  ``requires_coupler=true``，coupler 是独立字段，IR/compile/backend/canvas 全链路贯通），
  唯一真源 ``config/lab_criteria.json`` → ``capabilities.two_qubit_vendor.dsl_support = true``。
  厂商 ``DCZTuner`` 的其余类方法（``sweep_sq_phase`` / ``run_xeb`` …）没有一一对应的词表项，
  执行层用**同一个 ``cz.dcz`` 入口 + 边的 ``probe`` 参数**分阶段取证据
  （见 ``config/state_machine.json`` 的 ``pair_edges[].action.probe``）。
  解锁后 Router 对 pair 的判定**不再被改写成 hold**，原判定保留在
  ``router_decision`` / ``router_branch``；若真源被改回 ``dsl_support=false``，
  ``execution_capability()`` 会给出 ``executable=false``，服务端再把判定收成
  ``hold`` + ``G4`` + ``needs_human``（不假装可执行）。

纯函数、无 IO（除了读 json 结构表），可离线单测。
"""
from __future__ import annotations
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
from services.common.metrics import evaluate, evaluate_frame_residual, load_criteria
from services.common.state_machine import SCOPE_PAIR, evidence_provenance, load_state_machine, machine_for_scope, state_version, ttl_for
PAIR_STATES: List[str] = ['pair_ready', 'cz_point_found', 'phase_locked', 'frame_corrected', 'leakage_bounded', 'gate_verified']
PAIR_STATE_DESCRIPTIONS = {'pair_ready': '两比特前置齐备（两个比特都 ≥ amp_calibrated）', 'cz_point_found': 'CZ 工作点已粗定（ZPA 工作点已找到）', 'phase_locked': '条件相位 = π（cphase 落在 target±tolerance_rad 内）', 'frame_corrected': '动力学相位已补偿（补偿后残差达标）', 'leakage_bounded': '泄漏受控（cz_leakage ≤ 上界）', 'gate_verified': 'CZ 门保真度已验证（cz_gate_fidelity ≥ 下界）'}
PAIR_NEXT_ACTION = {'pair_ready': '先跑 CZ 工作点粗定（DCZTuner.initialize_gate / find_zpa_*）；前置比特不足时先把单比特补到 amp_calibrated', 'cz_point_found': '扫条件相位（sweep_sq_phase）标定到 π', 'phase_locked': '幅度×时长交替迭代收敛相位（自环，带次数上限）', 'frame_corrected': '校核泄漏（|2⟩ 能级占比）是否在上界内', 'leakage_bounded': '跑 CZXEB/IRB 验证门保真度', 'gate_verified': 'CZ 表征完成；掉档时按回退边退回相位标定'}
PAIR_EVIDENCE_SOURCES: Dict[str, Dict[str, Any]] = {'zpa_point': {'produced_by': ['cz.initialize_gate', 'cz.find_zpa_c_half_cycle', 'cz.find_zpa_q', 'cz.dcz'], 'note': 'ZPA 工作点类证据；对应 DCZTuner.initialize_gate / find_zpa_*；模拟侧 cz.dcz(probe=zpa) 可直接给出（扫耦合器相位旋钮实测条件相位曲线后拟合工作点）'}, 'cphase': {'produced_by': ['cz.sweep_sq_phase', 'cz.swap11to20_sq_phase', 'cz.dcz'], 'note': '条件相位，判据 config/lab_criteria.json:metrics.cphase（target π + tolerance_rad）；模拟侧 cz.dcz(probe=phase) 直接给出 cphase'}, 'frame_residual_rad': {'produced_by': ['cz.sq_phase_xeb', 'cz.run_xeb', 'cz.dcz'], 'note': '动力学相位补偿后的残差；与 cphase 共用同一容差口径；模拟侧 cz.dcz(probe=frame) 给出 frame_residual_rad'}, 'cz_leakage': {'produced_by': ['cz.interaction', 'cz.swap11to20', 'cz.dcz'], 'note': '漏到 |2⟩ 能级的占比，判据 metrics.cz_leakage.max_leakage；模拟侧 cz.dcz(probe=leakage) 给出 cz_leakage'}, 'cz_gate_fidelity': {'produced_by': ['cz.run_xeb', 'cz.sq_phase_xeb', 'cz.dcz'], 'note': 'CZ 门保真度，判据 metrics.cz_gate_fidelity.min_fidelity；与单比特 xeb.gate_fidelity 区分；模拟侧 cz.dcz(probe=fidelity) 给出同轮 reference 扣减后的 F_avg'}}
PAIR_MISSING_FOR_STATE: Dict[str, List[str]] = {'pair_ready': ['zpa_point'], 'cz_point_found': ['cphase'], 'phase_locked': ['frame_residual_rad'], 'frame_corrected': ['cz_leakage'], 'leakage_bounded': ['cz_gate_fidelity'], 'gate_verified': []}
PREREQUISITE_STATE = 'amp_calibrated'
SUCCESS_STATUSES = ('success', 'completed', 'qiskit_completed', 'ok', 'passed', 'done')
PAIR_METRIC_KEYS: Dict[str, str] = {'cphase': 'cphase', 'cphase_rad': 'cphase', 'cz_cphase': 'cphase', 'frame_residual_rad': 'frame_residual_rad', 'cz_frame_residual': 'frame_residual_rad', 'cz_leakage': 'cz_leakage', 'leakage': 'cz_leakage', 'cz_gate_fidelity': 'cz_gate_fidelity', 'cz_fidelity': 'cz_gate_fidelity', 'cz_gate_fidelity_avg': 'cz_gate_fidelity', 'cz_fidelity_refsub': 'cz_gate_fidelity'}
PAIR_METRIC_PRIORITY: Dict[str, int] = {'cphase': 30, 'cphase_rad': 20, 'cz_cphase': 10, 'frame_residual_rad': 30, 'cz_frame_residual': 20, 'cz_leakage': 30, 'leakage': 20, 'cz_gate_fidelity_avg': 30, 'cz_fidelity_refsub': 25, 'cz_gate_fidelity': 20, 'cz_fidelity': 10}
PAIR_FUNCTIONS = ('initialize_gate', 'find_zpa_c_half_cycle', 'find_zpa_q', 'find_zpa_q_half_cycle', 'zpa_c_m', 'zpa_q_m', 'sweep_sq_phase', 'swap11to20_sq_phase', 'gate_time_m', 'sq_phase_xeb', 'run_xeb', 'interaction', 'swap11to20', 'tune', 'zpa_q_czecho', 'zpa_c_czecho', 'gate_time_czecho', 'dcz')
ZPA_FUNCTIONS = ('initialize_gate', 'find_zpa_c_half_cycle', 'find_zpa_q', 'find_zpa_q_half_cycle')

def pair_name(qubits: Iterable[str]) -> str:
    """pair 的展示名：``q0+q1``（保留调用方给的顺序：CZ 有 control/target 之分）。"""
    pass

def pair_key(qubits: Iterable[str]) -> str:
    """pair 的身份键：``q0|q1``（排序后，与顺序无关，用于查表/去重）。"""
    pass

def _qubit_list(value: Any) -> List[str]:
    pass

def normalize_pair(payload: Any) -> Dict[str, Any]:
    """把各种入参写法归一成 ``{pair, qubits, coupler}``。

    支持：``{"qubits": ["q0","q1"]}``、``{"pair": "q0+q1"}``、
    ``{"control": "q0", "target": "q1"}``、``{"name": "q0-q1"}``。
    """
    pass

def pair_prerequisites(qubit_states: Iterable[Dict[str, Any]], threshold: str=PREREQUISITE_STATE) -> Dict[str, Any]:
    """两比特前置是否齐备（两个比特都 ≥ ``threshold``）。

    ``qubit_states`` 每项形如 ``{"qubit": "q0", "state": "amp_calibrated"}``；
    只给状态名（字符串）也认。
    """
    pass

def _flag(evidence: Dict[str, Any], key: str) -> bool:
    pass

def _number(value: Any) -> Optional[float]:
    pass

def _prereq_ready(prerequisites: Optional[Dict[str, Any]]) -> bool:
    """前置是否齐备（没给前置信息时按"齐备"处理，与 legacy 一致）。"""
    pass

def _prereq_reasons(prerequisites: Optional[Dict[str, Any]]) -> List[str]:
    """前置说明（reasons 的第一条）。"""
    pass

def _pair_evidence_eval(evidence: Dict[str, Any], criteria: Dict[str, Any]) -> Dict[str, Any]:
    """把 pair 证据求值成「判据结论 + 提示文案 + metrics」。

    **legacy 与声明式引擎共用这一份**：判据口径（走 lab_criteria.json）、
    reasons 文案、metrics 的键与形状只有一处实现，两条路径不会漂移。
    """

    def _eval(metric: str, key: str) -> Optional[Dict[str, Any]]:
        pass
    pass

def derive_pair_state(evidence: Optional[Dict[str, Any]]=None, criteria: Optional[Dict[str, Any]]=None, prerequisites: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """由证据推导 pair 当前状态（设计稿 §8.2 的六态链，**legacy 引擎**）。

    ``evidence`` 可用键：``zpa_point``(bool) / ``cphase``(rad) /
    ``frame_residual_rad``(rad) / ``cz_leakage``(ratio) / ``cz_gate_fidelity``(ratio)。

    前置未齐备（``prerequisites.satisfied == False``）时状态**封顶在 pair_ready**：
    单比特都没到 amp_calibrated，CZ 的任何结论都不可信（设计稿的 pair--degrade 边）。

    声明式版本见 :func:`derive_pair_state_declarative`（两者结果必须逐条一致）。
    """
    pass

def derive_pair_state_declarative(evidence: Optional[Dict[str, Any]]=None, criteria: Optional[Dict[str, Any]]=None, prerequisites: Optional[Dict[str, Any]]=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """由证据推导 pair 当前状态（**声明式引擎**，config 驱动）。

    与 :func:`derive_pair_state`（legacy）**字段集与语义完全一致**，
    差别只在「选哪个状态」这一步：

    * legacy：Python 里手写的链式递进；
    * 声明式：``state_machine.json`` 的 ``pair_states[*].when`` 表达式
      （累积式写法，复刻同一条链）。

    reasons / metrics / missing / next_action 走同一份实现（见
    :func:`_pair_evidence_eval`），所以两条路径逐条可比 ——
    ``tests/test_pair_state_expr_parity.py`` 守着这条线。
    """

    def _source(key: str) -> Dict[str, Any]:
        pass
    pass

def build_pair_record(qubits: Iterable[str], state_result: Dict[str, Any], evidence: Optional[Dict[str, Any]]=None, sources: Optional[Dict[str, Any]]=None, conflicts: Optional[List[Dict[str, Any]]]=None, criteria_version: Optional[str]=None, coupler: Optional[int]=None, now: Optional[float]=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """构造 pair 的**状态结论记录**（与 ``build_state_record`` 同契约，scope=pair）。

    结论 = 状态 + 凭据 + 判据版本 + 时效 + 前置。TTL 取 pair 结构表里该状态的 ``ttl_s``。
    """
    pass

def execution_capability(criteria: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """pair（CZ）动作当前能不能落进 DSL 执行。

    真源是 ``config/lab_criteria.json`` → ``capabilities.two_qubit_vendor``：
    ``dsl_support = false`` 表示 DSL 表达不了「2 比特 + 1 耦合器」，执行层必须 HOLD；
    ``dsl_support = true`` 时执行层解锁（词表项 ``cz.dcz`` 带 coupler 字段），
    ``executable = true``、``blocked_by = []``。
    """
    pass

def _bare(fn: Any) -> str:
    """去掉模块前缀：``cz.initialize_gate`` / ``DCZTuner.initialize_gate`` → ``initialize_gate``。

    与 ``state_evidence.functions_of`` 的约定一致（那里也不带 ``sq.`` 前缀），
    这样 ``PAIR_FUNCTIONS`` / ``ZPA_FUNCTIONS`` 只写裸方法名就能对上。
    """
    pass

def _functions_of(record: Dict[str, Any]) -> List[str]:
    pass

def _record_time(record: Dict[str, Any]) -> float:
    pass

def evidence_from_pair_records(records: Iterable[Dict[str, Any]], qubits: Iterable[str]) -> Dict[str, Any]:
    """把执行台账翻成 **pair 证据**（只认"两个比特都在记录里且成功"的记录）。

    与单比特的 ``state_evidence.evidence_from_records`` 分工相同：那里认 ``sq.*``
    的函数名与单比特指标，这里只认 CZ 类动作（``cz.*`` / DCZTuner 方法名）与
    ``cphase`` / ``cz_leakage`` / ``cz_gate_fidelity`` 三条指标。
    """
    pass

def state_table_pair() -> Dict[str, Any]:
    """pair 状态机全表（结构与 ``qubit_state.state_table()`` 同形，便于前端复用）。"""
    pass
