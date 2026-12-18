# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""registry 副本管理 —— LABRADREGISTRY 指向与副本恢复。

红线（AGENTS.md + 实验约定）:
  - live registry 永远只读：本模块任何写操作只允许落在副本上
  - 切换 = 改本服务感知的 LABRADREGISTRY 建议 + 生成需要人工执行的说明；
    不直接改用户环境变量（服务无权决定后续所有 LabRAD 连接走向）
  - restore = 从 live 只读拷贝键值到副本（覆盖副本，需独立闸门）

状态语义:
  current_env: 当前进程/系统里 LABRADREGISTRY 实际指向（"" = 用厂商 live 默认）
  建议: 栈启动（stack_manager.start_labrad_manager）永远用副本，
        故 current_env 只影响手动 ipython/厂商 GUI 场景
"""
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Dict

class RegistryManager:

    def __init__(self, gw: Dict[str, Any]):
        pass

    def status(self) -> Dict[str, Any]:

        def _info(p):
            pass
        pass

    def _table_diff(self) -> Dict[str, Any]:

        def tables(p):
            pass
        pass

    def switch(self, target: str) -> Dict[str, Any]:
        """target: 'sandbox' | 'live' | 'restore'。"""
        pass

    def restore_to_sandbox(self) -> Dict[str, Any]:
        """从 live 只读拷贝 -> 覆盖副本。live 文件只被读，永不被写。"""
        pass
