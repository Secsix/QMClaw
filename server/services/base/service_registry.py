# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/base/service_registry.py - 服务注册表

管理所有服务的配置和状态，支持服务发现。
"""
import json
import os
from pathlib import Path
from typing import Dict, Optional

class ServiceRegistry:
    """服务注册表

    管理服务配置，支持从配置文件加载。
    """
    _instance = None
    _lock = False

    def __new__(cls):
        pass

    def __init__(self):
        pass

    def load_config(self, config_path: Optional[str]=None) -> bool:
        """从配置文件加载服务配置

        Args:
            config_path: 配置文件路径，默认使用 config/services.json

        Returns:
            是否加载成功
        """
        pass

    def register(self, name: str, host: str, port: int, health_path: str='/health', enabled: bool=True):
        """注册服务

        Args:
            name: 服务名称
            host: 服务主机
            port: 服务端口
            health_path: 健康检查路径
            enabled: 是否启用
        """
        pass

    def unregister(self, name: str):
        """注销服务"""
        pass

    def get(self, name: str) -> Optional[Dict]:
        """获取服务配置"""
        pass

    def list_services(self, enabled_only: bool=True) -> Dict[str, Dict]:
        """列出所有服务"""
        pass

    def get_url(self, name: str) -> Optional[str]:
        """获取服务 URL"""
        pass

    def save_config(self):
        """保存配置到文件"""
        pass

    @classmethod
    def get_instance(cls) -> 'ServiceRegistry':
        """获取单例实例"""
        pass
