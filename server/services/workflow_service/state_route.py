# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""`state_route` 节点：把状态机 Router 接进运行时决策链。

设计稿（``docs/STATE_MACHINE_DESIGN.md`` §7.6）写下的目标链路是：

    候选生成 → ``route()`` 唯一准入判定 → 仅 G3 时回头调 LLM（限在 allowed_edges 内）
    → 落成可执行动作 → 执行层

现状：``decision`` 节点是 **LLM 直连**（模型自己决定下一步做什么），与「结论只能
程序下」相悖。本模块新增一个**独立节点类型** ``state_route``：

* ``accept``（G1 模板命中且稳定 / G2 模板命中但参数漂移）—— 直接用 Router 给的动作，
  **不问 LLM**；
* ``ask_llm``（G3 合法边存在但模板库里没有适用写法）—— 才去调 LLM，并且把
  ``allowed_edges`` 写进 system prompt；模型给出的 ``fn`` 若越界（不在候选内），
  **丢弃该建议并转 needs_human**，绝不放行越界动作；
* ``reject``（G0 候选动作不在 A(s) 内）/ ``hold``（G4 越权、连续失败、自环用尽）——
  直接转 needs_human，并把 ``missing``（还缺哪些证据）带上去。

``decision`` 节点一行不改：零回归风险，可以逐条流程灰度接入。

为什么还要 ``QmclawIrExecutor``
-------------------------------
IR 是 **op-based** 的，``decide`` op → 节点 type ``decision`` 的映射表（``OP_TO_NODE``）
住在 ``vendor/openqwf/const.py``，而 vendor 是「只读上游副本」这条红线不许改。
于是本仓在**部署侧**继承上游 ``IrExecutor``，只覆写两个小钩子：

1. :meth:`QmclawIrExecutor._node_type` —— ``prepare()`` 预建节点视图时，把
   ``mode: "state_route"`` 的 decide 语句认成 ``state_route``；
2. :meth:`QmclawIrExecutor._ensure_node` —— 真正下发前同样改写类型，并补回
   compile 阶段丢掉的字段（``qubit``）。

DSL 语法不变，写 ``decide ... mode "state_route" qubit "q0" choices ["sq.piamp"]``
就落到这里。``choices`` 在这个节点里的语义是**候选动作的 fn 列表**（缺省则由
quantum_service 按当前态的边表自动生成候选）。

节点结果结构
------------
* 成功（G1/G2 或 G3 通过校验）::

      {"status": "completed", "decision": "accept"|"ask_llm", "branch": "G1"|"G2"|"G3",
       "state": "unknown", "action": {"fn": "sq.spectroscopy", "params": {}, "edge_id": "..."},
       "allowed_edges": [...], "source": "template"|"llm",
       "action_kind": "read"|"write"|"execute"|"unknown", "route": {...摘要...}}

  只读动作（``action_kind == "read"``）的 accept 不需要写授权；写参数 / 未登记动作
  在闸门关闭时 Router 会直接给 ``hold``，这个节点拿到的是 ``needs_human``。

* 需要人工（G0/G4、LLM 越界、LLM 未配置）::

      {"status": "needs_human", "needs_human": True, "decision": ..., "branch": ...,
       "missing": {...}, "violations": [...], "question": "...", "route": {...}}

