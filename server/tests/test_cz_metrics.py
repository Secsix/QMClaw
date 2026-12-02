"""CZ（同轮 reference 扣减）口径的单测 —— 不需要 qiskit。

对应计划 P1：把 CZ 门保真度从「裸奇偶」升级成「同轮 reference 扣减」口径，
阈值落在 `server/config/lab_criteria.json`，口径计算落在
`services/quantum_service/cz_metrics.py`（纯 Python，不依赖 qiskit）。

测的东西：
* `reference_subtracted` 的扣减公式与理想/退化边界；
* `estimate_phase` 的相位拟合（含点数不足的退化路径）；
* `leakage_proxy` / `parity_from_counts` 的计数口径；
* `metric_convert` 把 CZ 指标别名翻成状态机证据键；
* `lab_criteria.json` 里 CZ 阈值与 `metrics.evaluate` 的判据一致。

跑法：
    cd server && python -m unittest tests.test_cz_metrics -v
"""
from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from services.common import metrics as metrics_mod  # noqa: E402
from services.common.metric_convert import to_evidence  # noqa: E402
from services.common.metrics import load_criteria  # noqa: E402
from services.quantum_service.cz_metrics import (  # noqa: E402
    PAULI_ERROR_WEIGHT,
    TARGET_CPHASE,
    estimate_phase,
    fit_zpa_working_point,
    gate_fidelity_avg,
    leakage_proxy,
    parity_from_counts,
    reference_subtracted,
    wrap_pi,
)


class TestReferenceSubtracted(unittest.TestCase):
    """e_CZ = (e_cycle - e_ref) / (1 - e_ref)，F_avg = 1 - 0.8·e_CZ。"""

    def test_ideal_has_no_error(self):
        r = reference_subtracted(-1.0, 1.0)
        self.assertAlmostEqual(r["e_cycle"], 0.0, places=9)
        self.assertAlmostEqual(r["e_ref"], 0.0, places=9)
        self.assertAlmostEqual(r["e_CZ"], 0.0, places=9)
        self.assertAlmostEqual(r["F_avg"], 1.0, places=9)
        self.assertAlmostEqual(r["cz_fidelity_refsub"], 1.0, places=9)
        self.assertAlmostEqual(r["cz_gate_fidelity_avg"], 1.0, places=9)
        self.assertAlmostEqual(r["cz_parity_refsub"], -1.0, places=9)

    def test_shared_error_is_absorbed_by_reference(self):
        """制备/读出误差两条线路都有 ⇒ 扣掉参考后不应算到 CZ 头上。"""
        r = reference_subtracted(-0.8, 0.8)
        self.assertAlmostEqual(r["e_cycle"], 0.1, places=9)
        self.assertAlmostEqual(r["e_ref"], 0.1, places=9)
        self.assertAlmostEqual(r["e_CZ"], 0.0, places=9)
        self.assertAlmostEqual(r["F_avg"], 1.0, places=9)

    def test_residual_error_is_attributed_to_cz(self):
        r = reference_subtracted(-0.8, 0.9)
        self.assertAlmostEqual(r["e_cycle"], 0.1, places=9)
        self.assertAlmostEqual(r["e_ref"], 0.05, places=9)
        expected = (0.1 - 0.05) / (1.0 - 0.05)
        self.assertAlmostEqual(r["e_CZ"], expected, places=9)
        self.assertAlmostEqual(
            r["F_avg"], 1.0 - PAULI_ERROR_WEIGHT * expected, places=9
        )
        self.assertAlmostEqual(
            r["cz_gate_fidelity_avg"], r["F_avg"], places=9
        )

    def test_flat_keys_present(self):
        r = reference_subtracted(-0.6, 0.9)
        for key in (
            "e_cycle",
            "e_ref",
            "e_CZ",
            "F_avg",
            "cz_error_cycle",
            "cz_error_ref",
            "cz_error_refsub",
            "cz_fidelity_refsub",
            "cz_gate_fidelity_avg",
            "cz_parity_refsub",
        ):
            self.assertIn(key, r)
        self.assertAlmostEqual(r["cz_error_refsub"], r["e_CZ"], places=9)
        self.assertAlmostEqual(r["cz_error_cycle"], r["e_cycle"], places=9)
        self.assertAlmostEqual(r["cz_error_ref"], r["e_ref"], places=9)

    def test_gate_fidelity_avg_threshold(self):
        """e_CZ = 0.025 ⇔ F_avg = 0.98（lab_criteria 的 target_gate_fidelity）。"""
        self.assertAlmostEqual(gate_fidelity_avg(0.025), 0.98, places=9)
        self.assertAlmostEqual(gate_fidelity_avg(0.0), 1.0, places=9)
        self.assertAlmostEqual(gate_fidelity_avg(0.1), 0.92, places=9)
        self.assertEqual(gate_fidelity_avg(-1.0), 1.0)  # 负误差截断到 0

    def test_degenerate_reference_does_not_divide_by_zero(self):
        r = reference_subtracted(-1.0, -1.0)  # 参考本身全错 ⇒ denom ≈ 0
        self.assertTrue(math.isfinite(r["e_CZ"]))
        self.assertGreaterEqual(r["e_CZ"], 0.0)


