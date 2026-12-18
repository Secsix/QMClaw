# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""芯片能力档案：把「状态图长什么样」变成配置合并的结果。

三层叠加（本模块只做前两层，runtime 由调用方把证据/记录传进来）：::

    base    server/config/state_machine.json        所有 scope 的状态 / 边 / 标签
      ↓
    chip    server/config/device_capabilities.json  能力标签 + 显式启停 + 边的覆盖
      ↓
    runtime 演练证据 / 运行台账 / 当前状态            判定时参与，不落配置

设计约束：

* **纯读**：本模块不连真机、不写台账、不判定状态（判定仍是 qubit_state / state_expr）。
* **单一入口**：其它模块想按芯片能力裁边，只能经过 :func:`profile_machine` /
  :func:`resolve_machine`，不要自己 ``json.load`` 结构表。
* **缺文件即全启用**：没有 ``device_capabilities.json`` 时行为与「只有结构表」完全一致，
  这样老机器 / 老部署不会因为新增能力档案而改变状态图。
"""
from __future__ import annotations
import json
import os
from typing import Any, Dict, List, Optional, Tuple
from services.common import state_machine as sm
_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
MISSING_NOTE = '没有 device_capabilities.json：全部 scope 按结构表启用'

def load_capabilities(path: Optional[str]=None, *, refresh: bool=False) -> Tuple[Dict[str, Any], Optional[str]]:
    """读芯片能力档案，返回 ``(data, path)``；文件不存在时返回 ``({}, None)``。"""
    pass

def capability_tags(caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """能力标签（``tunable`` / ``coupler`` / ``drag_required`` …）。

    两种写法都收：``{"capabilities": {"coupler": true}}`` 与
    ``{"capabilities": ["tunable", "coupler"]}``（列表写法等价于全部 true，
    手写档案时更省事）。
    """
    pass

def _scope_override(caps: Optional[Dict[str, Any]], scope: str) -> Dict[str, Any]:
    pass

def scope_status(scope: str, machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """这个 scope 在当前芯片下是否启用，以及**为什么**。"""
    pass

def edge_overrides(caps: Optional[Dict[str, Any]]=None) -> Dict[str, Dict[str, Any]]:
    pass
_PATCH_FIELDS = ('max_attempts', 'requires', 'guard', 'note', 'action', 'kind', 'enabled')

def apply_edge_overrides(edges: List[Dict[str, Any]], overrides: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """按边的 id 打补丁（``enabled: false`` 直接裁掉），返回 ``(edges, 被裁掉的 id)``。"""
    pass

def profile_machine(machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """基底结构 + 芯片覆盖 → 这台机器上「生效的」结构表（带启用标记，不改原表）。"""
    pass

def enabled_scopes(machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    """该芯片启用的 scope 清单（顺序与结构表声明一致）。"""
    pass

def resolve_machine(scope: str=sm.SCOPE_QUBIT, machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """按芯片能力解析某个 scope 的结构视图（禁用的 scope 直接报错，不静默降级）。"""
    pass

def explain(scope: str=sm.SCOPE_QUBIT, machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """回答「这张图为什么长这样」：scope 的启用依据 + 每条边的去留。"""
    pass

def summarize(machine: Optional[Dict[str, Any]]=None, caps: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """``GET /qubit/scopes`` 的返回体：这台机器的能力、启用了哪些 scope、结构版本。"""
    pass
