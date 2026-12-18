# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
实验执行工具

提供实验执行相关的量子工具实现。
"""
import json
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from .base import ExperimentResult, ParameterSchema, QuantumTool, ToolResult, ToolSchema
from .errors import ErrorCode, ExperimentNotFoundError, ExecutionError, LabRADError, QMClawError, TimeoutError

class RunCodeTool(QuantumTool):
    """直接执行代码工具

    直接执行 Python 代码字符串，调用 LabRAD 实验函数。
    """

    def __init__(self, executor: Callable[[str], Dict[str, Any]], is_connected: Callable[[], bool]=None, actuation_flags: Callable[[], Dict[str, bool]]=None, is_offline: Optional[Callable[[], bool]]=None):
        """
        Args:
            executor: 代码执行函数，签名为 (code: str) -> Dict[str, Any]
            is_connected: 连接检查函数，签名为 () -> bool
            actuation_flags: 写闸门查询，签名为 () -> {"allow_execute": bool, ...}
            is_offline: 离线模式查询，签名为 () -> bool。默认 False（按在线处理），
                即不传该参数时写闸门行为与改动前完全一致。
        """
        pass

    @property
    def name(self) -> str:
        pass

    @property
    def description(self) -> str:
        pass

    @property
    def schema(self) -> ToolSchema:
        pass

    def execute(self, code: str, timeout: int=300, **kwargs) -> ToolResult[Dict[str, Any]]:
        """执行代码"""
        pass

class RunExperimentTool(QuantumTool):
    """执行命名实验工具

    通过实验名称和参数执行预定义的量子实验。
    """

    def __init__(self, code_builder: Callable[[str, Dict[str, Any]], str], executor: Callable[[str], Dict[str, Any]], schema_getter: Callable[[str], Optional[Dict[str, Any]]]=None, is_connected: Callable[[], bool]=None, actuation_flags: Callable[[], Dict[str, bool]]=None, is_offline: Optional[Callable[[], bool]]=None):
        """
        Args:
            code_builder: 代码构建函数，签名为 (name: str, params: Dict) -> str
            executor: 代码执行函数，签名为 (code: str) -> Dict[str, Any]
            schema_getter: 实验 schema 获取函数，签名为 (name: str) -> Optional[Dict]
            is_connected: 连接检查函数，签名为 () -> bool
            actuation_flags: 写闸门查询，签名为 () -> {"allow_execute": bool, ...}
            is_offline: 离线模式查询，签名为 () -> bool。默认 False（按在线处理），
                即不传该参数时写闸门行为与改动前完全一致。
        """
        pass

    @property
    def name(self) -> str:
        pass

    @property
    def description(self) -> str:
        pass

    @property
    def schema(self) -> ToolSchema:
        pass

    def execute(self, experiment_name: str, params: Dict[str, Any]=None, target: str=None, notes: str='', timeout: int=300, **kwargs) -> ToolResult[Dict[str, Any]]:
        """执行实验"""
        pass

class ListExperimentsTool(QuantumTool):
    """列出实验工具"""

    def __init__(self, lister: Callable[[], List[Dict[str, str]]]):
        """
        Args:
            lister: 实验列表获取函数，签名为 () -> List[Dict]
        """
        pass

    @property
    def name(self) -> str:
        pass

    @property
    def description(self) -> str:
        pass

    @property
    def schema(self) -> ToolSchema:
        pass

    def execute(self, filter: str=None, **kwargs) -> ToolResult[List[Dict[str, Any]]]:
        """列出实验"""
        pass

class GetExperimentSchemaTool(QuantumTool):
    """获取实验 Schema 工具"""

    def __init__(self, schema_getter: Callable[[str], Optional[Dict[str, Any]]], experiment_lister: Callable[[], List[Dict[str, str]]]=None):
        """
        Args:
            schema_getter: schema 获取函数，签名为 (name: str) -> Optional[Dict]
            experiment_lister: 实验列表获取函数，签名为 () -> List[Dict]
        """
        pass

    @property
    def name(self) -> str:
        pass

    @property
    def description(self) -> str:
        pass

    @property
    def schema(self) -> ToolSchema:
        pass

    def execute(self, experiment_name: str, **kwargs) -> ToolResult[Dict[str, Any]]:
        """获取实验 schema"""
        pass
