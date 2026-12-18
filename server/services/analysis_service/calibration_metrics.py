# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""单比特标定的指标口径与门限（服务端唯一实现）。

这里只做**纯计算**：给定实验列 → 给指标；给定指标 → 给门限结论 / 下一步策略。
不连设备、不下发实验、不写寄存器。

门限不写在本模块里，唯一真源是 ``server/config/lab_criteria.json`` 的
``calibration_gates.thresholds``（见 :func:`gate_thresholds`）。
原实现曾在 ``tools/single_qubit_auto_calibration/``（已出库到本机历史归档），
口径搬到这里后由分析服务统一提供，工具层只做调用。
"""
from __future__ import annotations
import math
from typing import Any, Dict, Optional
import numpy as np
from ..common.metrics import load_criteria
DEFAULT_THRESHOLDS: Dict[str, float] = {'fast_visibility_min': 0.05, 'iq_snr_min': 0.1, 'iq_norm_min': 0.1, 'min_readout_fidelity': 0.8, 'rabi_swing_min': 0.15, 'rabi_sigma_k': 4.0, 'max_detune_mhz': 0.1, 'min_t1_us': 20.0}

def gate_thresholds(criteria: Optional[Dict[str, Any]]=None) -> Dict[str, float]:
    """取标定门限。配置缺失时回落到 :data:`DEFAULT_THRESHOLDS`。"""
    pass

def iq_metrics(cols: Dict[str, Any]) -> Dict[str, Any]:
    """读出 IQ 聚类指标：分离度 / SNR / 归一化 / 保真度。"""
    pass

def rabi_metrics(cols: Dict[str, Any], swing_min: Optional[float]=None, sigma_k: Optional[float]=None, thresholds: Optional[Dict[str, float]]=None) -> Dict[str, Any]:
    """Rabi 振荡指标：摆幅、噪声 sigma、最优点 amplitude。"""
    pass

def spectroscopy_metrics(cols: Dict[str, Any]) -> Dict[str, Any]:
    """频率扫描：取 P1 峰位置作为 f10。"""
    pass

def s21_metrics(cols: Dict[str, Any]) -> Dict[str, Any]:
    """S21 反射读数：找 0/1 幅度极小点与 0-1 距离最大点。"""
    pass

def ramsey_metrics(cols: Dict[str, Any]) -> Dict[str, Any]:
    """Ramsey 结果：优先用已有拟合列，否则说明需要外部拟合。"""
    pass

def iq_fast_pass(iq: Dict[str, Any], thresholds: Optional[Dict[str, float]]=None) -> bool:
    """快速门限：只要可见度够就先往下走。"""
    pass

def iq_final_pass(iq: Dict[str, Any], thresholds: Optional[Dict[str, float]]=None) -> bool:
    """终判门限：SNR、归一化、读出保真度同时达标。"""
    pass

def rabi_pass(rabi: Dict[str, Any], thresholds: Optional[Dict[str, float]]=None) -> bool:
    """Rabi 门限：摆幅与信噪倍数同时达标。"""
    pass

def final_pass(iq: Dict[str, Any], rabi: Dict[str, Any], ramsey: Optional[Dict[str, Any]], t1_us: Optional[float], thresholds: Optional[Dict[str, float]]=None) -> bool:
    """单比特是否算标定完成：读出 + Rabi + 失谐 + T1 全过。"""
    pass

def choose_strategy(*, s21_ok: bool, zpa_ok: bool, iq: Dict[str, Any], rabi: Dict[str, Any], ramsey: Optional[Dict[str, Any]]=None, t1_us: Optional[float]=None, readout_distance: Optional[float]=None, thresholds: Optional[Dict[str, float]]=None) -> str:
    """给定当前证据，给下一步该做什么（只给建议，不执行）。"""
    pass
