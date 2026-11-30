"""CZ（双比特）证据映射的单测：指标口径优先级 + pair 命名空间优先。

分工：
* 这里只测"证据怎么被翻译成 pair 证据"这一步；
* 指标数值口径（reference 扣减等）在 ``test_cz_metrics.py``；
* 状态推导与判据在 ``test_pair_state.py``。

守住三件事：
1. ``cz_gate_fidelity_avg`` / ``cz_fidelity_refsub`` 能落到 ``cz_gate_fidelity``；
2. 同一个证据键被多个口径给出时，**同轮 reference 扣减过的**那个赢
   （裸 parity 推出来的 cz_fidelity 把整条链路共同误差也算进门里）；
3. pair 证据写在 pair 命名空间（``q0+q1``）下时，比两个比特各自名下更优先。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common.pair_state import (  # noqa: E402
    PAIR_EVIDENCE_SOURCES,
    PAIR_FUNCTIONS,
    PAIR_METRIC_KEYS,
    PAIR_METRIC_PRIORITY,
    evidence_from_pair_records,
    pair_name,
)
from services.quantum_service.server import QuantumService  # noqa: E402


def _record(**overrides):
    record = {
        "run_id": "r1",
        "qubits": ["q0", "q1"],
        "status": "qiskit_completed",
        "manifest": {"functions": ["cz.dcz"]},
        "metrics": {"cphase": 3.14},
        "dataset_ids": ["d1"],
        "finished_at": 100.0,
    }
    record.update(overrides)
    return record


class TestPairMetricKeys(unittest.TestCase):
    """指标键 → 证据键的映射表。"""

    def test_reference_subtracted_keys_map_to_gate_fidelity(self):
        self.assertEqual(PAIR_METRIC_KEYS["cz_gate_fidelity_avg"], "cz_gate_fidelity")
        self.assertEqual(PAIR_METRIC_KEYS["cz_fidelity_refsub"], "cz_gate_fidelity")

    def test_priority_orders_reference_subtracted_above_raw(self):
        self.assertGreater(
            PAIR_METRIC_PRIORITY["cz_gate_fidelity_avg"],
            PAIR_METRIC_PRIORITY["cz_fidelity"],
        )
        self.assertGreater(
            PAIR_METRIC_PRIORITY["cz_fidelity_refsub"],
            PAIR_METRIC_PRIORITY["cz_fidelity"],
        )


class TestEvidenceFromPairRecordsPriority(unittest.TestCase):
    """同一证据键多口径时的取舍。"""

    def test_reference_subtracted_wins_over_raw_fidelity(self):
        out = evidence_from_pair_records(
            [
                _record(
                    metrics={
                        "cz_fidelity": 0.90,
                        "cz_gate_fidelity_avg": 0.985,
                    }
                )
            ],
            ["q0", "q1"],
        )
        self.assertAlmostEqual(out["evidence"]["cz_gate_fidelity"], 0.985)
        self.assertEqual(out["sources"]["cz_gate_fidelity"]["metric"], "cz_gate_fidelity_avg")

    def test_order_of_metrics_in_one_record_does_not_matter(self):
        forward = evidence_from_pair_records(
            [_record(metrics={"cz_gate_fidelity_avg": 0.985, "cz_fidelity": 0.90})],
            ["q0", "q1"],
        )
        backward = evidence_from_pair_records(
            [_record(metrics={"cz_fidelity": 0.90, "cz_gate_fidelity_avg": 0.985})],
            ["q0", "q1"],
        )
        self.assertAlmostEqual(
            forward["evidence"]["cz_gate_fidelity"], backward["evidence"]["cz_gate_fidelity"]
        )
        self.assertAlmostEqual(forward["evidence"]["cz_gate_fidelity"], 0.985)

    def test_later_lower_priority_metric_does_not_override(self):
        out = evidence_from_pair_records(
            [
                _record(run_id="r1", metrics={"cz_gate_fidelity_avg": 0.985}, finished_at=100.0),
                _record(run_id="r2", metrics={"cz_fidelity": 0.90}, finished_at=200.0),
            ],
            ["q0", "q1"],
        )
        self.assertAlmostEqual(out["evidence"]["cz_gate_fidelity"], 0.985)
        self.assertEqual(out["sources"]["cz_gate_fidelity"]["run_id"], "r1")

    def test_same_priority_later_run_still_wins(self):
        out = evidence_from_pair_records(
            [
                _record(run_id="r1", metrics={"cphase": 3.10}, finished_at=100.0),
                _record(run_id="r2", metrics={"cphase": 3.14}, finished_at=200.0),
            ],
            ["q0", "q1"],
        )
        self.assertAlmostEqual(out["evidence"]["cphase"], 3.14)
        self.assertEqual(out["sources"]["cphase"]["run_id"], "r2")


class TestPairEvidenceSources(unittest.TestCase):
    """证据来源表：模拟侧的 DSL 词表项 cz.dcz 也要列进去。"""

    def test_every_pair_evidence_can_come_from_cz_dcz(self):
        for key, meta in PAIR_EVIDENCE_SOURCES.items():
            with self.subTest(key=key):
                self.assertIn("cz.dcz", meta.get("produced_by") or [])

    def test_cz_dcz_is_a_known_pair_function(self):
        self.assertIn("dcz", PAIR_FUNCTIONS)


class _StubService:
    """只提供 `_drill_evidence` 的替身（不落盘、不建目录）。"""

    # `_merge_drill_pair` 末尾会调 `self._drill_summary(...)`（staticmethod），
    # 这里直接借用真实实现，避免桩子跟服务端行为漂移。
    _drill_summary = staticmethod(QuantumService._drill_summary)

    def __init__(self, mapping):
        self._mapping = mapping

    def _drill_evidence(self, qubit):
        return self._mapping.get(str(qubit), {"values": {}, "sources": {}})


class TestMergeDrillPairNamespace(unittest.TestCase):
    """pair 命名空间（q0+q1）优先于两个比特各自名下。"""

    def _merge(self, mapping, qubits=("q0", "q1")):
        stub = _StubService(mapping)
        return QuantumService._merge_drill_pair(stub, list(qubits), {}, {})

    def test_pair_namespace_value_wins_over_qubit_namespace(self):
        pair = pair_name(["q0", "q1"])
        merged, sources, conflicts, _drill = self._merge(
            {
                pair: {
                    "values": {"cz_gate_fidelity": 0.985},
                    "sources": {"cz_gate_fidelity": {"source": "demo"}},
                },
                "q0": {
                    "values": {"cz_gate_fidelity": 0.90},
                    "sources": {"cz_gate_fidelity": {"source": "manual"}},
                },
            }
        )
        self.assertAlmostEqual(merged["cz_gate_fidelity"], 0.985)
        self.assertEqual(sources["cz_gate_fidelity"]["scope"], "pair")
        self.assertEqual(sources["cz_gate_fidelity"]["pair"], pair)

    def test_qubit_namespace_fills_missing_keys_only(self):
        merged, sources, _conflicts, _drill = self._merge(
            {
                "q0": {
                    "values": {"cphase": 3.14},
                    "sources": {"cphase": {"source": "manual"}},
                },
                pair_name(["q0", "q1"]): {
                    "values": {"cz_leakage": 0.003},
                    "sources": {"cz_leakage": {"source": "demo"}},
                },
            }
        )
        self.assertAlmostEqual(merged["cphase"], 3.14)
        self.assertEqual(sources["cphase"]["scope"], "qubit")
        self.assertEqual(sources["cphase"]["qubit"], "q0")
        self.assertAlmostEqual(merged["cz_leakage"], 0.003)
        self.assertEqual(sources["cz_leakage"]["scope"], "pair")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
