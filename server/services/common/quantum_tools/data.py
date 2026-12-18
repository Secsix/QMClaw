# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
数据查询工具

提供实验历史和数据查询相关的工具实现。
"""
from typing import Any, Callable, Dict, List, Optional
from .base import ParameterSchema, QuantumTool, ToolResult, ToolSchema
from .errors import ErrorCode, NotFoundError

class ListHistoryTool(QuantumTool):
    """查询实验历史工具"""

    def __init__(self, history_lister: Callable[[int, Optional[str]], List[Dict[str, Any]]]):
        """
        Args:
            history_lister: 历史列表获取函数，签名为 (last_n: int, type: str) -> List[Dict]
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

    def execute(self, last_n: int=20, type: str=None, **kwargs) -> ToolResult[List[Dict[str, Any]]]:
        """查询实验历史"""
        pass

class GetExperimentDataTool(QuantumTool):
    """获取实验数据工具"""

    def __init__(self, experiment_loader: Callable[[str], Optional[Dict[str, Any]]], array_lister: Callable[[str], List[str]]=None):
        """
        Args:
            experiment_loader: 实验数据加载函数，签名为 (id: str) -> Optional[Dict]
            array_lister: 数组列表获取函数，签名为 (id: str) -> List[str]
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

    def execute(self, experiment_id: str, **kwargs) -> ToolResult[Dict[str, Any]]:
        """获取实验数据"""
        pass

class GetArrayDataTool(QuantumTool):
    """获取数组数据工具"""

    def __init__(self, array_getter: Callable[[str, str, Optional[int], Optional[int]], Optional[List[float]]], array_lister: Callable[[str], List[str]]=None):
        """
        Args:
            array_getter: 数组数据获取函数，签名为 (exp_id: str, name: str, start: int, end: int) -> Optional[List]
            array_lister: 数组列表获取函数，签名为 (exp_id: str) -> List[str]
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

    def execute(self, experiment_id: str, array_name: str, slice_start: int=None, slice_end: int=None, **kwargs) -> ToolResult[Dict[str, Any]]:
        """获取数组数据"""
        pass

class GetStatsTool(QuantumTool):
    """获取统计数据工具"""

    def __init__(self, stats_getter: Callable[[str, str], Optional[Dict[str, float]]], array_lister: Callable[[str], List[str]]=None):
        """
        Args:
            stats_getter: 统计获取函数，签名为 (exp_id: str, name: str) -> Optional[Dict]
            array_lister: 数组列表获取函数，签名为 (exp_id: str) -> List[str]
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

    def execute(self, experiment_id: str, array_name: str, **kwargs) -> ToolResult[Dict[str, float]]:
        """获取统计数据"""
        pass

class ListArraysTool(QuantumTool):
    """列出实验数组工具"""

    def __init__(self, array_lister: Callable[[str], Optional[List[str]]]):
        """
        Args:
            array_lister: 数组列表获取函数，签名为 (exp_id: str) -> Optional[List[str]]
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

    def execute(self, experiment_id: str, **kwargs) -> ToolResult[List[str]]:
        """列出数组"""
        pass
