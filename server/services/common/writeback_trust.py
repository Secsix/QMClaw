# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/writeback_trust.py — A2 写入前指标交叉判断（纯函数，可离线单测）

目标：写入参数前，用「QWF 外指标」交叉校验证据是否可信，避免只凭实验自身指标
就写参数。本模块只判定、不执行任何写操作，不 import 厂商库、不碰写闸门实现。

证据摘要（takeaway from run / run 产物）结构约定 —— 全部由调用方传入，缺字段即
fail-closed（trusted=False，reason 写明缺什么），绝不用伪造/占位数据补齐：

- ``source``: str，run 的实际后端来源。仅 ``labrad``（或 ``lqcs``）为可信真机；
  ``qiskit`` / ``offline_sim`` / ``demo`` / ``fallback`` / 缺失 → 硬检查不通过。
- ``metrics``: dict，实验自身指标（至少 contrast / t1_us / r2 三者齐全）；
  每个指标必须落在物理合理区间（见 PHYSICAL_RANGES），否则硬检查不通过。
- ``recent_runs``: list[dict]，近 N 次同类实验的指标（至少 2 条，含本次），
  每条至少含 contrast / t1_us / r2；与本次的偏差超过阈值 → 一致性硬检查不通过。
- ``snapshots``: dict，写入前后寄存器快照（``before`` / ``after`` 或
  ``before_qwf`` / ``before_node`` 两种称呼），至少 1 个 dict；用于证明
  「前后快照差异」证据确实被采集（A3 回滚链路会进一步使用）。

输出：``{"trusted": bool, "score": float, "checks": [...], "reason": str}``
任一硬检查不通过 → trusted=False；score 为 0..1 的通过比例（仅诊断，不单独放行）。
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
TRUSTED_SOURCES = ('labrad', 'lqcs')
PHYSICAL_RANGES: Dict[str, Tuple[float, float]] = {'contrast': (0.0, 1.0), 't1_us': (0.0, 10000.0), 'r2': (0.0, 1.0)}
RECENT_CONSISTENCY_MAX_REL = 0.25
MIN_RECENT_RUNS = 2
METRIC_ALIASES: Dict[str, Tuple[str, ...]] = {'contrast': ('contrast', 'readout_contrast', 'readout_fidelity'), 't1_us': ('t1_us', 'T1', 't1', 'T1_us'), 'r2': ('r2', 'r_squared', 'rsquared', 'fit_r2', 'R2')}
SNAPSHOT_KEYS = ('before', 'after', 'before_qwf', 'before_node')

def _number(value: Any) -> Optional[float]:
    pass

def _metric(mapping: Mapping[str, Any], name: str) -> Optional[float]:
    pass

def _check(name: str, passed: bool, detail: str) -> Dict[str, Any]:
    pass

def evaluate_trust(evidence: Optional[Mapping[str, Any]]=None, min_recent_runs: int=MIN_RECENT_RUNS, max_rel_deviation: float=RECENT_CONSISTENCY_MAX_REL) -> Dict[str, Any]:
    """交叉判断本次 run 证据是否可信（只判定，不写、不连硬件、不打网络）。

    Args:
        evidence: run 证据摘要（结构见模块 docstring）。None / 非 dict 视为缺全部字段。
        min_recent_runs: 近 N 次同类实验最少条数（含本次），默认 2。
        max_rel_deviation: 一致性相对偏差上限，默认 0.25。

    Returns:
        {"trusted", "score", "checks":[{name,passed,detail}], "reason"}。
        任一硬检查不通过 → trusted=False；reason 列出所有失败检查名和原因。
    """
    pass
