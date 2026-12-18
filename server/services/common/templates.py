# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/templates.py — 模板库与转移概率（纯标准库，可离线单测）。

设计稿 §9 / BACKLOG O4（P3）。三件事：

1. **模板是什么** —— 一份可复用的执行片段 + 适用边 + 可靠性估计 + 晋退状态。
   ``{"id", "edge", "action": {"fn", "params"}, "scope", "prior_success_rate",
   "observed": {"success", "failure"}, "success_rate", "status",
   "promote_threshold", "consecutive_success_for_promote",
   "degrade_threshold", "consecutive_failure_for_degrade", "source"}``。
2. **转移概率** —— 同一个动作在边上的成功率用 Bayesian 平滑：
   ``(success + alpha * prior) / (n + alpha)``，避免小样本假高（§9.2）。
3. **晋退** —— 连续成功达阈值且成功率 ≥ 晋升阈值 → ``promoted``（G1 直接命中，
   免 LLM）；连续失败达阈值或成功率跌破降级阈值 → ``degraded``（降权）；
   长期不用 / 边已删 → ``retired``（出库）。

边界：本模块**不读文件、不连库**（纯函数）。运行期实例的落盘在
``services/common/template_store.py``；结构真源仍是 ``config/state_machine.json``。
"""
from __future__ import annotations
import copy
import hashlib
import json
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
DEFAULT_ALPHA = 1.0
DEFAULT_PRIOR = 0.6
DEFAULT_PROMOTE_THRESHOLD = 0.8
DEFAULT_SUCCESS_FOR_PROMOTE = 3
DEFAULT_DEGRADE_THRESHOLD = 0.3
DEFAULT_FAILURE_FOR_DEGRADE = 2
DEFAULT_MIN_SAMPLES_FOR_DEGRADE = 2
STATUSES = ('promoted', 'normal', 'degraded', 'retired')
SUCCESS_STATUSES = ('success', 'completed', 'qiskit_completed', 'ok', 'passed', 'done')
FAILURE_STATUSES = ('failed', 'failure', 'error', 'timeout', 'aborted', 'cancelled', 'stuck')
HISTORY_LIMIT = 20
SCHEMA_VERSION = 2
ANY_VALUES = (None, '', 'any', '*')
DEFAULT_SCOPE_TYPE = 'qubit'
SCHEMA_FIELDS = ('id', 'edge', 'action', 'scope', 'applicability', 'preconditions', 'param_defaults', 'param_ranges', 'prior_success_rate', 'observed', 'effect_stats', 'success_rate', 'status', 'source')

def _as_dict(value: Any) -> Dict[str, Any]:
    pass

def _to_float(value: Any, default: Optional[float]=None) -> Optional[float]:
    pass

def _to_int(value: Any, default: int=0) -> int:
    pass

def _norm_str_list(value: Any) -> List[str]:
    """把 ``str | list`` 归一成去重保序的字符串列表（空串 / ``any`` 丢掉）。"""
    pass

def _norm_optional_text(value: Any) -> Optional[str]:
    pass

def normalize_applicability(template: Any) -> Dict[str, Any]:
    """适用范围：``{"chip": str|None, "qubits": [str], "scope": str|None}``。

    * ``chip=None`` / ``qubits=[]`` / ``scope=None`` 都表示「不限」；
    * 兼容老字段：``template["chip"]`` / ``template["qubit"]``；``scope`` 取顶层
      ``template["scope"]``（老模板默认 ``qubit``）。
    """
    pass

def normalize_preconditions(template: Any) -> Dict[str, Any]:
    """前置条件：``{"states": [...], "evidence": [...], "min_samples": int}``。

    接受三种输入：老式字符串 / 字符串列表（当作 states）/ 完整 dict。
    """
    pass

def normalize_param_defaults(template: Any) -> Dict[str, Any]:
    """参数默认值 = ``action.params`` 打底，``param_defaults`` 覆盖。

    ``$qubit`` 这类占位符原样保留（运行期由 Router 换成本轮比特）。
    """
    pass

def normalize_param_ranges(template: Any) -> Dict[str, Dict[str, Optional[float]]]:
    """参数可接受区间：``{key: {"min": num|None, "max": num|None}}``。

    兼容 ``[min, max]`` 写法；min > max 时交换；两端都没有的条目直接丢弃。
    """
    pass

def normalize_effect_stats(template: Any) -> Dict[str, Any]:
    """效果统计：``{success_count, failure_count, last_success_at, last_failure_at}``。

    计数以 ``observed`` 为准（老字段是唯一真源）；最近成功/失败时间缺省时
    从 ``history`` 里回填（history 有条数上限，更早的记录无法恢复）。
    """
    pass

def normalize_fn(value: Any) -> str:
    """``t1`` / ``sq.t1(q0)`` / `` sq.t1 `` → ``sq.t1``（统一成带前缀的短名）。"""
    pass

def normalize_template(raw: Any) -> Dict[str, Any]:
    """把一份模板补齐成完整结构（幂等；未登记的字段原样保留）。"""
    pass

def auto_template_id(edge: str, fn: str, params: Any=None) -> str:
    """没给 id 时按「边 + 动作 + 参数」生成稳定 id（同输入永远同 id）。"""
    pass

def success_rate(template: Any, alpha: Optional[float]=None) -> float:
    """Bayesian 平滑后的成功率：``(success + α·prior) / (success + failure + α)``。"""
    pass

def is_stable(template: Any) -> bool:
    """G1 的"近期稳定"：成功率够高，且连续成功次数够（或已被晋升）。"""
    pass

def evaluate_status(template: Any) -> str:
    """按 §9.3 判定模板该处于哪个状态（不改入参）。"""
    pass

def apply_outcome(template: Any, success: bool, now: Optional[float]=None, run_id: Optional[str]=None, alpha: Optional[float]=None) -> Dict[str, Any]:
    """记一次结果并重算晋退（返回**新字典**，不改入参）。

    返回的模板带 ``last_transition``（如 ``"normal->promoted"``，无变化为空串）
    和 ``last_outcome``，方便调用方审计"这次谁被晋升/降级了"。
    """
    pass

def retire(template: Any, reason: str='', now: Optional[float]=None) -> Dict[str, Any]:
    """出库（人工或"边已从结构里删掉"）：status → retired，保留历史。"""
    pass

def retire_stale(templates: Iterable[Any], max_idle_seconds: Optional[float]=None, now: Optional[float]=None, machine: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    """把「长期没用」或「边已不在结构里」的模板标成 retired（§9.3 第三种事件）。"""
    pass

def rank(templates: Iterable[Any], edge: Optional[str]=None) -> List[Dict[str, Any]]:
    """按平滑成功率排序（只做排序，不剪枝——剪枝是 Router 的职责）。"""
    pass

def template_fns(template: Any) -> List[str]:
    """模板可用的动作名：``action.fn`` + ``action.alternatives``（已归一成 ``sq.xxx``）。"""
    pass

def _declared_applicability(raw: Any) -> Dict[str, Any]:
    """只保留模板**显式声明**的适用范围，用来做硬过滤。

    老模板的顶层 ``scope`` 默认是 ``qubit``（几乎人人都有），如果直接拿它当硬
    约束，pair / pulse 场景会被误杀；因此只有当模板在 ``applicability`` 里显式
    写了 scope/chip/qubits 时才当作约束。顶层 ``chip`` / ``qubit`` 是老字段，
    属于显式声明，照常生效。
    """
    pass

def match_templates(templates: Iterable[Any], *, edge: Optional[str]=None, fn: Optional[str]=None, chip: Optional[str]=None, qubit: Optional[str]=None, scope: Optional[str]=None, params: Any=None, edge_mode: str='any', include_retired: bool=False) -> Dict[str, Any]:
    """按「边 + 动作 + 芯片 + 比特 + 作用域 + 参数区间」检索模板并排序。

    硬过滤（任一不满足即淘汰，不会被"强行匹配"）：

    * ``edge`` 给了就必须完全相等；``edge_mode="none_only"`` 时（Router 没有合法边）
      只接受 ``edge`` 为空的模板，``edge_mode="any"`` 时不做边约束；
    * ``chip`` / ``qubit`` / ``scope`` 只在模板**显式声明**适用范围时校验
      （未声明 = 通用模板，任何芯片/比特/作用域都可用）；
    * ``param_ranges`` 里登记的键，查询参数是数值且落在区间外即淘汰；查询没带
      该参数时不判（缺参数不当作不匹配）。

    排序（与 Router 老口径兼容）：动作名命中优先 → 平滑成功率从高到低 →
    最近成功时间从新到旧 → 适用范围越具体越靠前 → id 字典序。

    返回::

        {"hit": bool, "template": dict|None, "matches": [{"template", "score"}],
         "reason": "matched"|"no_match"|"empty_library", "rejected": [...],
         "query": {...}}

    ``reason == "no_match"`` 就是明确的「未命中」——调用方据此走 G3，
    **不要**退化成 peer / 第一条模板硬凑。
    """
    pass

def backfill_template(raw: Any) -> Dict[str, Any]:
    """把一份（可能是 v1 的）模板补齐到当前 schema，并报告补了哪些字段。

    纯函数、幂等：对补全后的模板再跑一次，``changed`` 为空。
    """
    pass

def backfill_templates(templates: Iterable[Any]) -> Dict[str, Any]:
    """批量补齐 schema（迁移脚本的纯函数内核），并给出字段完整度报告。"""
    pass

def templates_from_machine(machine: Any) -> List[Dict[str, Any]]:
    """读 ``machine["templates"]`` 并归一化（跳过 retired）。"""
    pass

def merge_templates(base: Iterable[Any], overlay: Iterable[Any]) -> List[Dict[str, Any]]:
    """按 id 合并：overlay（运行期实例）优先，base 里多出来的保留。"""
    pass

def outcome_from_record(record: Any) -> Optional[bool]:
    """从 RunRecord 判一次结果：成功要有数据集，失败看 status，其余返回 None（不计）。"""
    pass

def infer_outcomes(templates: Iterable[Any], records: Iterable[Any]) -> Dict[str, Any]:
    """把台账翻成「模板 → 结果」序列（歧义的不猜，记进 skipped）。"""
    pass

def update_from_records(templates: Iterable[Any], records: Iterable[Any], alpha: Optional[float]=None) -> Dict[str, Any]:
    """台账 → 概率更新（§9.2）：把唯一对应的结果累加进模板并重算晋退。"""
    pass

def from_rules(rules_doc: Any, machine: Any) -> Dict[str, Any]:
    """老 ``config/rules.json`` → 模板候选（§9.4 兼容读取，默认不落盘）。

    rules.json 是"症状 → 推荐函数"的表，不是状态机：这里只把它当作模板**候选**，
    只有当某个 fn 在结构表里**恰好落在一条边**上时才给出模板；否则记进 skipped，
    避免把同一个函数（如 sq.spectroscopy 同时属于 3 条边）硬塞进错误的状态转移。
    """
    pass

def stats(templates: Iterable[Any]) -> Dict[str, Any]:
    """模板库概况（给接口/前端看）。"""
    pass
