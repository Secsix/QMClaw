# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""三个后端的统一适配：``lqcs`` / ``qiskit`` / ``offline_sim``。

每个适配器都很薄 —— 它只做三件事：

1. 说清自己**能不能**跑这种 kind（静态能力，来自 ``catalog``）；
2. 把 ``ExperimentRequest`` 拼成该后端要的入参（代码 / payload）；
3. 把后端返回归一成 ``ExperimentResult``。

真正的硬件交互仍在 service 里（``_handle_execute`` / ``_execute_with_qiskit`` /
``_execute_offline_simulation``），所以写闸门、任务账本、审计一个都不绕过。
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
from . import catalog
from .base import BackendError, ExperimentRequest, ExperimentResult
from .codegen import build_vendor_call
BACKEND_LQCS = 'lqcs'
BACKEND_QISKIT = 'qiskit'
BACKEND_OFFLINE = 'offline_sim'

def _dataset_ids(payload: Dict[str, Any]) -> List[Any]:
    pass

def _result_from_payload(payload: Dict[str, Any], *, kind: str, backend: str, fn: str) -> ExperimentResult:
    pass

class _ServiceBackend:
    """所有适配器的共同部分：持有 service + kind 能力查询。"""
    name = ''

    def __init__(self, service: Any):
        pass

    def supports(self, kind: str) -> bool:
        pass

    def _spec(self, kind: str) -> Dict[str, Any]:
        pass

    def _execute(self, code: str, request: ExperimentRequest, force: Optional[str]=None) -> Dict[str, Any]:
        """统一走 ``_handle_execute``：审计记录 / run_id / warnings 一并保留。

        语义层的"强制后端"通过内部键 ``_force_backend`` 下传（只有本模块会带）。
        """
        pass

    def _build_code(self, request: ExperimentRequest, spec: Dict[str, Any]) -> str:
        pass

class LqcsBackend(_ServiceBackend):
    """真机（LabRAD / lqms）。"""

    def available(self) -> bool:
        pass

    def run(self, request: ExperimentRequest) -> ExperimentResult:
        pass

class QiskitBackend(_ServiceBackend):
    """qiskit/Aer 模拟（没有真机的机器上的主路径）。"""

    def available(self) -> bool:
        pass

    def run(self, request: ExperimentRequest) -> ExperimentResult:
        pass

class OfflineBackend(_ServiceBackend):
    """历史数据回放 / 模拟器（没真机、没 qiskit 时的降级路径）。"""

    def available(self) -> bool:
        pass

    def run(self, request: ExperimentRequest) -> ExperimentResult:
        pass

def adapter_for(service: Any, name: str):
    pass

def backend_status(service: Any) -> List[Dict[str, Any]]:
    """``GET /experiments/catalog`` 想显示"这台机器现在能用哪个后端"时用。"""
    pass

def _order(service: Any, backend: Optional[str]) -> List[str]:
    pass

def run_experiment(service: Any, request: ExperimentRequest, backend: Optional[str]=None, *, allow_fallback: bool=True) -> Dict[str, Any]:
    """跑一次实验，返回 ``{"result": ExperimentResult, "attempts": [...]}``。

    * ``backend`` 显式给出 → 只试它（失败即报，方便排查"到底是谁在跑"）；
    * 没给 → 按 ``BackendPolicy`` 的顺序依次尝试，第一个成功即返回。

    每个失败尝试都留一条 ``{backend, reason}``，让调用方知道"为什么没走它"。
    """
    pass
