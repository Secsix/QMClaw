# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Storage for QCA Service - HDF5 + SQLite based experiment storage."""
import json
import sqlite3
from pathlib import Path
from typing import Any, Optional
import h5py
HAS_H5PY = True
HAS_H5PY = False
from .models import ExperimentResult

def _get_db_path(data_dir: Path) -> Path:
    """Get SQLite database path."""
    pass

def _init_db(db_path: Path):
    """Initialize SQLite database schema."""
    pass

def save_experiment(result: ExperimentResult, data_dir: Path) -> Path:
    """Save experiment result to HDF5 and update SQLite index.

    Args:
        result: ExperimentResult to save
        data_dir: Root data directory

    Returns:
        Path to the saved HDF5 file
    """
    pass

def load_experiment(experiment_id: str, data_dir: Path) -> Optional[ExperimentResult]:
    """Load experiment result from HDF5.

    Args:
        experiment_id: Experiment ID
        data_dir: Root data directory

    Returns:
        ExperimentResult or None if not found
    """
    pass

def search_experiments(data_dir: Path, type: Optional[str]=None, last: Optional[int]=None) -> list[dict[str, Any]]:
    """Search experiments in SQLite index.

    Args:
        data_dir: Root data directory
        type: Filter by experiment type
        last: Return last N experiments

    Returns:
        List of experiment metadata dicts
    """
    pass

def list_arrays(experiment_id: str, data_dir: Path) -> Optional[list[dict[str, Any]]]:
    """List available arrays in an experiment.

    Args:
        experiment_id: Experiment ID
        data_dir: Root data directory

    Returns:
        List of array info dicts or None if experiment not found
    """
    pass

def get_array(experiment_id: str, array_name: str, data_dir: Path, start: Optional[int]=None, end: Optional[int]=None) -> Optional[list]:
    """Get array data from experiment.

    Args:
        experiment_id: Experiment ID
        array_name: Name of the array
        data_dir: Root data directory
        start: Start index for slicing
        end: End index for slicing

    Returns:
        Array data as list or None if not found
    """
    pass

def get_array_stats(experiment_id: str, array_name: str, data_dir: Path) -> Optional[dict[str, Any]]:
    """Get statistics for an array.

    Args:
        experiment_id: Experiment ID
        array_name: Name of the array
        data_dir: Root data directory

    Returns:
        Statistics dict or None if not found
    """
    pass