class TestEstimatePhase(unittest.TestCase):
    """相位拟合：P1(θ) = (1 - cos(φ+θ)) / 2。"""

    @staticmethod
    def _series(phi, n=9):
        thetas = [2.0 * math.pi * i / n for i in range(n)]
        probs = [(1.0 - math.cos(phi + t)) / 2.0 for t in thetas]
        return thetas, probs

    def test_fit_recovers_pi_phase(self):
        thetas, probs = self._series(math.pi)
        fit = estimate_phase(probs, thetas, target=TARGET_CPHASE)
        self.assertAlmostEqual(fit["phase_rad"], math.pi, places=6)
        self.assertAlmostEqual(fit["residual_rad"], 0.0, places=6)
        self.assertAlmostEqual(fit["amplitude"], 1.0, places=6)
        self.assertAlmostEqual(fit["r2"], 1.0, places=6)
        self.assertEqual(fit["points"], 9)

    def test_fit_recovers_zero_phase_for_frame_probe(self):
        thetas, probs = self._series(0.0)
        fit = estimate_phase(probs, thetas, target=0.0)
        self.assertAlmostEqual(fit["phase_rad"], 0.0, places=6)
        self.assertAlmostEqual(fit["residual_rad"], 0.0, places=6)

    def test_offset_shows_up_as_residual(self):
        """实际相位偏离目标 π 一点点 ⇒ residual_rad 不为 0。"""
        thetas, probs = self._series(math.pi - 0.02)
        fit = estimate_phase(probs, thetas, target=TARGET_CPHASE)
        self.assertAlmostEqual(fit["residual_rad"], 0.02, places=5)

    def test_too_few_points_degrades_gracefully(self):
        fit = estimate_phase([0.5, 0.5], [0.0, math.pi], target=TARGET_CPHASE)
        self.assertEqual(fit["points"], 2)
        self.assertEqual(fit["phase_rad"], 0.0)
        self.assertEqual(fit["residual_rad"], 0.0)


