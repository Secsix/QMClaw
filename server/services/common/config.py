# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/config.py - 配置管理

统一管理服务配置，支持环境变量和配置文件。
"""
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

def _server_dir() -> Path:
    pass

def _read_json_dict(path: Path) -> Dict[str, Any]:
    """读一个 JSON 对象；文件缺失或损坏时返回空 dict（不抛异常）。"""
    pass

def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """override 的同名键覆盖 base；两边都是 dict 时递归合并。"""
    pass

def load_system_config() -> Dict[str, Any]:
    """读取 config/system.json，并叠加 config/system.local.json（本机覆盖）。

    约定（2026-11-24）：被跟踪的 ``system.json`` 只放**通用默认值**——不含
    实验室账号、不含本机绝对路径；本机差异写在 ``config/system.local.json``，
    它**不入库**（见 .gitignore），且优先于 ``system.json`` 生效。

    文件不存在或损坏时返回空 dict（不抛异常）。
    """
    pass

def get_labrad_params() -> Dict[str, Any]:
    """LabRAD 连接参数。

    优先级：环境变量 LABRADHOST / LABRADPORT / LABRADTIMEOUT
           → config/system.json 的 lqcs.connection
           → 默认 localhost:7682 / 30s
    """
    pass

def labrad_connect():
    """按配置连接 LabRAD（host/port/timeout 可指向远程测控机）。"""
    pass

def get_labrad_paths() -> Dict[str, Optional[str]]:
    """config/system.json 的 lqcs.paths；值为 null 表示未显式配置。"""
    pass

def _load_fallback_service_config(service_name: str) -> Dict[str, Any]:
    pass

def get_actuation_flags(service_name: str='quantum_service') -> Dict[str, bool]:
    """写闸门：是否允许执行实验 / 改 qubit 参数。

    优先级：环境变量 QMCLAW_ALLOW_EXECUTE / QMCLAW_ALLOW_SET_PARAMS
           → fallback_config.json 的 {service}.actuation
           → 默认全部 false（只读联调）
    """

    def _flag(env_key: str, config_key: str) -> bool:
        pass
    pass
REPLAY_RECORD_MODES = ('off', 'code_only', 'full')
DEFAULT_REPLAY_RECORD_MODE = 'off'

def _replay_auto_record() -> str:
    """解析回放层自动录制模式：环境变量 → config → 默认 off。

    - off：完全不录（默认）
    - code_only：只录代码/比特/数据集号，不读设备
    - full：额外采 registry 前后快照（会增加 LabRAD 读，需评估对真机实验的影响）
    """
    pass

def _writer_mode() -> str:
    """解析单写者模式：环境变量 QMCLAW_WRITER_MODE → config → 默认 shadow。"""
    pass

class Config:
    """配置管理类"""
    _instance = None
    _config: Dict[str, Any] = {}

    def __new__(cls):
        pass

    def __init__(self):
        pass

    def _load_config(self):
        """加载配置"""
        pass

    def get(self, key: str, default: Any=None) -> Any:
        """获取配置值"""
        pass

    def set(self, key: str, value: Any):
        """设置配置值"""
        pass

    def update(self, data: Dict[str, Any]):
        """批量更新配置"""
        pass

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        pass
