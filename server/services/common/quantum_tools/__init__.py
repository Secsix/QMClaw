# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
统一量子测控工具集

提供一致的量子测控工具定义、注册和执行接口，供 agent_service、qca_service、hermes_service 使用。

核心组件:
- ToolResult: 统一返回格式
- QuantumTool: 工具基类
- ToolRegistry: 工具注册中心
- 核心工具实现

使用示例:
    from common.quantum_tools import ToolRegistry, ToolResult

    registry = ToolRegistry.get_instance()
    tools = registry.get_definitions()
    result = registry.execute("run_experiment", {"code": "sq.iqraw()"})
"""
from .base import ToolResult, ToolSchema, ParameterSchema, ReturnSchema, QuantumTool
from .registry import ToolRegistry
from .errors import ErrorCode, QMClawError, ValidationError, NotFoundError, ExperimentNotFoundError, QubitNotFoundError, TimeoutError, LabRADError, ExecutionError
from .execution import RunExperimentTool, RunCodeTool, ListExperimentsTool, GetExperimentSchemaTool
from .semantic import AnalyzeDatasetTool, SemanticRunExperimentTool, expose_run_code
from .qubit import GetQubitsTool, GetQubitParamsTool, SetQubitParamsTool
from .data import ListHistoryTool, GetExperimentDataTool, GetArrayDataTool, GetStatsTool, ListArraysTool
__all__ = ['ToolResult', 'ToolSchema', 'ParameterSchema', 'ReturnSchema', 'QuantumTool', 'ToolRegistry', 'ErrorCode', 'QMClawError', 'ValidationError', 'NotFoundError', 'ExperimentNotFoundError', 'QubitNotFoundError', 'TimeoutError', 'LabRADError', 'ExecutionError', 'RunExperimentTool', 'RunCodeTool', 'ListExperimentsTool', 'GetExperimentSchemaTool', 'SemanticRunExperimentTool', 'AnalyzeDatasetTool', 'expose_run_code', 'GetQubitsTool', 'GetQubitParamsTool', 'SetQubitParamsTool', 'ListHistoryTool', 'GetExperimentDataTool', 'GetArrayDataTool', 'GetStatsTool', 'ListArraysTool']
