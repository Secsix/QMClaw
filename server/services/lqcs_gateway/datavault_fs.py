# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
_H5_SUFFIXES = {'.hdf5', '.h5'}
_DIR_SUFFIX = '.dir'

def _resolve(root: str, rel: str) -> Path:
    """把相对路径解析到 root 下，拒绝逃逸（.. / 绝对路径 / 盘符）。

    DataVault 目录物理名带 .dir 后缀（<LAB_ID>.dir/test.dir/...），而 API 层用
    不带后缀的逻辑名（<LAB_ID>/test/...）。这里逐段自动补 .dir：段名目录不存在
    而同名 .dir 目录存在时优先 .dir；显式写了 .dir 的段原样使用。
    """
    pass

def list_sessions(gw: Dict[str, Any], user: Optional[str]=None) -> Dict[str, Any]:
    """枚举 users（root 下一级）或某 user 下的 sample/session。"""
    pass

def _session_dirs(sample_dir: Path) -> List[Path]:
    pass

def list_datasets(gw: Dict[str, Any], rel: str) -> Dict[str, Any]:
    """枚举 rel 路径下的子目录（groups）与 hdf5 数据集。"""
    pass

def read_dataset(gw: Dict[str, Any], rel: str, ds: str, max_rows: int=2000) -> Dict[str, Any]:
    """读一个 hdf5 数据集：列结构 + 前 max_rows 行 + 统计摘要。

    返回列化数据（columns: [{name, dtype, stats, values(截断)}]），
    前端可直接喂现有绘图组件。
    """
    pass

def _glob_escape(s: str) -> str:
    pass
