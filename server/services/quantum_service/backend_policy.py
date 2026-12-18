# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/quantum_service/backend_policy.py —— 实验后端的选择策略

quantum_service 有三条"执行实验"的路。它们不是互斥的"模式"，而是**一条按顺序
尝试的链**，第一个可用的胜出：

==  ==============  ==========  ==========================================
#   名称            类型        说明
==  ==============  ==========  ==========================================
1   ``lqcs``        hardware    真机通道（LabRAD + lqms），唯一的物理设备出口
2   ``qiskit``      simulator   Aer 本地模拟，不需要任何实验室依赖
3   ``offline_sim`` replay      历史数据 / 合成数据回放（offline_simulator）
==  ==============  ==========  ==========================================


为什么需要这个模块
------------------
改造前，"用不用真机"由 ``server._is_offline_mode`` 直接调用
``_ensure_connected()`` 判断，而那是一次**真实的连接尝试**：

* 在没装 lqms 的机器上，它会连试若干次、每次都打一大段 traceback；
* 它还在 ``_mode_lock`` 里执行，连接期间所有请求排队，服务看起来像卡死。

本模块把**探测**和**使用**分开：探测必须是毫秒级、可缓存、永不抛异常的；
真正的连接仍然由各后端自己负责（``LabRADClient`` / ``qiskit_backend``）。


唯一配置
--------
``config/fallback_config.json`` → ``quantum_service.backends``::

    "backends": {
      "order": ["lqcs", "qiskit", "offline_sim"],
      "disabled": [],
      "probe_ttl_s": 30,
      "qiskit_probe_ttl_s": 300
    }

``mode``（online / offline / auto）**保留为兼容别名**，不新增第二套开关：

* ``online``  → ``["lqcs"]``         严格真机，与改造前完全一致
* ``offline`` → ``["offline_sim"]``  与改造前完全一致
* ``auto``    → 配置里的 ``order``   （相比改造前新增了 qiskit 这一层）

