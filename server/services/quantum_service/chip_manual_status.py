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

# 人工标注的受控取值（人工写的**标签**，不是 verdict —— 不参与任何判级）。
# 顺序即前端下拉框顺序。
MANUAL_STATUS_OPTIONS: Tuple[str, ...] = (
    "正常",
    "存疑",
    "损坏",
    "待修",
    "停用",
)

# 错误码 → 统一信封码（与 template_admin 同体例）。
ERROR_CODES: Dict[str, int] = {
    "not_found": 404,
    "invalid_request": 400,
    "confirm_required": 400,
    "dry_run_required": 400,
    "forbidden": 403,
    "io_error": 500,
}

_LOCK = threading.Lock()


def error_code(code: str) -> int:
    return ERROR_CODES.get(code, 400)


def default_store_dir() -> Path:
    """默认落点：``<server>/data/state_ledger``（不写死本机绝对路径）。"""
    return Path(__file__).resolve().parent.parent.parent / "data" / "state_ledger"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _atomic_write_json(path: Path, payload: Any) -> None:
    """原子写：先写临时文件再 ``os.replace``，避免半截文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


class ManualStatusStore:
    """人工标注台账：读 / 干跑写入 / 确认写入 / 删除 / 回滚 / 审计。"""

    def __init__(self, store_dir: Optional[str] = None) -> None:
        base = Path(store_dir).expanduser() if store_dir else default_store_dir()
        self.store_dir = base
        self.status_path = base / "chip_manual_status.json"
        self.audit_path = base / "chip_manual_audit.json"
        self.snapshot_dir = base / "chip_manual_snapshots"

    # ── 读 ────────────────────────────────────────────────────────────────
    def read(self) -> Dict[str, Any]:
        """读当前人工标注：``{qubit: {status, note, updated_at, updated_by}}``。"""
        try:
            if not self.status_path.exists():
                return {}
            raw = self.status_path.read_text(encoding="utf-8")
            doc = json.loads(raw)
        except Exception as exc:  # noqa: BLE001 - 台账坏了也不能让端点崩
            raise ChipManualError("io_error", f"读取人工标注台账失败: {exc}") from exc
        if not isinstance(doc, dict):
            raise ChipManualError("io_error", "人工标注台账格式不对（应为对象）")
        return doc

    def read_audit(self) -> List[Dict[str, Any]]:
        """读审计记录（按时间正序）。"""
        try:
            if not self.audit_path.exists():
                return []
            doc = json.loads(self.audit_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ChipManualError("io_error", f"读取审计记录失败: {exc}") from exc
        if isinstance(doc, dict):
            entries = doc.get("entries")
            return entries if isinstance(entries, list) else []
        return doc if isinstance(doc, list) else []

    def list_snapshots(self) -> List[Dict[str, Any]]:
        """列出可用快照（新→旧）。"""
        out: List[Dict[str, Any]] = []
        if not self.snapshot_dir.exists():
            return out
        for item in sorted(self.snapshot_dir.glob("*.json"), reverse=True):
            try:
                stat = item.stat()
            except OSError:
                continue
            out.append(
                {
                    "snapshot_id": item.stem,
                    "path": str(item),
                    "bytes": stat.st_size,
                    "at_iso": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                }
            )
        return out

    # ── 写（干跑 / 确认）────────────────────────────────────────────────────
    def write(
        self,
        *,
        qubit: str,
        status: Optional[str] = None,
        note: Optional[str] = None,
        actor: str = "unknown",
        dry_run: bool = True,
        confirm: bool = False,
        delete: bool = False,
    ) -> Dict[str, Any]:
        """新增 / 修改 / 删除人工标注。

        ``dry_run=True``（默认）→ 只算计划不落盘；
        真正落盘需要 ``dry_run=False`` 且 ``confirm=True``。
        """
        name = str(qubit or "").strip()
        if not name:
            raise ChipManualError("invalid_request", "缺少 qubit")
        if not delete:
            label = str(status or "").strip()
            if not label:
                raise ChipManualError("invalid_request", "缺少 status（人工标注取值）")
            if label not in MANUAL_STATUS_OPTIONS:
                raise ChipManualError(
                    "invalid_request",
                    f"status 取值不在受控清单内：{label!r}（可选：{'、'.join(MANUAL_STATUS_OPTIONS)}）",
                )

        with _LOCK:
            current = self.read()
            before = current.get(name)
            if delete:
                if before is None:
                    raise ChipManualError("not_found", f"比特 {name} 没有人工标注，无需删除")
                after_state: Optional[Dict[str, Any]] = None
            else:
                after_state = {
                    "status": str(status).strip(),
                    "note": str(note or "").strip(),
                    "updated_at": _now_iso(),
                    "updated_by": str(actor or "unknown"),
                }

            planned = dict(current)
            if delete:
                planned.pop(name, None)
            else:
                planned[name] = dict(after_state or {})

            plan = {
                "action": "delete" if delete else ("update" if before else "create"),
                "qubit": name,
                "before": before,
                "after": after_state,
                "dry_run": bool(dry_run),
                "written": False,
            }

            if dry_run:
                plan["message"] = "干跑：以上是将要发生的改动，未落盘（dry_run=true）"
                return plan
            if not confirm:
                raise ChipManualError(
                    "confirm_required",
                    "落盘需要 confirm=true（干跑已算好「将改什么」，确认后再写）",
                )

            snapshot_id = self._snapshot(current)
            self._write_status(planned)
            audit_entry = self._audit(
                {
                    "action": plan["action"],
                    "qubit": name,
                    "before": before,
                    "after": after_state,
                    "actor": str(actor or "unknown"),
                    "snapshot_id": snapshot_id,
                    "at": _now_iso(),
                }
            )
            plan["written"] = True
            plan["snapshot_id"] = snapshot_id
            plan["audit_id"] = audit_entry.get("id")
            plan["message"] = "已落盘"
            return plan

    def rollback(self, *, snapshot_id: str, actor: str = "unknown", confirm: bool = False) -> Dict[str, Any]:
        """回滚到指定快照（回滚本身也写一次快照 + 一条审计）。"""
        sid = str(snapshot_id or "").strip()
        if not sid:
            raise ChipManualError("invalid_request", "缺少 snapshot_id")
        if not confirm:
            raise ChipManualError("confirm_required", "回滚需要 confirm=true")
        target = self.snapshot_dir / f"{sid}.json"
        if not target.exists():
            raise ChipManualError("not_found", f"快照不存在: {sid}")
        with _LOCK:
            current = self.read()
            try:
                restored = json.loads(target.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                raise ChipManualError("io_error", f"快照解析失败: {exc}") from exc
            if not isinstance(restored, dict):
                raise ChipManualError("io_error", "快照内容格式不对")
            rollback_snapshot = self._snapshot(current)
            self._write_status(restored)
            audit_entry = self._audit(
                {
                    "action": "rollback",
                    "qubit": None,
                    "before": current,
                    "after": restored,
                    "actor": str(actor or "unknown"),
                    "snapshot_id": rollback_snapshot,
                    "restored_from": sid,
                    "at": _now_iso(),
                }
            )
        return {
            "ok": True,
            "restored_from": sid,
            "snapshot_id": rollback_snapshot,
            "audit_id": audit_entry.get("id"),
            "entries": len(restored),
            "message": f"已回滚到快照 {sid}",
        }

    # ── 内部：快照 / 落盘 / 审计 ───────────────────────────────────────────
    def _snapshot(self, payload: Dict[str, Any]) -> str:
        """写入前自动快照，返回 snapshot_id。"""
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        sid = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 100000}"
        path = self.snapshot_dir / f"{sid}.json"
        counter = 0
        while path.exists():
            counter += 1
            sid = f"{sid}-{counter}"
            path = self.snapshot_dir / f"{sid}.json"
        _atomic_write_json(path, payload)
        return sid

    def _write_status(self, payload: Dict[str, Any]) -> None:
        try:
            _atomic_write_json(self.status_path, payload)
        except OSError as exc:
            raise ChipManualError("io_error", f"人工标注台账写入失败: {exc}") from exc

    def _audit(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        """追加一条审计记录。写审计失败不抛（降级为 warning），但主写入已生效。"""
        try:
            entries = self.read_audit()
        except ChipManualError:
            entries = []
        seq = len(entries) + 1
        record = {"id": f"AUD-{seq:06d}", **entry}
        entries.append(record)
        try:
            _atomic_write_json(self.audit_path, {"version": 1, "entries": entries})
        except OSError:
            # 审计写失败：不推翻已生效的主写入
            record["audit_write_failed"] = True
        return record


class ChipManualError(Exception):
    """人工标注台账的结构化错误。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_result(self) -> Dict[str, Any]:
        return {
            "ok": False,
            "error": self.message,
            "error_code": self.code,
            "http_status": error_code(self.code),
        }


