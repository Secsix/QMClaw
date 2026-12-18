# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/hermes_service/server.py - Hermes 微服务（完整 CLI 功能）

提供 Hermes Agent 功能：
- 聊天对话
- 工具调用（包括 Terminal）
- SSE 流式输出
- 会话管理（SQLite 持久化）
- Approval 确认（WebSocket）
- 量子测控工具集成

安全措施：
- Terminal 工作目录限制在项目目录内
- 所有危险操作需要 Approval 确认
- 120 秒 Approval 超时
"""
import json
import logging
import os
import sys
import time
import threading
import traceback
from typing import Any, Dict, List, Optional
from pathlib import Path
from io import StringIO
from ..base import BaseService, ServiceConfig, run_service, _safe_print
from ..common import config
from .approval_ws import WebSocketApprovalManager, APPROVAL_TIMEOUT
from .quantum_toolset import QuantumMCPServer, create_quantum_toolset, setup_hermes_tools, QUANTUM_SERVICE_URL as HERMES_QUANTUM_SERVICE_URL
QUANTUM_TOOLSET_AVAILABLE = True
QUANTUM_TOOLSET_AVAILABLE = False
from . import memory as memory_module
from . import skills as skills_module
from . import cron as cron_module

def _log(msg: str):
    """安全日志输出"""
    pass

def _handle_tool_progress(emit_ws_event, *args, **kwargs):
    """处理工具进度回调 - 发送详细工具执行日志到前端

    Hermes 传递的参数:
    - "tool.started": event_type, function_name, preview, args
    - "tool.completed": event_type, function_name, None, None, duration=..., is_error=..., result=...
    """
    pass
IMAGE_DISPLAY_SYSTEM_PROMPT = 'IMPORTANT: Image Display Guidelines\n\nWhen returning image data in tool results, the frontend supports these JSON formats ONLY:\n\n1. BASE64 FORMAT (preferred):\n   {"success": true, "image": "data:image/png;base64,<base64_data>"}\n\n2. FILE URL FORMAT:\n   {"success": true, "image_url": "/plots/<filename>.png"}\n   or {"success": true, "plotUrl": "/plots/<filename>.png"}\n\n3. NESTED FORMAT:\n   {"success": true, "data": {"image": "data:image/png;base64,..."}}\n\nCRITICAL RULES:\n- Do NOT use Markdown image syntax like ![](url) or ![alt](url) in text\n- The frontend CANNOT parse images from Markdown or plain text\n- Images are ONLY extracted from tool result JSON fields: image, image_url, plotUrl, data.image\n- If returning a file path URL, ensure the file exists at that path\n- Always return images as part of the tool result JSON, NOT as Markdown in the response text\n'

def _find_qmclaw_root():
    """Search upward for QMClaw root directory.

    From: <repo>/server/services/hermes_service/server.py
    To:   <repo root>  (5 levels up)
    """
    pass
from dotenv import load_dotenv
HERMES_AVAILABLE = False
AIAgent = None
from run_agent import AIAgent as _AIAgent
HERMES_AVAILABLE = True

def _load_model_configs() -> List[Dict[str, Any]]:
    """Load model configurations from model_configs.json."""
    pass

def _get_model_api_key(provider: str) -> str:
    """Get API key for a provider from environment."""
    pass
import asyncio

class SessionManager:
    """Manages Hermes Agent sessions with full CLI features."""

    def __init__(self, ws_manager: WebSocketApprovalManager, hermes_config: dict):
        pass

    def get_or_create(self, session_id: str, model_config: Dict[str, Any], enabled_toolsets: List[str]=None, disabled_toolsets: List[str]=None) -> Any:
        """Get existing session or create new one with full CLI features."""

        async def approval_callback(command: str, description: str) -> str:
            """Approval callback - requests user confirmation via WebSocket."""
            pass

        async def clarify_callback(question: str, choices=None, multi_select=False) -> str:
            """Clarify callback - requests user clarification via WebSocket."""
            pass

        def emit_ws_event(event_type: str, data: Any):
            """Send event to WebSocket (同步版本，放入队列由单独线程处理)"""
            pass

        def _event_worker():
            pass
        pass

    def get_session(self, session_id: str) -> Optional[Any]:
        """Get a session by ID."""
        pass

    def remove(self, session_id: str):
        """Remove a session."""
        pass

class HermesService(BaseService):
    """Hermes Agent 微服务（完整 CLI 功能）

    提供完整的 Hermes Agent 功能，包括：
    - AI 对话
    - 工具调用（包括 Terminal）
    - SSE 流式输出
    - 会话管理（SQLite 持久化）
    - Approval 确认（WebSocket）
    - 量子测控工具（通过 HTTP 调用 quantum_service）
    """

    def __init__(self, port: int=3012):
        pass

    def after_start(self):
        """启动后钩子 - 启动 WebSocket 服务器"""
        pass

    def before_start(self):
        """启动前初始化"""
        pass

    def support_streaming(self) -> bool:
        """支持 SSE 流式响应"""
        pass

    def handle_stream_request(self, path: str, data: Dict[str, Any], write_fn):
        """处理 SSE 流式请求"""
        pass

    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理请求"""
        pass

    def _handle_chat_stream(self, data: Dict[str, Any], write_fn) -> None:
        """处理流式聊天请求（SSE）

        Args:
            data: 请求数据
            write_fn: SSE 写入回调函数 (sse_data: str) => None
        """
        pass

    def _handle_health(self) -> Dict[str, Any]:
        """健康检查"""
        pass

    def _resolve_model_config(self, model: Optional[str]) -> Optional[Dict[str, Any]]:
        """按模型标识符解析模型配置。

        与 agent 侧保持**同一套语义**：前端两个面板传的都是 model_configs.json 里的 `id`
        （agent 走 context.model_id → llm_service；hermes 走 model → 这里）。

        匹配优先级：id → modelId → name。
        原来的实现只匹配 modelId/name，而前端传的是 id，只能靠"id 恰好等于 modelId"侥幸命中。
        都匹配不到时退回第一个 enabled 的模型（与原行为一致）。
        """
        pass

    def _handle_models(self) -> Dict[str, Any]:
        """获取可用模型列表"""
        pass

    def _handle_quantum_tools(self, path: str, method: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理量子/分析/工作流工具请求"""
        pass

    def _handle_chat(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理聊天请求"""
        pass

    def _handle_list_sessions(self) -> Dict[str, Any]:
        """列出所有会话"""
        pass

    def _handle_get_session(self, session_id: str) -> Dict[str, Any]:
        """获取会话详情"""
        pass

    def _handle_get_session_messages(self, session_id: str) -> Dict[str, Any]:
        """获取会话消息"""
        pass

    def _handle_delete_session(self, session_id: str) -> Dict[str, Any]:
        """删除会话"""
        pass

    def _handle_memory(self, method: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取记忆状态"""
        pass

    def _handle_memory_add(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """添加记忆"""
        pass

    def _handle_memory_edit(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """编辑记忆"""
        pass

    def _handle_memory_delete(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """删除记忆"""
        pass

    def _handle_skills(self) -> Dict[str, Any]:
        """获取 Skills 列表"""
        pass

    def _handle_skill_get(self, name: str) -> Dict[str, Any]:
        """获取 Skill 内容"""
        pass

    def _handle_skill_toggle(self, name: str, enabled: bool) -> Dict[str, Any]:
        """启用/禁用 Skill"""
        pass

    def _handle_cron(self, method: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取或创建 Cron 任务"""
        pass

    def _handle_cron_pause(self, job_id: str) -> Dict[str, Any]:
        """暂停任务"""
        pass

    def _handle_cron_resume(self, job_id: str) -> Dict[str, Any]:
        """恢复任务"""
        pass

    def _handle_cron_run(self, job_id: str) -> Dict[str, Any]:
        """立即运行任务"""
        pass

def main():
    """主入口"""
    pass

async def _run_websocket_server(ws_manager: WebSocketApprovalManager, port: int=3013):
    """运行 WebSocket 服务器（用于 Approval）"""

    async def handler(websocket):
        pass
    pass

def _start_websocket_thread(ws_manager: WebSocketApprovalManager, port: int=3013):
    """在单独线程中启动 WebSocket 服务器"""

    def run_loop():
        pass
    pass
