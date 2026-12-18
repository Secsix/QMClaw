# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""把 ``kind`` + 参数拼成后端能执行的 vendor 调用代码。

这段逻辑**只允许存在于测控微服务内部**。技能 / 智能体 / 前端永远不该看到
``sq.t1('q0', zpa=...)`` 这种字符串 —— 一旦它们能拼代码，就意味着它们知道
"哪个实验函数、参数叫 f10 还是 freq、要不要耦合器"，换后端或改参数口径时
整个生态都要跟着改。

实现策略：

1. 优先复用上游成熟实现 ``vendor/OpenQWF/adapters/lqcs.build_experiment_code``
   （它已经处理了多比特、类调用形态的 ``cz.dcz``、裸比特标识符、数据集探针）；
2. 上游不可用时退回本文件的极简实现（保证测控服务自己不依赖工作流服务也能跑）。
"""
from __future__ import annotations
import re
from typing import Any, Dict, List, Optional, Sequence
CODER = 'local'
_VENDOR_BUILD = None

def _vendor_builder():
    """延迟取上游实现（导入失败不能拖垮测控服务）。"""
    pass
_KWARG_ALIASES = {'freq_range': 'freq', 'detuning_range': 'detuning', 'amp_range': 'amp', 'drag_range': 'drag', 'power_range': 'power'}
_RANGE_KWARGS = {'freq', 'detuning', 'amp', 'drag', 'power', 'zpa_list', 'time_range', 'depth_range'}

def _is_range(value: Any) -> bool:
    pass

def _range_values(value: Any) -> Sequence[float]:
    pass

def _num(value: float) -> str:
    pass

def py_literal(value: Any) -> str:
    """最小可用字面量渲染（只有本兜底路径用）。"""
    pass

def normalize_params(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把语义参数名与"扫描区间"写法统一成 vendor 认得的形状。

    * ``freq_range`` / ``amp_range`` / ``detuning_range`` … → ``freq`` / ``amp`` / ``detuning``
    * 三元数值列表 ``[start, stop, step]`` → ``{"$arange": [...]}``
      （上游 ``py_literal`` 会渲染成 ``__import__("numpy").arange(...)``）
    """
    pass

def _render_params(params: Dict[str, Any]) -> List[str]:
    pass

def _local_build(fn: str, qubits: Sequence[str], params: Dict[str, Any]) -> str:
    pass

def build_vendor_call(fn: str, qubits: Sequence[str], params: Optional[Dict[str, Any]]=None, *, coupler: Optional[str]=None, report_dataset: bool=True) -> str:
    """拼出可执行代码。``fn`` 形如 ``sq.t1`` / ``cz.dcz``。"""
    pass
