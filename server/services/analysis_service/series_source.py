# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""真机 DataVault 直读取数（只读）。

背景
----
真机实验的数据集落在厂商 DataVault 里，编号是**裸号**（如 ``5210``），
而本仓离线库的编号是「日期_编号」（如 ``<SESSION_ID>``）。
``analysis_service`` 的 ``POST /fit`` 原先只查离线库，于是真机 run 的
analysis 节点一律报 ``Dataset not found: 5210``（2026-12-17 真机 run 的
5 个失败步全是这个原因）。

本模块负责三件事，**全部只读，不下发任何真机指令、不改任何配置**：

1. **裸号 → 文件**：用 ``lqcs.datavault_root`` + 会话路径定位 DataVault 目录，
   按序号找到 ``05210 - <QUBIT_ID>%c IQraw.hdf5`` 这样的文件；
2. **按 kind 选列**：DataVault 的列名写在 attrs 里（``Independent0.label`` /
   ``Dependent0.label``），本模块按 ``server/config/lab_criteria.json`` 的口径
   选 x / y 列（不再默认拿 ``f0``/``f1``——那会把 T1 拟合成 ``P1 | I``、
   把 Ramsey 拟合成 ``Amplitude``）；
3. **单位换算**：``delay`` 在厂商数据里是 **ns**，仓库口径是 **µs**；
   这里统一换算，换算记录在返回值的 ``unit_notes`` 里。

列选择口径（``lab_criteria.json``）::

    t1      indep=['delay']            deps=['P1 | I', 'P1 | X']  → y='P1 | X'，c 固定为 mean('P1 | I')
    t2_star indep=['delay']            deps=[... 'P1' ...]        → y='P1'
    xeb     indep=['k', 'm']           deps=['P0', 'P1']          → x='m'（按门深聚合），y='P1'
    iqraw   indep=['stats']            deps=['Is | I', ...]      → y='Is | I'（aux='Is | X'）
"""
from __future__ import annotations
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
from . import datavault
from . import fitting
NS_PER_US = 1000.0
_COLUMN_PLAN: Dict[str, Dict[str, Tuple[str, ...]]] = {'t1': {'x': ('delay',), 'y': ('P1 | X',), 'aux': ('P1 | I',)}, 'ramsey': {'x': ('delay',), 'y': ('P1',), 'aux': ()}, 'ramsey_df': {'x': ('delay',), 'y': ('P1',), 'aux': ()}, 'ramsey_t2': {'x': ('delay',), 'y': ('P1',), 'aux': ()}, 't2_echo': {'x': ('delay',), 'y': ('P1',), 'aux': ()}, 'spinecho_t2': {'x': ('delay',), 'y': ('P1',), 'aux': ()}, 'iqraw': {'x': ('stats',), 'y': ('Is | I',), 'aux': ('Is | X',)}, 'single_shot': {'x': ('stats',), 'y': ('Is | I',), 'aux': ('Is | X',)}, 'xeb': {'x': ('m',), 'y': ('P1',), 'aux': ('P0',)}, 's21': {'x': ('freq',), 'y': ('P1', 'deviation'), 'aux': ()}, 's21_dis': {'x': ('freq',), 'y': ('P1', 'deviation'), 'aux': ()}, 's21_zpa2d': {'x': ('freq', 'zpa'), 'y': ('P1', 'deviation'), 'aux': ()}, 'spectroscopy': {'x': ('freq',), 'y': ('P1', 'deviation'), 'aux': ()}, 'spectroscopy_auto': {'x': ('freq',), 'y': ('P1', 'deviation'), 'aux': ()}, 'pulsed_spec': {'x': ('freq',), 'y': ('P1', 'deviation'), 'aux': ()}, 'piamp': {'x': ('piAmp', 'df'), 'y': ('P1',), 'aux': ()}, 'time_rabi': {'x': ('piAmp', 'df'), 'y': ('P1',), 'aux': ()}, 'rabi': {'x': ('piAmp', 'df'), 'y': ('P1',), 'aux': ()}, 'drag_calibrate': {'x': ('drag', 'df'), 'y': ('P1',), 'aux': ()}}
_EXP_TO_KIND: Dict[str, str] = {'t1': 't1', 'ramsey': 'ramsey', 'ramsey_df': 'ramsey_df', 'ramsey_t2': 'ramsey_t2', 'spinecho_t2': 'spinecho_t2', 'iqraw': 'iqraw', 'xeb': 'xeb', 's21': 's21', 's21_dis': 's21_dis', 's21zpa2d': 's21_zpa2d', 'spectroscopy': 'spectroscopy', 'pipulse': 'piamp', 'pipulse_df': 'piamp', 'drag_calibrate': 'drag_calibrate'}

def kind_from_exp(exp: Optional[str]) -> Optional[str]:
    """从 DataVault 文件名的实验名（``Ramsey df`` / ``XEB reference``）推 kind。"""
    pass

def vault_root(root: Optional[str]=None) -> Optional[Path]:
    """DataVault 根目录：``lqcs.datavault_root``（system.json / system.local.json）。"""
    pass

def session_dir(session_path: Optional[Sequence[Any]]=None, root: Optional[str]=None) -> Optional[Path]:
    """把会话路径（``["", "<LAB_ID>", "test", "<SESSION_ID>"]``）解析成磁盘目录。

    DataVault 目录物理名带 ``.dir`` 后缀（``<LAB_ID>.dir/test.dir/...``），
    逐段自动补后缀；目录不存在时返回 None。
    """
    pass

def find_dataset_file(session_path: Optional[Sequence[Any]]=None, dataset_id: Any=None, root: Optional[str]=None) -> Optional[Path]:
    """按**裸号**找 DataVault 里的数据文件（如 ``5210`` → ``05210 - <QUBIT_ID>%c IQraw.hdf5``）。

    只读：只做 glob，不写不删。
    """
    pass

def resolve_kind(kind: Optional[str], exp: Optional[str]=None) -> str:
    """定 kind：**文件名里的实验名优先**，其次调用方给的 kind。

    为什么以文件名为准：列语义由"哪个实验产生这份数据"决定。真机 run 里
    stage 名与厂商实验名不一定对得上（``alphafine`` 这一步实际落的是
    ``Ramsey df`` 数据集），此时按文件名选列才不会把 ``Amplitude`` 当成
    读出概率来拟合。
    """
    pass

def _split_labels(attrs: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """把 attrs 里的列名拆成 (独立变量, 因变量) 两组（按编号顺序）。"""
    pass

def _pick(candidates: Sequence[str], columns: Dict[str, Any]) -> Optional[str]:
    pass

def _aggregate_by_x(x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """按 x 分组取 y 均值（XEB 每个 k 有多条 m 记录，先聚合再拟合）。"""
    pass

def load_series(path: Any, kind: Optional[str]=None) -> Dict[str, Any]:
    """读一个 DataVault 数据集，返回按 kind 选好的 ``(x, y)`` 与元信息。

    返回::

        {"x": np.ndarray, "y": np.ndarray, "x_label": str, "y_label": str,
         "aux": {label: np.ndarray}, "fixed_offset": float | None,
         "kind": str, "qubit": str, "experiment_type": str,
         "unit_notes": [str], "warnings": [str]}
    """
    pass

def series_for_dataset(dataset_id: Any, kind: Optional[str]=None, session_path: Optional[Sequence[Any]]=None, root: Optional[str]=None) -> Optional[Dict[str, Any]]:
    """裸号 → DataVault 直读；找不到返回 None（调用方决定回落）。"""
    pass
