# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""语义工具：让智能体只说「跑哪个实验、拟合哪个数据集」。

背景（2026-11-26，服务边界收口）：以前暴露给智能体的是 `run_code(code)` ——
它把一段调用厂商库的 Python 代码直接送进测控服务执行。这条路绕过了三样东西：

1. **后端适配**：同一段代码只对 lqcs 成立，qiskit / 离线回放根本看不懂；
2. **参数校验**：代码里的参数名写错要到真机上才炸；
3. **可审计**：代码字符串无法描述「跑的是哪个实验、哪个 kind」。

所以工具面收敛成两个语义工具：

- `run_experiment(kind, qubit, params)` → `POST /experiments/run`
- `analyze_dataset(dataset_id, kind)` → `POST /fit`

`run_code` 仍然保留（排障用），但**默认不注册**，要显式打开
（`QMCLAW_EXPOSE_RUN_CODE=1`）。默认状态下智能体看不到它。
"""
from __future__ import annotations
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional
from .base import ParameterSchema, QuantumTool, ToolResult, ToolSchema
from .errors import ErrorCode
RUN_TIMEOUT = 900.0
FIT_TIMEOUT = 300.0

def expose_run_code() -> bool:
    """是否把 `run_code` 暴露给智能体（默认关闭）。

    只在排障时由人临时打开；打开后仍然是**同一条服务链路**（写闸门、审计照旧），
    只是允许直接下发代码。
    """
    pass

def _post_json(url: str, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """POST JSON 并返回解析后的 body；HTTP 错误也把 body 带回来（服务端有结构化错误）。"""
    pass

class SemanticRunExperimentTool(QuantumTool):
    """按 kind 跑一次实验（语义入口，三后端通用）。

    与旧的 `run_code` 的区别：这里说「iqraw / t1 / spectroscopy」，
    由测控服务决定该实验在哪个后端可用、该拼什么调用、参数名对不对。
    """

    def __init__(self, quantum_service_url: str='http://localhost:3003'):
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

    def execute(self, kind: str, qubit: str, params: Optional[Dict[str, Any]]=None, backend: str='auto', **kwargs: Any) -> ToolResult[Dict[str, Any]]:
        pass

class AnalyzeDatasetTool(QuantumTool):
    """按 kind 拟合一个数据集（语义入口，拟合口径在服务里）。"""

    def __init__(self, analysis_service_url: str='http://localhost:3004'):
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

    def execute(self, dataset_id: str, kind: Optional[str]=None, do_plot: bool=False, engine: str='scipy', **kwargs: Any) -> ToolResult[Dict[str, Any]]:
        pass
__all__ = ['AnalyzeDatasetTool', 'SemanticRunExperimentTool', 'expose_run_code', 'FIT_TIMEOUT', 'RUN_TIMEOUT']
