# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""CZ（双比特）指标口径 —— **纯函数**，不依赖 qiskit。

这里只放"口径计算"：把实验原始量（奇偶期望、干涉概率序列、计数）换算成
CZ 判据需要的物理量。判据阈值本身在 `server/config/lab_criteria.json`，
本模块不写死任何阈值（`target_fidelity` / `max_pauli_error_refsub` 等）。

口径来源：厂商 SOP《CZ_SOP_INSPIRED_DESIGN.md》§1.1
    e_CZ = (e_cycle - e_ref) / (1 - e_ref)
    F_avg = 1 - 0.8 * e_CZ
目标保真度 98% ⇔ 扣参考后 CZ Pauli 误差 e_CZ ≤ 0.025。
`e_ref` 必须与 CZ **同一轮**测（reference = 去掉 CZ 的那条线路）。

设计约束（来自 `qiskit_experiments.py` 顶部注释）：本仓 qiskit 侧刻意懒加载
qiskit，因此本模块**不得 import qiskit**，保持纯 Python + math。
"""
from __future__ import annotations
import math
from typing import Any, Dict, List, Optional, Sequence
__all__ = ['TARGET_CPHASE', 'PAULI_ERROR_WEIGHT', 'reference_subtracted', 'gate_fidelity_avg', 'estimate_phase', 'leakage_proxy', 'parity_from_counts', 'wrap_pi', 'fit_zpa_working_point']
PAULI_ERROR_WEIGHT = 0.8

def wrap_pi(angle: float) -> float:
    """把角度折到 (-π, π]。"""
    pass

def gate_fidelity_avg(e_cz: float) -> float:
    """平均门保真度 F_avg = 1 - 0.8 * e_CZ（e_CZ 为扣参考后的 CZ Pauli 误差）。"""
    pass

def reference_subtracted(xx_cz: float, xx_ref: float) -> Dict[str, float]:
    """同轮 reference 扣减：把 CZ 线路与 reference 线路的奇偶期望换算成保真度。

    参数
    ----
    xx_cz : CZ 线路的 ⟨X0X1⟩（理想 -1：CZ 把 |Φ+⟩ 翻成 |Φ−⟩）
    xx_ref: reference 线路（同一线路去掉 CZ）的 ⟨X0X1⟩（理想 +1）

    口径
    ----
    一次奇偶翻转（使 ⟨X0X1⟩ 偏离理想值的 Pauli 错误）会让 X 基奇偶期望从理想值翻到对面：
      e_cycle = (1 + xx_cz) / 2      （理想 -1 ⇒ 0，翻转 ⇒ 1）
      e_ref   = (1 - xx_ref) / 2     （理想 +1 ⇒ 0，翻转 ⇒ 1）
    两条线路共用制备与读出误差，扣掉参考后剩下 CZ 自身的贡献：

      e_CZ = (e_cycle - e_ref) / (1 - e_ref)
      F_avg = 1 - 0.8 * e_CZ
    """
    pass

def _solve3(matrix: List[List[float]], rhs: List[float]) -> Optional[List[float]]:
    """3x3 线性方程组（高斯消元 + 部分主元）。解不出来返回 None。"""
    pass

def estimate_phase(prob1_series: Sequence[float], thetas: Sequence[float], target: float=TARGET_CPHASE) -> Dict[str, float]:
    """从干涉序列拟合条件相位。

    电路语义（见 `qiskit_circuits._cz_phase_series`）：target 先制备成 |+⟩，
    扫一个相位 θ（`rz(θ)`）后在 X 基测量，概率

        P1(θ) = (1 - cos(φ + θ)) / 2

    其中 φ 是线路给 target 带来的相对相位（理想 CZ 在 control=1 时 φ = π）。
    本函数对 P1(θ) 做最小二乘拟合

        P1(θ) = c0 + c1·cos θ + c2·sin θ

    并换算：
      φ = atan2(c2, -c1)，A = 2·√(c1²+c2²)（对比度，理想 1）

    `target` 是该探针的**理想相位**：相位探针传 π（默认），参考/帧探针传 0。
    `residual_rad` = |φ - target| 折到 [0, π]。
    """
    pass

def _linfit(xs: Sequence[float], ys: Sequence[float]) -> Optional[Dict[str, float]]:
    """一元最小二乘 y = a + b·x。点数不足或 x 无变化时返回 None。"""
    pass

def fit_zpa_working_point(knobs: Sequence[float], phases: Sequence[float], *, target: float=TARGET_CPHASE, min_points: int=5, min_slope: float=0.5, min_r2: float=0.5) -> Dict[str, Any]:
    """扫耦合器相位旋钮，找 CZ 工作点（条件相位 = target 的那一档旋钮）。

    口径
    ----
    扫描旋钮 u（rad），每个 u 实测一次条件相位 φ(u)（见
    `qiskit_circuits._cz_phase_series` 的干涉序列）。理想 CZ 在
    control=1 时给 target 加 π 相位；旋钮 u 把有效相位推成

        φ(u) = target + (δ − u)

    其中 δ 是耦合器的相位失配。于是 φ 穿过 target 的那一档旋钮就是工作点
    u\\* = δ（旋钮要往回拧多少，耦合器才落在最佳点）。

    拟合
    ----
    把 φ 折到 target 附近（`wrap_pi(φ − target)`），对 (u, φ−target) 做一元
    最小二乘 φ−target = a + b·u，解 a + b·u\\* = 0 得 u\\*。

    返回
    ----
    `zpa_point` 只在**确实解出工作点**时为 True：点数够、斜率够（相位随旋钮
    真的在动）、拟合质量够、解出的 u\\* 落在扫描范围内。任一条不满足就返回
    False —— 解不出就是解不出，不回落成 True（这是状态机的输入，不能糊弄）。
    解不出时 `zpa_residual_rad` 留 0.0（无拟合可言；不能用 inf，JSON 装不下）。

    注意：本函数**不设任何阈值口径**，判据阈值在 `server/config/lab_criteria.json`
    （由人维护）；这里的 min_points / min_slope / min_r2 只是"这次拟合还算不算
    一次有效扫描"的内部下限，不是物理判据。
    """
    pass

def leakage_proxy(p10_count: float, total: float) -> float:
    """泄漏代理：CZ 之后**留在目标态**的 population 占比反过来算。

    口径：制备 |q0=1, q1=0⟩（control 激发、target 基态）后施加 CZ —— 理想 CZ
    只给 |11⟩ 加相位，|10⟩ 本身不变，于是 |10⟩ 的计数占比 = 1 - 泄漏。

    参数
    ----
    p10_count: 逻辑 |10⟩（q0=1, q1=0）的计数（不是 qiskit 的 little-endian 键）
    total    : 总 shots

    说明：两能级模拟里没有 |2⟩ 能级，真机的"泄漏到 |2⟩"无法直接模拟，
    这里用"CZ 把 population 泵出目标态"作代理；真机口径见
    `lab_criteria.json` 的 `cz_leakage`（算法写的是 cz_nodes 的 |2⟩ 占比）。
    """
    pass

def parity_from_counts(counts: Dict[str, float], shots: Optional[float]=None) -> float:
    """从 Z 基计数算 ⟨Z0Z1⟩（两比特奇偶期望，理想 +1）。

    qiskit 的 counts 键是 little-endian（"01" 表示 q0=1, q1=0），
    取位规则与 `qiskit_circuits._qubit_bit` 一致。
    """
    pass
