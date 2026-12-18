# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/fallback_manager.py - 降级状态管理器

提供服务降级（degraded mode）的统一管理：
- 连接状态跟踪
- 重连策略（指数退避）
- 降级模式下返回本地数据
- 状态变更通知
"""
import json
import os
import threading
import time
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

class ConnectionState(Enum):
    """连接状态"""
    DISCONNECTED = 'disconnected'
    CONNECTING = 'connecting'
    CONNECTED = 'connected'
    DEGRADED = 'degraded'
    DEGRADED_PERMANENT = 'degraded_permanent'

class FallbackManager:
    """降级状态管理器

    使用方法:
    1. 初始化时加载配置
    2. 连接失败时调用 on_connection_failed()
    3. 连接成功时调用 on_connection_success()
    4. 使用 get_fallback_data() 获取降级数据
    5. 使用 start_reconnect_timer() 开始重连
    """

    def __init__(self, service_name: str, config_path: Optional[Path]=None, fallback_data_path: Optional[str]=None, max_retry_attempts: int=5, base_retry_delay: float=2.0, max_retry_delay: float=30.0):
        pass

    @property
    def state(self) -> ConnectionState:
        """获取当前状态"""
        pass

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        pass

    @property
    def is_degraded(self) -> bool:
        """是否处于降级模式"""
        pass

    @property
    def is_permanently_degraded(self) -> bool:
        """是否永久降级"""
        pass

    @property
    def retry_count(self) -> int:
        """当前重试次数"""
        pass

    @property
    def last_error(self) -> Optional[str]:
        """最后错误信息"""
        pass

    def set_state(self, new_state: ConnectionState, error: Optional[str]=None):
        """设置状态"""
        pass

    def on_connection_success(self):
        """连接成功回调"""
        pass

    def on_connection_failed(self, error: Optional[str]=None) -> bool:
        """连接失败回调

        返回:
            True - 继续重连
            False - 已达最大重试次数，进入永久降级
        """
        pass

    def get_retry_delay(self) -> float:
        """获取下一次重试延迟（指数退避）"""
        pass

    def start_reconnect_timer(self, reconnect_fn: Callable[[], bool]):
        """启动重连定时器

        Args:
            reconnect_fn: 重连函数，返回 True 表示成功
        """

        def _do_reconnect():
            pass
        pass

    def _cancel_retry_timer(self):
        """取消重连定时器"""
        pass

    def manual_reconnect(self, reconnect_fn: Callable[[], bool]) -> bool:
        """手动触发重连

        重置重试计数并尝试连接。
        """
        pass

    def reset(self):
        """重置状态"""
        pass

    def register_state_callback(self, callback: Callable[[ConnectionState, ConnectionState], None], description: str=''):
        """注册状态变更回调

        Args:
            callback: 回调函数，签名 (old_state, new_state)
            description: 回调描述（用于调试）
        """
        pass

    def _notify_state_change(self, old_state: ConnectionState, new_state: ConnectionState):
        """通知状态变更"""
        pass

    def get_fallback_data(self, data_type: str) -> Optional[Any]:
        """获取降级数据

        Args:
            data_type: 数据类型，如 "qubits.json", "experiments.json"

        Returns:
            数据内容，失败返回 None
        """
        pass

    def load_fallback_config(config_path: Optional[Path]=None) -> Dict[str, Any]:
        """加载降级配置

        Args:
            config_path: 配置文件路径，默认从 config/fallback_config.json 加载

        Returns:
            配置字典
        """
        pass

    def get_status_info(self) -> Dict[str, Any]:
        """获取状态信息"""
        pass
