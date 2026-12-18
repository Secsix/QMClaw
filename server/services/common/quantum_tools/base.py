# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
量子工具基类和统一返回格式

提供统一的数据结构和抽象基类，用于定义量子测控工具。
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Generic, List, Optional, TypeVar

@dataclass
class ParameterSchema:
    """参数 schema 定义"""
    name: str
    type: str
    description: str = ''
    required: bool = False
    default: Any = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    enum: Optional[List[Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为 OpenAI function calling 格式"""
        pass

@dataclass
class ReturnSchema:
    """返回 schema 定义"""
    type: str = 'object'
    description: str = ''

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class ToolSchema:
    """工具 schema 定义"""
    name: str
    description: str

    def to_openai_schema(self) -> Dict[str, Any]:
        """转换为 OpenAI function calling schema 格式"""
        pass

@dataclass
class ToolResult(Generic[T]):
    """统一返回格式

    所有量子测控工具的返回值都使用此格式。

    Attributes:
        success: 操作是否成功
        data: 返回数据（成功时）
        error: 错误信息（失败时）
        error_code: 错误码
        metadata: 元数据（如执行时间、数据源等）
    """
    success: bool
    data: Optional[T] = None
    error: Optional[str] = None
    error_code: Optional[str] = None

    @classmethod
    def ok(cls, data: T, **metadata) -> 'ToolResult[T]':
        """创建成功结果"""
        pass

    @classmethod
    def err(cls, error: str, error_code: str='INTERNAL_ERROR', **metadata) -> 'ToolResult':
        """创建错误结果"""
        pass

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        pass

    def to_api_response(self, request_id: str='') -> Dict[str, Any]:
        """转换为 API 响应格式（包含 request_id 和 timestamp）"""
        pass

class QuantumTool(ABC, Generic[T]):
    """量子工具基类

    所有量子测控工具必须继承此类并实现：
    - name: 工具名称
    - description: 工具描述
    - schema: 工具参数 schema
    - execute: 工具执行逻辑
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名称"""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述（用于 LLM 理解工具用途）"""
        pass

    @property
    def schema(self) -> ToolSchema:
        """工具参数 schema"""
        pass

    @abstractmethod
    def execute(self, **kwargs) -> ToolResult[T]:
        """执行工具

        Args:
            **kwargs: 工具参数

        Returns:
            ToolResult: 执行结果
        """
        pass

    def get_openai_definition(self) -> Dict[str, Any]:
        """获取 OpenAI function calling 格式的工具定义"""
        pass

@dataclass
class ExperimentResult:
    """实验结果数据结构"""
    id: str
    experiment_name: str
    status: str
    started_at: str = ''
    completed_at: str = ''
    target: Optional[str] = None
    error: Optional[str] = None
    notes: str = ''
    dataset_id: Optional[str] = None
    source_data: Optional[str] = None
    synthetic: bool = False

    def to_dict(self) -> Dict[str, Any]:
        pass

@dataclass
class QubitInfo:
    """量子比特信息"""
    name: str
    qubit_type: str = ''
    available: bool = True

    def to_dict(self) -> Dict[str, Any]:
        pass
