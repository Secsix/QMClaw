# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""真机可用性语义（唯一实现）。

背景（roadmap §3 #3）：``:3003`` 与 ``:3004`` 的健康检查各自手写一套判断——
"LabRAD 连上就 healthy、离线模式算 healthy、在线模式但没连上才算 degraded"这段
逻辑在两个服务里逐字重复；更糟的是两个服务还各有一份**永远走不到**的
``_handle_health``（``/health`` 在 ``base_service`` 的 HTTP 层就被拦下并走
``get_health()``），那份死代码的判据与活的那份**不一致**（analysis 的死版本
不含 stuck、也不认 offline_provider）。

于是把"可用性"提成一个显式对象：

    availability = {
        "state": "ok" | "degraded" | "unavailable",
        "reasonCode": None | "stuck" | "offline_mode" | "offline_fallback"
                            | "not_connected" | "initializing",
        "message": 人能看懂的一句话,
        "device": "labrad" | "datalab",
        "deviceConnected": bool,
        "mode": "online" | "offline" | "auto",
        "fallbackState": str,
        "sessionPath": [...] | None,
        "busy": bool,
        "ready": bool,
        "offlineAvailable": bool,
        "stuck": bool,
    }

语义约定：

* ``ok`` —— 真机链路可用（连上了；或离线模式下按配置就是预期行为）。
* ``degraded`` —— 还能应答，但真机能力受限（卡死闸门、在途请求、降级重连中）。
* ``unavailable`` —— 真机能力不可用，只能走离线/回放。

**与 ``status`` 的关系**：``status`` 是历史字段（``healthy`` / ``degraded``），
前端与多个服务按它取值，不能删。``derive_legacy_status()`` 把它从 ``state``
推出来，保证只有一个事实源；``unavailable`` 仍映射为 ``degraded``，
因为老消费者把非 ``healthy`` 一律当"不可用"，而 HTTP 码历史上就是 503。
"""
from typing import Any, Dict, Iterable, List, Optional
AVAILABILITY_STATES = ('ok', 'degraded', 'unavailable')
REASON_OK = None
REASON_STUCK = 'stuck'
REASON_OFFLINE_MODE = 'offline_mode'
REASON_OFFLINE_FALLBACK = 'offline_fallback'
REASON_NOT_CONNECTED = 'not_connected'
REASON_INITIALIZING = 'initializing'
_NORMALIZED_MODES = {'online': 'online', 'offline': 'offline', 'auto': 'auto', '': 'auto', None: 'auto'}

def normalize_mode(mode: Any) -> str:
    """把 ``Mode`` 枚举 / 字符串归一成 ``online`` / ``offline`` / ``auto``。

    认不出来的一律按 ``auto``（最保守：既不假装在线，也不假装离线）。
    """
    pass

def build_availability(*, device: str, device_connected: bool, mode: Any='auto', fallback_state: Optional[str]=None, offline_available: bool=False, stuck: bool=False, busy: bool=False, session_path: Optional[Iterable[Any]]=None, initializing: bool=False, message: Optional[str]=None) -> Dict[str, Any]:
    """按统一判据算出可用性对象。

    判据顺序（先命中先返回）：

    1. ``stuck`` → ``degraded`` / ``stuck``（闸门关着，比"没连上"更该被看到）
    2. ``device_connected`` → ``ok``
    3. ``mode == "offline"`` → ``ok`` / ``offline_mode``（离线是配置，不是故障）
    4. ``mode == "auto"`` 且 ``offline_available`` → ``ok`` / ``offline_fallback``
    5. ``mode == "auto"`` 且 ``fallback_state == "degraded_permanent"``
       → ``unavailable`` / ``not_connected``
    6. ``initializing`` → ``degraded`` / ``initializing``
    7. 其余 → ``unavailable`` / ``not_connected``
    """
    pass

def derive_legacy_status(availability: Dict[str, Any]) -> str:
    """把可用性对象折成历史 ``status``（``healthy`` / ``degraded``）。

    只有 ``ok`` 算 ``healthy``；``degraded`` 与 ``unavailable`` 都是 ``degraded``
    —— 与改动前完全一致，避免把已经为 503 的场景变成 200。
    """
    pass

def health_status_code(health: Dict[str, Any]) -> int:
    """``/health`` 的 HTTP 码：``healthy`` → 200，其余 → 503。

    优先看 ``availability.state``（新事实源），退回历史 ``status`` 字段。
    """
    pass

def describe_availability() -> Dict[str, Any]:
    """给 ``/health`` 之外的自检、文档用的说明表（确定性，无时间戳）。"""
    pass
