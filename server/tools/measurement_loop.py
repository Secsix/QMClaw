# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""tools/measurement_loop.py — 状态驱动的测控循环（驾驭层执行端）。

和 `demo_control_console.py` 的区别，一句话：

    六阶段剧本 = 照着清单跑；这个循环 = 每轮现问状态机「现在能做什么」。

每轮只有四步，顺序不许换：

    ① POST /api/quantum/qubit/state   → 当前态（结构版本 / 判据版本 / 证据）
    ② POST /api/quantum/qubit/route   → 下一步（不传 actions，服务端按 A(s) 生成候选）
    ③ 按 decision 分支：accept 直接跑 / ask_llm 停下交人 / reject 什么都不跑 / hold 停下
    ④ 只有 execute 分支才：提交 QWF → 等运行 → 取指标 → 换算 → 落证据（source=loop）

退出码约定（DSH 驾驭层靠它判断该不该停下来问人）：

    0  execute（继续下一轮，或已到终态）
    2  rejected  —— G0：动作不在 A(s) 内 / 当前态没有合法边，一个实验都没发
    3  needs_decision —— G3：模板库没有可用写法，候选已打印，等人指定
    4  hold      —— G4：闸门拦截 / 写授权关闭 / 自环次数用尽
    5  服务不可用（:3002 / :3003 / :3008 没起来，或接口报错）

两条不做的事：

- **不猜参数**：`--decide-params` 不给就只传动作本身的 params（通常是空的）。
  `sq.spectroscopy` 的 freq、`sq.t1` 的 zpa 这类真机必需参数，脚本只提示；
  要强制拦下来就用 `--strict-params`（模拟后端不传也能跑，所以默认不拦）。
- **不假装台账证据**：模拟后端的 run 没有 dataset_ids，台账通道看不见它们，
  所以只能走演练证据通道（标 source=loop）。看板上会显示黄色「演练证据」标记，
  谁看都知道这不是真机实测。
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from demo_control_console import DEFAULT_BASE, DEFAULT_TIMEOUT, DEFAULT_TTL_S, _fmt_seconds, collect_metrics, metrics_to_evidence, post_json, read_state, state_name, submit_qwf, wait_run, write_evidence
from .demo_control_console import DEFAULT_BASE, DEFAULT_TIMEOUT, DEFAULT_TTL_S, _fmt_seconds, collect_metrics, metrics_to_evidence, post_json, read_state, state_name, submit_qwf, wait_run, write_evidence
TERMINAL_STATE = 'characterized'
KIND_EXECUTE = 'execute'
KIND_NEEDS_DECISION = 'needs_decision'
KIND_REJECTED = 'rejected'
KIND_HOLD = 'hold'
KIND_DONE = 'done'
EXIT_CODES: Dict[str, int]
EXIT_SERVICE_DOWN = 5
MAX_STALLED_ROUNDS = 2
FUNCTION_TIMEOUTS: Dict[str, int] = {'sq.iqraw': 120, 'sq.spectroscopy': 900, 'sq.spectroscopy_iq': 900, 'sq.pidf': 900, 'sq.piamp': 300, 'sq.time_rabi': 300, 'sq.rabi': 300, 'sq.ramsey_df': 300, 'sq.ramsey': 300, 'sq.t1': 4200, 'sq.xeb': 1500}
DEFAULT_FUNCTION_TIMEOUT = 300
FUNCTION_BUDGETS: Dict[str, str] = {'sq.iqraw': '5m', 'sq.spectroscopy': '15m', 'sq.piamp': '8m', 'sq.time_rabi': '8m', 'sq.ramsey_df': '10m', 'sq.ramsey': '10m', 'sq.t1': '90m', 'sq.xeb': '40m'}
DEFAULT_BUDGET = '10m'
PARAM_HINTS: Dict[str, Dict[str, str]] = {'sq.spectroscopy': {'freq': '扫频要显式给频段（例 {"freq": [4.0, 3.0, -0.002]}），否则退化成标量'}, 'sq.spectroscopy_iq': {'freq': '扫频要显式给频段'}, 'sq.t1': {'zpa': 'T1 要固定 zpa 才是 1D 时间扫描'}, 'sq.time_rabi': {'amp': '幅度扫描要给起始幅度'}}
EVIDENCE_SOURCE = 'loop'
from services.common.templates import FAILURE_STATUSES as TEMPLATE_FAILURE_STATUSES
from services.common.templates import SUCCESS_STATUSES as TEMPLATE_SUCCESS_STATUSES
TEMPLATE_SUCCESS_STATUSES = ('completed', 'ok', 'success')
TEMPLATE_FAILURE_STATUSES = ('failed', 'failure', 'error', 'timeout', 'aborted', 'cancelled', 'stuck')
TEMPLATE_SOURCE = 'loop'

