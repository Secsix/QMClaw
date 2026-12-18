# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/evidence_store.py — 演练证据（manual evidence）的落盘器。

用途（BACKLOG O8 / 控制台演示）：

模拟后端（qiskit / offline_sim）产出的 metrics 键与状态机认的键不同，而且
``evidence_from_records`` 只认「成功且带 dataset_ids」的台账记录 —— 模拟实验两条都不满足，
所以只跑实验永远推不动状态。演示需要一条**可持久化**的「演练证据」通道：

* ``data/state_ledger/evidence.json`` = 演练证据（人/脚本写，``source="manual"``）；
* 真正的证据链仍然是执行台账（``data/run-records``），本模块**不参与**它的读写；
* 合流时**真实证据优先**，演练证据只补缺（见 ``state_evidence.merge_drill_evidence``）；
* 每条证据带 ``expires_at``（默认 8 小时），到期自动失效 —— 长期污染状态是要付代价的。

纯 IO 模块，判定逻辑一律在 ``services/common/qubit_state.py``（红线：不改）。
"""
from __future__ import annotations
import json
import os
import tempfile
import threading
import time
from typing import Any, Dict, Iterable, List, Optional
STORE_VERSION = 1
STORE_FILENAME = 'evidence.json'
DEFAULT_SOURCE = 'manual'

def default_store_dir() -> str:
    """``<server>/data/state_ledger``（与 ``templates.json`` 同目录）。"""
    pass

def _now(now: Optional[float]=None) -> float:
    pass

def normalize_entry(key: str, value: Any, source: Optional[str]=None, run_id: Optional[str]=None, note: str='', ttl_s: Optional[float]=None, now: Optional[float]=None, created_at: Optional[float]=None) -> Dict[str, Any]:
    """归一化一条证据（值原样保留：bool / int / float / str）。

    key 一律收成 ``strip().lower()``：状态机认的证据键全是小写
    （``contrast`` / ``t1_us`` / ``xeb_gate_fidelity`` …），调用方写 ``T1_us``
    或带空格时不该被当成另一条无关键。
    """
    pass

def is_active(entry: Any, now: Optional[float]=None) -> bool:
    """未过期（``expires_at`` 为空 = 永不过期）。"""
    pass

def classify_value(value: Any) -> str:
    """值的类型标签（bool 必须先判，Python 里 bool 是 int 的子类）。"""
    pass

class EvidenceStore:
    """演练证据的读写（线程安全；目录不可写时降级到临时目录，不抛异常）。"""

    def __init__(self, path: Optional[str]=None):
        pass

    @property
    def path(self) -> str:
        pass

    def _read_path(self) -> Optional[str]:
        pass

    def load(self) -> Dict[str, Any]:
        """读全表；不存在 / 坏了都返回空表（不抛）。"""
        pass

    def _qubits(self) -> Dict[str, Dict[str, Any]]:
        pass

    def save(self, qubits: Dict[str, Dict[str, Any]]) -> bool:
        """原子写（临时文件 + fsync + os.replace）；失败降级到临时目录。"""
        pass

    def entries(self, qubit: str, now: Optional[float]=None, include_expired: bool=False) -> List[Dict[str, Any]]:
        """某个比特的有效证据（按 key 排序；``include_expired`` 用于审计）。"""
        pass

    def values(self, qubit: str, now: Optional[float]=None) -> Dict[str, Any]:
        """``{key: value}``（过期的自动剔除）。"""
        pass

    def sources(self, qubit: str, now: Optional[float]=None) -> Dict[str, Any]:
        """``{key: {source, run_id, note, created_at, expires_at}}``。"""
        pass

    def summary(self, qubit: Optional[str]=None, now: Optional[float]=None) -> Dict[str, Any]:
        pass

    def set_entry(self, qubit: str, key: str, value: Any, source: Optional[str]=None, run_id: Optional[str]=None, note: str='', ttl_s: Optional[float]=None, now: Optional[float]=None) -> Dict[str, Any]:
        """写入/覆盖一条证据，返回归一化后的 entry。"""
        pass

    def merge(self, qubit: str, values: Dict[str, Any], source: Optional[str]=None, run_id: Optional[str]=None, note: str='', ttl_s: Optional[float]=None, now: Optional[float]=None) -> Dict[str, Any]:
        """批量写入（同 key 覆盖；``None`` 值跳过）。"""
        pass

    def remove(self, qubit: str, keys: Optional[Iterable[str]]=None) -> Dict[str, Any]:
        """删某比特的若干 key（``keys`` 为空 = 删该比特全部）。"""
        pass

    def reset(self, qubit: Optional[str]=None) -> Dict[str, Any]:
        """清空（给了 qubit 只清它，否则清全表）。"""
        pass
