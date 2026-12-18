# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""QCA Service - Quantum Calibration Agent based on NVIDIA QCA Blueprint.

This service provides:
- Deep Agent with LangChain/LangGraph
- Experiment execution via QMClaw quantum_service
- Experiment history management (HDF5 + SQLite)
- Natural language experiment control
"""
import json
import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from deepagents import create_deep_agent
from deepagents.backends.local_shell import LocalShellBackend
DEEP_AGENTS_AVAILABLE = True
DEEP_AGENTS_AVAILABLE = False
create_deep_agent = None
LocalShellBackend = None
from core import storage, discovery
from core.workflow_validation import get_workflow_nodes
from prompt import load_system_prompt
MINIMAX_BASE_URL = 'https://api.minimaxi.com/v1'
MINIMAX_MODEL = 'MiniMax-Text-01'

def _call_minimax(messages: list, temperature: float=0.7) -> dict:
    """Direct HTTP call to MiniMax API."""
    pass

def create_chat_model():
    """Create chat model - use MiniMax (legacy langchain approach)."""
    pass

def load_tools():
    """Load tools for the agent."""
    pass

def create_agent():
    """Create the Deep Agent."""
    pass

def _simple_chat(message: str) -> dict:
    """Simple chat handler using direct MiniMax API calls."""
    pass
_agent = None
_backend = None
_checkpointer = None
_agent_initialized = False

def _init_agent_background():
    """Initialize agent in background thread."""
    pass

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize agent on startup (non-blocking)."""
    pass

class ChatRequest(BaseModel):
    message: str
    thread_id: Optional[str] = None

class RunExperimentRequest(BaseModel):
    experiment_name: str
    params: Optional[dict] = None
    notes: str = ''

@app.get('/health')
async def health():
    """Health check - always returns quickly."""
    pass

@app.get('/capabilities')
async def get_capabilities():
    """List all available experiments."""
    pass

@app.get('/schema/{name}')
async def get_schema(name: str):
    """Get experiment schema."""
    pass

@app.get('/history')
async def get_history(last: Optional[int]=None, type: Optional[str]=None):
    """List experiment history."""
    pass

@app.get('/history/{experiment_id}')
async def get_history_detail(experiment_id: str):
    """Get experiment details."""
    pass

@app.get('/history/{experiment_id}/arrays')
async def get_arrays(experiment_id: str):
    """List arrays in experiment."""
    pass

@app.get('/history/{experiment_id}/array/{array_name}')
async def get_array(experiment_id: str, array_name: str, start: Optional[int]=None, end: Optional[int]=None):
    """Get array data."""
    pass

@app.get('/workflows')
async def list_workflows():
    """List saved workflows."""
    pass

@app.post('/chat')
async def chat(req: ChatRequest):
    """Deep Agent powered chat endpoint.

    Uses the vendor's Deep Agent with LangGraph for:
    - Natural language understanding
    - Tool execution (run_experiment, lab, etc.)
    - Multi-turn conversation with memory
    """
    pass
