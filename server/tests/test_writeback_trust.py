"""A2 写入前指标交叉判断单测（不启停服务、不打网络、不碰写闸门实现）。

覆盖要求：
1. 证据齐全且一致（真机来源 + 指标在物理区间 + 近 N 次一致 + 前后快照）→ trusted；
2. 近 N 次一致性失败 → trusted=False；
3. 模拟后端证据（source=qiskit/offline_sim）→ trusted=False；
4. 缺字段（source / metrics / recent_runs / snapshots）→ trusted=False 且 reason 写清缺什么；
5. A1+A2 合成：即使闸门已开、level=low，trusted=False 仍 allowed=False +
   requires_confirm=True；trusted=True 保留基础判定；不传 trust 向后兼容。
"""
from __future__ import annotations

import copy
import pathlib
import sys
import unittest
from unittest import mock

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common.writeback_policy import evaluate_writeback  # noqa: E402
from services.common.writeback_trust import evaluate_trust  # noqa: E402
from services.quantum_service.server import QuantumService  # noqa: E402


def _good_evidence() -> dict:
    return {
        "source": "labrad",
        "metrics": {"contrast": 0.85, "t1_us": 120.0, "r2": 0.95},
        "recent_runs": [
            {"contrast": 0.84, "t1_us": 118.0, "r2": 0.94},
            {"contrast": 0.86, "t1_us": 121.0, "r2": 0.95},
        ],
        "snapshots": {
            "before": {"fread": 5.10e9},
            "after": {"fread": 5.11e9},
        },
    }


_AUTO_POLICY = {"mode": "auto", "allowed_qubits": ["<QUBIT_ID>"], "levels": {
    "low": {"keys": ["fread"], "criteria": {"r2_min": 0.9, "contrast_min": 0.7}},
    "critical": {"keys": ["timing.xy"], "criteria": {}},
    "forbidden": {"keys": ["registry_version"], "key_prefixes": ["system."], "criteria": {}},
}}
_GATE_OPEN = {"allow_set_params": True, "allow_execute": False}
_GOOD_METRICS = {"r2": 0.95, "contrast": 0.85, "t1_us": 120.0}


class TestEvaluateTrust(unittest.TestCase):
    def test_complete_consistent_evidence_trusted(self) -> None:
        result = evaluate_trust(_good_evidence())
        self.assertTrue(result["trusted"], result["reason"])
        self.assertEqual(result["score"], 1.0)
        self.assertTrue(all(c["passed"] for c in result["checks"]))
        self.assertEqual(len(result["checks"]), 4)
        self.assertEqual(result["reason"], "all_checks_passed")

    def test_recent_consistency_failure(self) -> None:
        evidence = _good_evidence()
        evidence["recent_runs"][0]["contrast"] = 0.10  # 远低于 0.85
        result = evaluate_trust(evidence)
        self.assertFalse(result["trusted"])
        failed = [c["name"] for c in result["checks"] if not c["passed"]]
        self.assertEqual(failed, ["recent_consistency"])
        self.assertIn("recent_consistency", result["reason"])

    def test_simulated_backend_evidence_untrusted(self) -> None:
        for source in ("qiskit", "offline_sim", "demo", "fallback"):
            evidence = _good_evidence()
            evidence["source"] = source
            result = evaluate_trust(evidence)
            self.assertFalse(result["trusted"], source)
            self.assertIn("source_is_labrad", result["reason"])

    def test_missing_fields_untrusted_with_explicit_reason(self) -> None:
        # 每个字段单独缺失，都要 trusted=False 且 reason 写明缺什么。
        for key in ("source", "metrics", "recent_runs", "snapshots"):
            evidence = _good_evidence()
            evidence.pop(key)
            result = evaluate_trust(evidence)
            self.assertFalse(result["trusted"], key)
            self.assertTrue(result["reason"].startswith("untrusted:"), key)
            self.assertTrue(any(not c["passed"] for c in result["checks"]), key)
        empty = evaluate_trust(None)
        self.assertFalse(empty["trusted"])
        self.assertIn("<missing>", empty["reason"])

    def test_physical_range_violation_untrusted(self) -> None:
        evidence = _good_evidence()
        evidence["metrics"]["contrast"] = 1.8  # >1 不可能
        result = evaluate_trust(evidence)
        self.assertFalse(result["trusted"])
        self.assertIn("metrics_physical_range", result["reason"])

    def test_too_few_recent_runs_untrusted(self) -> None:
        evidence = _good_evidence()
        evidence["recent_runs"] = [evidence["recent_runs"][0]]
        result = evaluate_trust(evidence)
        self.assertFalse(result["trusted"])
        self.assertIn("recent_runs 只有 1 条", result["reason"])

    def test_aliases_supported(self) -> None:
        """真机 run 变量名可能不同（T1/readout_fidelity/R2），别名都要认。"""
        evidence = {
            "source": "lqcs",
            "metrics": {"readout_fidelity": 0.85, "T1": 120.0, "fit_r2": 0.95},
            "recent_runs": [
                {"readout_fidelity": 0.84, "T1": 118.0, "fit_r2": 0.94},
                {"readout_fidelity": 0.86, "T1": 121.0, "fit_r2": 0.95},
            ],
            "snapshots": {"before_qwf": {"fread": 5.1e9}},
        }
        self.assertTrue(evaluate_trust(evidence)["trusted"])

    def test_no_fabricated_placeholder_data(self) -> None:
        """{} / 全空结构不得被当成有效证据。"""
        for evidence in ({}, {"metrics": {}}, {"recent_runs": []}):
            result = evaluate_trust(evidence)
            self.assertFalse(result["trusted"])
            self.assertTrue(result["reason"])


