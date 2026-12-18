"""chip_manual_status 单测：干跑 / 确认落盘 / 快照回滚 / 审计 / 导出分层。

全程临时目录，不连真机、不写真实 server/data/。
用 ``python -m pytest server/tests/test_chip_manual_status.py -q`` 跑。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from itertools import count
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SERVER_DIR = _REPO_ROOT / "server"
for _candidate in (str(_SERVER_DIR), str(_REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from services.quantum_service.chip_manual_status import (  # noqa: E402
    MANUAL_STATUS_OPTIONS,
    ChipManualError,
    ManualStatusStore,
    export_csv,
    export_rows,
)

_TMP_COUNTER = count()


@pytest.fixture
def store_dir():
    directory = Path(tempfile.gettempdir()) / f"chip-manual-test-{os.getpid()}-{next(_TMP_COUNTER)}"
    directory.mkdir(parents=True, exist_ok=True)
    try:
        yield directory
    finally:
        shutil.rmtree(str(directory), ignore_errors=True)


# ── 干跑 ──────────────────────────────────────────────────────────────────────


def test_dry_run_does_not_write(store_dir):
    store = ManualStatusStore(str(store_dir))
    plan = store.write(qubit="<QUBIT_ID>", status="损坏", note="传输线异常", actor="tester")

    assert plan["dry_run"] is True
    assert plan["written"] is False
    assert plan["action"] == "create"
    assert plan["after"]["status"] == "损坏"
    # 干跑不得落盘
    assert not (store_dir / "chip_manual_status.json").exists()
    assert store.read() == {}


def test_dry_run_existing_entry_reports_before(store_dir):
    store = ManualStatusStore(str(store_dir))
    store.write(qubit="<QUBIT_ID>", status="正常", dry_run=False, confirm=True)

    plan = store.write(qubit="<QUBIT_ID>", status="损坏", dry_run=True)
    assert plan["action"] == "update"
    assert plan["before"]["status"] == "正常"
    assert plan["after"]["status"] == "损坏"
    # 干跑不改变真值
    assert store.read()["<QUBIT_ID>"]["status"] == "正常"


# ── 确认落盘 ──────────────────────────────────────────────────────────────────


def test_confirm_required_to_write(store_dir):
    store = ManualStatusStore(str(store_dir))
    with pytest.raises(ChipManualError) as excinfo:
        store.write(qubit="<QUBIT_ID>", status="损坏", dry_run=False, confirm=False)
    assert excinfo.value.code == "confirm_required"
    assert store.read() == {}


def test_write_creates_entry_with_audit_and_snapshot(store_dir):
    store = ManualStatusStore(str(store_dir))
    result = store.write(qubit="<QUBIT_ID>", status="损坏", note="待复核", actor="alice", dry_run=False, confirm=True)

    assert result["written"] is True
    assert result["snapshot_id"]
    assert result["audit_id"].startswith("AUD-")

    entry = store.read()["<QUBIT_ID>"]
    assert entry["status"] == "损坏"
    assert entry["note"] == "待复核"
    assert entry["updated_by"] == "alice"

    audit = store.read_audit()
    assert len(audit) == 1
    assert audit[0]["action"] == "create"
    assert audit[0]["qubit"] == "<QUBIT_ID>"
    assert audit[0]["before"] is None
    assert audit[0]["after"]["status"] == "损坏"

    snapshots = store.list_snapshots()
    assert len(snapshots) == 1


def test_update_then_delete(store_dir):
    store = ManualStatusStore(str(store_dir))
    store.write(qubit="<QUBIT_ID>", status="正常", dry_run=False, confirm=True)
    store.write(qubit="<QUBIT_ID>", status="待修", note="复测", dry_run=False, confirm=True)
    assert store.read()["<QUBIT_ID>"]["status"] == "待修"

    store.write(qubit="<QUBIT_ID>", delete=True, dry_run=False, confirm=True)
    assert "<QUBIT_ID>" not in store.read()
    actions = [entry["action"] for entry in store.read_audit()]
    assert actions == ["create", "update", "delete"]


def test_delete_missing_raises_not_found(store_dir):
    store = ManualStatusStore(str(store_dir))
    with pytest.raises(ChipManualError) as excinfo:
        store.write(qubit="<QUBIT_ID>", delete=True, dry_run=False, confirm=True)
    assert excinfo.value.code == "not_found"


def test_invalid_status_rejected(store_dir):
    store = ManualStatusStore(str(store_dir))
    with pytest.raises(ChipManualError) as excinfo:
        store.write(qubit="<QUBIT_ID>", status="随便写的", dry_run=True)
    assert excinfo.value.code == "invalid_request"
    assert "正常" in str(excinfo.value)


def test_missing_qubit_rejected(store_dir):
    store = ManualStatusStore(str(store_dir))
    with pytest.raises(ChipManualError) as excinfo:
        store.write(qubit="  ", status="正常", dry_run=True)
    assert excinfo.value.code == "invalid_request"


def test_status_options_are_controlled():
    assert "正常" in MANUAL_STATUS_OPTIONS
    assert "损坏" in MANUAL_STATUS_OPTIONS


# ── 快照回滚 ──────────────────────────────────────────────────────────────────


def test_rollback_restores_previous_state(store_dir):
    store = ManualStatusStore(str(store_dir))
    store.write(qubit="<QUBIT_ID>", status="正常", dry_run=False, confirm=True)
    # 这次写入前的快照 = {"<QUBIT_ID>": 正常}
    store.write(qubit="<QUBIT_ID>", status="损坏", dry_run=False, confirm=True)
    assert set(store.read()) == {"<QUBIT_ID>", "<QUBIT_ID>"}

    snapshots = store.list_snapshots()  # 新 → 旧
    # 第一次写入前的快照是空 dict；第二次写入前的快照 = {"<QUBIT_ID>": 正常}（新→旧排序里是 index 0）
    target = snapshots[0]["snapshot_id"]
    result = store.rollback(snapshot_id=target, actor="alice", confirm=True)

    assert result["ok"] is True
    assert set(store.read()) == {"<QUBIT_ID>"}
    # 回滚本身也写审计
    assert store.read_audit()[-1]["action"] == "rollback"


def test_rollback_requires_confirm(store_dir):
    store = ManualStatusStore(str(store_dir))
    store.write(qubit="<QUBIT_ID>", status="正常", dry_run=False, confirm=True)
    with pytest.raises(ChipManualError) as excinfo:
        store.rollback(snapshot_id=store.list_snapshots()[0]["snapshot_id"], confirm=False)
    assert excinfo.value.code == "confirm_required"


def test_rollback_unknown_snapshot(store_dir):
    store = ManualStatusStore(str(store_dir))
    with pytest.raises(ChipManualError) as excinfo:
        store.rollback(snapshot_id="nope", confirm=True)
    assert excinfo.value.code == "not_found"


# ── 导出：程序结论与人工标注分层 ─────────────────────────────────────────────


def test_export_separates_verdict_and_manual_columns():
    manual = {"<QUBIT_ID>": {"status": "损坏", "note": "待复核", "updated_by": "alice"}}
    program = {"<QUBIT_ID>": {"verdict": "good", "contrast": 0.82}, "<QUBIT_ID>": {"verdict": "unusable", "contrast": 0.1}}

    rows = export_rows(manual, program)
    by_name = {row["qubit"]: row for row in rows}
    assert by_name["<QUBIT_ID>"]["verdict"] == "good"
    assert by_name["<QUBIT_ID>"]["manual_status"] == "损坏"
    # 没有人工标注的比特，manual_status 为空，但程序 verdict 仍在
    assert by_name["<QUBIT_ID>"]["verdict"] == "unusable"
    assert by_name["<QUBIT_ID>"]["manual_status"] is None

    csv_text = export_csv(manual, program)
    header = csv_text.splitlines()[0]
    assert "verdict" in header and "manual_status" in header
    assert "<QUBIT_ID>" in csv_text and "损坏" in csv_text


def test_export_manual_never_writes_into_verdict():
    manual = {"<QUBIT_ID>": {"status": "损坏"}}
    program = {"<QUBIT_ID>": {"verdict": "good", "contrast": 0.9}}
    rows = export_rows(manual, program)
    assert rows[0]["verdict"] == "good"
