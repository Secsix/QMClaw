"""两比特指标名对齐：宿主 qiskit CZ 产出的原始名 ↔ lab_criteria 里的 registry 名。

背景：宿主 qiskit CZ 模拟产出 `cz_gate_fidelity_avg` / `cz_error_refsub` /
`bell_parity` 这类原始名，而工作流里写的是 registry 名（`cz_gate_fidelity` /
`cz_refsub` / `cz_parity`）。两边必须能互相解析，否则 quality_gate 会报
"metric not found upstream"。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.common import metrics as M  # noqa: E402
from services.workflow_service.server import WorkflowService  # noqa: E402


class TestCriteriaNameAliases:
    """CRITERIA_NAME_ALIASES：绑定里的原始指标名 → registry 指标名。"""

    @pytest.mark.parametrize("raw,expected", [
        ("cz_gate_fidelity_avg", "cz_gate_fidelity"),
        ("cz_fidelity_refsub", "cz_gate_fidelity"),
        ("cz_error_refsub", "cz_refsub"),
        ("cz_refsub", "cz_refsub"),
        ("bell_parity", "cz_parity"),
        ("parity_z", "cz_parity"),
        ("parity_x", "cz_parity"),
        ("cz_parity_refsub", "cz_parity"),
        ("leakage", "cz_leakage"),
        ("bell_fidelity", "bell_fidelity"),
        ("cz_fidelity", "cz_fidelity"),
    ])
    def test_alias_resolution(self, raw, expected):
        assert M.criteria_metric_name(raw) == expected

    def test_alias_resolution_with_ref(self):
        assert M.criteria_metric_name("$c1.cz_gate_fidelity_avg") == "cz_gate_fidelity"
        assert M.criteria_metric_name("$c1.bell_parity") == "cz_parity"

    def test_lookup_candidates_include_registry_name(self):
        cands = M.metric_lookup_candidates("cz_gate_fidelity")
        assert cands[0] == "cz_gate_fidelity"
        assert "cz_gate_fidelity_avg" in cands
        assert "cz_fidelity_refsub" in cands

    def test_lookup_candidates_strip_ref_prefix(self):
        assert M.metric_lookup_candidates("$c1.cz_parity")[0] == "cz_parity"


class TestCZEvaluators:
    """四个两比特判据在宿主 metrics 模块里可求值（原先只有上游有）。"""

    def test_bell_fidelity(self):
        ok = M.evaluate("bell_fidelity", 0.995)
        assert ok["ok"] is True
        bad = M.evaluate("bell_fidelity", 0.50)
        assert bad["ok"] is False

    def test_cz_fidelity(self):
        assert M.evaluate("cz_fidelity", 0.9875)["ok"] is True
        assert M.evaluate("cz_fidelity", 0.80)["ok"] is False

    def test_cz_parity_takes_abs(self):
        # 宿主 qiskit 产的 cz_parity 是负的（理想 -1），判定必须取绝对值
        out = M.evaluate("cz_parity", -0.975)
        assert out["ok"] is True
        assert out["value"] == pytest.approx(0.975)

    def test_cz_refsub_dict_and_scalar(self):
        d = M.evaluate("cz_refsub", {"pauli_error": 0.00754, "gate_fidelity": 0.99397})
        assert d["ok"] is True
        s = M.evaluate("cz_refsub", 0.00754)
        assert s["ok"] is True
        bad = M.evaluate("cz_refsub", 0.20)
        assert bad["ok"] is False

    def test_raw_host_metric_names_evaluate(self):
        """宿主原始名直接喂进 evaluate 也能落到对应判据。"""
        assert M.evaluate("cz_gate_fidelity_avg", 0.99397)["ok"] is True
        assert M.evaluate("cz_error_refsub", 0.00754)["ok"] is True
        assert M.evaluate("bell_parity", 0.99)["ok"] is True
        assert M.evaluate("leakage", 0.01)["ok"] is True

    @pytest.mark.parametrize("metric,level,value", [
        ("cz_parity", "min", 0.5),
        ("cz_refsub", "max", 0.025),
        ("bell_fidelity", "min", 0.8),
        ("cz_fidelity", "min", 0.9),
        ("cz_gate_fidelity", "min", 0.98),
        ("cz_leakage", "max", 0.01),
    ])
    def test_resolve_threshold(self, metric, level, value):
        got = M.resolve_threshold(metric, level)
        assert got.get("error") is None, got
        assert got["value"] == pytest.approx(value)


class TestQualityGateAliasLookup:
    """quality_gate 用 registry 名也能取到后端产出的原始名。"""

    def _svc(self):
        svc = WorkflowService.__new__(WorkflowService)
        return svc

    def _node(self, metric, threshold=0.9, operator=">="):
        class _N:
            pass
        n = _N()
        n.config = {"metric": metric, "threshold": threshold, "operator": operator}
        n.depends = ["c1"]
        return n

    def _ctx(self):
        return {"c1": {"status": "completed", "metrics": {
            "cz_gate_fidelity_avg": 0.99397,
            "cz_error_refsub": 0.00754,
            "bell_parity": 0.99,
            "cz_leakage": 0.01,
        }}}

    def test_quality_gate_finds_alias(self):
        svc = self._svc()
        out = svc._exec_quality_gate(self._node("cz_gate_fidelity", 0.98), self._ctx())
        assert out["status"] == "completed"
        assert out["passed"] is True
        assert out["value"] == pytest.approx(0.99397)

    def test_quality_gate_finds_refsub_alias(self):
        svc = self._svc()
        out = svc._exec_quality_gate(self._node("cz_refsub", 0.025, "<="), self._ctx())
        assert out["passed"] is True
        assert out["value"] == pytest.approx(0.00754)

    def test_quality_gate_missing_metric_still_fails(self):
        svc = self._svc()
        out = svc._exec_quality_gate(self._node("no_such_metric", 0.5), self._ctx())
        assert out["status"] == "failed"
        assert "not found upstream" in out["error"]

    def test_stop_condition_finds_alias(self):
        svc = self._svc()
        assert svc._stop_condition_met(
            {"metric": "cz_gate_fidelity", "op": ">=", "threshold": 0.98}, self._ctx()
        ) is True
