# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/qiskit_circuits.py — Qiskit 线路构造与拟合实现

把 `config/experiment_configs.json` 里的**同一套实验词表**映射到 qiskit 线路。
词表与真机共用，这样上层（agent / workflow / 前端）不需要为 qiskit 另开一套命名。

**为什么要做"映射"而不是"直接跑线路"**

`sq.*` 是超导测控语义（扫频找 P1、T1 指数衰减、IQ 聚类），
qiskit 是门模型语义（h / cx / measure）。两者没有一一对应关系，
所以每个实验都要有一条明确的"物理等价物"：

- **exact**：qiskit 有原生等价物（Ramsey = H→phase→H、T1 = amplitude damping、
  SWAP = swap 门），线路本身就是那个物理过程。
- **model**：qiskit 没有原生等价物（VNA 扫频、腔 S21、DRAG 泄漏），
  用一个**显式声明的等效模型**换算成线路。曲线形态可信，
  但绝对刻度（GHz / µs）取决于传入的先验参数，**不等于真机标定值**。

这个区分会随每个实验的结果一起返回（`approximation` 字段），
调用方据此判断该数据能不能当真机值用。

**单位制**：qiskit 里 ħ=1，所有时间/频率都是无量纲的。
T1/T2 等有物理单位的量，靠入参里的先验（`t1_us` / `t2_us`）换算成 SI，
换算关系写在该实验的 `params` 描述里。