def export_rows(
    manual: Dict[str, Any],
    program: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """导出用：把**程序结论**与**人工标注**并成一行，列名分开。

    ``program`` 是 ``{qubit: {"verdict": ..., "contrast": ...}}``；
    人工标注只取 ``status``（标签）与 ``note``，绝不写进 ``verdict`` 列。
    """
    names = sorted(set(manual) | set(program))
    rows: List[Dict[str, Any]] = []
    for name in names:
        m = manual.get(name) or {}
        p = program.get(name) or {}
        rows.append(
            {
                "qubit": name,
                # 程序结论（判据 verdict，唯一决定底色）
                "verdict": p.get("verdict"),
                "contrast": p.get("contrast"),
                # 人工标注（独立列，不参与判级）
                "manual_status": m.get("status"),
                "manual_note": m.get("note"),
                "manual_updated_at": m.get("updated_at"),
                "manual_updated_by": m.get("updated_by"),
            }
        )
    return rows


def export_csv(manual: Dict[str, Any], program: Dict[str, Any]) -> str:
    """导出 CSV（列名分开：verdict / manual_status 各一列）。"""
    import csv
    import io

    rows = export_rows(manual, program)
    buffer = io.StringIO()
    fieldnames = [
        "qubit",
        "verdict",
        "contrast",
        "manual_status",
        "manual_note",
        "manual_updated_at",
        "manual_updated_by",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def copy_store_for_backup(store_dir: Path) -> None:
    """把整个台账目录复制一份（运维手工备份用；agent 不自动调用）。"""
    shutil.copytree(store_dir, store_dir.parent / (store_dir.name + ".bak"), dirs_exist_ok=True)
