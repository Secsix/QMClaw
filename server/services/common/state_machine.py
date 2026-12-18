# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""状态机的**结构层**：合法边 A(s)、三道闸门参数、状态结论记录。

与 `services.common.qubit_state` 的分工（红线：不改 `qubit_state.py` 的判定口径，
它同时被 `vendor/openqwf/qwf/qubit_state.py` 镜像，见设计稿 §12.3）：

* `qubit_state.py` 负责「证据 → 状态」的**纯判定**（单向推进，取满足的最深态）；
* 本模块负责**结构**：合法边 A(s)、每态 TTL、闸门配置、以及带凭据/版本/时效的
  「状态结论记录」（设计稿 §5.2）。

结构真源 = `config/state_machine.json`；阈值真源仍是 `config/lab_criteria.json`
（边表是结构、阈值是数值，混在一起改阈值会污染结构版本 —— 设计稿 D2）。

纯函数、无 IO 副作用（除了读 json），可离线单测。
"""
from __future__ import annotations
import json
import os
import time
from typing import Any, Dict, List, Optional
_CACHE: Dict[str, Dict[str, Any]] = {}

def load_state_machine(path: Optional[str]=None) -> Dict[str, Any]:
    """读取 state_machine.json（带进程内缓存，path 不同则分开缓存）。"""
    pass

def state_version(machine: Optional[Dict[str, Any]]=None) -> str:
    """结构版本（写进状态结论记录，用于解释"结论是按哪版结构下的"）。"""
    pass

def state_definitions(machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    pass

def ttl_for(state: str, machine: Optional[Dict[str, Any]]=None) -> Optional[float]:
    """该状态的 TTL（秒）。None = 永不过期（如 unknown）。"""
    pass

def all_edges(machine: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    """全部合法边（结构表；不按状态过滤）。"""
    pass

def edges_for(state: str, machine: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    """A(s)：当前态 s 下允许的全部转移边（前向 + 自环 + 回退）。

    PPT 原话：「A(s) 就是三类边的总称……任何模板、任何 agent 生成的动作，
    只能从这三类边里选，不能自创第四类。」
    """
    pass

def edge_by_id(edge_id: str, machine: Optional[Dict[str, Any]]=None) -> Optional[Dict[str, Any]]:
    pass

def gate_config(machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """三道闸门（GATE-PRE / GATE-VER / GATE-TTL）的参数。"""
    pass

def templates(machine: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    """模板库（P3 落地；此前为空）。"""
    pass

def _evidence_provenance(key: str, value: Any, source: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把 `state_evidence` 的 sources 条目整形成结论记录里的凭据。"""
    pass

def build_state_record(qubit: str, state_result: Dict[str, Any], evidence: Optional[Dict[str, Any]]=None, sources: Optional[Dict[str, Any]]=None, conflicts: Optional[List[Dict[str, Any]]]=None, criteria_version: Optional[str]=None, now: Optional[float]=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """构造**状态结论记录**（设计稿 §5.2）。

    结论 = 状态 + 凭据 + 判据版本 + 时效。没有凭据就无法复核，没有版本就无法解释
    判据变化，没有时效就无法发现过期。

    入参 `state_result` 是 `qubit_state.derive_state()` 的返回值（只读消费，不改它）。
    """
    pass

def record_validity(record: Dict[str, Any], now: Optional[float]=None) -> Dict[str, Any]:
    """状态结论是否仍然有效（GATE-TTL 的判定基础；**纯计算**）。

    返回 ``{"valid", "expired", "expires_at", "reason"}``。
    """
    pass
SCOPE_QUBIT = 'qubit'
SCOPE_PAIR = 'pair'
_SCOPE_FALLBACK_SPECS: Dict[str, Dict[str, Any]]

def scope_specs(machine: Optional[Dict[str, Any]]=None) -> Dict[str, Dict[str, Any]]:
    """scope 声明表：优先读结构表的 ``scopes`` 段，缺省从旧键推导。

    每个 scope 可声明：``states_key`` / ``edges_key`` / ``enabled_by``（芯片能力标签）/
    ``engine``（legacy = qubit_state.py，config = state_expr.py）/ ``label`` /
    ``prerequisite``（前置 scope 与状态）。qubit 永远排在最前。
    """
    pass

def scope_names(machine: Optional[Dict[str, Any]]=None) -> List[str]:
    """结构表声明了哪些 scope（顺序即展示顺序）。"""
    pass

def machine_for_scope(scope: str, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """取出某个 scope 的结构视图（``states`` / ``edges`` 换成该 scope 自己的）。"""
    pass

def pair_machine(machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """pair scope 的结构视图（等价于 ``machine_for_scope("pair")``）。"""
    pass

def has_scope(scope: str, machine: Optional[Dict[str, Any]]=None) -> bool:
    """结构表里是否有这个 scope 的表。"""
    pass

def scope_states(scope: str=SCOPE_QUBIT, machine: Optional[Dict[str, Any]]=None) -> List[str]:
    """按 index 排出某个 scope 的状态序列。"""
    pass

def _config_state_table(scope: str, view: Dict[str, Any]) -> Dict[str, Any]:
    """配置驱动 scope 的状态表（形状与 ``qubit_state.state_table()`` 对齐，便于前端复用）。"""
    pass

def state_table_extended(machine: Optional[Dict[str, Any]]=None, scope: str=SCOPE_QUBIT) -> Dict[str, Any]:
    """状态机全表 = 该 scope 的状态表 + 边表 + 闸门 + 结构版本。

    旧表字段**一字不改**地保留在结果里，前端与自检脚本按新表读即可。
    """
    pass

def _action_fns(action: Optional[Dict[str, Any]]) -> List[str]:
    pass

def action_matches_edge(action: Optional[Dict[str, Any]], edge: Dict[str, Any]) -> bool:
    """动作是否命中这条边（fn 相同，或 fn 落在 alternatives 里）。"""
    pass

def resolve_edges(action: Optional[Dict[str, Any]], state: Optional[str]=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """把动作解析成候选边（跨态），并区分「在 A(s) 内」与「别的态才有」。

    支持两种动作写法：
      * `{"edge_id": "unknown->freq_locked"}` —— 直接指定结构边；
      * `{"fn": "sq.spectroscopy"}` —— 按函数名匹配（含 alternatives）。
    """
    pass

def _evidence_keys(record: Dict[str, Any]) -> List[str]:
    pass

def _required_evidence_for_state(state: str, machine: Optional[Dict[str, Any]]=None) -> List[str]:
    """某个状态要「算数」所需要的证据键（states[state].requires）。"""
    pass

def evaluate_gates(record: Dict[str, Any], action: Optional[Dict[str, Any]]=None, criteria_version: Optional[str]=None, now: Optional[float]=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """三道闸门求值：这个动作**能不能下**。

    入参：
      * `record` —— 状态结论记录（`build_state_record()` 的产物）；
      * `action` —— 待下发的动作（`{"fn": ...}` 或 `{"edge_id": ...}`）；
      * `criteria_version` —— 当前判据版本（`config/lab_criteria.json` 的 version）；
        传 None 时退回用记录里的版本，无法判定就跳过版本核对；
      * `now` —— 当前时间戳（默认取 `time.time()`）。

    返回：`{"ok", "decision", "current_state", "allowed_edges", "candidate_edges",
    "gates", "violations", "blocked_by", "needs_rerun", "reason"}`。

    `ok=False` 表示有闸门拦下了动作（`blocked_by` 指出是哪几道）。
    """
    pass