**分层**：本文件**依赖 qiskit**，`import` 它就等于要求环境里装了 qiskit。
目录/元数据在 `qiskit_experiments.py`（不依赖 qiskit），
由那边懒加载本文件 —— 这样没装 qiskit 的机器上服务照样起得来，
只是真正执行实验时才报"后端不可用"。
"""
from __future__ import annotations
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Pauli, Statevector, random_clifford
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, ReadoutError, amplitude_damping_error, depolarizing_error, thermal_relaxation_error
from services.quantum_service.cz_metrics import TARGET_CPHASE, estimate_phase, fit_zpa_working_point, leakage_proxy, parity_from_counts, reference_subtracted, wrap_pi
from services.quantum_service.qiskit_experiments import ExperimentOutcome, QiskitRequest
_NOISY_GATES_1Q = ['h', 's', 'sdg', 't', 'tdg', 'sx', 'sxdg', 'x', 'y', 'z', 'p', 'rz', 'rx', 'ry', 'u', 'u1', 'u2', 'u3', 'id']
_NOISY_GATES_2Q = ['cx', 'swap', 'cz', 'echo']

def _sv_z(circ: QuantumCircuit) -> float:
    """无噪声态矢量的 ⟨Z⟩（确定性，不消耗 shots）。"""
    pass

def _sv_expect(circ: QuantumCircuit, pauli: str) -> float:
    """无噪声态矢量的 ⟨P⟩（实部）。"""
    pass

def _aer_counts(circ: QuantumCircuit, shots: int, seed: int, noise_model: Optional[NoiseModel]=None) -> Dict[str, int]:
    """跑一次有 shots 的测量，返回 counts。"""
    pass

def _p1(counts: Dict[str, int], shots: int) -> float:
    """P(|1⟩)（单比特 counts，键是 '0' / '1'）。"""
    pass

def _qubit_bit(key: str, qubit_index: int) -> str:
    """从 counts 的键里取某个**量子比特**对应的位。

    qiskit 的 counts 串是**高位在左**（c_{n-1}…c_1 c_0）。
    经典比特 c_q 就是量子比特 q 的测量结果（`measure([0,1],[0,1])` 时 q↔c 一一对应），
    所以量子比特 q 对应串里从右往左数第 q 个字符。
    """
    pass

def _z_from_counts(counts: Dict[str, int], shots: int, qubit_index: int=0) -> float:
    """从 counts 还原某个量子比特的 ⟨Z⟩。"""
    pass

def _fit_exp_decay(t: List[float], y: List[float]) -> Optional[float]:
    """拟合 y = exp(-t/T)，返回 T。点数不足或斜率非负时返回 None。"""
    pass

def _estimate_frequency(t: List[float], y: List[float]) -> float:
    """用 FFT 估一个初始频率（只用作拟合初值）。

    **不要用 `det_guess or 1e6` 这种写法**：det_guess=0.0 是 falsy，
    会被换成 1 MHz —— 而真实信号里根本没有 1 MHz 的成分，
    拟合就从完全错误的起点出发，最后收敛到一个纯属噪声的频率。
    """
    pass

def _fit_damped_cosine(t: List[float], y: List[float], det_guess_hz: float=0.0) -> Tuple[Optional[float], Optional[float], bool]:
    """拟合 y = A·exp(-t/T2)·cos(2π·f·t + φ)。

    返回 (T2, f, resolved)：
    - T2 / f 为 None 表示拟合失败
    - resolved=False 表示扫描窗口内不足半个周期，**频率不可分辨**，
      此时调用方应改用先验值（否则会报出一个纯噪声的频率）
    """

    def model(tt, amp, tau, freq, phase):
        pass
    pass

def _extremum_center(x: List[float], y: List[float], mode: str='max') -> Optional[float]:
    """求曲线极值位置（峰位/谷位），用相邻三点做抛物线插值细化。

    比二次多项式全局拟合稳得多 —— 谱学曲线是洛伦兹型，
    全局二次拟合会把整条曲线当成抛物线，峰位可能偏到窗口边缘。
    """
    pass

def _linear_xeb_fidelity(p_ideal: np.ndarray, p_noisy: np.ndarray) -> Optional[float]:
    """线性交叉熵基准（linear XEB）保真度 —— **对噪声一阶敏感**的那个估计量。

        F_XEB = (Σ p_i·q_i − Σ p_i²) / (Σ p_i² − 1/d)

    单比特（d = 2）时退极化噪声下这是**精确**的：

        q = (1−λ)·p + λ/d   ⇒   Σpq − 1/d = (1−λ)·(Σp² − 1/d)
        ⇒  F_XEB = 1 − λ = α^d

    所以按深度拟合 F(d) = A·α^d 就能直接读出每周期的退极化率。
    分母 Σp² − 1/d 是理想分布相对均匀分布的"可分辨度"：理想分布越接近
    (1/d, …, 1/d)，单次测量能区分的信号就越少。分母趋零时返回 None，
    由调用方跳过该条序列 —— 硬算会得到 0/0 的假保真度。

    为什么不用 Hellinger/Bhattacharyya（(Σ√(pq))²）：
    它把概率差压成平方项，2.6% 的概率差只对应 0.2% 的保真度差，
    F(d) 因此不随深度单调衰减，拟合出的 error_per_cycle 会远小于注入的噪声 ——
    指标看着"很好看"，但物理上是空的。
    """
    pass

def _detuning_response(delta_hz: np.ndarray, rabi_rate_hz: float, p_max: float=1.0) -> np.ndarray:
    """失谐驱动的跃迁概率 P_up(δ) —— 长脉冲极限（Landau-Zener）。

    P_up(δ) = Ω²/(Ω² + δ²) · p_max，Ω = 2π·rabi_rate_hz。

    选这个式子而不是有限脉宽的 sin²(Ω_eff·t/2) 形式，有两个理由：

    1. **无旁瓣**。有限脉宽公式在远离共振处会因 sin² 振荡出旁瓣，
       谱学图上就是一串假峰；洛伦兹线型才是扫描实验该有的样子。
    2. **标度自洽**。Ω 的时间单位必须和驱动时长匹配，否则整条曲线
       会被 sin² 的小角度近似压成一条平线（共振结构根本没出来）。
       这里 Ω 直接用 rabi_rate_hz 定义，HWHM 就是 rabi_rate_hz（Hz），
       与扫描窗口 df_hz 天然可比。
    """
    pass

def _population_circuit(p_up: float) -> QuantumCircuit:
    """构造一个达到指定 P(|1⟩) 的单比特线路。

    R_y(β) 作用在 |0⟩ 上给出 P(|1⟩) = sin²(β/2)，取 β = 2·arcsin(√p) 即得。
    这是"等效态制备"：驱动失谐那一段是解析算的，态的制备与测量交给 qiskit。
    """
    pass

def _build_t1(req: QiskitRequest) -> ExperimentOutcome:
    """T1 弛豫 —— amplitude damping 通道，**原生等价**。

    制备 |1⟩ → 施加衰减 γ = 1 - exp(-t/T1) → P(|1⟩) = exp(-t/T1)。
    线路就是那个物理过程，所以是 exact。
    """
    pass

def _build_ramsey(req: QiskitRequest) -> ExperimentOutcome:
    """Ramsey —— H → phase(ωt) → H，叠加相位 + phase damping。**原生等价**。"""
    pass

def _build_piamp(req: QiskitRequest) -> ExperimentOutcome:
    """π 脉冲幅度标定 —— Rabi 振荡扫描。**原生等价**（振幅→转角用线性模型）。

    旧版本用饱和模型 θ(a) = θ_sat·tanh(k·a) + 纯态 ⟨Z⟩，
    结果是 cos 的一段单调下降 —— **画出来根本不像 Rabi 振荡**，
    幅度标定也就没有物理意义。

    现在改成教科书式的线性 Rabi：
    - θ(a) = θ_max·a/amp_max（θ_max 默认 4π ⇒ 扫 2 个完整周期）
    - 纵轴用 P(|1⟩) = (1−⟨Z⟩)/2，直接读跃迁概率
    - 每个点加二项采样噪声（shots 由请求给），曲线才有实验味
    - π 脉冲 = **P1 的第一个极大值**（转角到 π，完全反转）
    """
    pass

def _build_spectroscopy(req: QiskitRequest) -> ExperimentOutcome:
    """频率扫描找共振 —— **等效模型**（qiskit 没有 VNA / 驱动频率）。

    扫描失谐 δ，测跃迁概率 P_up(δ)，峰值处即共振。
    """
    pass

def _build_pulsed_spec(req: QiskitRequest) -> ExperimentOutcome:
    """脉冲谱学 —— spectroscopy + π 泵浦脉冲。**等效模型**。

    与 spectroscopy 的区别：先做一次 π 泵浦把比特打到 |1⟩，再扫频探测。
    """
    pass

def _build_s21(req: QiskitRequest) -> ExperimentOutcome:
    """腔透射 S21 —— **等效模型**（qiskit 没有谐振腔）。

    用比特跃迁概率作为腔透射的代理：共振处透射下凹。
    """
    pass

def _build_s21_dis(req: QiskitRequest) -> ExperimentOutcome:
    """色散位移 —— **等效模型**。

    比特处于 |0⟩ / |1⟩ 时腔的共振中心相差 χ，两条曲线的峰位差即色散位移。
    """
    pass

def _build_iqraw(req: QiskitRequest) -> ExperimentOutcome:
    """IQ 原始数据 —— 单发读出的 I/Q 点云。**等效模型**。

    旧版本用「制备态 → rz(相位) → ry(π/4)」算 ⟨σx⟩/⟨σy⟩，
    但 **rz 加在 |0⟩ 或 |1⟩ 上只改全局相位**，⟨X⟩/⟨Y⟩ 与相位完全无关 ⇒
    600 个点全落在一条线上，看着像一条"噪声带"而不是两簇。
    而且误判时把坐标取反 —— 真实误判是**判决标签**错，坐标不会跑到对面去。

    现在的模型（读出色散矢量的标准写法）：
    - |0⟩ 的色散位移矢量 ≈ 0（落在原点附近）
    - |1⟩ 的位移矢量长度 `separation_amp`，方向固定（+I 轴）
    - 每次读出有一个相位抖动 θ ~ N(0, phase_sigma)，把整个矢量旋转
    - 再加各向同性的读出噪声 `readout_sigma`（簇半径）
    - 读出误判只翻**判决标签**，坐标不动
    """
    pass

def _build_single_shot(req: QiskitRequest) -> ExperimentOutcome:
    """单发读出保真度 —— 加读出翻转通道。**原生等价**。"""
    pass

def _build_swap(req: QiskitRequest) -> ExperimentOutcome:
    """SWAP 门表征 —— **原生等价**（两比特 swap 门 + Bell 基测量）。

    多比特（2026-11-19）：`req.qubit_list` 的**顺序**就是线路里两个物理比特的
    顺序 —— names[0] → 线路 qubit 0，names[1] → 线路 qubit 1。
    只给一个名字时第二个用默认 `q1`（与旧行为一致）。
    """
    pass
_CZ_PROBES = ('full', 'bell', 'parity', 'reference', 'fidelity', 'phase', 'frame', 'leakage', 'zpa')

def _cz_phase_series(req: QiskitRequest, noise_model: Optional[NoiseModel], *, apply_cz: bool, control_excited: bool, thetas: List[float], seed_base: int, cz_angle: Optional[float]=None) -> Tuple[List[float], List[float]]:
    """CZ 相位干涉序列（每个 θ 一条线路）。

    线路：control 制备 |1⟩（可选）→ target 制备 |+⟩ → CZ(0,1)（可选）→
    rz(θ, target) → H(target) → 测 target。

    理想下 P1(θ) = (1 - cos(θ + φ)) / 2，φ 是 CZ 落在 target 上的相位
    （CZ 打开时 φ = π，不打开时 φ = 0）。`cz_metrics.estimate_phase` 拟合这个模型。

    `noise_model` 传给 `_aer_counts`（None = 无噪声）。

    `cz_angle` 不为 None 时用**受控相位**代替 CZ：CP(φ) 给 target 挂 φ 的相位，
    于是实测 φ 就是传入的 `cz_angle`（CZ 本身等价于 CP(π)）。这是模拟侧
    「耦合器相位失配」的唯一入口 —— 真机上这个相位由耦合器旋钮给，不是软件设的。
    """
    pass

def _build_cz(req: QiskitRequest) -> ExperimentOutcome:
    """CZ（DCZ）门表征 —— **原生等价**（Bell 态 + CZ 相位 + 奇偶校验 + 同轮 reference 扣减）。

    真机上 CZ 是**可调耦合器门**（`cz_nodes.DCZTuner`，2 比特 + 1 耦合器），
    这里用 qiskit 原生的 `cz` 门做等价模拟：分探针各测一个量。

    探针（`params.probe`，默认 `full` = 下面全部都跑）：
      - `bell`      Bell 态检查：H(0) → CX(0,1) → Z 基测量
                    `bell_fidelity` = P00 + P11（理想 1.0），`bell_parity` = ⟨Z0Z1⟩（理想 +1）
      - `parity`    CZ 相位检查：H(0) → CX(0,1) → CZ(0,1) → H(0) → H(1) → Z 基测量
                    末两个 H 把测量基从 Z 换成 X，于是 E[z0·z1] = ⟨X0X1⟩
                    理想：CZ 把 |Φ+⟩ 翻成 |Φ−⟩，⟨X0X1⟩ = −1；没有 CZ 时 |Φ+⟩ 不变，⟨X0X1⟩ = +1
                    `cz_parity` = ⟨X0X1⟩，`cz_fidelity` = (1 - ⟨X0X1⟩)/2（理想 1.0）
      - `reference` 同一条奇偶线路去掉 CZ（**同 seed、同制备同读出**）⇒ `cz_parity_ref`（理想 +1）
      - `fidelity`  cycle + 同轮 reference 扣减：e_CZ = (e_cycle - e_ref) / (1 - e_ref)，
                    F_avg = 1 - 0.8·e_CZ ⇒ `cz_error_refsub` / `cz_gate_fidelity_avg`
      - `phase`     条件相位干涉扫描（control=|1⟩ + CZ）⇒ `cphase`（理想 π）+ `cphase_residual_rad`
      - `frame`     同一套干涉序列但不打开 CZ ⇒ `frame_residual_rad`（理想 0，即帧误差）
      - `leakage`   制备 |10⟩ 加 CZ，看 |10⟩ 还剩多少 ⇒ `cz_leakage`（理想 0）

    `probe=zpa` 工作点扫描（**模拟侧可算**）：真机上 DCZ 零点扫描要靠
    `cz_nodes` 的耦合器旋钮，软件给不出；模拟侧用「耦合器相位失配」建模：
    旋钮 u 扫过一段范围，每个 u 实测一次条件相位 φ(u)，拟合 φ 穿过 π 的
    那个 u 就是工作点偏移。口径见 `cz_metrics.fit_zpa_working_point`
    （φ(u) = target + (δ − u)，解出 δ = 工作点偏移）。
    ⇒ `zpa_point`（布尔：工作点找到 / 没找到）、`zpa_offset`（偏移量 rad，纯展示）。

    counts 键是 little-endian（'01' 表示 q0=1, q1=0），取位用 `_qubit_bit`。

    口径与上游 `vendor/openqwf/qwf/two_qubit_metrics.py` 一致：
    这里的 `bell_parity` ≡ 上游 `parity_z`，这里的 `cz_parity` ≡ 上游 `parity_x`
    （理想 CZ 相位实验 parity_x = −1 ⇒ cz_fidelity = (1 − parity_x)/2 = 1.0）。
    """
    pass

def _build_xeb(req: QiskitRequest) -> ExperimentOutcome:
    """交叉熵基准 —— 随机 Clifford 序列 vs 理想分布。**原生等价**。

    XEB 的要害是**保真度随线路深度的衰减**，不是单条线路的保真度：

        F(d) ≈ A · α^d        →    每周期错误率 ε = 1 - α

    把不同深度的序列混在一起平均，会得到一个"看起来很漂亮的平均值"，
    但它既不随深度变化，`error_per_cycle` 也就不随注入的噪声变化 ——
    指标在物理上是空的。这里按深度分层测 F(d)，再对 log F(d) 做直线拟合。

    估计量用**线性 XEB**（见 `_linear_xeb_fidelity`），它对退极化噪声一阶敏感、
    在单比特下精确满足 F(d)=α^d。Hellinger/Bhattacharyya 那种 (Σ√(pq))²
    是二次敏感的：概率差 2.6% 只给 0.2% 的保真度差，F(d) 既不随深度单调衰减，
    拟合出的 error_per_cycle 也会比注入的噪声小一个量级 —— 指标是空的。
    """
    pass

def _build_allxy(req: QiskitRequest) -> ExperimentOutcome:
    """AllXY —— 门误差组合扫描。**等效模型**（用退极化噪声代表门误差）。

    经典 AllXY 序列（脉冲串）与各自的理想期望值；实测值与理想值的偏离即误差。
    """
    pass

def _build_drag_calibrate(req: QiskitRequest) -> ExperimentOutcome:
    """DRAG 系数标定 —— **等效模型**（qiskit 无三能级，用"泄漏旗标"代理）。

    两个比特：q0 = 计算比特，q1 = 泄漏旗标。
    - 泄漏概率 p_leak(α) = k·(α − α_opt)²
    - 相位误差 φ(α) = c·α（DRAG 的正交分量带来的相干误差）
    扫 α，取保真度最高处作为 optimal_drag。

    多比特（2026-11-19）：`req.qubit_list[0]` 是计算比特，`[1]` 是泄漏旗标。
    """
    pass
