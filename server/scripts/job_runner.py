# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Job Runner Server - Persistent subprocess with pre-initialized backend.

Architecture:
  1. Start up, initialize LabRAD/backend once (20s)
  2. Enter event loop — read Base64-encoded code from stdin
  3. Execute code, write JSON result to stdout
  4. Repeat step 2-3 (no re-init needed)

Cancellation: poll a CANCEL_FILE every 0.5s during execution.

Usage:
  echo "<base64-code>" | python job_runner.py <job_id>
  # Or for persistent mode (no re-init):
  python job_runner.py --interactive
"""
import os
import sys
import json
import subprocess
from typing import Dict, Any, Optional, List
import base64
import time
import signal
import traceback
import tempfile
import urllib.parse
import threading
import atexit
from io import StringIO

class ServiceManager:
    """自动管理微服务的启动和停止"""
    SERVICES = {'llm': {'port': 3006, 'script': 'services/llm_service/server.py', 'description': 'LLM Service'}, 'quantum': {'port': 3003, 'script': 'services/quantum_service/server.py', 'description': 'Quantum Service'}, 'analysis': {'port': 3004, 'script': 'services/analysis_service/server.py', 'description': 'Analysis Service'}, 'agent': {'port': 3005, 'script': 'services/agent_service/server.py', 'description': 'Agent Service'}, 'image': {'port': 3007, 'script': 'services/image_service/server.py', 'description': 'Image Service'}, 'workflow': {'port': 3008, 'script': 'services/workflow_service/server.py', 'description': 'Workflow Service'}, 'task_queue': {'port': 3009, 'script': 'services/task_queue/server.py', 'description': 'Task Queue Service'}}

    def __init__(self):
        pass

    def _check_port_available(self, port: int) -> bool:
        """检查端口是否可用"""
        pass

    def _wait_for_service(self, name: str, port: int, timeout: int=30) -> bool:
        """等待服务就绪"""
        pass

    def start_all(self, services: Optional[List[str]]=None, timeout: int=30) -> bool:
        """启动所有或指定的服务"""
        pass

    def stop_all(self):
        """停止所有服务"""
        pass
_service_manager: Optional[ServiceManager] = None

def _get_service_manager() -> ServiceManager:
    pass
_service_proxy = None
from services import client_proxy
_service_proxy = None

def _stop_all_services():
    """退出时停止所有微服务"""
    pass

def _signal_handler(signum, frame):
    pass

def _try_service_call(service_method, fallback_result=None, fallback_error_msg=None):
    """尝试调用服务方法，失败时返回回退值"""
    pass

def _handle_backend_action(action: str, data: dict, cid: str='') -> dict:
    """Handle backend-style requests - progressive migration to microservices.

    When QMCLAW_USE_SERVICES=true, this function will delegate to microservices.
    Otherwise, it uses the legacy direct LabRAD calls.
    """
    pass

def _handle_backend_action_via_services(action: str, data: dict, cid: str='') -> dict:
    """Handle backend actions via microservices."""
    pass

def _legacy_handle_backend_request(action: str, data: dict, cid: str='') -> dict:
    """Legacy implementation of backend request handling.

    This is the original handle_backend_request function preserved for
    backward compatibility and for actions that haven't been migrated yet.
    """
    pass

def _sanitize_string(s):
    """Remove or replace surrogate characters that can't be encoded as UTF-8."""
    pass
_image_classifier = None
_activity_classifier = None
_onnx_classifier = None
_quantized_classifier = None
_classifier_model_path = None

class _FakeIp:

    def run_line_magic(self, n, l):
        pass

    def run_cell(self, c):
        pass
import IPython.core.getipython
os.environ['SDL_VIDEODRIVER'] = 'dummy'

def _load_session_config():
    """Load session config from JSON file.

    查找顺序：``session.local.json``（本机覆盖，不入库）→ ``session.json``。
    """
    pass

def _save_session_config(user: str, path: list):
    """Save session config to the local override file (never the tracked one)."""
    pass

def _get_full_session_path():
    """Get full LabRAD session path from config."""
    pass

def _load_rules_config():
    """Load rules config from JSON file."""
    pass

def _save_rules_config(rules: list):
    """Save rules config to JSON file."""
    pass
_BACKEND_ADAPTER = None

def _setup_backends_path():
    """Add server directory to Python path for backends module."""
    pass

def _setup_ray():
    """Initialize Ray connection and start Device Manager actor."""
    pass
_cxn = _s = _sq = _data = _qter = _BasicTuner = _generate_qubit = _backend = None
_all_qubits: Dict[str, Any] = {}
_all_couplers: Dict[str, Any] = {}
_current_session_path = []

def reload_qubits(session_path):
    """Reload qubits for the given session path using adapter or direct lqms calls."""

    def _switch():
        pass
    pass

def _update_globals_from_adapter():
    """Update job_runner globals from backend adapter for backward compatibility."""
    pass

