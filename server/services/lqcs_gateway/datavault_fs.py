# -*- coding: utf-8 -*-
"""DataVault 文件系统直读 —— 无 LabRAD 依赖的历史实验数据浏览。

厂商 DataVault 用文件系统后端（实测逆向确认）:
  <root>/<User>.dir/<sample>.dir/<session>.dir/<NNNNN> - <name>.hdf5
  session 目录含 session.ini（[File System] counter / [Information] created）
  hdf5 内: /DataVault 结构化数组，列名 f0..fN（带 attrs 元信息）

只读红线: 本模块对 DataVault 目录只做读操作。
"""
import configparser
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

_H5_SUFFIXES = {".hdf5", ".h5"}
_DIR_SUFFIX = ".dir"


def _resolve(root: str, rel: str) -> Path:
    """把相对路径解析到 root 下，拒绝逃逸（.. / 绝对路径 / 盘符）。

    DataVault 目录物理名带 .dir 后缀（LQHL.dir/test.dir/...），而 API 层用
    不带后缀的逻辑名（LQHL/test/...）。这里逐段自动补 .dir：段名目录不存在
    而同名 .dir 目录存在时优先 .dir；显式写了 .dir 的段原样使用。
    """
    if not root:
        raise ValueError("lqcs.datavault_root 未配置（system.json lqcs 块）")
    base = Path(root).resolve()
    rel_clean = (rel or "").strip("/\\").replace("\\", "/")
    if rel_clean:
        # 逐段拒绝 .. 与盘符
        segs = []
        for seg in rel_clean.split("/"):
            if seg in ("..", ".") or (len(seg) > 1 and seg[1] == ":"):
                raise ValueError(f"非法路径段: {seg}")
            segs.append(seg)
        p = base
        for seg in segs:
            cand_plain = p / seg
            cand_dir = p / (seg + _DIR_SUFFIX)
            if cand_dir.is_dir() and not cand_plain.is_dir():
                p = cand_dir
            else:
                p = cand_plain
        p = p.resolve()
    else:
        p = base
    if not (p == base or base in p.parents):
        raise ValueError("路径逃逸被拒绝")
    return p


def list_sessions(gw: Dict[str, Any], user: Optional[str] = None) -> Dict[str, Any]:
    """枚举 users（root 下一级）或某 user 下的 sample/session。"""
    root = gw.get("datavault_root") or ""
    base = _resolve(root, "")
    if not base.exists():
        return {"error": f"datavault_root 不存在: {base}", "available": False}
    if user is None:
        users = sorted({d.name[:-len(_DIR_SUFFIX)] for d in base.iterdir()
                        if d.is_dir() and d.name.endswith(_DIR_SUFFIX)})
        return {"ok": True, "root": str(base), "users": users}
    user_dir = _resolve(root, user)
    if not user_dir.exists():
        return {"error": f"user 不存在: {user}", "available": False}
    samples = sorted({d.name[:-len(_DIR_SUFFIX)] for d in user_dir.iterdir()
                      if d.is_dir() and d.name.endswith(_DIR_SUFFIX)})
    return {"ok": True, "user": user, "samples": samples}


def _session_dirs(sample_dir: Path) -> List[Path]:
    return sorted([d for d in sample_dir.iterdir()
                   if d.is_dir() and d.name.endswith(_DIR_SUFFIX)])


def list_datasets(gw: Dict[str, Any], rel: str) -> Dict[str, Any]:
    """枚举 rel 路径下的子目录（groups）与 hdf5 数据集。"""
    root = gw.get("datavault_root") or ""
    p = _resolve(root, rel)
    if not p.exists():
        return {"error": f"路径不存在: {rel}", "available": False}
    groups: List[str] = []
    datasets: List[Dict[str, Any]] = []
    for child in sorted(p.iterdir()):
        if child.is_dir() and child.name.endswith(_DIR_SUFFIX):
            groups.append(child.name[:-len(_DIR_SUFFIX)])
        elif child.is_file() and child.suffix.lower() in _H5_SUFFIXES:
            st = child.stat()
            datasets.append({
                "id": child.name,
                "name": child.name,
                "size": st.st_size,
                "mtime": st.st_mtime,
            })
        elif child.is_file() and child.name == "session.ini":
            pass
    out: Dict[str, Any] = {"ok": True, "path": rel, "groups": groups, "datasets": datasets}
    ini = p / "session.ini"
    if ini.exists():
        try:
            cp = configparser.ConfigParser()
            cp.read(ini, encoding="utf-8")
            info = {s: dict(cp[s]) for s in cp.sections()}
            out["session_info"] = info
        except Exception:  # noqa: BLE001
            pass
    return out


def read_dataset(gw: Dict[str, Any], rel: str, ds: str, max_rows: int = 2000) -> Dict[str, Any]:
    """读一个 hdf5 数据集：列结构 + 前 max_rows 行 + 统计摘要。

    返回列化数据（columns: [{name, dtype, stats, values(截断)}]），
    前端可直接喂现有绘图组件。
    """
    import numpy as np

    root = gw.get("datavault_root") or ""
    p = _resolve(root, rel)
    if not (p / ds).exists():
        # 容错: 允许传 "00001 - xxx" 不带 .hdf5
        cands = [c for c in p.glob(f"{_glob_escape(ds)}*.hdf5")] if p.exists() else []
        if not cands:
            return {"error": f"数据集不存在: {rel}/{ds}"}
        p = p / cands[0].name
    else:
        p = p / ds

    import h5py

    with h5py.File(str(p), "r") as f:
        if "DataVault" not in f:
            return {"error": f"hdf5 里没有 /DataVault 节点: {p.name}",
                    "keys": list(f.keys())}
        arr = f["DataVault"][:]
        attrs = {}
        try:
            for k, v in f["DataVault"].attrs.items():
                attrs[str(k)] = str(v)
        except Exception:  # noqa: BLE001
            pass

    names = list(arr.dtype.names or [])
    n = arr.shape[0]
    columns = []
    for name in names:
        col = np.asarray(arr[name])
        entry: Dict[str, Any] = {"name": name, "dtype": str(col.dtype)}
        try:
            cf = col.astype(float)
            finite = cf[np.isfinite(cf)]
            if finite.size:
                entry["stats"] = {
                    "min": float(finite.min()), "max": float(finite.max()),
                    "mean": float(finite.mean()), "std": float(finite.std()),
                }
        except (TypeError, ValueError):
            entry["kind"] = "non_numeric"
        vals = col[:max_rows]
        entry["values"] = [v.item() if hasattr(v, "item") else v for v in vals]
        columns.append(entry)
    return {
        "ok": True,
        "file": p.name,
        "path": rel,
        "rows": int(n),
        "truncated": bool(n > max_rows),
        "attrs": attrs,
        "columns": columns,
    }


def _glob_escape(s: str) -> str:
    return re.sub(r"([*\[\]?])", r"[\1]", s)
