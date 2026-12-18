"""A3 写后变坏判定 + 回退编排 + 审计只读查询单测（不打网络、不启停服务、不碰厂商库）。

覆盖：变好不回退、变坏回退、回退失败显式失败、影子模式只报告、审计字段完整、
只读查询按比特/时间/结果筛选。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common.writeback_rollback import evaluate_post_write  # noqa: E402
from services.common.writeback_trust import evaluate_trust  # noqa: E402
from services.quantum_service.server import QuantumService  # noqa: E402

TRUSTED = evaluate_trust({
    "source": "labrad",
    "metrics": {"contrast": 0.85, "t1_us": 120.0, "r2": 0.95},
    "recent_runs": [
        {"contrast": 0.84, "t1_us": 118.0, "r2": 0.94},
        {"contrast": 0.86, "t1_us": 121.0, "r2": 0.95},
    ],
    "snapshots": {"before": {"fread": 5.1e9}},
})
GOOD_BEFORE = {"r2": 0.95, "contrast": 0.85, "t1_us": 120.0}
GOOD_AFTER = {"r2": 0.95, "contrast": 0.85, "t1_us": 120.0}
THRESHOLDS = {"r2_min": 0.9, "contrast_min": 0.7, "t1_min_us": 50.0}


class _FakeAutoRevert:
    def __init__(self, mode: str) -> None:
        self.mode = mode

    def load_policy(self) -> dict:
        return {"mode": self.mode, "always_skip": [], "report_only": []}


class TestEvaluatePostWrite(unittest.TestCase):
    def test_improved_or_stable_not_degraded(self) -> None:
        result = evaluate_post_write(GOOD_BEFORE, GOOD_AFTER, THRESHOLDS, TRUSTED)
        self.assertFalse(result["degraded"], result["reason"])
        self.assertEqual(result["reason"], "post_write_ok")
        self.assertTrue(all(c["passed"] for c in result["checks"]))

    def test_degraded_below_policy_floor(self) -> None:
        result = evaluate_post_write(
            GOOD_BEFORE, {"r2": 0.82, "contrast": 0.85, "t1_us": 120.0}, THRESHOLDS, TRUSTED,
        )
        self.assertTrue(result["degraded"])
        self.assertIn("policy_floor:r2", result["reason"])

    def test_degraded_relative_worsening(self) -> None:
        result = evaluate_post_write(
            GOOD_BEFORE, {"r2": 0.60, "contrast": 0.85, "t1_us": 120.0}, THRESHOLDS, TRUSTED,
        )
        self.assertTrue(result["degraded"])
        self.assertIn("relative:r2", result["reason"])

    def test_missing_readback_fails_closed(self) -> None:
        result = evaluate_post_write(GOOD_BEFORE, {}, THRESHOLDS, TRUSTED)
        self.assertTrue(result["degraded"])
        self.assertIn("readback_complete", result["reason"])

    def test_untrusted_evidence_degraded(self) -> None:
        result = evaluate_post_write(GOOD_BEFORE, GOOD_AFTER, THRESHOLDS,
                                     evaluate_trust({"source": "qiskit"}))
        self.assertTrue(result["degraded"])
        self.assertIn("a2_trust", result["reason"])


class TestRollbackOrchestration(unittest.TestCase):
    def _service(self, mode: str) -> QuantumService:
        service = object.__new__(QuantumService)
        service._audit_writeback = mock.Mock()  # type: ignore[method-assign]
        service._qwf_autorevert = mock.Mock(  # type: ignore[method-assign]
            return_value=_FakeAutoRevert(mode))
        service._handle_qwf_rollback = mock.Mock(  # type: ignore[method-assign]
            return_value={"success": True, "restored": [{"key": "fread", "ok": True}]})
        return service

    def _payload(self, degraded: bool) -> dict:
        return {
            "name": "<QUBIT_ID>",
            "run_id": "run-a3-001",
            "dataset_id": 4242,
            "metrics_before": GOOD_BEFORE,
            "metrics_after": {"r2": 0.40, "contrast": 0.85, "t1_us": 120.0} if degraded else GOOD_AFTER,
            "before_snapshot": {"fread": 5.10e9},
            "snapshots": {"before": {"fread": 5.10e9}, "after": {"fread": 5.11e9}},
        }

    def test_good_metrics_no_rollback(self) -> None:
        service = self._service("auto")
        report = service._writeback_post_write_check(
            "<QUBIT_ID>", {"success": True}, self._payload(False),
            [{"key": "fread", "level": "low"}], TRUSTED,
        )
        self.assertFalse(report["degraded"])
        self.assertFalse(report["rollback"]["attempted"])
        service._handle_qwf_rollback.assert_not_called()

    def test_degraded_rolls_back_in_auto_mode(self) -> None:
        service = self._service("auto")
        report = service._writeback_post_write_check(
            "<QUBIT_ID>", {"success": True}, self._payload(True),
            [{"key": "fread", "level": "low"}], TRUSTED,
        )
        self.assertTrue(report["degraded"])
        self.assertTrue(report["rollback"]["attempted"])
        self.assertTrue(report["rollback"]["success"])
        payload = service._handle_qwf_rollback.call_args.args[0]
        self.assertEqual(payload["before"], {"fread": 5.10e9})
        self.assertEqual(payload["name"], "<QUBIT_ID>")
        audit = service._audit_writeback.call_args.args[0]
        self.assertEqual(audit["run_id"], "run-a3-001")
        self.assertEqual(audit["dataset_id"], 4242)
        self.assertEqual(audit["decision_source"]["levels"], ["low"])
        self.assertTrue(audit["decision_source"]["trusted"])
        self.assertTrue(audit["rollback"]["success"])

    def test_rollback_failure_is_explicit(self) -> None:
        service = self._service("auto")
        service._handle_qwf_rollback = mock.Mock(  # type: ignore[method-assign]
            return_value={"success": False, "error": "write_rejected"})
        report = service._writeback_post_write_check(
            "<QUBIT_ID>", {"success": True}, self._payload(True),
            [{"key": "fread", "level": "low"}], TRUSTED,
        )
        self.assertTrue(report["rollback"]["attempted"])
        self.assertFalse(report["rollback"]["success"])
        self.assertTrue(any("rollback_failed" in e for e in report["errors"]))
        self.assertFalse(service._audit_writeback.call_args.args[0]["rollback"]["success"])

    def test_shadow_mode_reports_only(self) -> None:
        service = self._service("shadow")
        report = service._writeback_post_write_check(
            "<QUBIT_ID>", {"success": True}, self._payload(True),
            [{"key": "fread", "level": "low"}], TRUSTED,
        )
        self.assertTrue(report["degraded"])
        self.assertFalse(report["rollback"]["attempted"])
        self.assertIn("shadow_mode", report["rollback"]["reason"])
        service._handle_qwf_rollback.assert_not_called()

    def test_missing_before_snapshot_fails_explicitly(self) -> None:
        service = self._service("auto")
        payload = self._payload(True)
        payload.pop("before_snapshot")
        payload.pop("snapshots")
        report = service._writeback_post_write_check(
            "<QUBIT_ID>", {"success": True}, payload,
            [{"key": "fread", "level": "low"}], TRUSTED,
        )
        self.assertFalse(report["rollback"]["attempted"])
        self.assertTrue(any("before_snapshot_required" in e for e in report["errors"]))


class TestReadOnlyRecords(unittest.TestCase):
    def test_filters_records(self) -> None:
        service = object.__new__(QuantumService)
        with tempfile.TemporaryDirectory() as tmp:
            # 让 server.py 的 Path(__file__).parent.parent.parent/"data" 指到 tmp：
            # __file__ = tmp/services/quantum_service/server.py → parent.parent.parent = tmp
            fake_file = pathlib.Path(tmp) / "services" / "quantum_service" / "server.py"
            fake_file.parent.mkdir(parents=True, exist_ok=True)
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir(exist_ok=True)
            (data_dir / "registry_writes.jsonl").write_text("\n".join(json.dumps(r) for r in [
                {"time": "2026-12-09T10:00:00+0800", "name": "<QUBIT_ID>", "ok": True, "key": "fread"},
                {"time": "2026-12-09T11:00:00+0800", "name": "<QUBIT_ID>", "ok": False, "key": "f10"},
                {"time": "2026-12-09T11:30:00+0800", "name": "<QUBIT_ID>", "ok": True, "key": "fread"},
            ]) + "\n", encoding="utf-8")
            with mock.patch("services.quantum_service.server.__file__", str(fake_file)):
                result = service._handle_writeback_records({"name": "<QUBIT_ID>", "result": "failed"})

        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["records"][0]["key"], "f10")
        self.assertEqual(result["filters"]["result"], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
