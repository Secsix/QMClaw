# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""QMClaw-specific experiment runner using quantum_service API."""
import json
from pathlib import Path
from typing import Any, Optional
QUANTUM_SERVICE_URL = 'http://localhost:3003'

def run_experiment(name: str, params: dict, scripts_dir: Path, timeout: int=300) -> dict:
    """Run an experiment via QMClaw quantum_service.

    Args:
        name: Experiment name (function name)
        params: Parameters to pass to experiment
        scripts_dir: Directory containing experiment scripts
        timeout: Timeout in seconds (default 300)

    Returns:
        Result dictionary with status, results, arrays, plots, metadata

    Raises:
        ValueError: If experiment not found or validation fails
        RuntimeError: If execution fails
    """
    pass

def _build_experiment_code(experiment_name: str, params: dict) -> str:
    """Build experiment code from name and params."""
    pass

def _parse_result(result: dict) -> dict:
    """Parse execution result into standard format."""
    pass
from .discovery import discover_experiments, get_experiment_schema
from .models import ExperimentSchema, ParameterSpec, ExperimentResult
