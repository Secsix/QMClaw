# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
数据类型定义

提供量子测控相关的额外数据类型定义。
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

class ExperimentType(str, Enum):
    """实验类型枚举"""
    SPECTROSCOPY = 'spectroscopy'
    S21 = 's21'
    IQRAW = 'iqraw'
    T1 = 't1'
    RAMSEY = 'ramsey'
    RAMSEY_DF = 'ramsey_df'
    PIAMP = 'piamp'
    SINGLE_SHOT = 'single_shot'
    ALLXY = 'allxy'
    XEB = 'xeb'
    SWAP = 'swap'
    DRAG = 'drag_calibrate'
    CUSTOM = 'custom'

class QubitType(str, Enum):
    """量子比特类型枚举"""
    TRANSMON = 'transmon'
    FLUXONIUM = 'fluxonium'
    UNKNOWN = 'unknown'

@dataclass
class SessionInfo:
    """会话信息"""
    name: str
    path: List[str]
    host: str = ''
    port: int = 0
    user: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class ConnectionStatus:
    """连接状态"""
    connected: bool
    initialized: bool
    session_path: Optional[List[str]] = None
    qubit_count: int = 0
    last_error: Optional[str] = None
    mode: str = 'online'

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class ToolCall:
    """工具调用记录"""
    tool_name: str
    args: Dict[str, Any]
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration: float = 0
    timestamp: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class AgentMessage:
    """Agent 消息"""
    role: str
    content: str
    timestamp: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class ExperimentSchema:
    """实验 Schema 定义"""
    name: str
    description: str
    module_path: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class QubitParams:
    """量子比特参数"""
    f10: Optional[float] = None
    fread: Optional[float] = None
    fc: Optional[float] = None
    f21: Optional[float] = None
    bias_z: Optional[float] = None
    pi_amp: Optional[float] = None
    pi_length: Optional[float] = None
    pi_alpha: Optional[float] = None
    pi_zpa: Optional[float] = None
    readin_power: Optional[float] = None
    readin_length: Optional[float] = None
    readin_ring_power: Optional[float] = None
    readin_ring_length: Optional[float] = None
    readout_amp: Optional[float] = None
    readout_length: Optional[float] = None
    readout_window_type: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        pass

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'QubitParams':
        """从字典创建"""
        pass

@dataclass
class ExecutionContext:
    """代码执行上下文"""
    cxn: Any = None
    s: Any = None
    sq: Any = None
    data: Any = None
    qter: Any = None

    def to_globals(self) -> Dict[str, Any]:
        """转换为 exec() 的全局变量字典"""
        pass

@dataclass
class APIResponse:
    """统一 API 响应"""
    success: bool
    data: Any = None
    error: Optional[Dict[str, Any]] = None
    request_id: str = ''
    timestamp: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass
