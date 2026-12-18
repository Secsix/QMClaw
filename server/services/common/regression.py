# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""回放回归（QMClaw Architecture Roadmap §2.6 Replay → CI 覆盖真机链路）。

思路
----
真机 fixture 里同时记着两件事：

* **真机当时的结果**（``registry_after``）：厂商实验实际把哪些键改成了什么；
* **仿真结果**（``simulate(code, registry_before)``）：我们以为它会改什么。

两者的差就是**厂商语义漂移**。把这套比对做成一个可批量跑的回归，
CI 每次跑一遍：有漂移就红，等于"厂商换了行为/我们的语义模型过期了"会立刻暴露，
而不是等真机跑偏了才发现。

本模块**不连设备**，纯离线；fixture 缺失时给出 ``empty`` 结论而不是假装通过。
"""
from __future__ import annotations
import os
from typing import Any, Dict, Iterable, List, Optional
from .replay import ReplayStore, replay_fixture
DRIFT_LABELS = {'simulated_only': '仿真以为会改，真机没改', 'recorded_only': '真机改了，仿真没预测到', 'value_mismatch': '两边都改了，但值不一样'}

def classify_fixture(fixture: Dict[str, Any]) -> Dict[str, Any]:
    """回放单个 fixture，返回一条可读的用例结论。"""
    pass

def run_regression(fixtures: Iterable[Dict[str, Any]], *, max_drift: int=0) -> Dict[str, Any]:
    """批量回放，返回一份回归结论。

    ``max_drift``：允许的漂移条数上限（默认 0 = 一条漂移就红）。
    """
    pass

def load_fixtures(directory: Optional[str]=None, limit: int=50, store: Optional[ReplayStore]=None) -> List[Dict[str, Any]]:
    """从 fixture 目录读回 fixture 全量内容（list 只给摘要，这里补齐）。

    可以传入外部 ``store``，保证列目录和读内容用的是**同一个**实例 ——
    否则两个实例各自的降级状态可能不同，报告就会指错目录。
    """
    pass

def regression_from_directory(directory: Optional[str]=None, limit: int=50, max_drift: int=0) -> Dict[str, Any]:
    """端到端：读目录 → 回放 → 出结论。"""
    pass

def format_report(report: Dict[str, Any]) -> str:
    """人读的报告（CLI 用）。"""
    pass
__all__ = ['DRIFT_LABELS', 'classify_fixture', 'format_report', 'load_fixtures', 'regression_from_directory', 'run_regression']
