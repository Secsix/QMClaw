# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Router：状态机路由判定（设计稿 §7 / BACKLOG O3 · P2）。

纯函数边界（设计稿 §7.1）：
  * **不做 IO** —— 不读文件、不查库、不发请求。结构表（边表 / 模板库）由调用方
    通过 ``machine=`` 或 ``environment["machine"]`` 传进来；实在没传时才回落到
    ``load_state_machine()``（只读 json）。单测里请显式传入 ``machine``，保证纯度。
  * **不用随机数** —— 同一份输入永远得到同一份输出。
  * **不读对话上下文** —— 函数签名里根本没有对话历史的入口（不变式①）。

判定链（设计稿 §7.2）：

    候选动作 a
      → [闸门] GATE-PRE / GATE-VER / GATE-TTL（任一 blocking → 整体拦下）
      → [剪枝] 候选 ∩ A(s)（不变式③：硬约束先剪枝，概率只在合法边内重分配）
      → [匹配] 模板库匹配（命中且稳定 → G1；命中但参数漂移 → G2；无适用模板 → G3）
      → [闸门外] G4（越权 / 连续失败 / 自环次数用尽 → hold，需人介入）

G0–G4 的口径见设计稿 §7.4：
  * G0 前置不满足 → ``reject``，并返回 ``missing``（还缺哪些证据 / 状态）。
    **不允许**靠概率或 LLM 绕过。
  * G1 模板命中且近期稳定 → ``accept``，直接用模板的动作与参数。
  * G2 模板在但参数漂移 → ``accept`` + ``requires_param_refresh: true``。
  * G3 合法边存在但没有适用模板 → ``ask_llm``；LLM 只能在 ``allowed_edges`` 内选，
    产出必须落成 qwf（不变式②）。
  * G4 越权或连续失败 → ``hold`` + ``needs_human: true``。越权只在**该动作的写语义**
    需要闸门而闸门没开时成立：只读动作（``action_kind == "read"``）的 accept 免授权，
    写参数 / 未知动作仍按 ``config/state_machine.json`` 的 ``action_semantics`` 判定。

返回（设计稿 §7.3）::

    {decision, branch, allowed_edges, chosen_action, reason, evidence_ref,
     needs_human, confidence, gates}
