# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""chip_manual_status.py — 芯片比特「人工标注」台账（写入侧）。

与实测真值**分层存放**：本模块只管人工标注，**绝不写** run-records /
workflow-runs / lab_criteria.json / state_machine.json / device_capabilities.json，
也**不碰**真机写闸门（``allow_execute`` / ``allow_set_params`` 一个字都不改）。
比特底色永远由判据 verdict 决定，人工标注只用角标 / 描边 / 文字标签表达。

落点（全部在 ``server/data/`` 下，该目录已被 .gitignore 挡住，不入库）：

| 文件 | 作用 |
|------|------|
| ``state_ledger/chip_manual_status.json`` | 当前人工标注（唯一真源） |
| ``state_ledger/chip_manual_audit.json`` | 审计留痕（谁 / 何时 / 改了什么） |
| ``state_ledger/chip_manual_snapshots/`` | 每次写入前的自动快照（可回滚） |

写入三件套（对应任务要求）：

1. **干跑**：``dry_run`` 默认 ``True`` —— 只算「将改什么」，不落盘；
   必须显式 ``dry_run=False`` 且 ``confirm=True`` 才真正写。
2. **快照**：每次落盘前把当前 JSON 复制到 snapshots/ 目录，带时间戳与序号；
   ``rollback(snapshot_id)`` 可回滚到任一快照。
3. **审计**：每次落盘追加一条审计记录（``AUD-`` 自增 id、操作者、时间、
   操作前后值、快照 id）。审计写失败不让主写入失败（降级为 warning）。

本模块纯函数式 IO，不连真机、不发 HTTP。
"""
from __future__ import annotations
import json
import os
import shutil
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
MANUAL_STATUS_OPTIONS: Tuple[str, ...] = ('正常', '存疑', '损坏', '待修', '停用')
ERROR_CODES: Dict[str, int] = {'not_found': 404, 'invalid_request': 400, 'confirm_required': 400, 'dry_run_required': 400, 'forbidden': 403, 'io_error': 500}

def error_code(code: str) -> int:
    pass

def default_store_dir() -> Path:
    """默认落点：``<server>/data/state_ledger``（不写死本机绝对路径）。"""
    pass

def _now_iso() -> str:
    pass

def _atomic_write_json(path: Path, payload: Any) -> None:
    """原子写：先写临时文件再 ``os.replace``，避免半截文件。"""
    pass

class ManualStatusStore:
    """人工标注台账：读 / 干跑写入 / 确认写入 / 删除 / 回滚 / 审计。"""

    def __init__(self, store_dir: Optional[str]=None) -> None:
        pass

    def read(self) -> Dict[str, Any]:
        """读当前人工标注：``{qubit: {status, note, updated_at, updated_by}}``。"""
        pass

    def read_audit(self) -> List[Dict[str, Any]]:
        """读审计记录（按时间正序）。"""
        pass

    def list_snapshots(self) -> List[Dict[str, Any]]:
        """列出可用快照（新→旧）。"""
        pass

    def write(self, *, qubit: str, status: Optional[str]=None, note: Optional[str]=None, actor: str='unknown', dry_run: bool=True, confirm: bool=False, delete: bool=False) -> Dict[str, Any]:
        """新增 / 修改 / 删除人工标注。

        ``dry_run=True``（默认）→ 只算计划不落盘；
        真正落盘需要 ``dry_run=False`` 且 ``confirm=True``。
        """
        pass

    def rollback(self, *, snapshot_id: str, actor: str='unknown', confirm: bool=False) -> Dict[str, Any]:
        """回滚到指定快照（回滚本身也写一次快照 + 一条审计）。"""
        pass

    def _snapshot(self, payload: Dict[str, Any]) -> str:
        """写入前自动快照，返回 snapshot_id。"""
        pass

    def _write_status(self, payload: Dict[str, Any]) -> None:
        pass

    def _audit(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        """追加一条审计记录。写审计失败不抛（降级为 warning），但主写入已生效。"""
        pass

class ChipManualError(Exception):
    """人工标注台账的结构化错误。"""

    def __init__(self, code: str, message: str) -> None:
        pass

    def to_result(self) -> Dict[str, Any]:
        pass

def export_rows(manual: Dict[str, Any], program: Dict[str, Any]) -> List[Dict[str, Any]]:
    """导出用：把**程序结论**与**人工标注**并成一行，列名分开。

    ``program`` 是 ``{qubit: {"verdict": ..., "contrast": ...}}``；
    人工标注只取 ``status``（标签）与 ``note``，绝不写进 ``verdict`` 列。
    """
    pass

def export_csv(manual: Dict[str, Any], program: Dict[str, Any]) -> str:
    """导出 CSV（列名分开：verdict / manual_status 各一列）。"""
    pass

def copy_store_for_backup(store_dir: Path) -> None:
    """把整个台账目录复制一份（运维手工备份用；agent 不自动调用）。"""
    pass