class TestLeakageAndParity(unittest.TestCase):
    def test_leakage_proxy(self):
        self.assertAlmostEqual(leakage_proxy(1000, 1000), 0.0, places=9)
        self.assertAlmostEqual(leakage_proxy(900, 1000), 0.1, places=9)
        self.assertEqual(leakage_proxy(0, 0), 0.0)  # 总数为 0 不炸
        self.assertEqual(leakage_proxy(2000, 1000), 0.0)  # 截断到 [0,1]

    def test_parity_from_counts(self):
        # little-endian：'00' ⇒ q0=0,q1=0；'11' ⇒ q0=1,q1=1
        self.assertAlmostEqual(
            parity_from_counts({"00": 500, "11": 500}), 1.0, places=9
        )
        self.assertAlmostEqual(
            parity_from_counts({"01": 500, "10": 500}), -1.0, places=9
        )
        mixed = parity_from_counts({"00": 375, "01": 125, "10": 125, "11": 375})
        self.assertAlmostEqual(mixed, 0.5, places=9)

    def test_wrap_pi(self):
        self.assertAlmostEqual(wrap_pi(3 * math.pi), math.pi, places=9)
        self.assertAlmostEqual(wrap_pi(-3 * math.pi), math.pi, places=9)
        self.assertAlmostEqual(wrap_pi(0.5), 0.5, places=9)


class TestEvidenceMapping(unittest.TestCase):
    """CZ 指标 → 状态机证据键（pair scope 用）。"""

    def _evidence(self, metrics):
        evidence, _notes = to_evidence(metrics)
        return evidence

    def test_avg_fidelity_alias(self):
        ev = self._evidence({"cz_gate_fidelity_avg": 0.9812})
        self.assertIn("cz_gate_fidelity", ev)
        self.assertAlmostEqual(ev["cz_gate_fidelity"], 0.9812, places=6)

    def test_refsub_fidelity_alias(self):
        ev = self._evidence({"cz_fidelity_refsub": 0.975})
        self.assertIn("cz_gate_fidelity", ev)
        self.assertAlmostEqual(ev["cz_gate_fidelity"], 0.975, places=6)

    def test_raw_fidelity_alias(self):
        ev = self._evidence({"cz_fidelity": 0.99})
        self.assertIn("cz_gate_fidelity", ev)

    def test_frame_residual_passthrough(self):
        ev = self._evidence({"frame_residual_rad": 0.012})
        self.assertIn("frame_residual_rad", ev)
        self.assertAlmostEqual(ev["frame_residual_rad"], 0.012, places=6)

    def test_cphase_passthrough(self):
        ev = self._evidence({"cphase": 3.13})
        self.assertIn("cphase", ev)


class TestLabCriteria(unittest.TestCase):
    """阈值与判据口径必须写在 lab_criteria.json（人改）。"""

    def setUp(self):
        self.criteria = load_criteria()

    def test_cz_gate_fidelity_threshold_is_098(self):
        th = self.criteria["metrics"]["cz_gate_fidelity"]["thresholds"]
        self.assertAlmostEqual(float(th["min_fidelity"]), 0.98, places=9)

    def test_cz_refsub_block_exists(self):
        metrics_def = self.criteria["metrics"]["cz_refsub"]["thresholds"]
        self.assertAlmostEqual(
            float(metrics_def["max_pauli_error_refsub"]), 0.025, places=9
        )
        self.assertAlmostEqual(
            float(metrics_def["target_gate_fidelity"]), 0.98, places=9
        )

    def test_evaluate_uses_configured_threshold(self):
        ok = metrics_mod.evaluate("cz_gate_fidelity", 0.98, self.criteria)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["verdict"], "verified")
        bad = metrics_mod.evaluate("cz_gate_fidelity", 0.97, self.criteria)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["verdict"], "degraded")