class TestA1A2Composition(unittest.TestCase):
    def test_untrusted_blocks_low_even_when_gate_open(self) -> None:
        decision = evaluate_writeback(
            "fread", 5.1e9, _GOOD_METRICS,
            policy=_AUTO_POLICY, actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
            trust=evaluate_trust(_good_evidence() | {"source": "qiskit"}),
        )
        self.assertEqual(decision["level"], "low")
        self.assertFalse(decision["allowed"])
        self.assertTrue(decision["requires_confirm"])
        self.assertIn("cross_check_untrusted", decision["reason"])

    def test_trusted_preserves_base_decision(self) -> None:
        trust = evaluate_trust(_good_evidence())
        self.assertTrue(trust["trusted"])
        decision = evaluate_writeback(
            "fread", 5.1e9, _GOOD_METRICS,
            policy=_AUTO_POLICY, actuation=_GATE_OPEN, qubit="<QUBIT_ID>", trust=trust,
        )
        self.assertTrue(decision["allowed"])
        self.assertFalse(decision["requires_confirm"])

    def test_trust_missing_fails_closed(self) -> None:
        for bad_trust in ({}, {"trusted": False}, None):
            decision = evaluate_writeback(
                "fread", 5.1e9, _GOOD_METRICS,
                policy=_AUTO_POLICY, actuation=_GATE_OPEN, qubit="<QUBIT_ID>", trust=bad_trust,
            )
            if bad_trust is None:  # 不传参数 = 保持 A1 原行为（向后兼容）
                continue
            self.assertFalse(decision["allowed"])
            self.assertTrue(decision["requires_confirm"])

    def test_no_trust_arg_backward_compatible(self) -> None:
        decision = evaluate_writeback(
            "fread", 5.1e9, _GOOD_METRICS,
            policy=_AUTO_POLICY, actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertTrue(decision["allowed"])
        self.assertNotIn("trust", decision)


class TestPreviewEndpointA2(unittest.TestCase):
    def test_preview_exposes_trust_and_blocks_candidates(self) -> None:
        service = object.__new__(QuantumService)
        candidates = [
            {"key": "fread", "proposed": 5.1e9, "action": "write",
             "quality": _GOOD_METRICS, "reasons": [], "unique_key": "u1"},
        ]
        preview_data = {"name": "<QUBIT_ID>", **_good_evidence(), "source": "qiskit"}
        with mock.patch.object(service, "_writeback_collect",
                               return_value=(candidates, {}, [], {}, {}, "<QUBIT_ID>")), \
             mock.patch.object(service, "_actuation_flags", return_value=_GATE_OPEN), \
             mock.patch.object(service, "_audit_writeback_candidate"):
            resp = service._handle_qubit_registry_writeback_preview(preview_data)

        self.assertFalse(resp["trust"]["trusted"])
        self.assertFalse(resp["candidates"][0]["allowed"])
        self.assertTrue(resp["candidates"][0]["requires_confirm"])
        # 既有字段语义不变
        self.assertEqual(resp["writable"], candidates)
        self.assertEqual(resp["gate"]["allow_set_params"], True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
