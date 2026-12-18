# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/offline_data_lab.py - 离线数据实验室

模拟 lqms.data_process.dataAnalysisCore.DataLab 的接口，
使离线绘图命令（如 qter.fitData）能够正常工作。
"""
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np

def _log(msg: str):
    """安全日志输出"""
    pass

class OfflineDataLab:
    """
    模拟 DataLab 接口的离线数据加载器

    主要功能:
    - 加载 HDF5 数据集
    - 提供 data 属性（numpy 数组）
    - 支持通过实验编号或 dataset_id 加载

    使用方式与在线 DataLab 兼容:
        lab = OfflineDataLab(provider)
        lab.loadDataset(123)  # 通过实验编号
        lab.loadDatasetById("<SESSION_ID>")  # 通过 dataset_id
        print(lab.data)  # numpy array
    """

    def __init__(self, offline_provider: 'OfflineDataProvider'):
        """
        初始化离线数据实验室

        Args:
            offline_provider: OfflineDataProvider 实例
        """
        pass

    @property
    def data(self) -> Optional[np.ndarray]:
        """获取当前加载的数据数组"""
        pass

    @property
    def dataset_name(self) -> str:
        """获取当前数据集名称"""
        pass

    @property
    def dataset(self) -> Optional[Any]:
        """获取当前数据集信息"""
        pass

    @property
    def session_path(self) -> List[str]:
        """获取当前会话路径"""
        pass

    def switch_session(self, path: Union[str, List[str]]):
        """
        切换会话（离线模式下设置过滤条件）

        Args:
            path: 会话路径，如 "<LAB_ID>/test/20251005" 或 ["<LAB_ID>", "test", "20251005"]
        """
        pass

    def loadDataset(self, exp_num: int):
        """
        通过实验编号加载数据集

        Args:
            exp_num: 实验编号（如 123）

        注意: 离线模式下，实验编号对应 datasets.json 中的索引顺序
        """
        pass

    def loadDatasetById(self, dataset_id: str):
        """
        通过 dataset_id 加载数据集

        Args:
            dataset_id: 数据集 ID，如 "<SESSION_ID>"
        """
        pass

    def loadDatasetByName(self, name: str):
        """
        通过数据集名称加载

        Args:
            name: 数据集名称，如 "00001 - <QUBIT_ID>%c S21.hdf5"
        """
        pass

    def _load_from_dataset(self, dataset: Any):
        """
        从 DatasetInfo 加载数据

        Args:
            dataset: DatasetInfo 实例
        """
        pass

    def set_filter(self, qubit: Optional[str]=None, experiment_type: Optional[str]=None, date: Optional[str]=None):
        """
        设置过滤条件

        Args:
            qubit: Qubit 名称
            experiment_type: 实验类型
            date: 日期
        """
        pass

    def get_dir_contents(self, path: str='') -> Tuple[List[str], List[str]]:
        """
        获取目录内容（模拟 DataLab 接口）

        Args:
            path: 目录路径

        Returns:
            (子目录列表, 数据集名称列表)
        """
        pass

    def find_ds_num(self, name_pattern: str) -> List[int]:
        """
        查找匹配的数据集编号

        Args:
            name_pattern: 名称模式（支持部分匹配）

        Returns:
            匹配的实验编号列表
        """
        pass

    def get_current_info(self) -> Dict[str, Any]:
        """获取当前数据集信息"""
        pass

class OfflineQubitUpdater:
    """
    模拟 QubitUpdater 的离线版本

    用于执行 qter.fitData() 等绘图命令
    支持与在线模式相同的 fitData 接口。
    """
    FIT_FUNCTIONS = {}

    def __init__(self, data_lab: OfflineDataLab, info: Optional[Any]=None):
        """
        初始化离线 QubitUpdater

        Args:
            data_lab: OfflineDataLab 实例
            info: InfoBase 实例（可选，离线模式下为 None）
        """
        pass

    def fitData(self, datasets=None, fit_func=None, qname=None, update=False, collect=False, config_name=None, des=None, **kwargs):
        """
        拟合数据（模拟 qter.fitData）

        参数与在线 QubitUpdater.fitData 兼容:
            datasets: 实验编号（可选，默认使用当前加载的数据集）
            fit_func: 拟合函数（可选，自动检测）
            qname: qubit 名称（可选）
            update: 是否更新 qubit 参数（离线模式下忽略）
            collect: 是否收集结果并返回
            config_name: 配置名称（可选）
            des: 描述（可选）

        Returns:
            拟合结果（collect=True 时返回）
        """

        def _exp_decay(t, A, tau, c):
            pass

        class MockDataLab:
            """模拟 DataLab 用于离线拟合"""

            def __init__(self, data_array, dataset_name):
                pass
        pass

    def _fit_iqraw(self, data: np.ndarray, info: Dict[str, Any], do_plot: bool=True, collect: bool=False):
        """
        IQ Raw 数据分析

        对 IQ 数据进行双高斯拟合，提取 SNR、分离度等指标。

        Args:
            data: IQ 数据，形状为 (N, 5)，包含 I, Q, 权重等
            info: 数据集信息
            do_plot: 是否绘图
            collect: 是否收集结果

        Returns:
            拟合结果字典（collect=True 时返回）
        """
        pass

    def _auto_detect_fit_func(self, exp_type: str, dataset_name: str):
        """根据实验类型或数据集名称自动检测拟合函数"""
        pass

    def _init_fit_functions(self):
        """初始化拟合函数映射（从 lqms 加载）"""
        pass

    def _default_plot(self, data, info, exp_type):
        """默认绘图函数"""
        pass

    def _plot_fit_result(self, result, data, info, fit_func_name):
        """绘制拟合结果"""
        pass

    def get_metrics(self) -> Dict[str, float]:
        """
        从当前数据提取指标

        Returns:
            指标字典
        """
        pass