def init_backend(max_retries=3, delay=5):

    def _switch_with_timeout():
        pass
    pass

def check_cancel(job_id):
    pass

def run_job(code_b64, job_id):
    pass

def resolve_template(value, node_results, workflow_ctx):
    """Recursively resolve {{...}} templates in a value."""

    def replacer(m):
        pass
    pass

def run_workflow_node(node, node_results, workflow_ctx, check_cancel_fn):
    """Execute a single workflow node and return its result with input/output details."""

    def run_experiment_with_analysis(exp_fn, exp_qubit, exp_params, exp_idx, exp_reason=''):
        """Run a single experiment and optionally analyze the plot."""
        pass

    def run_code():
        pass
    pass

def send_feishu_notification(template: str, workflow_ctx: dict, node_results: dict, webhook_url: str) -> dict:
    """Send notification via Feishu webhook.

    The template supports {{nodes.n1.metric}} variable substitution.
    """
    pass

def get_api_key_for_provider(provider: str) -> str:
    """Get API key for a provider from environment variables."""
    pass

def infer_provider_from_model(model: str) -> str:
    """Infer the provider from the model name if not explicitly set."""
    pass

def get_openai_client(api_key: str, provider: str='', base_url: str=''):
    """Create an OpenAI-compatible client based on provider."""
    pass

def _get_minimax_key() -> str:
    """Get MiniMax API key - defined at module level to avoid local variable issues."""
    pass

def call_minimax_api(messages: list, model: str, api_key: str, temperature: float=0.3, max_tokens: int=500) -> dict:
    """Call MiniMax API using OpenAI-compatible endpoint (matches Model Registry)."""
    pass

def llm_decide(prompt: str, context: str, api_key: str, model: str='gpt-4o', temperature: float=0.3, max_tokens: int=500, system_prompt: str='', provider: str='', base_url: str='') -> dict:
    """Call LLM to make a decision.

    Args:
        prompt: The user's question/prompt
        context: Additional context from previous nodes
        api_key: API key (OpenAI or MiniMax)
        model: Model to use (default: gpt-4o)
        temperature: Sampling temperature (default: 0.3)
        max_tokens: Maximum tokens in response (default: 500)
        system_prompt: Optional custom system prompt
        provider: Model provider (openai, minimax, deepseek, anthropic)
        base_url: Custom API base URL (optional)
    """
    pass

def smart_decision(system_prompt: str, user_message: str, api_key: str, model: str='gpt-4o', temperature: float=0.3, max_tokens: int=1000, provider: str='', base_url: str='') -> dict:
    """Call LLM for smart decision with structured output.

    Args:
        system_prompt: System prompt defining the task
        user_message: User's message with metrics/context
        api_key: API key
        model: Model to use
        temperature: Sampling temperature
        max_tokens: Maximum tokens in response
        provider: Model provider (openai, minimax, deepseek, anthropic)
        base_url: Custom API base URL
    """
    pass

def llm_analyze_image(image_path: str, prompt: str, api_key: str, model: str='gpt-4o', system_prompt: str='', provider: str='', base_url: str='') -> dict:
    """Call LLM to analyze an experiment plot image.

    Args:
        image_path: Path to the image file
        prompt: Analysis prompt
        api_key: API key (OpenAI or MiniMax)
        model: Model to use (default: gpt-4o)
        system_prompt: Optional system prompt
        provider: Model provider (openai, minimax, deepseek, anthropic)
        base_url: Custom API base URL (optional)
    """
    pass

def parse_metrics(stdout: str) -> dict:
    """Parse metrics from experiment stdout."""
    pass

def _query_historical_data(qubit: str, experiment_type: str='', time_range: str='count', time_value: int=10, _data=None) -> list:
    """Query historical experiment data from DataVault.

    Args:
        qubit: Qubit name to query
        experiment_type: Type of experiment (e.g., "iqraw", "s21") - empty for all
        time_range: "count" (last N experiments) or "days" (last N days)
        time_value: Number of experiments or days
        _data: DataLab instance for accessing DataVault

    Returns:
        List of historical entries, each with dataset_idx, experiment_type, timestamp
    """
    pass

def _load_experiment_configs() -> dict:
    """Load experiment configurations from experiment_configs.json."""
    pass

def _serialize_for_json(obj):
    """Convert object to JSON-serializable format."""
    pass

def run_workflow_node_with_loop(node, node_results, workflow_ctx, check_cancel_fn, loop_state=None):
    """Execute a single workflow node, with While loop support.

    If the node is a 'while' type, execute the loop body iteratively until
    the condition is met or max iterations reached.
    """
    pass

def run_workflow(workflow_json: str, workflow_id: str):
    """Execute a full workflow JSON with parallel scheduling and While loop support."""

    def wf_check_cancel(wf_id=None):
        pass
    pass

def handle_backend_request(action, data):
    """Handle backend-style requests - progressive migration to microservices.

    When QMCLAW_USE_SERVICES=true and services are available, this delegates to microservices.
    Otherwise, it falls back to the legacy implementation.
    """
    pass

