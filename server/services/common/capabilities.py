# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/capabilities.py — 能力探测（静态 AST，不 import 硬件栈）

为什么需要它（_local/docs/ARCHITECTURE_ROADMAP.md §2.2 / §3 问题⑤）：
能力基线（"这台机器上哪些实验函数真的能调"）不能只写死在一台机器上 ——
2026-11-19 就因为基线过期，把 4 个**真实存在**的函数（spectroscopy_iq /
time_rabi / iqcenter / impa_gain）误判成"运行时不存在"。

现在的做法：
- 用 `ast` **静态解析 .py 源码**拿到"源码里有什么功能"；
- 与"运行时实际导出了什么"比对（`KNOWN_RUNTIME_EXPORTS` 基线，
  或用 `probe_runtime_exports()` 到装了 lqms 的解释器里现场探一次）；
- 输出 `missing_in_runtime`，让上层（lint / 端口层 / 目标求解）能提前知道"这个实验跑不了"。

**2026-11-19 实测结论**（<PATH>，编译版 .pyd）：
sq_nodes 导出 35 个公开名字（22 个实验函数），**只缺 `pidf21`**。
双比特能力在另一个模块 `cz_nodes.DCZTuner`（类方法 + 需要耦合器），见 `TWO_QUBIT_VENDOR`。

约束：纯标准库；不 import lqms（避免 torch/MKL DLL 冲突与启动开销）；
不碰 LabRAD → 可在 CI / 影子实例离线跑。
"""
from __future__ import annotations
import ast
import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Optional
KNOWN_RUNTIME_EXPORTS: Dict[str, List[str]] = {'lqms.measure.tuners.sq_nodes': ['ERROR_COLOR', 'INFO_COLOR', 'QuantumObject', 'WARN_COLOR', 'basex', 'colorama', 'convertUnits', 'impa_gain', 'iqcenter', 'iqraw', 'np', 'ph', 'piamp', 'pidf', 'plt', 'pulse_shape', 'pulse_shape_ramsey', 'ramsey_df', 'ramsey_t2', 's21', 's21_dis', 's21_power2d', 's21_zpa2d', 'set_pi', 'smt_experiment', 'spectroscopy', 'spectroscopy_auto', 'spectroscopy_iq', 'spinecho_t2', 'st', 't1', 'test_timing_xyz', 'time_rabi', 'util', 'xeb'], 'lqms.measure.tuners.base_experiment': ['AlphaFine', 'AutoScanExperiment', 'BaseExperiment', 'BasicTuner', 'Dataset', 'IQraw', 'MultiTypeExperiment', 'PiAmpFine', 'PiPulse', 'PulseShape', 'PulseShapeFreq', 'PulseShapeRamsey', 'Qubit', 'Ramsey', 'ResonatorPhotonDecay', 'S21', 'Spectroscopy', 'SpectroscopyAuto', 'SpinEchoCPMG', 'T1', 'TimingXYZ', 'XEB'], 'lqms.measure.tuners.cz_nodes': ['DCZTuner', 'Dataset', 'DiskDict', 'KeyDictCoupler', 'KeyDictQubit', 'MultiDCZTuner', 'QuantumObject', 'Qubit', 'SMTRunner']}
KNOWN_MISSING: List[str] = ['pidf21']
TWO_QUBIT_VENDOR: Dict[str, Dict[str, Any]] = {'lqms.measure.tuners.cz_nodes': {'class': 'DCZTuner', 'init': "DCZTuner(qubits, gate_name='DCZGate', overwrite=False)", 'requires_coupler': True, 'coupler_index': 2, 'methods': ['initialize_gate', 'swap11to20', 'interaction', 'find_zpa_c_half_cycle', 'find_zpa_q', 'zpa_c_m', 'zpa_q_m', 'sweep_sq_phase', 'swap11to20_sq_phase', 'gate_time_m', 'zpa_q_czecho', 'zpa_c_czecho', 'gate_time_czecho', 'sq_phase_xeb', 'run_xeb', 'tune'], 'experiment_classes': ['TQExperiment', 'Swap11to20', 'Swap11to20Entanglement', 'Swap11to20SQphase', 'CZEcho', 'CZXeb', 'Interaction', 'CriticalZpaC'], 'batch': ['MultiDCZTuner', 'SMTRunner'], 'dsl_support': True, 'note': 'DSL 侧已能表达双比特动作（词表项 cz.dcz 带 coupler 字段）；厂商 DCZTuner 的类方法本身仍无一一对应的词表项，执行层走 cz.dcz + probe 参数分阶段代替。'}}

def find_lqms_root() -> Optional[str]:
    """在 sys.path 中找到 lqms 包目录（不 import 它）。"""
    pass

def scan_defs(path: str) -> List[str]:
    """静态解析一个 .py 文件，返回其中定义的顶层函数与类名。"""
    pass

def discover_shadowed(tuners_dir: str) -> List[Dict[str, Any]]:
    """找出"同目录下 .pyd 与 .py 并存"的模块（.pyd 优先被导入 → 遮蔽 .py）。"""
    pass

def probe_runtime_exports(module_name: str, python_executable: Optional[str]=None, timeout: int=30) -> Optional[List[str]]:
    """现场探一次运行时到底导出了什么。

    **用子进程**跑，不在本进程 import lqms —— 避免 torch/MKL DLL 冲突
    和几百 MB 的启动开销（本模块的硬约束）。

    探不到（没装 lqms / 解释器不对 / 超时）→ 返回 `None`，
    调用方回落到 `KNOWN_RUNTIME_EXPORTS` 基线。

    Args:
        module_name: 如 `lqms.measure.tuners.sq_nodes`
        python_executable: 装了 lqms 的解释器；默认当前解释器
            （服务进程的解释器通常**没有** lqms → 探不到是正常的）
        timeout: 秒
    """
    pass

def capability_report(lqms_root: Optional[str]=None, probe: bool=False, python_executable: Optional[str]=None) -> Dict[str, Any]:
    """生成能力报告。

    Args:
        lqms_root: lqms 包目录（默认在 sys.path 里找）
        probe: 是否现场探测运行时导出（起子进程，慢一点；默认关）

    Returns:
        {
          "lqms_root": str|None,
          "shadowed_modules": [...],
          "capabilities": {module: {"source_functions":[...], "runtime_exports":[...],
                                     "missing_in_runtime":[...], "runtime_source": "probe"|"baseline"}},
          "known_missing": [...],
          "two_qubit_vendor": {...},
          "verdict": "degraded" | "ok",
          "note": "...",
        }
    """
    pass

def unavailable_experiments(report: Optional[Dict[str, Any]]=None) -> List[str]:
    """返回因能力缺失而不可用的实验函数名清单（供 lint / 前端置灰）。"""
    pass
