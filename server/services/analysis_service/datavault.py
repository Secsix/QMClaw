# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""DataVault（LabRAD HDF5）离线读取工具。

只依赖 h5py + numpy，可直接读 <vault>/<session>.dir 下的数据文件。

文件命名：  "03649 - q21_5%c IQraw.hdf5"
            └序号 └比特名 └实验名

HDF5 结构：
  /DataVault          结构化数组，字段 f0..fN（f0 = 独立变量，其余 = 因变量）
  /DataVault.attrs    Independent<i>.label / Dependent<i>.label  → 列名
                      Param.xxx                                → 测量时的参数快照
                      Access/Creation Time                      → 时间戳
"""
from __future__ import annotations
import base64
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
import h5py
import numpy as np

def parse_name(path: Path):
    pass

def _b64(s) -> bytes | None:
    pass

def decode_labrad_value(raw: bytes):
    """解码 LabRAD tagged data（data URL 里的 base64 部分）。

    布局：[4 字节头][1 字节 tag][payload]
      'i' int32   : payload = int32 长度(4) + 4 字节值
      's' string  : payload = int32 字节数 + int32 字符数 + utf8
      'v' float64 : payload = 6 字节(长度等) + **大端** float64
      '*' complex : payload = int32 字节数 + int32 个数 + 数据
    """
    pass

def _flatten(prefix: str, node, out: dict):
    """把 parse_parameters 那种嵌套字典压平成 {'q21_5.f10': 值}。"""
    pass

@dataclass
class Dataset:
    index: int
    qubit: str
    exp: str
    path: Path
    creation_time: float = 0.0

    def param(self, name: str, default=None):
        """按短名取值：param('f10') 会先找 '<qubit>.f10'。"""
        pass

    def qubit_params(self) -> dict:
        """该比特的寄存器参数（去掉 'q21_5.' 前缀）。"""
        pass

def list_datasets(vault_dir, start=None, end=None) -> list[Dataset]:
    """列出 [start, end] 序号区间内的所有数据集。"""
    pass

def read_dataset(ds: Dataset) -> Dataset:
    """把 HDF5 读进 Dataset（列 + 参数）。"""
    pass
