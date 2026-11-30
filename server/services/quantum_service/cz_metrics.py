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

__all__ = [
    "TARGET_CPHASE",
    "PAULI_ERROR_WEIGHT",
    "reference_subtracted",
    "gate_fidelity_avg",
    "estimate_phase",
    "leakage_proxy",
    "parity_from_counts",
    "wrap_pi",
    "fit_zpa_working_point",
]

#: 理想 CZ 的条件相位（rad）—— CZ 在 control=1 时给 target 加 π 相位。
TARGET_CPHASE = math.pi

#: Pauli 误差 → 平均门保真度的换算系数：F_avg = 1 - 0.8 * e_CZ。
PAULI_ERROR_WEIGHT = 0.8


def wrap_pi(angle: float) -> float:
    """把角度折到 (-π, π]。"""
    a = float(angle)
    a = (a + math.pi) % (2.0 * math.pi) - math.pi
    if a == -math.pi:
        a = math.pi
    return a


def gate_fidelity_avg(e_cz: float) -> float:
    """平均门保真度 F_avg = 1 - 0.8 * e_CZ（e_CZ 为扣参考后的 CZ Pauli 误差）。"""
    e = max(0.0, float(e_cz))
    return max(0.0, min(1.0, 1.0 - PAULI_ERROR_WEIGHT * e))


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
    e_cycle = max(0.0, (1.0 + float(xx_cz)) / 2.0)
    e_ref = max(0.0, (1.0 - float(xx_ref)) / 2.0)
    denom = 1.0 - e_ref
    if denom > 1e-9:
        e_cz = (e_cycle - e_ref) / denom
    else:  # 参考本身已经全错（极端情形），退化成直接相减
        e_cz = e_cycle - e_ref
    e_cz = max(0.0, e_cz)
    f_avg = gate_fidelity_avg(e_cz)
    return {
        "e_cycle": e_cycle,
        "e_ref": e_ref,
        "e_CZ": e_cz,
        "F_avg": f_avg,
        # 扁平键（便于直接落进 metrics dict）
        "cz_error_cycle": e_cycle,
        "cz_error_ref": e_ref,
        "cz_error_refsub": e_cz,
        "cz_fidelity_refsub": max(0.0, 1.0 - e_cz),
        "cz_gate_fidelity_avg": f_avg,
        # 扣参考后的等效 X 基奇偶（理想 -1）
        "cz_parity_refsub": 2.0 * e_cz - 1.0,
    }


def _solve3(matrix: List[List[float]], rhs: List[float]) -> Optional[List[float]]:
    """3x3 线性方程组（高斯消元 + 部分主元）。解不出来返回 None。"""
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        a[col], a[pivot] = a[pivot], a[col]
        for r in range(3):
            if r == col:
                continue
            factor = a[r][col] / a[col][col]
            if factor == 0.0:
                continue
            for c in range(col, 4):
                a[r][c] -= factor * a[col][c]
    return [a[i][3] / a[i][i] for i in range(3)]


def estimate_phase(
    prob1_series: Sequence[float],
    thetas: Sequence[float],
    target: float = TARGET_CPHASE,
) -> Dict[str, float]:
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
    n = min(len(prob1_series), len(thetas))
    if n < 3:
        return {
            "amplitude": 0.0,
            "phase_rad": 0.0,
            "residual_rad": 0.0,
            "r2": 0.0,
            "offset": 0.0,
            "points": float(n),
        }

    ys = [float(prob1_series[i]) for i in range(n)]
    xs = [float(thetas[i]) for i in range(n)]
    c_list = [math.cos(x) for x in xs]
    s_list = [math.sin(x) for x in xs]

    # 正规方程：[Σ1 Σcos Σsin; Σcos Σcos² Σcos·sin; Σsin Σcos·sin Σsin²] · c = rhs
    m = [
        [float(n), sum(c_list), sum(s_list)],
        [sum(c_list), sum(c * c for c in c_list), sum(c * s for c, s in zip(c_list, s_list))],
        [sum(s_list), sum(c * s for c, s in zip(c_list, s_list)), sum(s * s for s in s_list)],
    ]
    rhs = [
        sum(ys),
        sum(y * c for y, c in zip(ys, c_list)),
        sum(y * s for y, s in zip(ys, s_list)),
    ]
    sol = _solve3(m, rhs)
    if sol is None:
        return {
            "amplitude": 0.0,
            "phase_rad": 0.0,
            "residual_rad": 0.0,
            "r2": 0.0,
            "offset": 0.0,
            "points": float(n),
        }
    c0, c1, c2 = sol

    mean_y = sum(ys) / n
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    ss_res = sum((y - (c0 + c1 * c + c2 * s)) ** 2 for y, c, s in zip(ys, c_list, s_list))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-15 else 1.0

    amplitude = 2.0 * math.hypot(c1, c2)
    # wrap_pi 把 (-π, π] 归一化：φ=π 时 atan2 常常给回 -π（c2 是 -0.0），
    # 不归一化的话同一相位会出现 +π / -π 两个值，残差也会跳。
    phase = wrap_pi(math.atan2(c2, -c1))
    residual = abs(wrap_pi(phase - float(target)))
    return {
        "amplitude": amplitude,
        "phase_rad": phase,
        "residual_rad": residual,
        "r2": r2,
        "offset": c0,
        "points": float(n),
    }


