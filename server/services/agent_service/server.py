# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/agent_service/server.py - Agent 服务

提供量子智能体功能：
- QuantumAgent - 量子实验执行智能体
- ReAct 推理引擎
- 工具注册和管理
- 统一量子测控工具集成
"""
import json
import time
import threading
import sys
import traceback
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
from ..base import BaseService, ServiceConfig, run_service, _safe_print
from ..common import setup_logging, config
from ..common.config import load_system_config
from ..common import memory_store
from ..common import reflection_engine
from ..common.quantum_tools import ToolRegistry, ToolResult
from .adapter import AgentServiceAdapter, setup_agent_tools, fetch_experiment_plot

def _log(msg: str):
    """安全日志输出"""
    pass
WORKING_MEMORY_DEFAULTS: Dict[str, int] = {'window_size': 10, 'summary_threshold': 20, 'session_ttl': 86400}

def _positive_int(value: Any, default: int) -> int:
    """配置值收敛成正整数；bool / 非数字 / <=0 一律回退默认值。"""
    pass

def load_memory_config(raw: Optional[Dict[str, Any]]=None) -> Dict[str, int]:
    """读取工作记忆配置。

    raw 为 None 时读 config/system.json；显式传入 dict 时只用它（便于测试与复用）。
    任何异常都收敛成默认值，不向上抛。
    """
    pass

class TaskStatus(Enum):
    """任务状态"""
    PENDING = 'pending'
    RUNNING = 'running'
    COMPLETED = 'completed'
    FAILED = 'failed'

@dataclass
class AgentMessage:
    """智能体消息"""
    role: str
    content: str

@dataclass
class AgentTask:
    """智能体任务"""
    task_id: str
    message: str
    mode: str = 'react'
    model: str = 'deepseek-flash'
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    completed_at: Optional[float] = None

class Tool:
    """工具基类"""
    name: str = ''
    description: str = ''

    def execute(self, **kwargs) -> Dict[str, Any]:
        pass

class QuantumExperimentTool(Tool):
    """量子实验工具"""

    def __init__(self, executor):
        pass

    def execute(self, code: str, qubit: Optional[str]=None, **kwargs) -> Dict[str, Any]:
        """执行量子实验"""
        pass

class GetQubitsTool(Tool):
    """获取量子比特工具"""

    def __init__(self, qubit_getter):
        pass

    def execute(self, **kwargs) -> Dict[str, Any]:
        """获取量子比特列表"""
        pass

class ListExperimentsTool(Tool):
    """列出实验工具"""

    def __init__(self, experiment_lister):
        pass

    def execute(self, filter: Optional[str]=None, **kwargs) -> Dict[str, Any]:
        """列出实验"""
        pass

class AgentService(BaseService):
    """Agent 服务

    核心功能:
    - QuantumAgent - 量子实验执行智能体
    - ReAct 推理引擎
    - 工具注册和管理
    - 统一量子测控工具（通过 adapter 集成）
    """

    def __init__(self, port: int=3005):
        pass

    def register_tool(self, tool: Tool):
        """注册工具"""
        pass

    def _call_llm(self, messages: List[Dict], model: str='deepseek-flash', temperature: float=0.7, tools: Optional[List[Dict[str, Any]]]=None) -> Dict[str, Any]:
        """调用 LLM 服务

        tools 非空时走原生 function calling；llm_service 会把响应里的 tool_calls
        归一化成 [{id, name, arguments(dict)}] 并附带 assistant_message 供回灌。
        """
        pass

    @staticmethod
    def _compact_for_llm(payload: Dict[str, Any]) -> Dict[str, Any]:
        """压缩工具结果再喂给 LLM：曲线数组只留点数，避免白烧 token"""
        pass

    @staticmethod
    def _summarize_tool_result(payload: Dict[str, Any]) -> str:
        """生成给人看的工具结果摘要（写入 steps[].observation）"""
        pass
    _METRIC_DISPLAY = {'t1': ('T1 (µs)', 1000000.0), 't2': ('T2 (µs)', 1000000.0), 'peak_freq': ('峰值频率 (GHz)', 1e-09), 'peak_value': ('峰值幅度', 1.0), 'gate_fidelity': ('门保真度', 1.0), 'average_fidelity': ('平均保真度', 1.0), 'swap_fidelity': ('SWAP 保真度', 1.0), 'error_per_cycle': ('单周期误差', 1.0), 'separation': ('IQ 分离度', 1.0), 'pi_amplitude': ('π 脉冲幅度', 1.0), 'optimal_drag': ('最优 DRAG', 1.0)}

    @staticmethod
    def _finalize_response(result: Dict[str, Any]) -> str:
        """组装最终回复文本。

        合成数据时**强制**补一条提示，而不是依赖模型自觉说明 ——
        这是给用户看的关键免责信息。
        """
        pass

    @classmethod
    def _to_display_results(cls, metrics: Dict[str, Any]) -> Dict[str, float]:
        """把工具返回的 metrics 换算成前端可直接显示的量"""
        pass

    def _wm_session_id(self, task: AgentTask) -> str:
        """会话键：与 _record_episode 保持一致，context.session_id 优先，退回 task_id。"""
        pass

    def _wm_evict_stale(self, session_id: str) -> None:
        """TTL 惰性淘汰：只在该会话被访问时检查，顺带清掉其它已过期的会话。

        不启后台线程：淘汰完全由访问触发，避免会话表在长跑进程里无限增长。
        """
        pass

    def _wm_get_turns(self, session_id: str) -> List[Dict[str, str]]:
        """取该会话的历史轮次（副本）；过期的会话先被惰性淘汰。"""
        pass

    @staticmethod
    def _wm_round_text(round_turns: List[Dict[str, str]]) -> str:
        """一轮压成一行：user → assistant，换行拍平，最多 120 字符。"""
        pass

    def _wm_history_messages(self, session_id: str) -> List[Dict[str, str]]:
        """把历史轮次转成可注入 messages 的片段。

        窗口规则：保留第 1 轮 + 最近 window_size 轮；中间部分折叠成**一条**
        role=system 的压缩消息（纯截断，不调 LLM）。
        """
        pass

    def _wm_append_turn(self, session_id: str, user_content: str, assistant_content: str) -> None:
        """一轮成功结束后追加 user/assistant 两条并刷新 updated_at。"""
        pass

    def _react_reason(self, task: AgentTask) -> Dict[str, Any]:
        """ReAct 推理循环（原生 function calling 版本）

        旧实现依赖文本 "Action: tool(args)" 协议 + eval 解析参数，但 system prompt
        从未教会模型这个格式 —— 模型只会吐它原生的 tool-call 标记，解析不到就被当成
        最终答案返回，导致工具从不执行。现改为把 registry 里的 OpenAI 工具定义直接
        交给模型，用响应中的 tool_calls 驱动循环。
        """

        def _final(success: bool, **extra) -> Dict[str, Any]:
            pass
        pass

    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理 Agent 请求"""
        pass

    def _handle_api_v1(self, path: str, method: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理 API v1 请求"""
        pass

    def _handle_health(self) -> Dict[str, Any]:
        """健康检查"""
        pass

    def _handle_chat(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理聊天请求"""
        pass

    def _handle_chat_stream(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理流式聊天（简单版本，实际使用 SSE）"""

        def run_task():
            pass
        pass

    def _handle_tasks(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        """获取任务列表"""
        pass

    def _handle_task_status(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取任务状态"""
        pass

    def _handle_tools(self) -> Dict[str, Any]:
        """获取工具列表"""
        pass

    @staticmethod
    def _q(query: Dict[str, List[str]], key: str, default=None):
        """从 query dict（值为 list）里取单个值"""
        pass

    def _handle_memory(self, path: str, method: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理 /memory/* 请求"""
        pass

    @staticmethod
    def _extract_dataset_id(steps: List[Dict[str, Any]]) -> Optional[str]:
        """从本轮 steps 里尽力捞出离线数据集 id（找不到返回 None，绝不抛异常）。

        steps 目前是 {tool, input, observation}，其中 observation 是给人看的字符串
        摘要，所以多数轮次捞不到 —— 返回 None 是正常结果，不视为错误。
        将来若把 metadata（dict）或 dict 形态的 observation / result 记进 steps，
        这里无需改动即可取到。
        """
        pass
    _EXEC_TOOL_HINTS = ('run_experiment', 'run_code', 'execute')
    _EXEC_SUCCESS_HINTS = ('status=success', 'offline_simulated')
    _EXEC_BLOCKED_HINTS = ('只读联调', 'FORBIDDEN', 'read_only')

    @classmethod
    def _experiment_outcome(cls, steps: Any, charts: Any) -> Tuple[bool, Optional[str]]:
        """本轮实验到底有没有真的执行 —— 只补口径字段，不动 status 语义。

        返回 (executed, blocked_reason)：

        * 本轮没有实验/执行类步骤（tool 名不含 run_experiment/run_code/execute）
          -> ``(False, None)`` —— 压根没尝试，不算被拦
        * 有实验类步骤 + 命中放行迹象（observation 含 ``status=success`` /
          ``offline_simulated``，或 charts 非空）-> ``(True, None)``
        * 有实验类步骤 + 命中被拦迹象（observation 含 ``只读联调`` /
          ``FORBIDDEN`` / ``read_only``）-> ``(False, "FORBIDDEN")``
        * 有尝试但判不出成功也判不出被拦 -> ``(False, "UNKNOWN")``

        判定顺序照上面四条：放行迹象优先于被拦迹象（两者同时命中时按"执行过"算，
        因为 charts 非空只可能是真跑出了图）。blocked_reason 为 None 的两种含义
        由 executed 区分：``(False, None)`` = 没尝试，``(True, None)`` = 跑成了。

        动机：写闸门关闭时 agent 侧的 run_experiment/run_code 在调用服务前就被
        拒掉，而该轮 status 仍是 success（agent 轮次确实成功结束了），metrics 里
        又只有 iterations/duration_ms —— 用户会看到"实验成功"却没有图。这里把
        "有没有真执行"单独记成一个字段，status 的取值逻辑一字未改。

        纯函数 + 全程兜底：steps / charts / observation 是脏数据时不抛异常，
        一律按"判不出"处理（返回 UNKNOWN，不影响已落盘的主干字段）。
        """
        pass

    def _record_episode(self, task: 'AgentTask', result: Dict[str, Any]) -> Optional[str]:
        """把一轮对话写入记忆。

        一轮 = 一次 /chat 调用。ReAct 的每次迭代存进该 episode 的 steps。
        写盘失败绝不能影响对话返回，所以整体 try/except 包住。
        """
        pass

    def get_health(self) -> Dict[str, Any]:
        """获取健康状态"""
        pass

def main():
    """主入口"""
    pass
