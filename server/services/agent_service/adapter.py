# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Agent Service 适配器

将现有的自定义 Tool 类适配到统一的 ToolRegistry。
通过 HTTP 调用 quantum_service 执行实验，实现与设备的解耦。
"""
import json
import os
import time
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Optional
from ..common.quantum_tools import AnalyzeDatasetTool, GetQubitParamsTool, GetQubitsTool, ListExperimentsTool, RunCodeTool, SemanticRunExperimentTool, ListHistoryTool, ToolRegistry, ToolResult, expose_run_code
QUANTUM_SERVICE_URL = 'http://localhost:3003'
ANALYSIS_SERVICE_URL = 'http://localhost:3004'
_EXPERIMENT_TEMPLATES: Dict[str, str] = {}
_EXPERIMENT_TEMPLATES_LOADED = False

def _load_experiment_templates() -> Dict[str, str]:
    """读取 config/experiment_configs.json 的 defaultCommand 模板（带缓存）

    返回 {experiment_key: "sq.t1({qubit}, do_plot=True)"}。
    这是该配置文件里的权威调用约定；配置 key 与真实函数名可能不同
    （例如 ramsey -> sq.ramsey_df），以模板为准可自动修正。
    读取失败时返回空 dict，由 build_experiment_code 回退。
    """
    pass
_EXPERIMENT_PLOT_COMMANDS: Dict[str, str] = {}
_EXPERIMENT_PLOT_COMMANDS_LOADED = False

def _load_experiment_plot_commands() -> Dict[str, str]:
    """读取 config/experiment_configs.json 的 defaultPlotCommand（带缓存）

    返回 {experiment_key: "qter.fitData({exp_num})"}。
    experiments 页画图用的就是这个字段，agent 要出"同款图"必须读同一份配置，
    否则两边各写一套版式、迟早漂移。
    """
    pass

def fetch_experiment_plot(dataset_id: str, experiment_name: str='', analysis_service_url: str=ANALYSIS_SERVICE_URL, quantum_service_url: str=QUANTUM_SERVICE_URL) -> Optional[str]:
    """向 analysis_service 取"experiments 页同款"的实验图。

    数据源切换（C6）：
    - data_source == "labrad"（已连真机）→ 走在线绘图端点 /plot 或 /plot/historical，
      避免"已连上真机、agent 却仍在展示离线/合成图"。
    - 其余（offline / fallback）→ 走 /plot/offline/v2，与 experiments 页逐字节同源。

    Args:
        dataset_id: 本次实验命中的离线数据集 id（离线链路）；在线链路可为空
        experiment_name: 实验 key，用于取 defaultPlotCommand

    Returns:
        Base64 data URL 或 /plots/*.png 路径；任何失败都返回 None。
    """
    pass

def _get_data_source(quantum_service_url: str=QUANTUM_SERVICE_URL) -> str:
    """查询 quantum_service 当前数据来源：labrad / offline / fallback。"""
    pass

def _fetch_online_plot(experiment_name: str, analysis_service_url: str) -> Optional[str]:
    """在线绘图：走 analysis_service 的在线端点，返回 /plots/*.png 路径。"""
    pass

def _http_call(url: str, data: dict=None, method: str='GET') -> dict:
    """发送 HTTP 请求到 quantum_service"""
    pass

def _poll_job(job_id: str, base_url: str=QUANTUM_SERVICE_URL, timeout_s: float=300.0, interval_s: float=1.0) -> dict:
    """轮询 `GET /jobs/{id}` 到终态，返回 job 的 result（阶段 16a 的兜底路径）。

    - 只读、不碰设备；异常/超时回结构化错误，绝不抛给上层；
    - 终态集合与 `dsl/backends/lqcs.py` 的 `submit_and_wait` 保持一致，
      避免同一套 job 在两处被判成不同状态。
    """
    pass

def _analysis_service_url() -> str:
    """analysis_service 地址（语义拟合工具用）：允许用环境变量覆盖默认 :3004。"""
    pass

def setup_agent_tools(registry: ToolRegistry, quantum_service_url: str=QUANTUM_SERVICE_URL) -> ToolRegistry:
    """设置 agent_service 的工具到注册中心

    通过 HTTP 调用 quantum_service 执行实验，实现与设备的解耦。

    Args:
        registry: 工具注册中心实例
        quantum_service_url: quantum_service 地址

    Returns:
        注册了工具的 ToolRegistry 实例
    """

    def is_connected() -> bool:
        """检查 quantum_service 是否可用"""
        pass

    def actuation_flags() -> Dict[str, bool]:
        """读与 quantum_service 同一份写闸门配置"""
        pass

    def is_offline() -> bool:
        """quantum_service 当前是否处于离线模式。

        离线豁免口径与 quantum_service/server.py 的 `if self._is_offline_mode:
        return self._execute_offline_simulation(...)` 对齐：离线模拟不碰硬件、
        不受写闸门限制；真机在线仍严格受闸门约束。

        仅在写闸门关闭、且 agent 侧工具即将拒绝时才会被调用（开销可忽略）。
        任何查询失败都视为「非离线」，即退回改动前的严格闸门行为。
        """
        pass

    def get_qubits() -> List[Dict[str, Any]]:
        """获取量子比特列表"""
        pass

    def get_qubit_params(name: str) -> Optional[Dict[str, Any]]:
        """获取量子比特参数"""
        pass

    def list_experiments() -> List[Dict[str, str]]:
        """列出实验"""
        pass

    def execute_code(code: str) -> Dict[str, Any]:
        """执行代码。

        阶段 16a 起 `/execute` 默认改成异步（提交即回 job_id），但 agent 这条链路是
        "调一次拿结果"的交互路径，所以**显式**带 `wait=True` 保持旧契约；
        万一上游仍回了 `queued`（例如中间层又塞了 async），这里自己轮询到底，
        绝不把 job_id 当结果丢给 agent。
        """
        pass

    def build_experiment_code(name: str, target: str, params: Dict[str, Any]) -> str:
        """按 config/experiment_configs.json 的 defaultCommand 模板生成实验代码。

        模板形如 "sq.t1({qubit})"，是该配置文件里的权威调用约定。
        旧实现生成的是 "sq.t1(target='<QUBIT_ID>')"，有两个问题：
          1. qubit 传成了关键字参数，而离线模拟器的解析正则期望**位置参数**，
             会把 "target='<QUBIT_ID>'" 整串当成 qubit 名
          2. 函数名硬拼 "sq.<name>"，对 ramsey 是错的（模板里是 sq.ramsey_df）

        注意：服务端下发的命令**不带 do_plot**。微服务跑在无显示环境里，
        do_plot=True 会在工作线程拉起 GUI 把服务卡死（2026-11-03 iqraw 实测），
        画图统一由 analysis_service 的 /plot 负责。
        """
        pass

    def list_history(last_n: int, type: str=None) -> List[Dict[str, Any]]:
        """查询实验历史"""
        pass
    pass

class AgentServiceAdapter:
    """Agent Service 适配器

    将 agent_service 工具适配到统一的 ToolRegistry。
    通过 HTTP 调用 quantum_service。
    """

    def __init__(self, quantum_service_url: str=QUANTUM_SERVICE_URL):
        """
        Args:
            quantum_service_url: quantum_service 地址
        """
        pass

    def _setup_tools(self):
        """设置工具"""
        pass

    def set_quantum_service_url(self, url: str):
        """设置 quantum_service 地址"""
        pass

    def execute_tool(self, name: str, args: Dict[str, Any]) -> ToolResult:
        """执行工具"""
        pass

    def get_tools(self) -> List[Dict[str, Any]]:
        """获取工具定义列表"""
        pass

    def get_registry(self) -> ToolRegistry:
        """获取注册中心"""
        pass
