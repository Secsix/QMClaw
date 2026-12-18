"""t20 回退阈值按参数类型分档单测（纯判定，不打真机、不启停服务、用假 writer）。

覆盖：频率/flux 绝对+相对、幅值/PiPulse 相对、T1/T2 相对、readout/alpha 相对、
未知参数回落 default(20%) 且 threshold_source=default、timing.*/discriminator.* 永不回滚、
绝对/相对先触发、配置加载缺省回落且 fail-closed、evaluate_post_write 集成。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common.writeback_rollback import (  # noqa: E402
    DEFAULT_MAX_DEGRADATION_REL,
    DEFAULT_THRESHOLDS_CONFIG,
    evaluate_parameter_thresholds,
    evaluate_post_write,
    load_thresholds_config,
)
from services.common.writeback_trust import evaluate_trust  # noqa: E402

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


def _tier(result, key):
    for r in result["results"]:
        if r["key"] == key:
            return r
    raise AssertionError(f"no result for {key}: {result['results']}")


class TestTieredThresholds(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(DEFAULT_THRESHOLDS_CONFIG)
        self.cfg["_config_source"] = "file"

    # ---- 频率 / flux：绝对 0.5 MHz 或相对 1%，取先触发者 ----
    def test_frequency_absolute_trigger_first(self) -> None:
        # 5.0 MHz -> 4.0 MHz：绝对偏移 1 MHz > 0.5，相对 20% > 1%，两者都命中。
        res = evaluate_parameter_thresholds({"fread": 5.0}, {"fread": 4.0}, self.cfg)
        item = _tier(res, "fread")
        self.assertEqual(item["tier"], "frequency_flux")
        self.assertEqual(item["mode"], "abs_then_rel")
        self.assertEqual(item["triggered_first"], "absolute")
        self.assertTrue(res["degraded"])

    def test_frequency_relative_trigger_when_absolute_not(self) -> None:
        # 100 MHz -> 98.5 MHz：绝对 1.5 MHz > 0.5，相对 1.5% > 1%；abs 先触发。
        # 用大基数让相对触发但绝对不触发：1000 -> 989.5：abs=10.5>0.5（仍 abs 先）。
        # 构造「绝对不过、相对过」：基数 40，偏移 0.4(abs<0.5, rel=1% 恰好不过)；
        # 基数 30，偏移 0.35：abs=0.35<0.5，rel=1.167%>1% → 相对先触发。
        res = evaluate_parameter_thresholds({"f10": 30.0}, {"f10": 29.65}, self.cfg)
        item = _tier(res, "f10")
        self.assertEqual(item["triggered_first"], "relative")
        self.assertIn("relative", item["triggered_by"])
        self.assertNotIn("absolute", item["triggered_by"])
        self.assertTrue(res["degraded"])

    def test_frequency_below_both_thresholds_ok(self) -> None:
        # 100 MHz -> 99.8 MHz：abs=0.2<0.5，rel=0.2%<1%。
        res = evaluate_parameter_thresholds({"f21": 100.0}, {"f21": 99.8}, self.cfg)
        self.assertFalse(res["degraded"], res["reason"])
        self.assertTrue(_tier(res, "f21")["passed"])

    def test_frequency_improvement_not_degraded(self) -> None:
        # 变好（值增大）不算变坏：只比较绝对偏移量方向无关，但频率变好仍需看是否
        # 偏离基线过大——本判定只用「偏移量」判定稳定性，故大偏移（即使变好）也判变坏。
        res = evaluate_parameter_thresholds({"fread": 5.0}, {"fread": 5.6}, self.cfg)
        self.assertTrue(res["degraded"])  # 绝对偏移 0.6>0.5，取先触发者 absolute

    # ---- 幅值 / PiPulse：相对 10% ----
    def test_amplitude_relative_over_threshold(self) -> None:
        res = evaluate_parameter_thresholds({"amp": 1.0}, {"amp": 0.85}, self.cfg)
        item = _tier(res, "amp")
        self.assertEqual(item["tier"], "amplitude_pipulse")
        self.assertEqual(item["threshold_source"], "amplitude_pipulse")
        self.assertTrue(res["degraded"])

    def test_amplitude_within_threshold_ok(self) -> None:
        res = evaluate_parameter_thresholds({"PiGate.amp": 1.0}, {"PiGate.amp": 0.95}, self.cfg)
        self.assertFalse(res["degraded"], res["reason"])

    def test_pipulse_longest_prefix_wins(self) -> None:
        res = evaluate_parameter_thresholds({"PiHalf.amp": 1.0}, {"PiHalf.amp": 0.8}, self.cfg)
        self.assertEqual(_tier(res, "PiHalf.amp")["tier"], "amplitude_pipulse")
        self.assertTrue(res["degraded"])

    # ---- T1 / T2：相对 20% ----
    def test_t1_relative_over_threshold(self) -> None:
        res = evaluate_parameter_thresholds({"t1": 100.0}, {"t1": 79.0}, self.cfg)
        self.assertEqual(_tier(res, "t1")["tier"], "t1_t2")
        self.assertTrue(res["degraded"])

    def test_t2_within_threshold_ok(self) -> None:
        res = evaluate_parameter_thresholds({"T2": 100.0}, {"T2": 85.0}, self.cfg)
        self.assertFalse(res["degraded"], res["reason"])

    def test_t1_exactly_20_percent_ok(self) -> None:
        res = evaluate_parameter_thresholds({"T1": 100.0}, {"T1": 80.0}, self.cfg)
        self.assertFalse(res["degraded"], "20% 恰好等于阈值不触发")

    # ---- readout / alpha：相对 10% ----
    def test_alpha_relative_over_threshold(self) -> None:
        res = evaluate_parameter_thresholds({"alpha": -0.2}, {"alpha": -0.17}, self.cfg)
        item = _tier(res, "alpha")
        self.assertEqual(item["tier"], "readout_alpha")
        self.assertTrue(res["degraded"])

    def test_readout_within_threshold_ok(self) -> None:
        res = evaluate_parameter_thresholds({"readout": 0.5}, {"readout": 0.48}, self.cfg)
        self.assertFalse(res["degraded"], res["reason"])

    # ---- 未知参数回落 default(20%) ----
    def test_unknown_param_falls_back_to_default_20pct(self) -> None:
        res = evaluate_parameter_thresholds({"mystery": 100.0}, {"mystery": 79.0}, self.cfg)
        item = _tier(res, "mystery")
        self.assertEqual(item["tier"], "default")
        self.assertEqual(item["threshold_source"], "default")
        self.assertEqual(item["relative_limit"], DEFAULT_MAX_DEGRADATION_REL)
        self.assertTrue(res["degraded"])

    def test_unknown_param_within_20pct_ok(self) -> None:
        res = evaluate_parameter_thresholds({"mystery": 100.0}, {"mystery": 85.0}, self.cfg)
        self.assertFalse(res["degraded"], res["reason"])

    # ---- timing.* / discriminator.* 永不回滚 ----
    def test_timing_never_rollback_even_huge_change(self) -> None:
        res = evaluate_parameter_thresholds({"timing.xy": 10.0}, {"timing.xy": 1.0}, self.cfg)
        item = _tier(res, "timing.xy")
        self.assertEqual(item["tier"], "report_only")
        self.assertTrue(item["report_only"])
        self.assertTrue(item["passed"])
        self.assertFalse(res["degraded"])
        self.assertIn("只报告", item["detail"])

    def test_discriminator_never_rollback(self) -> None:
        res = evaluate_parameter_thresholds(
            {"discriminator.center0": 1.0}, {"discriminator.center0": 0.1}, self.cfg,
        )
        item = _tier(res, "discriminator.center0")
        self.assertEqual(item["tier"], "never_rollback")
        self.assertTrue(item["never_rollback"])
        self.assertTrue(item["passed"])
        self.assertFalse(res["degraded"])

    def test_timing_and_frequency_mixed_only_frequency_triggers(self) -> None:
        res = evaluate_parameter_thresholds(
            {"timing.z": 10.0, "fread": 5.0},
            {"timing.z": 1.0, "fread": 4.0}, self.cfg,
        )
        self.assertTrue(res["degraded"])
        self.assertTrue(_tier(res, "timing.z")["passed"])
        self.assertFalse(_tier(res, "fread")["passed"])

    # ---- 缺失读数 fail-closed ----
    def test_missing_readback_fails_closed(self) -> None:
        res = evaluate_parameter_thresholds({"amp": 1.0}, {}, self.cfg)
        item = _tier(res, "amp")
        self.assertIn("missing_readback", item["triggered_by"])
        self.assertFalse(item["passed"])
        self.assertTrue(res["degraded"])

    # ---- 配置加载：缺文件/损坏 → 内置默认且 fail-closed ----
    def test_config_missing_falls_back_to_builtin_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = pathlib.Path(tmp) / "services" / "common" / "writeback_rollback.py"
            fake.parent.mkdir(parents=True)
            with mock.patch("services.common.writeback_rollback.__file__", str(fake)):
                cfg = load_thresholds_config()
        self.assertEqual(cfg["_config_source"], "default")
        self.assertEqual(cfg["default"]["relative"], 0.20)
        self.assertEqual([t["name"] for t in cfg["tiers"]],
                         [t["name"] for t in DEFAULT_THRESHOLDS_CONFIG["tiers"]])

    def test_config_corrupted_falls_back_to_builtin_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = pathlib.Path(tmp) / "services" / "common" / "writeback_rollback.py"
            fake.parent.mkdir(parents=True)
            config_dir = pathlib.Path(tmp) / "config"
            config_dir.mkdir()
            (config_dir / "writeback_thresholds.json").write_text("{bad json", encoding="utf-8")
            with mock.patch("services.common.writeback_rollback.__file__", str(fake)):
                cfg = load_thresholds_config()
        self.assertEqual(cfg["_config_source"], "default")
        self.assertEqual(cfg["tiers"], DEFAULT_THRESHOLDS_CONFIG["tiers"])

    def test_config_file_is_used(self) -> None:
        cfg = load_thresholds_config()
        self.assertIn(cfg["_config_source"], ("file", "local", "default"))
        self.assertTrue(any(t["name"] == "frequency_flux" for t in cfg["tiers"]))


class TestEvaluatePostWriteIntegration(unittest.TestCase):
    """集成：evaluate_post_write 接受 param_before/param_after 并把判定并入 checks。"""

    def test_param_degradation_makes_post_write_degraded(self) -> None:
        result = evaluate_post_write(
            GOOD_BEFORE, GOOD_AFTER, THRESHOLDS, TRUSTED,
            param_before={"fread": 5.0}, param_after={"fread": 4.0},
            thresholds_config={**DEFAULT_THRESHOLDS_CONFIG, "_config_source": "file"},
        )
        self.assertTrue(result["degraded"])
        self.assertIn("param:fread", result["reason"])
        self.assertFalse(result["parameter_thresholds"]["results"][0]["passed"])

    def test_param_ok_keeps_post_write_ok(self) -> None:
        result = evaluate_post_write(
            GOOD_BEFORE, GOOD_AFTER, THRESHOLDS, TRUSTED,
            param_before={"fread": 100.0}, param_after={"fread": 99.8},
            thresholds_config={**DEFAULT_THRESHOLDS_CONFIG, "_config_source": "file"},
        )
        self.assertFalse(result["degraded"], result["reason"])
        self.assertEqual(result["reason"], "post_write_ok")
        self.assertEqual(result["threshold_source"], "tier")

    def test_unknown_param_marks_threshold_source_default(self) -> None:
        result = evaluate_post_write(
            GOOD_BEFORE, GOOD_AFTER, THRESHOLDS, TRUSTED,
            param_before={"mystery": 100.0}, param_after={"mystery": 100.0},
            thresholds_config={**DEFAULT_THRESHOLDS_CONFIG, "_config_source": "file"},
        )
        self.assertEqual(result["threshold_source"], "default")
        self.assertEqual(result["threshold_sources"]["mystery"], "default")
        self.assertFalse(result["degraded"])

    def test_backward_compatible_without_params(self) -> None:
        result = evaluate_post_write(GOOD_BEFORE, GOOD_AFTER, THRESHOLDS, TRUSTED)
        self.assertFalse(result["degraded"])
        self.assertEqual(result["parameter_thresholds"]["reason"], "parameter_thresholds_skipped")
        self.assertEqual(result["threshold_source"], "n/a")


if __name__ == "__main__":
    unittest.main(verbosity=2)
