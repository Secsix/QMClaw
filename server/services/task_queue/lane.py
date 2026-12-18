# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/task_queue/lane.py - 硬件通道单槽位调度内核

为什么是两层粒度（而不是二选一）：

  执行层 = 单个测控实验。硬件通道是物理资源，同一毫秒只能有一条脉冲序列在飞，
          所以真正的互斥单位必须是"一个实验"，通道并发度恒为 1。

  调度层 = qwf 任务（租约）。标定结果的可信度依赖序列不被插入：一次 `sq.pidf`
          能把 f10 挪走几十 MHz，`sq.iqraw` 每次都会重写 discriminator 中心，
          `sq.s21_dis` 甚至会无条件改写 fread。别的实验若插进一条 18 步流程中间，
          前面几步的标定就静默作废（不报错，只给出自洽的错数字）。
          所以工作流以"租约"的形式整段占住通道。

  两者结合：租约在存续期间持有通道优先权，其子实验排在队首；租约结束后单实验才进。
  租约默认整段独占，`yieldBetweenNodes=True` 时才允许别的单实验在"当前没有本租约
  子任务在排队"的空隙（即节点边界，此时没有脉冲在飞）插进来。

本模块只管调度，不认识 HTTP、不认识 Task 类的具体字段（通过回调注入）。
"""
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

class Lease:
    """硬件租约：一个工作流整段独占硬件通道的预约。"""
    __slots__ = ('id', 'workflow_id', 'priority', 'created_at', 'granted_at', 'expires_at', 'ttl', 'yield_between_nodes', 'status', 'owner', 'metadata')

    def __init__(self, workflow_id: str, priority: int=5, ttl: float=600.0, yield_between_nodes: bool=False, owner: str='', metadata: Optional[Dict[str, Any]]=None):
        pass

    def grant(self, now: Optional[float]=None) -> None:
        pass

    def renew(self, now: Optional[float]=None) -> None:
        """续期：每提交一个子实验、每次心跳都会续，避免长流程被误判超时。"""
        pass

    def close(self, status: str) -> None:
        pass

    @property
    def alive(self) -> bool:
        pass

    def to_dict(self) -> Dict[str, Any]:
        pass

def _sort_key_lease(lease: Lease):
    pass

class HardwareLane:
    """硬件通道单槽位调度器。

    回调注入（避免本模块依赖 Task / BaseService）：
      pending_provider() -> List[task]     当前排队的"占用硬件"任务，已按优先级排序
      workflow_of(task)  -> str            任务所属工作流（租约匹配用）
      on_run(task)       -> None           真正执行（阻塞到实验结束）
    """

    def __init__(self, pending_provider: Callable[[], List[Any]], workflow_of: Callable[[Any], str], on_run: Callable[[Any], None], default_ttl: float=600.0, poll_interval: float=0.25):
        pass

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def poke(self) -> None:
        """有新任务 / 租约变化时叫醒调度线程。"""
        pass

    def acquire_lease(self, workflow_id: str, priority: int=5, ttl: Optional[float]=None, yield_between_nodes: bool=False, owner: str='', metadata: Optional[Dict[str, Any]]=None) -> Lease:
        pass

    def lease(self, lease_id: str) -> Optional[Lease]:
        pass

    def find_lease_by_workflow(self, workflow_id: str) -> Optional[Lease]:
        pass

    def release_lease(self, lease_id: str) -> bool:
        pass

    def renew_for_workflow(self, workflow_id: str) -> Optional[Lease]:
        pass

    def lease_position(self, lease_id: str) -> int:
        """0 = 下一个拿到通道的租约；-1 = 不是 pending（已授予或已结束）。"""
        pass

    def _loop(self) -> None:
        pass

    def _pick(self) -> Optional[Any]:
        pass

    def _active_locked(self) -> Optional[Lease]:
        pass

    def _leases_ahead(self, lease: Lease) -> bool:
        """是否还有更早/更高优先级的 pending 租约——有就不能插队授予。"""
        pass

    def _head_pending_lease_locked(self) -> Optional[Lease]:
        pass

    def _grant_locked(self, lease: Lease, now: float) -> None:
        pass

    def _expire_locked(self, now: float) -> None:
        pass

    def snapshot(self) -> Dict[str, Any]:
        pass