所以默认配置下：真机行为一字未改；没有 lqcs 的演示机自动落到 qiskit。
"""
from __future__ import annotations
import importlib.util
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional
BACKEND_LQCS = 'lqcs'
BACKEND_QISKIT = 'qiskit'
BACKEND_OFFLINE = 'offline_sim'
BACKEND_KINDS: Dict[str, str]
BACKEND_LABELS: Dict[str, str]
DEFAULT_ORDER: List[str]
MODE_ORDERS: Dict[str, List[str]]
DEFAULT_PROBE_TTL_S = 30.0
DEFAULT_QISKIT_PROBE_TTL_S = 300.0
DEFAULT_TCP_TIMEOUT_S = 2.0

@dataclass
class BackendState:
    """一个后端的可用性快照（``checked_at`` 为 monotonic 秒）"""
    name: str
    kind: str
    available: bool
    reason: Optional[str] = None
    checked_at: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        pass

def _default_log(message: str) -> None:
    """默认日志：带 ``[quantum_service]`` 前缀，网关的日志过滤器才放行（约定 9）"""
    pass

def module_available(module: str) -> bool:
    """``find_spec`` 级快筛：毫秒级、不导入模块、不触发副作用。

    这是整个策略能"便宜"的关键——没装 lqms 的机器连一次连接都不用试。
    """
    pass

def _tcp_reachable(host: str, port: int, timeout: float) -> tuple[bool, Optional[str]]:
    pass

def _labrad_endpoint() -> tuple[Optional[str], Optional[int], Optional[str]]:
    """从 ``services.common.config`` 取 LabRAD 的 host/port；取不到不抛异常。"""
    pass

def probe_lqcs(*, host: Optional[str]=None, port: Optional[int]=None, timeout: float=DEFAULT_TCP_TIMEOUT_S, lqms_module: str='lqms') -> BackendState:
    """真机通道探测：先看 Python 包，再看 TCP 端口。

    两级的意义：没有 lqms 的机器（演示机、纯前端开发机）**一次连接都不试**；
    装了 lqms 但 LabRAD 没起时，用一次短超时的 TCP 探测快速判定。
    """
    pass

def probe_qiskit(status_fn: Optional[Callable[[], Dict[str, Any]]]=None) -> BackendState:
    """qiskit 探测：委托 ``qiskit_backend.status()``（它自己会挑对解释器）。"""
    pass

def probe_offline_sim(provider_ready: bool, *, data_path: Optional[str]=None, reason: Optional[str]=None) -> BackendState:
    """离线回放探测：只依赖进程内是否拿到了 ``OfflineDataProvider``。"""
    pass

def _normalize_order(order: Optional[Iterable[str]]) -> List[str]:
    """只保留已知后端名，去重保序；空/非法则退回默认顺序。"""
    pass

class BackendPolicy:
    """后端顺序解析 + 探测缓存 + 运行期偏好。

    线程安全：``resolve`` / ``prefer`` / ``report`` 走同一把锁；实际探测在锁外
    进行（每后端各自一把锁防重复探测），因此一个慢后端不会卡住其它后端的查询。
    """

    def __init__(self, order: Optional[Iterable[str]]=None, disabled: Optional[Iterable[str]]=None, *, probe_ttl_s: float=DEFAULT_PROBE_TTL_S, qiskit_probe_ttl_s: float=DEFAULT_QISKIT_PROBE_TTL_S, probes: Optional[Dict[str, Callable[[], BackendState]]]=None, logger: Optional[Callable[[str], None]]=None):
        pass

    @classmethod
    def from_config(cls, config: Optional[Dict[str, Any]], *, probes: Optional[Dict[str, Callable[[], BackendState]]]=None, logger: Optional[Callable[[str], None]]=None) -> 'BackendPolicy':
        """从 ``fallback_config.json`` 的 ``quantum_service.backends`` 构造。"""
        pass

    def resolve(self, mode: Optional[str]=None) -> List[str]:
        """给定 ``mode``，返回要依次尝试的后端名列表。

        ``online`` / ``offline`` 是硬指定，**不受运行期偏好影响**（否则"严格真机"
        就不严格了）；只有 ``auto``（或未指定）才把偏好提到最前。
        """
        pass

    @property
    def preferred(self) -> Optional[str]:
        pass

    @property
    def disabled(self) -> List[str]:
        pass

    @property
    def order(self) -> List[str]:
        pass

    def prefer(self, name: Optional[str]) -> None:
        """把某后端提到 auto 顺序的最前；传 ``None`` 清除偏好。"""
        pass

    def clear_preference(self) -> None:
        pass

    def set_disabled(self, names: Iterable[str]) -> None:
        """运维开关：临时排除某些后端（不写回配置文件）。"""
        pass

    def _ttl_for(self, name: str) -> float:
        pass

    def state(self, name: str, *, force: bool=False) -> BackendState:
        """返回某后端的状态；命中缓存则直接返回，否则探测一次。"""
        pass

    def _log_transition(self, state: BackendState) -> None:
        """只在可用性**发生变化**时打一条，避免每请求刷屏（约定 6 的思路）。"""
        pass

    def invalidate(self, name: Optional[str]=None) -> None:
        pass

    def active(self, mode: Optional[str]=None) -> Optional[str]:
        """按顺序找第一个可用的后端；全不可用返回 ``None``。"""
        pass

    def peek_active(self, mode: Optional[str]=None) -> Optional[str]:
        """只用**已缓存**的探测结果判断，绝不触发新探测。

        给高频的 ``/health`` 用：普通请求不该因为一次探测（qiskit 可能起子进程、
        lqcs 可能做 TCP 超时）而变慢。没有缓存时返回 ``None``（= 尚未判定）。
        """
        pass

    def cache_snapshot(self) -> Dict[str, Dict[str, Any]]:
        """已缓存的各后端状态快照（不探测），键为后端名。"""
        pass

    def is_hardware(self, mode: Optional[str]=None) -> bool:
        """当前生效的是不是真机通道（即"要不要碰物理设备"）。"""
        pass

    def report(self, mode: Optional[str]=None, *, force: bool=False) -> Dict[str, Any]:
        """给 ``GET /backends`` 用的完整快照。"""
        pass