"""
from __future__ import annotations
import time
from typing import Any, Dict, List, Optional, Tuple
from services.common.state_machine import evaluate_gates, load_state_machine, resolve_edges
DEFAULT_ALPHA = 1.0
DEFAULT_PRIOR = 0.5
DEFAULT_PROMOTE_THRESHOLD = 0.8
DEFAULT_SUCCESS_STREAK = 3
DEFAULT_MAX_CONSECUTIVE_FAILURES = 3
DEFAULT_ACTION_SEMANTICS = {'default_kind': 'unknown', 'kinds': {'read': {'needs_any': []}, 'write': {'needs_any': ['allow_set_params']}, 'execute': {'needs_any': ['allow_execute']}, 'unknown': {'needs_any': ['allow_execute', 'allow_set_params']}}, 'fns': {'sq.iqraw': 'read', 'sq.t1': 'read', 'sq.ramsey_df': 'read', 'sq.ramsey': 'read', 'sq.xeb': 'read', 'sq.s21': 'read', 'sq.spectroscopy': 'write', 'sq.spectroscopy_iq': 'write', 'sq.pidf': 'write', 'sq.piamp': 'write', 'sq.time_rabi': 'write', 'sq.rabi': 'write', 'sq.set_pi': 'write'}}

def _as_dict(value: Any) -> Dict[str, Any]:
    pass

def _action_semantics(machine: Dict[str, Any]) -> Dict[str, Any]:
    """合并 ``machine["action_semantics"]``：配置优先，缺项取内置兜底。"""
    pass

def _normalize_fn(value: Any) -> str:
    """``sq.t1(q0)`` / ``sq.t1`` → ``sq.t1``（去掉调用括号与首尾空白）。"""
    pass

def _action_kind(semantics: Dict[str, Any], action: Any) -> str:
    """动作 → ``read|write|execute|unknown``（未登记的动作落 ``default_kind``）。"""
    pass

def _authorization_for(semantics: Dict[str, Any], action: Any, actuation: Dict[str, Any]) -> Dict[str, Any]:
    """动作的写授权判定：kind → ``needs_any``（其中任一闸门打开即满足）。"""
    pass

def _normalize_actions(actions: Any) -> List[Dict[str, Any]]:
    """候选动作归一化：允许 `{"fn": ...}` / `{"edge_id": ...}` / 纯字符串。"""
    pass

def _normalize_state(state: Any) -> Dict[str, Any]:
    pass

def _template_fns(template: Dict[str, Any]) -> List[str]:
    pass

def _bayesian_success_rate(template: Dict[str, Any]) -> float:
    """模板成功率的 Bayesian 平滑（设计稿 §9.1）。"""
    pass

def _match_template(templates: Any, edge_id: Optional[str], fn: Optional[str], *, chip: Optional[str]=None, qubit: Optional[str]=None, scope: Optional[str]=None, params: Any=None) -> Optional[Dict[str, Any]]:
    """按「边 + 动作 + 芯片 + 比特 + 作用域 + 参数区间」匹配模板，返回最佳一条。

    检索内核在 ``services.common.templates.match_templates``（纯函数、明确返回
    「未命中」）；这里保持 Router 的老契约——命中返回模板 dict，未命中返回
    ``None``，由 route() 据此走 G3，**不强行匹配**。

    ``edge_id`` 为空时沿用老语义：只接受没登记边的模板（``none_only``）。
    排序：动作名命中 → 平滑成功率 → 最近成功时间 → 适用范围具体度 → id。
    """
    pass

def _is_stable(template: Dict[str, Any], fn: Optional[str], history: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
    """「近期稳定」判定（设计稿 §9.2）：成功率达标，且近期连续成功次数够。"""
    pass

def _params_drift(template: Dict[str, Any], record: Dict[str, Any], tolerance: float=0.0) -> Optional[Dict[str, Any]]:
    """参数漂移判定（G2）：模板记的取值基准跟当前证据对不上。

    模板可以带 ``params_evidence``（``{证据键: 当时写模板时的取值}``）；
    当前结论记录里的同一证据键与之偏差超阈值 → 参数需要重新标定。
    """
    pass

def _evidence_refs(record: Dict[str, Any], history: Dict[str, Any]) -> List[str]:
    pass

def _gate_name(gate: Any) -> str:
    """闸门名统一成 ``GATE-XXX``（state_machine 内部用 PRE/VER/TTL 简写）。"""
    pass

def _aggregate_gates(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把每个候选动作的闸门结果压成「每个闸门一条」。"""
    pass

def route(state: Any, actions: Any, criteria: Any=None, history: Any=None, environment: Any=None, machine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """状态机路由判定（设计稿 §7）。

    入参：
      * `state` —— 状态结论记录（``build_state_record()`` 的产物，或纯状态名）。
      * `actions` —— 候选动作列表（``{"fn": ...}`` / ``{"edge_id": ...}``）。
      * `criteria` —— 判据上下文：``{"version": "1.0.0", "confidence": 0.9}``。
      * `history` —— 历史摘要：``{"attempts": {fn: n}, "consecutive_failures": {fn: n},
        "success_streak": {fn: n}, "evidence_ref": [...] }``。
      * `environment` —— 环境：``{"actuation": {"allow_execute": bool,
        "allow_set_params": bool}, "now": ts, "machine": {...}}``。
      * `machine` —— 结构表（边表 + 模板库）；不传则回落 ``load_state_machine()``。

    返回：见模块头部；``decision`` ∈ ``accept|hold|ask_llm|reject``，
    ``branch`` ∈ ``G0|G1|G2|G3|G4``。
    """

    def _chosen_from_template(entry: Dict[str, Any]) -> Dict[str, Any]:
        pass
    pass
