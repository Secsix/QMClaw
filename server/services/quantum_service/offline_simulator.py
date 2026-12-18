# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/offline_simulator.py - 离线实验模拟器

在离线模式下，基于历史数据模拟实验执行：
- 解析实验代码
- 查找匹配的离线数据
- 生成模拟输出
"""
import json
import random
import time
import re
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

class ExperimentSimulator:
    """
    实验模拟器

    根据实验类型和历史数据生成合理的模拟输出。
    支持的实验类型:
    - spectroscopy: 频率扫描
    - s21: S21 测量
    - iqraw: IQ 原始数据
    - t1: T1 弛豫
    - ramsey: Ramsey 干涉
    - piamp: π脉冲幅度
    - xeb: 交叉熵基准测试
    - allxy: AllXY 表征
    - single_shot: 单次读取
    """
    SIMULATION_STRATEGIES = {'spectroscopy': 'frequency_sweep', 's21': 'frequency_sweep', 'iqraw': 'iq_clusters', 't1': 'exponential_decay', 'ramsey': 'damped_oscillation', 'piamp': 'rabi_oscillation', 'ramsey_df': 'damped_oscillation', 'xeb': 'xeb_simulation', 'allxy': 'allxy_simulation', 'single_shot': 'iq_clusters', 's21_dis': 'frequency_sweep', 'pulsed_spec': 'frequency_sweep', 'swap': 'swap_simulation', 'drag_calibrate': 'drag_simulation'}
    EXP_FUNC_MAP = {'spectroscopy': 'spectroscopy', 's21': 's21', 'iqraw': 'iqraw', 't1': 't1', 'ramsey': 'ramsey_df', 'ramsey_df': 'ramsey_df', 'piamp': 'piamp', 'xeb': 'xeb', 'allxy': 'allxy', 'single_shot': 'single_shot', 's21_dis': 's21_dis', 'pulsed_spec': 'pulsed_spec', 'swap': 'swap', 'drag_calibrate': 'drag_calibrate'}

    def __init__(self, offline_provider: 'OfflineDataProvider'):
        """
        初始化实验模拟器

        Args:
            offline_provider: OfflineDataProvider 实例
        """
        pass

    @classmethod
    def _split_call_args(cls, body: str) -> List[str]:
        """按**顶层**逗号切参数表（括号/方括号/引号里的逗号不算）。"""
        pass

    @classmethod
    def _parse_kwarg(cls, value: str) -> Any:
        """把一个 kwarg 的值转成 Python 字面量（尽力而为，失败就留字符串）。"""
        pass
    _VENDOR_CALL_CACHE: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None

    @classmethod
    def _vendor_call_targets(cls) -> Dict[Tuple[str, str], Dict[str, Any]]:
        """从实验词表读出 (class, method) → {function, coupler_index} 的索引。

        词表里 cz.dcz 的登记形如::

            "call": {"module": "lqms.measure.tuners.cz_nodes",
                     "class": "DCZTuner", "method": "tune", "coupler_index": 2}

        真机跑双比特 CZ 时代码是"先构造再调方法"，宿主要靠这张表把代码
        还原回实验名；表读不到就返回空索引（老行为不变）。
        """
        pass

    @staticmethod
    def _scan_call_args(code: str, open_idx: int) -> Tuple[str, int]:
        """从 open_idx 处的 '(' 扫到配对的 ')'，返回 (参数表文本, 结束下标)。"""
        pass

    @classmethod
    def _parse_bit_list(cls, literal: str) -> List[str]:
        """解析比特列表字面量（`[q0, q1, c0]` 或 `['q0', 'q1']`）。"""
        pass

    @classmethod
    def _parse_class_call_code(cls, code: str):
        """解析"类方法形态"的实验代码。

        真机双比特 CZ 的代码形如::

            from lqms.measure.tuners.cz_nodes import DCZTuner
            _qm_tuner = DCZTuner([q0, q1, c0], gate_name='DCZGate', overwrite=False)
            _qm_tuner.tune(error_rate=0.01)

        返回 (实验类型, 比特列表, 参数字典)；认不出来返回 None。
        耦合器是**附加资源**（只对真机有意义），按词表 coupler_index 从比特
        列表里摘掉，qiskit 侧只留 2 个比特。
        """
        pass

    @classmethod
    def parse_experiment_code(cls, code: str) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
        """解析实验代码（单比特视图：只返回第一个比特）。

        兼容入口 —— 多比特请用 `parse_experiment_code_multi`。
        """
        pass

    @classmethod
    def parse_experiment_code_multi(cls, code: str) -> Tuple[Optional[str], List[str], Optional[Dict[str, Any]]]:
        """
        解析实验代码（**多比特**，2026-11-19）

        返回 (实验类型, 比特列表, 参数字典)。比特列表 = 调用里的**位置参数**：
        ``sq.swap(q0, q1)`` → ``["q0", "q1"]``；``sq.t1(q0, points=21)`` → ``["q0"]``。

        Args:
            code: 实验代码，如 "sq.spectroscopy(q1, do_plot=True)"

        Returns:
            (实验类型, 比特名列表, 参数字典) 或 (None, [], None)
        """
        pass

    def find_matching_datasets(self, qubit: Optional[str]=None, experiment_type: Optional[str]=None) -> List[Any]:
        """
        查找匹配的离线数据集

        Args:
            qubit: Qubit 名称
            experiment_type: 实验类型

        Returns:
            匹配的数据集列表
        """
        pass

    def simulate(self, code: str, qubit: Optional[str]=None, params: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        """
        模拟实验执行

        Args:
            code: 实验代码
            qubit: Qubit 名称（从代码解析或显式提供）
            params: 实验参数

        Returns:
            模拟结果字典
        """
        pass
    X_UNIT_SCALE = {'t1': 1e-09, 'ramsey': 1e-09, 'ramsey_df': 1e-09, 'spinechocpmg': 1e-09, 's21': 1000000000.0, 's21_dis': 1000000000.0, 's21power2d': 1000000000.0, 's21zpa2d': 1000000000.0, 'spectroscopy': 1000000000.0, 'spectroscopyauto': 1000000000.0}

    def _load_data(self, exp_type: str, dataset: Any) -> Optional[Dict[str, Any]]:
        """加载数据集，并把扫描轴从历史数据的原生单位换算到 SI。

        必须在**计算 metrics / 生成 stdout 之前**完成换算 —— 否则 stdout 里
        会留下未换算的原始值（例如 T1 报成 8000），而 metrics 却是换算后的值，
        两者自相矛盾。
        """
        pass

    def _simulate_frequency_sweep(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟频率扫描实验（如 S21、spectroscopy）"""
        pass

    def _simulate_exponential_decay(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟指数衰减实验（如 T1）"""
        pass

    def _simulate_damped_oscillation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟阻尼振荡实验（如 Ramsey）"""
        pass

    def _simulate_iq_clusters(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 IQ 聚类实验（如 iqraw、single_shot）"""
        pass

    def _simulate_rabi_oscillation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 Rabi 振荡实验（如 piamp）"""
        pass

    def _simulate_xeb_simulation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 XEB 实验"""
        pass

    def _simulate_allxy_simulation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 AllXY 实验"""
        pass

    def _simulate_swap_simulation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 SWAP 实验"""
        pass

    def _simulate_drag_simulation(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """模拟 DRAG 校准实验"""
        pass

    def _simulate_generic(self, exp_type: str, qubit: Optional[str], dataset: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """通用模拟方法"""
        pass

    def _generate_synthetic_data(self, exp_type: str, qubit: Optional[str], params: Dict[str, Any]) -> Dict[str, Any]:
        """生成合成数据（当没有匹配的历史数据时）"""
        pass

    def _generate_plot_data(self, x: List[float], y: List[float], exp_type: str, qubit: Optional[str]) -> Dict[str, Any]:
        """生成绘图数据"""
        pass

    def get_last_result(self) -> Optional[Dict[str, Any]]:
        """获取上次模拟结果"""
        pass