* 路由服务不可用 / 缺 qubit：``{"status": "failed", "error": ...}``（不下发任何动作）。
"""
from __future__ import annotations
import json
import time
import urllib.request
from typing import Any, Dict, List, Optional
STATE_ROUTE_NODE = 'state_route'
DEFAULT_ROUTE_TIMEOUT = 60.0

def _log(msg: str) -> None:
    """带前缀的日志（与 server.py 的 ``_log`` 同前缀，方便按服务筛）。"""
    pass

def _post_json(url: str, payload: Dict[str, Any], timeout: float=DEFAULT_ROUTE_TIMEOUT) -> Dict[str, Any]:
    """POST 一个 JSON 并解析 JSON 响应。

    单独抽出来是为了**可测**：单测直接替换本函数，不用真起 quantum_service。
    """
    pass

def _normalize_actions(raw: Any) -> List[Dict[str, Any]]:
    """把 config 里的候选动作归一成 ``[{fn|edge_id, params, intent}]``。

    接受三种写法：``"sq.piamp"`` / ``{"fn": "sq.piamp"}`` / ``{"edge_id": "..."}``。
    """
    pass

def _resolve_qubit(service: Any, node: Any, config: Dict[str, Any], context: Dict[str, Any]) -> str:
    """比特来源：config.qubit（支持 ``{{ref}}``） → 上游节点结果 → 空。"""
    pass

def _route_summary(route: Dict[str, Any]) -> Dict[str, Any]:
    """只留可观测字段，避免把整个 candidates 列表塞进节点结果。"""
    pass

def _render_stdout(route: Dict[str, Any], extra: str='') -> str:
    pass
CATALOG_TTL = 60.0
_CATALOG_CACHE: Dict[str, Any] = {'url': '', 'at': 0.0, 'data': {}}

def _get_json(url: str, timeout: float=10.0) -> Dict[str, Any]:
    """GET 一个 JSON（能力目录用；失败抛异常，由调用方决定是否降级）。"""
    pass

def _fn_to_kind(fn: Any) -> str:
    """`sq.iqraw` → `iqraw`；`cz.dcz` 保持 `cz.dcz`（它就是 kind 名）。"""
    pass

def _catalog(service: Any, base: str, timeout: float=10.0) -> Dict[str, Any]:
    """取能力目录（按 URL 缓存 CATALOG_TTL 秒）；取不到返回 `{}`（= 不过滤）。"""
    pass

def _runnable_kinds(catalog: Dict[str, Any]) -> tuple:
    """从能力目录算出「至少有一个可用后端支持」的 kind 集合。

    返回 `(kinds, backends, reason)`；拿不到目录时 `(set(), [], "…不可用")`，
    调用方据此**跳过过滤**（宁可交给 Router 判，也不要因为目录取不到就卡死）。
    """
    pass

def _runnable_from_caps(caps: Dict[str, Any]) -> set:
    """从 `backend_capabilities` 快照还原可做 kind 集合（裁剪已内联，避免二次请求）。"""
    pass

def _filter_actions(actions: List[Dict[str, Any]], allowed_kinds: set) -> tuple:
    """按 kind 能力裁掉候选；返回 `(kept, dropped)`，dropped 带原因。"""
    pass

def _apply_backend_filter(service: Any, base: str, route: Dict[str, Any]) -> Dict[str, Any]:
    """把路由结果里的候选动作按后端能力裁一遍，并写 `backend_warnings`。

    只动**建议面**（`llm_task.allowed_actions` / `candidates`），不动 `allowed_edges`：
    边表是状态语义，能不能在这个后端做是另一回事。裁完没有候选时，后续分支会转人工。
    """
    pass

def _llm_config_and_chat():
    """取（延迟导入）LLM 配置读取器与 chat 调用。

    单独抽成函数是给单测留的替换点：`state_route._llm_config_and_chat = ...`。
    """
    pass

def _allowed_action_list(route: Dict[str, Any]) -> List[Dict[str, Any]]:
    pass

def _parse_llm_json(content: str) -> Dict[str, Any]:
    """模型常带 markdown 围栏或前言后语，这里做宽容解析。"""
    pass

def _ask_llm(service: Any, config: Dict[str, Any], route: Dict[str, Any], qubit: str) -> Dict[str, Any]:
    """G3：把 Router 给的合法边交给 LLM，**只接受落在候选内的 fn**。"""
    pass

def execute_state_route(service: Any, node: Any, context: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """执行一个 ``state_route`` 节点（纯判定 + 可能的 LLM 咨询，**不下发硬件**）。"""
    pass

def install(service: Any) -> None:
    """把一个 WorkflowService 实例接上 ``state_route`` 执行器（幂等）。"""

    def _executor(node: Any, context: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        pass
    pass

def _ir_executor_base():
    """延迟取上游 ``IrExecutor``（避免模块导入期就拉起整个 DSL 门面）。"""
    pass

class QmclawIrExecutor(_ir_executor_base()):
    """本仓的 IR 执行器：只改「哪条语句落到哪个节点类型」这一件事。

    上游 ``OP_TO_NODE`` 把 ``decide`` 一律映射成 ``decision``；本仓需要
    ``decide ... mode "state_route"`` 落成 ``state_route``。红线下不能改 vendor，
    所以在部署侧继承 + 覆写下面两个钩子（其余执行逻辑一行不动）。
    """
    _state_route_nodes: Optional[Dict[str, Dict[str, Any]]] = None

    def _sr_index(self) -> Dict[str, Dict[str, Any]]:
        pass

    @staticmethod
    def _is_state_route_stmt(stmt: Any) -> bool:
        pass

    def _node_type(self, st):
        pass

    def _ensure_node(self, name, node_type, config, depends):
        pass