class TestS21DipEvaluation(unittest.TestCase):
    """lab_criteria 有 s21_dip 阈值，evaluate 就必须有对应求值器（曾缺失导致 KeyError）。"""

    def setUp(self):
        self.criteria = load_criteria()

    def test_dispatch_no_longer_raises(self):
        out = metrics_mod.evaluate("s21_dip", -25.0, self.criteria)
        self.assertEqual(out["metric"], "s21_dip")
        self.assertTrue(out["ok"])

    def test_deep_dip_and_small_offset_is_good(self):
        out = metrics_mod.evaluate(
            "s21_dip", {"depth_db": -25.0, "offset_from_fread_mhz": 1.5}, self.criteria
        )
        self.assertTrue(out["ok"])
        self.assertEqual(out["verdict"], "good")

    def test_shallow_dip_is_poor(self):
        th = self.criteria["metrics"]["s21_dip"]["thresholds"]
        shallow = float(th["min_depth_db"]) + 1.0  # e.g. -19 dB > -20 dB
        out = metrics_mod.evaluate("s21_dip", {"depth_db": shallow}, self.criteria)
        self.assertFalse(out["ok"])
        self.assertEqual(out["verdict"], "poor")
        self.assertIn("dip 深度", out["next_step"])

    def test_large_offset_is_poor(self):
        th = self.criteria["metrics"]["s21_dip"]["thresholds"]
        big = float(th["max_offset_from_fread_mhz"]) + 1.0
        out = metrics_mod.evaluate(
            "s21_dip", {"depth_db": -30.0, "offset_from_fread_mhz": big}, self.criteria
        )
        self.assertFalse(out["ok"])
        self.assertIn("频偏", out["next_step"])

    def test_analysis_service_raw_keys_are_understood(self):
        # 分析服务 s21_dip() 产 amp_amp0_min / fread_meas_amp0 / fread_ref
        out = metrics_mod.evaluate(
            "s21_dip",
            {"amp_amp0_min": -28.0, "fread_meas_amp0": 4350.5, "fread_ref": 4350.0},
            self.criteria,
        )
        self.assertTrue(out["ok"])
        self.assertAlmostEqual(out["value"]["offset_from_fread_mhz"], 0.5, places=6)

    def test_missing_depth_is_poor_not_crash(self):
        out = metrics_mod.evaluate("s21_dip", {}, self.criteria)
        self.assertFalse(out["ok"])
        self.assertIn("缺 dip 深度", out["next_step"])


class TestFitZpaWorkingPoint(unittest.TestCase):
    """扫耦合器相位旋钮拟合 CZ 工作点（φ(u)=target+(δ−u)，解 u*=δ）。"""

    @staticmethod
    def _series(offset: float, n: int = 9, span: float = 0.2):
        knobs = [(-span + 2.0 * span * i / (n - 1)) for i in range(n)]
        phases = [TARGET_CPHASE + (offset - u) for u in knobs]
        return knobs, phases

    def test_finds_offset(self):
        knobs, phases = self._series(0.05)
        out = fit_zpa_working_point(knobs, phases)
        self.assertTrue(out["zpa_point"])
        self.assertAlmostEqual(out["zpa_offset"], 0.05, places=6)
        self.assertAlmostEqual(out["zpa_slope"], -1.0, places=6)
        self.assertGreater(out["zpa_r2"], 0.99)
        self.assertEqual(out["zpa_points"], 9)

    def test_too_few_points_is_not_found(self):
        knobs, phases = self._series(0.05, n=3)
        out = fit_zpa_working_point(knobs, phases)
        self.assertFalse(out["zpa_point"])
        self.assertEqual(out["zpa_offset"], 0.0)
        self.assertEqual(out["zpa_residual_rad"], 0.0)  # 不能是 inf（JSON 装不下）

    def test_flat_curve_is_not_found(self):
        knobs = [-0.2, -0.1, 0.0, 0.1, 0.2]
        phases = [TARGET_CPHASE] * 5  # 相位不随旋钮动 → 没扫到工作点
        out = fit_zpa_working_point(knobs, phases)
        self.assertFalse(out["zpa_point"])

    def test_offset_outside_scan_is_not_found(self):
        knobs, phases = self._series(1.5)  # 工作点在扫描范围外
        out = fit_zpa_working_point(knobs, phases)
        self.assertFalse(out["zpa_point"])

    def test_result_is_json_serialisable(self):
        knobs, phases = self._series(0.05)
        out = fit_zpa_working_point(knobs, phases)
        json.dumps(out)  # 不抛异常即通过
        self.assertIsInstance(out["zpa_point"], bool)


if __name__ == "__main__":
    unittest.main()
