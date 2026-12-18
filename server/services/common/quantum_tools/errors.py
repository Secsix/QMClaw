# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
统一错误码定义

定义所有量子测控工具使用的错误码。
"""
from enum import Enum
from typing import Any, Dict, Optional

class ErrorCode(str, Enum):
    """错误码枚举"""
    SUCCESS = 'SUCCESS'
    VALIDATION_ERROR = 'VALIDATION_ERROR'
    UNAUTHORIZED = 'UNAUTHORIZED'
    FORBIDDEN = 'FORBIDDEN'
    NOT_FOUND = 'NOT_FOUND'
    EXPERIMENT_NOT_FOUND = 'EXPERIMENT_NOT_FOUND'
    QUBIT_NOT_FOUND = 'QUBIT_NOT_FOUND'
    DATASET_NOT_FOUND = 'DATASET_NOT_FOUND'
    CONFLICT = 'CONFLICT'
    TIMEOUT = 'TIMEOUT'
    LABRAD_ERROR = 'LABRAD_ERROR'
    SERVICE_UNAVAILABLE = 'SERVICE_UNAVAILABLE'
    INTERNAL_ERROR = 'INTERNAL_ERROR'
    TOOL_ERROR = 'TOOL_ERROR'
    EXECUTION_ERROR = 'EXECUTION_ERROR'
    PARAM_VALIDATION_ERROR = 'PARAM_VALIDATION_ERROR'
    BUSY = 'BUSY'
    DEGRADED = 'DEGRADED'
    OFFLINE_MODE = 'OFFLINE_MODE'

class QMClawError(Exception):
    """量子测控工具异常基类"""

    def __init__(self, message: str, error_code: ErrorCode=ErrorCode.INTERNAL_ERROR, details: Optional[Dict[str, Any]]=None, hint: str=''):
        pass

    def to_dict(self) -> Dict[str, Any]:
        pass

    def to_result_dict(self) -> Dict[str, Any]:
        """转换为 ToolResult.to_dict() 格式"""
        pass

class ValidationError(QMClawError):
    """参数验证错误"""

    def __init__(self, message: str, details: Optional[Dict[str, Any]]=None, hint: str=''):
        pass

class NotFoundError(QMClawError):
    """资源不存在错误"""

    def __init__(self, message: str, resource_type: str='', details: Optional[Dict[str, Any]]=None):
        pass

class ExperimentNotFoundError(NotFoundError):
    """实验不存在错误"""

    def __init__(self, experiment_name: str, available: list=None):
        pass

class QubitNotFoundError(NotFoundError):
    """量子比特不存在错误"""

    def __init__(self, qubit_name: str, available: list=None):
        pass

class TimeoutError(QMClawError):
    """执行超时错误"""

    def __init__(self, message: str='Execution timed out', timeout: int=0):
        pass

class LabRADError(QMClawError):
    """LabRAD 错误"""

    def __init__(self, message: str, details: Optional[Dict[str, Any]]=None):
        pass

class ExecutionError(QMClawError):
    """代码执行错误"""

    def __init__(self, message: str, code: str='', details: Optional[Dict[str, Any]]=None):
        pass

def get_error_message(error_code: ErrorCode) -> str:
    """获取错误码对应的默认消息"""
    pass

def is_retryable(error_code: ErrorCode) -> bool:
    """判断错误是否可重试"""
    pass
