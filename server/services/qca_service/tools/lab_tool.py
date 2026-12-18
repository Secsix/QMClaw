# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""QCA Service tools - QMClaw-specific implementation.

This module provides tools for the Deep Agent that use QMClaw's quantum_service
instead of the vendor's subprocess execution.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from langchain_core.tools import tool
import sys
from core import discovery, models
from core.models import ExperimentSchema, ParameterSpec, ExperimentResult
from .runner import run_experiment as qca_run_experiment

def _get_dirs() -> tuple[Path, Path]:
    """Get scripts and data directories."""
    pass

@tool
def lab(action: str, experiment_name: Optional[str]=None, experiment_id: Optional[str]=None, array_name: Optional[str]=None, slice_start: Optional[int]=None, slice_end: Optional[int]=None, last_n: Optional[int]=None, filter_type: Optional[str]=None) -> dict[str, Any]:
    """Quantum calibration query tool. Get experiment info, history, and data.

    Actions:
    - info: Get full documentation including all experiments (START HERE)
    - list_experiments: List all available experiments
    - schema: Get detailed schema for a specific experiment
    - history_list: List past experiments
    - history_show: Get experiment details
    - list_arrays: List available arrays in an experiment
    - get_array: Get array data
    - get_stats: Get array statistics
    """
    pass

@tool
def run_experiment(experiment_name: str, params: Optional[dict]=None, notes: str='') -> dict[str, Any]:
    """Execute a quantum calibration experiment.

    Args:
        experiment_name: Name of the experiment to run
        params: Dictionary of experiment parameters
        notes: Optional notes to attach to the experiment run

    Returns experiment results including ID, status, and any generated data.
    """
    pass

def _get_info() -> dict:
    """Get comprehensive info: all experiments with full parameter schemas."""
    pass

def _list_experiments() -> dict:
    """List all available experiments."""
    pass

def _get_schema(experiment_name: Optional[str]) -> dict:
    """Get schema for a specific experiment."""
    pass

def _run_experiment(experiment_name: str, params: Optional[dict], notes: str, scripts_dir: Path, data_dir: Path) -> dict:
    """Run an experiment and store results."""
    pass

def _history_list(last_n: Optional[int]=None, filter_type: Optional[str]=None) -> dict:
    """List past experiments."""
    pass

def _history_show(experiment_id: Optional[str]) -> dict:
    """Get full details of an experiment."""
    pass

def _list_arrays(experiment_id: Optional[str]) -> dict:
    """List arrays in an experiment."""
    pass

def _get_array(experiment_id: Optional[str], array_name: Optional[str], slice_start: Optional[int]=None, slice_end: Optional[int]=None) -> dict:
    """Get array data with optional slicing."""
    pass

def _get_stats(experiment_id: Optional[str], array_name: Optional[str]) -> dict:
    """Get statistics for an array."""
    pass
__all__ = ['lab', 'run_experiment']
