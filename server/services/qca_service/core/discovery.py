# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Experiment discovery via AST parsing."""
import ast
import json
import math
from pathlib import Path
from typing import Optional
from .models import ExperimentSchema, ParameterSpec

def discover_experiments(scripts_dir: Path) -> list[ExperimentSchema]:
    """Discover experiments from Python scripts using AST parsing.

    Scans the scripts directory for Python files and extracts experiment
    schemas without executing any code.

    Args:
        scripts_dir: Directory containing experiment scripts

    Returns:
        List of experiment schemas
    """
    pass

def get_experiment_schema(name: str, scripts_dir: Path) -> Optional[ExperimentSchema]:
    """Get schema for a specific experiment by name.

    Args:
        name: Experiment name (function name)
        scripts_dir: Directory containing experiment scripts

    Returns:
        Experiment schema or None if not found
    """
    pass

def _extract_schema_from_file(script_path: Path) -> Optional[ExperimentSchema]:
    """Extract experiment schema from a single Python file."""
    pass

def _parse_function_parameters(func_def: ast.FunctionDef) -> list[ParameterSpec]:
    """Parse function parameters from AST."""
    pass

def _parse_annotation(annotation: ast.expr) -> dict:
    """Parse type annotation to extract type and range."""
    pass

def _parse_annotated(subscript: ast.Subscript) -> dict:
    """Parse Annotated[type, (min, max)] annotation."""
    pass

def _get_type_name(node: ast.expr) -> Optional[str]:
    """Get the type name from an annotation node."""
    pass

def _eval_default(node: ast.expr) -> tuple[bool, any]:
    """Evaluate JSON-compatible defaults and distinguish unresolved values."""
    pass

def _eval_literal(node: ast.expr) -> Optional[any]:
    """Safely evaluate AST literal to Python value."""
    pass
