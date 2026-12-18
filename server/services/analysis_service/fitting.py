# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""按实验种类拟合数据集，产出状态机认的物理量。

为什么放在微服务里
------------------
以前「Ramsey 该提什么参数、T1 用什么模型、XEB 的 p 怎么折成门保真度」这些口径写在
技能文档和一个叫 ``qter.fitData`` 的厂商方法里：技能文档会过期，厂商方法只在装了 LQCS 的
机器上存在。换一台只有 qiskit 的机器，同一批数据就没人能拟合。

现在口径在这一个文件里：

- ``analysis_service`` 的 ``POST /fit {dataset_id, kind}`` 直接调 :func:`analyse`；
- 双引擎：``engine="lqcs"`` 走厂商 ``fitData``（有 LQCS 才有），``engine="scipy"`` 走本模块，
  ``engine="auto"``（默认）先 lqcs 后 scipy；
- 技能只记「这个 kind 现在给什么物理量、门限是多少」，不记模型和代码。

拟合模型（都是最小可解释版本，参数名即物理量）
------------------------------------------------
=============  ==========================================  ==========================
kind           模型                                        产出
=============  ==========================================  ==========================
t1             A·exp(-t/T1)+c                              t1_us
ramsey 族      A·exp(-(t/T2)^p)·cos(2πft+φ)+c              t2_star_us、ramsey_freq
t2_echo 族     A·exp(-(t/T2e)^p)+c                         t2_echo_us
spectroscopy   洛伦兹峰/谷                                 f10、fwhm
s21            洛伦兹谷（谐振腔）                          f0、dip_depth
xeb            A·p^m+c                                     xeb_p、xeb_gate_fidelity
iqraw          双高斯（I 轴两峰）                          contrast、dmu_sig
piamp/rabi     正弦 A·sin(2πft+φ)+c                        pi_amplitude
drag_calibrate 抛物线 a·x²+bx+c                             drag_delta（极值位置）
=============  ==========================================  ==========================

