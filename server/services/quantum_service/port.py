# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/quantum_service/port.py — Qubit Port 设备抽象层（纯委派，可离线单测）

背景（docs/ARCHITECTURE_ROADMAP.md §2.2）：
厂商实验函数（sq.*）语义隐式、副作用静默（auto-update 改 f10/fread）、能力随安装
版本漂移（.pyd 遮蔽）。本层把"对一个比特做什么"收敛成 5 个语义操作，并内建：

1. 参数校验与钳制（非法参数在触达硬件前就被拒）
2. 能力探测（不可用的实验函数直接拒绝，而不是跑到一半报 AttributeError）
3. 事务语义：前快照 → 执行 → 后快照 → diff（可回滚、可审计）

设计约束：
- **纯委派**：本模块不 import lqms、不直接碰 LabRAD，只调用 QuantumService 已有能力
  → 可以用假 service 做离线单测。
- 端口不绕过写闸门：所有写操作仍然经过 service 的 allow_execute / allow_set_params。
"""
from __future__ import annotations
from typing import Any, Callable, Dict, List, Optional
from services.common.capabilities import capability_report
from services.common.errors import error_envelope
from services.common.runrecord import diff_snapshots
DEFAULT_DF = 0.3
DEFAULT_TIMEOUT = 300

class QubitPort:
    """单个比特的操作端口。

    Args:
        service: QuantumService 实例（或任何提供同名内部方法的替身）。
        program_runner: 可选回调 `fn(ir, **opts) -> dict`，用于把"编排"交给
            :3008/workflows/run_ir（单写者原则）。不注入时 program() 只做本地校验。
    """

    def __init__(self, service: Any, program_runner: Optional[Callable[..., Dict[str, Any]]]=None):
        pass

    def read_state(self, qubit: str) -> Dict[str, Any]:
        """读取比特寄存器快照（只读）。"""
        pass

    def capabilities(self) -> Dict[str, Any]:
        """能力探测：当前安装里哪些实验函数实际可用。"""
        pass

    def apply_pulse(self, qubit: str, params: Dict[str, Any], *, dry_run: bool=False) -> Dict[str, Any]:
        """写比特参数（受 allow_set_params 闸门约束）。

        params 形如 {"f10": 3.62, "PiGate.amp": 1.2}；键名必须是 registry 里的叶子键。
        """
        pass

    def measure(self, code: str, *, task_id: Optional[str]=None, timeout: int=DEFAULT_TIMEOUT, qubit: Optional[str]=None) -> Dict[str, Any]:
        """执行一段实验代码（受 allow_execute 闸门与硬件通道约束）。

        事务语义：执行前后各取一次 registry 快照，返回 diff。
        """
        pass

    def probe_transition(self, qubit: str, *, df: float=DEFAULT_DF, task_id: Optional[str]=None, timeout: int=DEFAULT_TIMEOUT, method: str='pidf') -> Dict[str, Any]:
        """探测比特跃迁频率（扫频）。

        默认用 `sq.pidf`（扫频找 P1 峰）。update=False → 不让厂商函数回写 f10，
        避免污染寄存器（fread/f10 auto-update 是本项目反复踩的坑）。

        返回：{code, method, df, result, registry_diff}
        """
        pass

    def program(self, ir: Any, **opts: Any) -> Dict[str, Any]:
        """编排一段实验 IR（单写者入口）。

        需要注入 program_runner（指向 :3008/workflows/run_ir）；未注入时只做本地
        校验并返回明确错误，不自己偷偷执行。
        """
        pass

    def _unavailable(self) -> List[str]:
        """当前安装里不可用的实验函数（来自能力探测）。"""
        pass
