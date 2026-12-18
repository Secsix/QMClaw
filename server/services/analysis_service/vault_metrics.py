# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""单比特体检：基于 DataVault 离线数据的指标计算。

每个实验类型的指标：
  IQraw      → IQraw 归一化分离度 / 单发 SNR
  PiPulse    → Rabi 振荡拟合（最佳 pi 幅度、对比度、周期）
  PiPulse df → 失谐扫描（共振 df）
  Ramsey df  → T2* 与失谐
  Spectroscopy→ 比特频率 f10（实测）
  S21_dis    → 读出谐振腔频率 fread（实测）与 |0>/|1> 分辨率
"""
from __future__ import annotations
import math
import numpy as np
from scipy.optimize import curve_fit

def iqraw_metrics(cols: dict) -> dict:
    """IQraw：两态 IQ 云团的分离度。

    Is|Q0>, Qs|Q0> 为 |0> 态，Is|Q1>, Qs|Q1> 为 |1> 态。
      sep       : 两个复平面的平均中心距离（ADC counts）
      snr       : 单发 SNR = sep / sqrt((σ0²+σ1²)/2)
      norm      : 归一化分离度 = sep / (|z0|+|z1|)      ← 判活主指标
      fidelity  : 最优线性判别的单发判别正确率
    """
    pass

def _rabi(x, a, b, f, ph, tau):
    pass
RABI_SWING_THRESH = 0.15
RABI_SIGMA_K = 4.0

def rabi_fit(cols: dict) -> dict:
    """PiPulse：判断 P1(piAmp) 是否呈现 Rabi 振荡。

    主判据（与拟合参数无关，避免噪声数据拟合发散）：
      * 出现内部极大值（峰），且峰后有回落（谷不在数据末端）
      * 峰谷落差 ≥ RABI_SWING_THRESH，且 ≥ RABI_SIGMA_K × 噪声σ（二阶差分 MAD 估计）
    辅助：阻尼余弦拟合给出周期与最优 pi 幅度。
    """
    pass

def _ramsey(x, a, b, f, ph, tau):
    pass

def ramsey_fit(cols: dict) -> dict:
    """Ramsey df：P1(delay) 阻尼余弦拟合 → T2* 与失谐。

    初值用 FFT 主频（否则多参数拟合常退化到错误频率）。
    """
    pass

def _refine_peak(x, y, i, kind='max'):
    """在极值点附近做抛物线拟合精修。"""
    pass

def spectroscopy_peak(cols: dict) -> dict:
    """Spectroscopy：P1(freq) 峰 → 比特频率。"""
    pass

def s21_dip(cols: dict) -> dict:
    """S21_dis：|0> 态幅度谷 → 读出腔频率；distance|01 → 分辨率。"""
    pass

def pipulse_df_scan(cols: dict) -> dict:
    """PiPulse df：失谐扫描峰 → 共振失谐。"""
    pass
