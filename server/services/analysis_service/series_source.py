"""真机 DataVault 直读取数（只读）。

背景
----
真机实验的数据集落在厂商 DataVault 里，编号是**裸号**（如 ``5210``），
而本仓离线库的编号是「日期_编号」（如 ``20251103_00001``）。
``analysis_service`` 的 ``POST /fit`` 原先只查离线库，于是真机 run 的
analysis 节点一律报 ``Dataset not found: 5210``（2026-12-17 真机 run 的
5 个失败步全是这个原因）。

本模块负责三件事，**全部只读，不下发任何真机指令、不改任何配置**：

1. **裸号 → 文件**：用 ``lqcs.datavault_root`` + 会话路径定位 DataVault 目录，
   按序号找到 ``05210 - q2ld3%c IQraw.hdf5`` 这样的文件；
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

#: ns → µs 的换算系数（厂商 delay 列是 ns，仓库口径是 µs）
NS_PER_US = 1000.0

#: kind → 列选择计划：x 候选、y 候选、aux 候选（按顺序取第一个存在的）
_COLUMN_PLAN: Dict[str, Dict[str, Tuple[str, ...]]] = {
    # T1：y 取激发后的读出 'P1 | X'；'P1 | I' 是基线，用作固定 offset
    "t1": {"x": ("delay",), "y": ("P1 | X",), "aux": ("P1 | I",)},
    # Ramsey 族：阻尼余弦，y 取读出概率
    "ramsey": {"x": ("delay",), "y": ("P1",), "aux": ()},
    "ramsey_df": {"x": ("delay",), "y": ("P1",), "aux": ()},
    "ramsey_t2": {"x": ("delay",), "y": ("P1",), "aux": ()},
    "t2_echo": {"x": ("delay",), "y": ("P1",), "aux": ()},
    "spinecho_t2": {"x": ("delay",), "y": ("P1",), "aux": ()},
    # IQ 单发：I 轴单发值（aux 给 X 制备列，算 contrast 用）
    "iqraw": {"x": ("stats",), "y": ("Is | I",), "aux": ("Is | X",)},
    "single_shot": {"x": ("stats",), "y": ("Is | I",), "aux": ("Is | X",)},
    # XEB：m 是门深（同一 m 下有多条随机线路 k），按 m 聚合存活概率
    "xeb": {"x": ("m",), "y": ("P1",), "aux": ("P0",)},
    # 谐振腔 / 比特谱：扫频，y 取读出概率（峰或谷由拟合器判）
    "s21": {"x": ("freq",), "y": ("P1", "deviation"), "aux": ()},
    "s21_dis": {"x": ("freq",), "y": ("P1", "deviation"), "aux": ()},
    "s21_zpa2d": {"x": ("freq", "zpa"), "y": ("P1", "deviation"), "aux": ()},
    "spectroscopy": {"x": ("freq",), "y": ("P1", "deviation"), "aux": ()},
    "spectroscopy_auto": {"x": ("freq",), "y": ("P1", "deviation"), "aux": ()},
    "pulsed_spec": {"x": ("freq",), "y": ("P1", "deviation"), "aux": ()},
    # 幅度扫描（Rabi / π 脉冲）
    "piamp": {"x": ("piAmp", "df"), "y": ("P1",), "aux": ()},
    "time_rabi": {"x": ("piAmp", "df"), "y": ("P1",), "aux": ()},
    "rabi": {"x": ("piAmp", "df"), "y": ("P1",), "aux": ()},
    "drag_calibrate": {"x": ("drag", "df"), "y": ("P1",), "aux": ()},
}

#: DataVault 文件名里的实验名 → kind（厂商命名 → 仓库 kind）
_EXP_TO_KIND: Dict[str, str] = {
    "t1": "t1",
    "ramsey": "ramsey",
    "ramsey_df": "ramsey_df",
    "ramsey_t2": "ramsey_t2",
    "spinecho_t2": "spinecho_t2",
    "iqraw": "iqraw",
    "xeb": "xeb",
    "s21": "s21",
    "s21_dis": "s21_dis",
    "s21zpa2d": "s21_zpa2d",
    "spectroscopy": "spectroscopy",
    "pipulse": "piamp",
    "pipulse_df": "piamp",
    "drag_calibrate": "drag_calibrate",
}


def kind_from_exp(exp: Optional[str]) -> Optional[str]:
    """从 DataVault 文件名的实验名（``Ramsey df`` / ``XEB reference``）推 kind。"""
    if not exp:
        return None
    key = str(exp).strip().lower().replace(" ", "_").replace("-", "_")
    if key.endswith("_reference"):
        key = key[: -len("_reference")]
    if key in _EXP_TO_KIND:
        return _EXP_TO_KIND[key]
    normalized = fitting.normalize_kind(key)
    if normalized in fitting.FITTERS:
        return normalized
    # 兜底：厂商命名里带后缀的实验名（s21zpa2d / spectroscopy_auto ...）
    for needle, kind in (
        ("s21", "s21"),
        ("spectro", "spectroscopy"),
        ("ramsey", "ramsey"),
        ("t1", "t1"),
        ("iq", "iqraw"),
        ("xeb", "xeb"),
        ("pipulse", "piamp"),
        ("rabi", "piamp"),
    ):
        if needle in key:
            return kind
    return None


# ── 路径解析 ──────────────────────────────────────────────────────────────


def vault_root(root: Optional[str] = None) -> Optional[Path]:
    """DataVault 根目录：``lqcs.datavault_root``（system.json / system.local.json）。"""
    if root:
        return Path(root)
    try:
        from ..common.config import load_system_config

        gw = (load_system_config().get("lqcs") or {}).get("gateway") or {}
    except Exception:  # noqa: BLE001
        gw = {}
    raw = gw.get("datavault_root") or ""
    return Path(raw) if raw else None


def session_dir(
    session_path: Optional[Sequence[Any]] = None,
    root: Optional[str] = None,
) -> Optional[Path]:
    """把会话路径（``["", "LQHL", "test", "20251103_LD_SQ"]``）解析成磁盘目录。

    DataVault 目录物理名带 ``.dir`` 后缀（``LQHL.dir/test.dir/...``），
    逐段自动补后缀；目录不存在时返回 None。
    """
    base = vault_root(root)
    if base is None or not base.exists():
        return None
    parts = [str(p).strip() for p in (session_path or []) if str(p).strip()]
    current = base
    for seg in parts:
        candidate = current / (seg + ".dir")
        current = candidate if candidate.is_dir() else (current / seg)
    return current if current.is_dir() else None


def find_dataset_file(session_path: Optional[Sequence[Any]] = None,
                      dataset_id: Any = None,
                      root: Optional[str] = None) -> Optional[Path]:
    """按**裸号**找 DataVault 里的数据文件（如 ``5210`` → ``05210 - q2ld3%c IQraw.hdf5``）。

    只读：只做 glob，不写不删。
    """
    number = str(dataset_id or "").strip()
    if not number.isdigit():
        return None
    folder = session_dir(session_path, root)
    if folder is None:
        return None
    value = int(number)
    patterns = [f"{value:05d} - *.hdf5", f"{value} - *.hdf5"]
    patterns += [f"{value:0{width}d} - *.hdf5" for width in range(1, 9)]
    for pattern in patterns:
        hits = sorted(folder.glob(pattern))
        if hits:
            return hits[0]
    # 兜底：逐个文件按序号匹配（文件名序号可能不是零填充的）
    for path in sorted(folder.glob("*.hdf5")):
        parsed = datavault.parse_name(path)
        if parsed and parsed[0] == value:
            return path
    return None


def resolve_kind(kind: Optional[str], exp: Optional[str] = None) -> str:
    """定 kind：**文件名里的实验名优先**，其次调用方给的 kind。

    为什么以文件名为准：列语义由"哪个实验产生这份数据"决定。真机 run 里
    stage 名与厂商实验名不一定对得上（``alphafine`` 这一步实际落的是
    ``Ramsey df`` 数据集），此时按文件名选列才不会把 ``Amplitude`` 当成
    读出概率来拟合。
    """
    file_kind = fitting.normalize_kind(kind_from_exp(exp) or "")
    requested = fitting.normalize_kind(kind or "")
    if file_kind and file_kind in fitting.FITTERS:
        return file_kind
    if requested and requested in fitting.FITTERS:
        return requested
    return file_kind or requested


# ── 读数 ──────────────────────────────────────────────────────────────────


def _split_labels(attrs: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """把 attrs 里的列名拆成 (独立变量, 因变量) 两组（按编号顺序）。"""
    indep: List[Tuple[int, str]] = []
    deps: List[Tuple[int, str]] = []
    for key, value in attrs.items():
        text = str(key)
        if text.startswith("Independent") and text.endswith(".label"):
            try:
                indep.append((int(text[len("Independent"):-len(".label")]), str(value)))
            except ValueError:
                continue
        elif text.startswith("Dependent") and text.endswith(".label"):
            try:
                deps.append((int(text[len("Dependent"):-len(".label")]), str(value)))
            except ValueError:
                continue
    indep.sort()
    deps.sort()
    return [label for _, label in indep], [label for _, label in deps]


def _pick(candidates: Sequence[str], columns: Dict[str, Any]) -> Optional[str]:
    for label in candidates or ():
        if label in columns:
            return label
    return None


def _aggregate_by_x(x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """按 x 分组取 y 均值（XEB 每个 k 有多条 m 记录，先聚合再拟合）。"""
    unique, inverse = np.unique(x, return_inverse=True)
    if unique.size == x.size:
        return x, y
    sums = np.zeros(unique.size, dtype=float)
    counts = np.zeros(unique.size, dtype=float)
    np.add.at(sums, inverse, y)
    np.add.at(counts, inverse, 1.0)
    means = sums / np.maximum(counts, 1.0)
    return unique, means


def load_series(path: Any, kind: Optional[str] = None) -> Dict[str, Any]:
    """读一个 DataVault 数据集，返回按 kind 选好的 ``(x, y)`` 与元信息。

    返回::

        {"x": np.ndarray, "y": np.ndarray, "x_label": str, "y_label": str,
         "aux": {label: np.ndarray}, "fixed_offset": float | None,
         "kind": str, "qubit": str, "experiment_type": str,
         "unit_notes": [str], "warnings": [str]}
    """
    file_path = Path(path)
    parsed = datavault.parse_name(file_path)
    index, qubit, exp = parsed if parsed else (0, "", "")
    ds = datavault.read_dataset(
        datavault.Dataset(index=index, qubit=qubit, exp=exp, path=file_path)
    )
    indep_labels, dep_labels = _split_labels(ds.attrs)
    kind_key = resolve_kind(kind, exp)
    plan = _COLUMN_PLAN.get(kind_key, {})

    columns = ds.columns
    x_label = _pick(plan.get("x", ()), columns)
    y_label = _pick(plan.get("y", ()), columns)
    if x_label is None or y_label is None:
        # 没命中计划：退回「第一个独立变量 + 第一个因变量」
        x_label = x_label or (indep_labels[0] if indep_labels else None)
        y_label = y_label or (dep_labels[0] if dep_labels else None)
    if x_label is None or y_label is None:
        raise ValueError(f"数据集没有可用的 x/y 列：{file_path.name}")

    x = np.asarray(columns[x_label], dtype=float)
    y = np.asarray(columns[y_label], dtype=float)

    unit_notes: List[str] = []
    if x_label == "delay":
        x = x / NS_PER_US
        unit_notes.append(f"delay 列原为 ns，已换算为 µs（×1/{NS_PER_US:g}）")

    aux: Dict[str, np.ndarray] = {}
    for label in plan.get("aux", ()) or ():
        if label in columns:
            aux[label] = np.asarray(columns[label], dtype=float)

    fixed_offset: Optional[float] = None
    if kind_key == "t1" and "P1 | I" in columns:
        baseline = np.asarray(columns["P1 | I"], dtype=float)
        fixed_offset = float(np.nanmean(baseline))
        unit_notes.append(
            "T1 固定 offset c = mean('P1 | I')（lab_criteria: exponential_with_fixed_offset）"
        )

    warnings: List[str] = []
    if kind_key == "xeb":
        x, y = _aggregate_by_x(x, y)
        warnings.append(
            "XEB 判据按 lab_criteria 走厂商 px.XEB；此处为按门深 m 聚合的离线衰减拟合，仅供参考"
        )
    if kind_key == "iqraw" and "Is | X" in aux:
        warnings.append("contrast 按 lab_criteria 用 'Is | I' 与 'Is | X' 两列计算")

    return {
        "x": x,
        "y": y,
        "x_label": x_label,
        "y_label": y_label,
        "aux": aux,
        "fixed_offset": fixed_offset,
        "kind": kind_key,
        "qubit": qubit,
        "experiment_type": exp,
        "dataset_index": index,
        "file_path": str(file_path),
        "unit_notes": unit_notes,
        "warnings": warnings,
    }


def series_for_dataset(
    dataset_id: Any,
    kind: Optional[str] = None,
    session_path: Optional[Sequence[Any]] = None,
    root: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """裸号 → DataVault 直读；找不到返回 None（调用方决定回落）。"""
    path = find_dataset_file(session_path, dataset_id, root)
    if path is None:
        return None
    return load_series(path, kind)
