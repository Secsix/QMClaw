# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/offline_data_provider.py - 离线数据提供器

从 offline_data 目录读取历史测控数据，提供：
- Qubit 列表查询
- 实验类型列表
- 数据集索引和 HDF5 数据读取
"""
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

@dataclass
class DatasetInfo:
    """数据集信息"""
    id: str
    name: str
    qubit: str
    experiment_type: str
    date: str
    file_path: str
    file_size: int

@dataclass
class QubitInfo:
    """量子比特信息"""
    name: str
    dates: List[str]
    experiments: List[str]

class OfflineDataProvider:
    """离线数据提供器

    从 offline_data 目录读取历史 HDF5 数据，建立索引。
    """
    EXPERIMENT_TYPE_MAP = {'s21': 's21', 'iqraw': 'iqraw', 'pipulse': 'pipulse', 'pipulse df': 'pipulse_df', 'spectroscopy': 'spectroscopy', 'xeb reference': 'xeb', 's21power2d': 's21power2d', 's21zpa2d': 's21zpa2d'}

    def __init__(self, data_path: str):
        """初始化离线数据提供器

        Args:
            data_path: 离线数据目录路径，如 "data/offline_data"
        """
        pass

    @property
    def data_path(self) -> Path:
        """获取数据路径"""
        pass

    @property
    def is_available(self) -> bool:
        """检查离线数据是否可用"""
        pass

    def load(self) -> bool:
        """加载离线数据索引

        优先从预生成的索引文件加载，如果不存在则扫描 HDF5 目录。
        """
        pass

    def _scan_date_dir(self, date_dir: Path, date: str):
        """扫描日期目录"""
        pass

    def _parse_hdf5_filename(self, file_path: Path, date: str) -> Optional[DatasetInfo]:
        """解析 HDF5 文件名

        文件名格式: "00001 - <QUBIT_ID>%c S21.hdf5"
        返回: DatasetInfo 或 None
        """
        pass

    def get_qubits(self) -> List[Dict[str, Any]]:
        """获取所有量子比特列表

        Returns:
            Qubit 列表
        """
        pass

    def get_qubit(self, name: str) -> Optional[QubitInfo]:
        """获取指定量子比特信息

        Args:
            name: Qubit 名称

        Returns:
            QubitInfo 或 None
        """
        pass

    def get_experiments(self) -> List[Dict[str, str]]:
        """获取实验类型列表

        Returns:
            实验列表
        """
        pass

    def get_datasets(self, qubit: Optional[str]=None, experiment_type: Optional[str]=None, date: Optional[str]=None) -> List[DatasetInfo]:
        """获取数据集列表（可选过滤）

        Args:
            qubit: Qubit 名称过滤
            experiment_type: 实验类型过滤
            date: 日期过滤

        Returns:
            匹配的数据集列表
        """
        pass

    def get_dataset(self, dataset_id: str) -> Optional[DatasetInfo]:
        """获取指定数据集

        Args:
            dataset_id: 数据集 ID (格式: "date_expnum")

        Returns:
            DatasetInfo 或 None
        """
        pass

    def load_hdf5_data(self, file_path: str) -> Optional[Dict[str, Any]]:
        """加载 HDF5 文件数据

        Args:
            file_path: HDF5 文件路径

        Returns:
            包含 'x', 'y' 数据的字典，或 None
        """
        pass

    def get_summary(self) -> Dict[str, Any]:
        """获取数据摘要

        Returns:
            包含统计信息的字典
        """
        pass

def generate_offline_index(data_path: str, output_path: Optional[str]=None) -> Dict[str, Any]:
    """生成离线数据索引

    Args:
        data_path: 离线数据目录路径
        output_path: 输出目录路径（默认与 data_path 相同）

    Returns:
        索引摘要
    """
    pass