def _handle_backend_request_original(action, data, cid=''):
    """Original implementation of handle_backend_request.

    This contains all the original backend request handling logic.
    """

    def get_dir_tree(path, depth=0, max_depth=5):
        """Recursively get directory tree."""
        pass

    def _reload():
        pass

    def switch_session(session):
        pass

    def get_param(obj, key, default=None):
        pass

    def get_nested_param(obj, parent, child, default=None):
        pass

    def check_cxn():
        pass
    pass

def _get_activity_classifier():
    """Lazily initialize and return the ActivityClassifier."""
    pass

def _run_image_classify_images(folder_path, backend, review_threshold, margin_threshold):
    """Batch classify all images in a folder."""
    pass

def _run_image_classify_single(image_path, backend):
    """Single image inference."""
    pass

def _run_image_classify_latest_experiment(qubit_id, experiment_type, backend, review_threshold, margin_threshold):
    """Find latest experiment image from DataVault and classify it."""
    pass

def _get_classifier_model_info():
    """Return model file info."""
    pass

def _get_classification_stats(since_hours):
    """Return classification stats from SQLite."""
    pass

def _run_image_train_model(epochs, batch_size, imbalance_mode):
    """Trigger model training."""
    pass

class MCPClient:
    """MCP tool caller — connects to external MCP servers (streamable-http)."""

    def __init__(self, config_path=None):
        pass

    def _default_config(self):
        pass

    def _load_config(self):
        pass

    def call_tool(self, tool_id, tool_input):
        pass

    def list_tools(self):
        pass

    def list_servers(self):
        pass

class SkillManager:
    """Skill manager — loads skills.json, matches user messages, executes skill steps."""

    def __init__(self, config_path=None):
        pass

    def _default_config(self):
        pass

    def _load_skills(self):
        pass

    def match_skill(self, user_message):
        pass

    def execute_skill(self, skill_id, params):
        pass

    def add_skill(self, skill_data):
        pass

    def delete_skill(self, skill_id):
        pass

    def list_skills(self):
        pass

class QuantumAgent:
    """Quantum Control Agent with ReAct / Plan-and-Execute / Reflexion modes."""

    def __init__(self, mode='react', model_name=None, sse_cid=None):
        pass

    def _emit_sse(self, event_type, data):
        """Emit an SSE event to stdout if sse_cid is set."""
        pass

    def chat(self, message, context=None):
        """Main entry point. Returns dict with response, steps, results."""
        pass

    def _register_tools(self):
        pass

    def _execute_tool(self, tool_name, tool_input):
        """Execute a tool by name with given input dict."""
        pass

    def _react_loop(self, intent):
        pass

    def _plan_and_execute(self, intent):
        pass

    def _reflexion_loop(self, intent):
        pass

    def _call_llm(self, prompt, temperature=0.3):
        """Call LLM with a text prompt. Returns the response text."""
        pass

    def _build_react_prompt(self, intent, steps, observation):
        pass

    def _build_plan_prompt(self, intent):
        pass

    def _parse_llm_response(self, response):
        """Parse LLM text response to extract action/finish.

        Handles cases where LLM returns multiple JSON blocks or extra text.
        Only parses the first valid JSON object.
        """
        pass

    def _is_ok(self, reflection_text):
        """Check if reflection indicates success."""
        pass

    def _summarize(self, intent, steps, final_content):
        """Build final result dict."""
        pass

    def _tool_run_experiment(self, inp):
        """Execute a quantum experiment. Reuses run_workflow_node logic."""
        pass

    def _tool_query_datavault(self, inp):
        """Query DataVault for historical experiment data."""
        pass

    def _tool_analyze_results(self, inp):
        """Analyze experiment results and extract metrics."""
        pass

    def _tool_classify_image(self, inp):
        """Classify an experiment image using ML model."""
        pass

    def _tool_llm_reasoning(self, inp):
        """Simple LLM reasoning tool."""
        pass

    def _tool_mcp_call(self, inp):
        """Call an external MCP tool."""
        pass

    def _tool_match_skill(self, inp):
        """Match skills based on user message."""
        pass

    def _tool_execute_skill(self, inp):
        """Execute a learned skill template."""
        pass

def _run_single_experiment(qubit, fn, params):
    """Run a single experiment and return results. Reuses experiment node logic."""
    pass

def _run_agent_chat(message, mode, context):
    """Top-level handler for agent_chat backend action."""
    pass

def _emit_sse(cid, event_type, data):
    """Emit an SSE event to stdout for streaming to frontend."""
    pass

def _run_agent_chat_stream(cid, message, mode, context):
    """Streaming version of agent_chat - emits SSE events for real-time progress."""
    pass
import threading, queue as _queue
_backend_queue: _queue.Queue
_backend_results: dict = {}

def _backend_worker():
    """Background thread: process backend requests from queue, write results."""
    pass

def check_workflow_cancel(workflow_id=None):
    pass