def _linfit(xs: Sequence[float], ys: Sequence[float]) -> Optional[Dict[str, float]]:
    """一元最小二乘 y = a + b·x。点数不足或 x 无变化时返回 None。"""
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    mx = sum(float(xs[i]) for i in range(n)) / n
    my = sum(float(ys[i]) for i in range(n)) / n
    sxx = sum((float(xs[i]) - mx) ** 2 for i in range(n))
    if sxx <= 1e-15:
        return None
    sxy = sum((float(xs[i]) - mx) * (float(ys[i]) - my) for i in range(n))
    b = sxy / sxx
    a = my - b * mx
    resid = [float(ys[i]) - (a + b * float(xs[i])) for i in range(n)]
    ss_tot = sum((float(ys[i]) - my) ** 2 for i in range(n))
    ss_res = sum(r * r for r in resid)
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-15 else 1.0
    rms = math.sqrt(sum(r * r for r in resid) / n)
    return {"a": a, "b": b, "r2": r2, "rms": rms, "points": float(n)}


def fit_zpa_working_point(
    knobs: Sequence[float],
    phases: Sequence[float],
    *,
    target: float = TARGET_CPHASE,
    min_points: int = 5,
    min_slope: float = 0.5,
    min_r2: float = 0.5,
) -> Dict[str, Any]:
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
    n = min(len(knobs), len(phases))
    out: Dict[str, Any] = {
        "zpa_point": False,
        "zpa_offset": 0.0,
        "zpa_residual_rad": 0.0,
        "zpa_slope": 0.0,
        "zpa_r2": 0.0,
        "zpa_points": float(n),
    }
    if n < int(min_points):
        return out

    xs = [float(knobs[i]) for i in range(n)]
    ys = [wrap_pi(float(phases[i]) - float(target)) for i in range(n)]
    fit = _linfit(xs, ys)
    if fit is None:
        return out

    a = fit["a"]
    b = fit["b"]
    out["zpa_slope"] = b
    out["zpa_r2"] = fit["r2"]
    if abs(b) < float(min_slope) or fit["r2"] < float(min_r2):
        return out

    u_star = -a / b
    lo = min(xs)
    hi = max(xs)
    if not (lo - 1e-9 <= u_star <= hi + 1e-9):
        # 解出的工作点不在扫描范围内 —— 没扫到，不能算找到
        return out

    out["zpa_offset"] = u_star
    out["zpa_residual_rad"] = fit["rms"]
    out["zpa_point"] = True
    return out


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
    tot = float(total)
    if tot <= 0.0:
        return 0.0
    leaked = 1.0 - (float(p10_count) / tot)
    return max(0.0, min(1.0, leaked))


def parity_from_counts(counts: Dict[str, float], shots: Optional[float] = None) -> float:
    """从 Z 基计数算 ⟨Z0Z1⟩（两比特奇偶期望，理想 +1）。

    qiskit 的 counts 键是 little-endian（"01" 表示 q0=1, q1=0），
    取位规则与 `qiskit_circuits._qubit_bit` 一致。
    """
    total = float(sum(counts.values()))
    if shots:
        total = float(shots) or total
    if total <= 0.0:
        return 0.0
    acc = 0.0
    for key, c in counts.items():
        bits = key.replace(" ", "")
        q0 = bits[-1] if len(bits) >= 1 else "0"
        q1 = bits[-2] if len(bits) >= 2 else "0"
        z0 = 1.0 if q0 == "0" else -1.0
        z1 = 1.0 if q1 == "0" else -1.0
        acc += float(c) * z0 * z1
    return acc / total