def bare_fn(fn: Any) -> str:
    """`sq.t1(delay=1)` / ` sq.t1 ` → `sq.t1`。"""
    pass

def allowed_actions(route: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """route 结果里「本轮允许的动作」。G3 看 llm_task，其余看 chosen_action。"""
    pass

def find_action(route: Optional[Dict[str, Any]], fn: Optional[str]=None, edge_id: Optional[str]=None) -> Optional[Dict[str, Any]]:
    """人指定的动作是否真在候选里。不在就返回 None —— 不给越界开后门。"""
    pass

def normalize_allowlist(doc: Any) -> List[Dict[str, Any]]:
    """把人维护的白名单文档归一化成条目列表（纯函数，不碰文件）。

    文档形如 ``{"enabled": true, "entries": [{"fn": "sq.piamp",
    "edges": ["freq_locked->amp_calibrated"]}]}``。

    - ``enabled`` 不为真 → 返回 []（G3 恢复默认停人）。
    - 每条必须有 ``fn``；``edges`` 缺省表示该 fn 的任意边都放行。
    - 这里只做归一化，**不**判断是否越权；越权由 :func:`allowlist_pick`
      在当轮 ``allowed_actions`` 内过滤，白名单永远不能放行非法动作。
    """
    pass

def load_allowlist(path: Optional[str]) -> List[Dict[str, Any]]:
    """读人维护的白名单文件；返回归一化条目。路径为空 → []。"""
    pass

def allowlist_pick(route: Optional[Dict[str, Any]], entries: Optional[List[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """在当轮 ``allowed_actions`` 内找第一个命中白名单的动作。

    白名单只「放行」合法边内已存在的动作，绝不新增、绝不越权：候选来自
    :func:`allowed_actions`（其本身源自 route 的合法边），这里只做匹配过滤。
    """
    pass

def _merge_params(action_params: Any, extra: Optional[Dict[str, Any]], qubit: str) -> Dict[str, Any]:
    pass

def plan_round(route: Dict[str, Any], current_state: Optional[str]=None, *, qubit: str='', decide_fn: Optional[str]=None, decide_edge: Optional[str]=None, decide_params: Optional[Dict[str, Any]]=None, strict_params: bool=False, terminal: str=TERMINAL_STATE, auto_allowlist: Optional[List[Dict[str, Any]]]=None) -> Dict[str, Any]:
    """把一次 route 结果翻译成「这一轮干什么」。纯函数，不执行任何实验。

    ``auto_allowlist`` 为预授权白名单条目（见 :func:`normalize_allowlist`）：
    仅当 G3（ask_llm）且人未显式指定 decide_fn/decide_edge 时，用它从当轮
    ``allowed_actions`` 内自动选一个动作；命中不了仍停人。
    """
    pass

def exit_code_for(kind: str) -> int:
    """plan 的 kind → 进程退出码。"""
    pass

def _arg_text(value: Any) -> str:
    """把 Python 值写成 QWF args 能解析的字面量。"""
    pass

def render_args(params: Optional[Dict[str, Any]]) -> str:
    pass

def qwf_slug(fn: str) -> str:
    pass
_ANALYSIS_SKIP_LOGGED: set = set()

def _analysis_plan(fn: str) -> Dict[str, Any]:
    """取该实验的分析节点登记（阈值来自 lab_criteria.json 的生成时快照）。

    懒 import：`--help` / 纯参数解析时不必初始化 services.config 那一串。
    """
    pass

def build_qwf(fn: str, qubit: str, params: Optional[Dict[str, Any]]=None, note: str='', *, workflow_id: Optional[str]=None, timeout: Optional[int]=None, budget: Optional[str]=None) -> str:
    """生成一份单节点 QWF 文本（结构检查能过：meta/env/budget/measure/say 齐全）。

    采集节点之后按 ``services/common/analysis_nodes.py`` 的登记补分析节点
    （``analyze``，宿主的 analyze 执行器接管），并在 say 结论里引用本次指标。
    **没有分析 kind 的实验（sq.pidf / 全部 cz.* 等）不生成任何多余节点**。
    """
    pass

def _print_plan(plan: Dict[str, Any], round_index: int, rounds: int, qubit: str) -> None:
    pass

def _execute_round(base: str, qubit: str, plan: Dict[str, Any], *, ttl_s: float, timeout: float, run_timeout: float, dry_run: bool) -> Dict[str, Any]:
    pass

def _template_params(qubit: str) -> Dict[str, Any]:
    """模板里只固化「作用在哪个比特上」。

    真机必需的一次性数值参数（freq / zpa / amp）**不进模板** —— 模板是跨比特复用的，
    把某个比特的频率固化进去，换个比特就是错的实验。参数每轮照旧由人给
    （``--decide-params``）或由人预授权的策略给。
    """
    pass

def _writeback_template(base: str, plan: Dict[str, Any], result: Dict[str, Any], qubit: str, *, timeout: float=30.0) -> Optional[Dict[str, Any]]:
    """把这一轮「边 + 动作 + 成败」回写进模板库（回写失败只告警，不中断循环）。

    成败口径与服务端模板库一致：

    - 运行成功**且有指标/证据** ⇒ 记一次成功（「跑了但没产出数据」不算数）；
    - 运行失败（failed / timeout / stuck …）⇒ 记一次失败；
    - 其它状态（跑挂了、状态不明）⇒ 不记（不猜）。

    连续成功攒够 ``consecutive_success_for_promote`` 次后模板升到 ``promoted``，
    Router 的 G1 就会自动命中 —— 这就是「G3 只问一次，之后自己走」的那条闭环。
    """
    pass

def _round_summary(round_index: int, plan: Dict[str, Any], result: Optional[Dict[str, Any]]=None, after: Optional[str]=None) -> Dict[str, Any]:
    """把一轮的结果压成 DSH agent 好消费的结构化摘要（纯组装，不碰网络）。"""
    pass

def run_loop(base: str=DEFAULT_BASE, qubit: str='q0', *, max_rounds: int=8, interval: float=0.0, ttl_s: float=DEFAULT_TTL_S, timeout: float=DEFAULT_TIMEOUT, run_timeout: float=600.0, decide_fn: Optional[str]=None, decide_edge: Optional[str]=None, decide_params: Optional[Dict[str, Any]]=None, strict_params: bool=False, dry_run: bool=False, reset: bool=False, verbose: bool=True, auto_allowlist: Optional[List[Dict[str, Any]]]=None, step: bool=False) -> Dict[str, Any]:
    """跑循环，返回结构化结果（含 ``exit`` 退出码与每轮摘要）。

    ``step=True`` 时只跑一轮就返回（DSH agent 单步驾驭用），结构化字段见
    :func:`_round_summary`。``auto_allowlist`` 为预授权白名单条目。
    """
    pass

def main(argv: Optional[List[str]]=None) -> int:
    pass