约定
----
1. 拟合失败就 ``ok=False`` 并给 ``reason``，**不拿初值冒充结果**。
2. ``fit`` 为真才写 ``metrics``；``r2`` 一并返回，低于 0.5 时 ``warnings`` 里提示「拟合质量差」。
3. 不 import 厂商模块（``engine="lqcs"`` 分支里才延迟 import，且失败退 scipy）。
"""
from __future__ import annotations
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np
R2_WARN_THRESHOLD = 0.5
XEB_MIN_R2 = 0.5

def gate_fidelity_from_p(p: float) -> float:
    """1 比特：``F = 1 - (1-p)/2``（``p`` 是每周期存活率）。"""
    pass

def extract_series(data: Any) -> Tuple[np.ndarray, np.ndarray]:
    """从数据集里抽出 ``(x, y)``。

    支持：``(n, 2+)`` 的 ndarray（第一列 x、第二列 y）、``{"x": ..., "y": ...}``、
    一维 ndarray（下标作 x）。
    """
    pass

def _as_float(values: Any) -> np.ndarray:
    pass

def _mask(x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    pass

def _r2(y: np.ndarray, y_fit: np.ndarray) -> float:
    pass

def _curve_fit(model: Callable[..., np.ndarray], x: np.ndarray, y: np.ndarray, p0: Sequence[float], bounds: Tuple[Sequence[float], Sequence[float]]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """统一用 scipy 的 ``curve_fit``；不可用或失败返回 None（由调用方决定怎么报）。"""
    pass

def _width_half(x: np.ndarray, y: np.ndarray, dip: bool=True) -> float:
    """用半高（或半深）宽度粗估 FWHM，作为洛伦兹拟合失败时的兜底。"""
    pass

def _exp_decay(x, amp, tau, offset):
    pass

def _stretched_exp(x, amp, tau, power, offset):
    pass

def _ramsey(x, amp, tau, power, freq, phase, offset):
    pass

def _lorentzian(x, amp, center, width, offset):
    pass

def _sinusoid(x, amp, freq, phase, offset):
    pass

def _xeb_decay(x, amp, p, offset):
    pass

def _quadratic(x, a, b, c):
    pass

def _fit_t1(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    """自由三参 T1 拟合（``c`` 也参与拟合）。

    真机 T1 **不要**用这个：``server/config/lab_criteria.json`` 的
    ``t1.algorithm=exponential_with_fixed_offset`` 要求 ``c`` 固定为
    ``P1 | I`` 的均值（基线），否则 ``c`` 会漂到 0.2~0.3 附近给出错误 T1。
    固定 ``c`` 的版本见 :func:`_fit_t1_fixed_offset`。
    """
    pass

def _fit_t1_fixed_offset(x: np.ndarray, y: np.ndarray, offset: float) -> Dict[str, Any]:
    """T1 固定基线拟合：``P1_X(t) = c + A·exp(-t/T1)``，``c`` 固定为 ``P1 | I`` 均值。

    口径来源：``server/config/lab_criteria.json`` → ``t1``
    （``exponential_with_fixed_offset``）。真机实测（2026-12-17，<QUBIT_ID>）：
    自由三参给出 T1≈43µs，固定 c 后给出 ≈27.8µs（与厂商口径一致）。
    """

    def model(t, amp, tau):
        pass
    pass

def _fit_ramsey(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    pass

def _fit_t2_echo(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    pass

def _fit_spectroscopy(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    """扫频：默认找谷（dip）；若数据更像峰（峰在中间且高于两端），改找峰。"""
    pass

def _fit_xeb(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    pass

def _fit_iqraw(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    """IQ 单发：拿 I 轴直方图做双高斯，算两峰间距 / 宽度（separ'' → contrast）。"""
    pass

def _fit_iqraw_with_aux(x: np.ndarray, y: np.ndarray, aux_x: np.ndarray) -> Dict[str, Any]:
    """IQ 单发（双制备列）：``y`` 是 ``Is | I``，``aux_x`` 是 ``Is | X``。

    口径来源：``lab_criteria.json`` → ``contrast``
    （``contrast = |P(1|prep X) - P(1|prep I)|``）与 ``dmu_sig``
    （``|mean_I - mean_X| / sigma``）。阈值 center 取 ``Is | I`` 两簇中点。
    """
    pass

def _fit_piamp(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    """幅度扫描（Rabi / π 脉冲幅度）：正弦拟合，π 幅度取拟合曲线第一个峰值位置。

    ``x`` 是扫描幅度、``y`` 是激发概率（或读出信号）。初值靠 FFT 给频率，
    否则 curve_fit 容易掉进「几乎不振荡」的坏盆里（真机数据尤其明显）。
    """
    pass

def _fit_drag(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    pass
FITTERS: Dict[str, Callable[[np.ndarray, np.ndarray], Dict[str, Any]]]
KIND_ALIASES: Dict[str, str] = {'t1_fixed_zpa': 't1', 'ramsey_fringe': 'ramsey', 'spec': 'spectroscopy', 'iq': 'iqraw', 'allxy_drag': 'drag_calibrate'}

def normalize_kind(kind: Any) -> str:
    pass

def kinds() -> List[str]:
    pass

def analyse(kind: Any, data: Any, *, engine: str='scipy', fixed_offset: Optional[float]=None, aux: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """对一份数据集做拟合。

    ``engine``：``scipy``（默认）/ ``lqcs``（需要厂商模块，失败会回落 scipy 并在
    ``engine_attempts`` 里留痕）/ ``auto``。

    ``fixed_offset``：固定基线（T1 用，= ``mean('P1 | I')``，lab_criteria 口径）。
    ``aux``：额外的同长度列（IQ 单发用 ``Is | X``）。
    """
    pass

def _annotate(result: Dict[str, Any], y: np.ndarray) -> Dict[str, Any]:
    """统一补 ``r2`` 的 warnings 与 ``metrics`` 里的数值规范化。"""
    pass

def _lqcs_fit(kind: str, x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    """厂商引擎：只有装了 LQCS 才有。这里只做「有没有」的判断并如实报告。

    真正的 ``qter.fitData`` 需要 DataVault 会话与活数据上下文，硬套到任意 (x, y)
    上会得到与数据集无关的结果 —— 所以本函数**不伪造**厂商拟合，
    仅在厂商模块存在时把它标记为「可用但需要 DataVault 上下文」。
    """
    pass
