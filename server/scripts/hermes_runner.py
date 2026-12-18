# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Hermes Agent Runner - Integration module for QMClaw.

This module provides the interface between the QMClaw backend and Hermes-Agent AIAgent.
It wraps AIAgent with QMClaw-specific quantum control tools.

Usage:
    from hermes_runner import HermesRunner
    runner = HermesRunner(model="anthropic/claude-sonnet-4.6", base_url="...")
    result = await runner.run("Run a qubit calibration")
"""
import os
import sys
import json
import asyncio
import logging
import threading
import traceback
import urllib.request
import urllib.error
from typing import Dict, Any, List, Optional, Callable
from datetime import datetime
from io import StringIO

def _find_qmclaw_root(start_dir: str) -> str:
    """Search upward for QMClaw root (contains vendor/hermes-agent)."""
    pass
_READ_ONLY_SQ_PREFIXES = ('sq.get_', 'sq.read_', 'sq.query_', 'sq.list_', 'sq.status', 'sq.measure', 'sq.getqubits')

def _is_read_only_sq_function(full_name: str) -> bool:
    """返回 True 仅当该函数确认为只读（无写参数副作用）。"""
    pass

def _post_json(url: str, payload: Dict[str, Any], timeout: float=30.0) -> Dict[str, Any]:
    """Minimal JSON POST client (stdlib only) for the留痕 registry write endpoint."""
    pass

def load_model_configs() -> List[Dict[str, Any]]:
    """Load model configurations from model_configs.json."""
    pass

def get_model_config(model_id: str=None, model_name: str=None) -> Optional[Dict[str, Any]]:
    """Get model config by id or name."""
    pass

def get_all_enabled_models() -> List[Dict[str, Any]]:
    """Get all enabled models from config."""
    pass

def get_model_api_key(provider: str) -> str:
    """Get API key for a provider."""
    pass
from dotenv import load_dotenv
import run_agent
from model_tools import get_tool_definitions, handle_function_call
from toolsets import get_all_toolsets, get_toolset_info
HERMES_AVAILABLE = True
HERMES_AVAILABLE = False
import traceback

class QMClawMemoryProvider:
    """Session-isolated memory provider for QMClaw quantum experiments.

    This provider stores conversation history per session_id and provides
    context recall for relevant quantum control tasks.
    """
    pre_compress_checkpoint_api_version = 2

    def __init__(self):
        pass

    @property
    def name(self) -> str:
        pass

    def is_available(self) -> bool:
        """Always available since we manage our own storage."""
        pass

    def initialize(self, session_id: str, **kwargs) -> None:
        """Initialize memory provider for a session."""
        pass

    def _load_session(self) -> None:
        """Load memory from disk for this session."""
        pass

    def _save_session(self) -> None:
        """Save memory to disk for this session."""
        pass

    def unavailable_reason(self) -> str:
        pass

    def system_prompt_block(self) -> str:
        """System prompt for quantum control context."""
        pass

    def prefetch(self, query: str, *, session_id: str='') -> str:
        """Return relevant context from conversation history."""
        pass

    def queue_prefetch(self, query: str, *, session_id: str='') -> None:
        """Queue background recall (no-op for in-memory storage)."""
        pass

    def recall_status(self):
        """Return recall status for indicator."""
        pass

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str='', messages: Optional[List[Dict[str, Any]]]=None) -> None:
        """Persist a completed turn."""
        pass

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        """Return tool schemas for quantum control functions."""
        pass

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        """Handle memory-related tool calls."""
        pass

    def shutdown(self) -> None:
        """Clean shutdown - save any pending memory."""
        pass

    def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
        """Called at turn start."""
        pass

    def on_session_end(self, messages: List[Dict[str, Any]]) -> None:
        """Called at session end."""
        pass

    def on_session_switch(self, new_session_id: str, *, parent_session_id: str='', reset: bool=False, rewound: bool=False, **kwargs) -> None:
        """Handle session switch."""
        pass

    def on_pre_compress(self, messages: List[Dict[str, Any]]) -> str:
        """Extract insights before compression."""
        pass

    def on_delegation(self, task: str, result: str, *, child_session_id: str='', **kwargs) -> None:
        """Handle delegation observation."""
        pass

    def get_config_schema(self) -> List[Dict[str, Any]]:
        """Return configuration schema."""
        pass

    def save_config(self, values: Dict[str, Any], hermes_home: str) -> None:
        """Save configuration."""
        pass

    def on_memory_write(self, action: str, target: str, content: str, metadata: Optional[Dict[str, Any]]=None) -> None:
        """Handle memory write event."""
        pass

    def backup_paths(self) -> List[str]:
        """Return backup paths outside hermes_home."""
        pass

class QMClawToolWrapper:
    """Wrapper to expose QMClaw quantum control functions as Hermes tools."""

    def __init__(self):
        pass

    def initialize(self):
        """Initialize QMClaw backend connection."""
        pass

    def execute_sq_function(self, fn_name: str, qubit_name: str, **params) -> Dict[str, Any]:
        """Execute a sq.* function with a compliance split.

        只读函数（get_*/read_*/measure* 等）保留本地直调；**任何写参数函数禁止
        直调厂商 sq.**，统一改走 POST :3003/qubit/registry/write（六闸 + 审计）。
        写路径返回端点原始结果（applied/rejected/changes），由调用方/上层解释。
        """
        pass

class HermesRunner:
    """Runner for Hermes-Agent AIAgent with QMClaw quantum control tools."""

    def __init__(self, base_url: str=None, api_key: str=None, model: str=None, session_id: str=None, enabled_toolsets: List[str]=None, disabled_toolsets: List[str]=None, skip_memory: bool=False, skip_background_review: bool=True, **kwargs):
        """Initialize Hermes runner.

        Args:
            base_url: API endpoint URL (from model config if not provided)
            api_key: API key (from model config/provider env if not provided)
            model: Model name or id (from model_configs.json if not provided)
            session_id: Unique session identifier
            enabled_toolsets: List of toolsets to enable
            disabled_toolsets: List of toolsets to disable
            skip_memory: Skip memory provider initialization
            skip_background_review: Skip background skill/memory review
        """
        pass

    def _init_agent(self):
        """Initialize the AIAgent instance."""
        pass

    def initialize_backend(self) -> bool:
        """Initialize QMClaw backend connection for quantum tools."""
        pass

    @property
    def agent(self):
        """Get the AIAgent instance (lazy initialization)."""
        pass

    def run_sync(self, message: str, context: Dict[str, Any]=None) -> Dict[str, Any]:
        """Run a synchronous conversation.

        Args:
            message: User message
            context: Optional context dict

        Returns:
            Dict with keys: completed, final_response, messages, etc.
        """
        pass

    async def run_async(self, message: str, context: Dict[str, Any]=None) -> Dict[str, Any]:
        """Run an async conversation.

        Args:
            message: User message
            context: Optional context dict

        Returns:
            Dict with keys: completed, final_response, messages, etc.
        """
        pass

    def run_with_streaming(self, message: str, on_thinking: Callable[[str], None]=None, on_tool_call: Callable[[str, Dict], None]=None, on_response: Callable[[str], None]=None) -> Dict[str, Any]:
        """Run conversation with streaming callbacks.

        Args:
            message: User message
            on_thinking: Called with thinking/reasoning content
            on_tool_call: Called with (tool_name, args) for each tool call
            on_response: Called with response chunks

        Returns:
            Dict with final result
        """
        pass

    def close(self):
        """Clean up resources."""
        pass

def _run_hermes_chat(message: str, model: str=None, base_url: str=None, enabled_toolsets: List[str]=None, session_id: str=None) -> Dict[str, Any]:
    """Handle hermes_chat backend action.

    This is called from the backend worker thread.
    """
    pass

def _run_hermes_chat_stream(cid: str, message: str, model: str=None, base_url: str=None, session_id: str=None) -> Dict[str, Any]:
    """Handle streaming hermes_chat backend action.

    This emits SSE events to stdout for real-time streaming to frontend.
    """

    def emit(event_type: str, data: Any):
        """Emit SSE event with CID prefix for Express routing.

        Format: "SSE: {cid} | event: {type}
data: {json}

"
        The "|" separates CID from SSE body for Express parsing.
        """
        pass

    def on_thinking(content: str):
        pass

    def on_tool_call(tool_name: str, args: Dict):
        pass

    def on_response(content: str):
        pass
    pass
