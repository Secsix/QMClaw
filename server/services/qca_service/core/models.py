# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Data models for QCA Service."""
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

@dataclass
class ParameterSpec:
    """Specification for an experiment parameter.

    Attributes:
        name: Parameter name
        type: Parameter type (int, float, str, bool, list, dict)
        default: Default value (None if required)
        default_resolved: Whether discovery could safely evaluate the default
        range: Tuple of (min, max) for numeric types
        required: Whether parameter is required
    """
    name: str
    type: str
    default: Optional[Any] = None
    default_resolved: bool = True
    range: Optional[tuple[float, float]] = None
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        pass

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'ParameterSpec':
        """Create from dictionary."""
        pass

@dataclass
class ExperimentSchema:
    """Schema for an experiment.

    Attributes:
        name: Experiment name
        description: Description from docstring
        parameters: List of parameter specifications
        module_path: Path to the module file
    """
    name: str
    description: str
    parameters: list[ParameterSpec]
    module_path: str

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        pass

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'ExperimentSchema':
        """Create from dictionary."""
        pass

@dataclass
class ExperimentResult:
    """Result of an experiment execution.

    Attributes:
        id: Experiment ID (YYYYMMDD_HHMMSS_type)
        type: Experiment type (function name)
        timestamp: ISO 8601 timestamp (UTC)
        status: Status (success or failed)
        target: Target from params (e.g., qubit_0)
        params: Input parameters (dict)
        results: Result scalars (dict)
        arrays: Result arrays (dict of lists/arrays)
        plots: Plot data (list of {name, format, data})
        notes: User notes
        file_path: Path to HDF5 file
    """
    id: str
    type: str
    timestamp: str
    status: str
    target: Optional[str] = None
    notes: str = ''
    file_path: str = ''

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        pass

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'ExperimentResult':
        """Create from dictionary."""
        pass
