"""A1 参数回写分级判定单测（不启停服务、不打网络、不碰写闸门实现）。

覆盖任务要求的四条硬约束：
1. 三级判定：low / critical / forbidden 各归其位，未知键 fail-closed；
2. shadow 模式：闸门开、证据齐也一律 allowed=False（只判定不写）；
3. 闸门关：任何级别、任何模式都不放行（不绕过写闸门）；
4. forbidden 永不放行：即使 mode=auto + 闸门开 + 证据满分。

外加：比特边界（仅 <QUBIT_ID>）、证据缺失/低分不放行、预览端点向后兼容（新增字段不改
action/writable 既有语义）。全部用内联 policy 夹具，不受本机 config/*.local.json
或他人并发改动影响；唯一读盘的是「入库默认 mode=shadow」这一条守卫测试。
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys
import unittest
from unittest import mock

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common.writeback_policy import (  # noqa: E402
    classify_key,
    evaluate_writeback,
    load_writeback_policy,
)
from services.quantum_service.server import QuantumService  # noqa: E402


def _policy(mode: str = "auto") -> dict:
    """内联策略夹具，结构对齐 writeback_policy.json，避免依赖本机覆盖文件。"""
    return {
        "mode": mode,
        "allowed_qubits": ["<QUBIT_ID>"],
        "levels": {
            "low": {
                "keys": ["fread", "f10", "amp", "PiGate.amp"],
                "criteria": {"r2_min": 0.9, "contrast_min": 0.7},
            },
            "critical": {
                "keys": ["timing.xy", "discriminator.center0"],
                "criteria": {"r2_min": 0.9},
            },
            "forbidden": {
                "keys": ["registry_version", "calibration_epoch", "system_state"],
                "key_prefixes": ["system.", "security.", "internal."],
                "criteria": {},
            },
        },
    }


_GATE_OPEN = {"allow_set_params": True, "allow_execute": False}
_GATE_CLOSED = {"allow_set_params": False, "allow_execute": False}
_GOOD_EVIDENCE = {"r2": 0.95, "contrast": 0.85, "t1_us": 120.0}


class TestClassifyKey(unittest.TestCase):
    def test_three_levels(self) -> None:
        policy = _policy()
        self.assertEqual(classify_key("fread", policy), "low")
        self.assertEqual(classify_key("timing.xy", policy), "critical")
        self.assertEqual(classify_key("registry_version", policy), "forbidden")

    def test_unknown_key_is_forbidden_fail_closed(self) -> None:
        policy = _policy()
        self.assertEqual(classify_key("totally_unknown_key", policy), "forbidden")
        self.assertEqual(classify_key("", policy), "forbidden")

    def test_forbidden_prefix(self) -> None:
        policy = _policy()
        self.assertEqual(classify_key("security.token", policy), "forbidden")
        self.assertEqual(classify_key("system.clock", policy), "forbidden")

    def test_forbidden_overrides_misconfigured_low(self) -> None:
        """同一键同时列入 forbidden 与 low 时，永不放行优先。"""
        policy = _policy()
        policy["levels"]["low"]["keys"].append("registry_version")
        self.assertEqual(classify_key("registry_version", policy), "forbidden")


class TestEvaluateWriteback(unittest.TestCase):
    def test_shadow_never_allows_even_with_gate_and_good_evidence(self) -> None:
        decision = evaluate_writeback(
            "fread", 5.1e9, _GOOD_EVIDENCE,
            policy=_policy("shadow"), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertEqual(decision["level"], "low")
        self.assertFalse(decision["allowed"])
        self.assertIn("judge_only", decision["reason"])
        self.assertFalse(decision["requires_confirm"])

    def test_off_mode_never_allows(self) -> None:
        for mode in ("off", "unknown_mode", ""):
            decision = evaluate_writeback(
                "fread", 1.0, _GOOD_EVIDENCE,
                policy=_policy(mode), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
            )
            self.assertFalse(decision["allowed"], mode)

    def test_auto_low_allowed_when_gate_open_and_evidence_pass(self) -> None:
        decision = evaluate_writeback(
            "fread", 5.1e9, _GOOD_EVIDENCE,
            policy=_policy("auto"), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertEqual(decision["level"], "low")
        self.assertTrue(decision["allowed"])
        self.assertEqual(decision["reason"], "evidence_ok")

    def test_gate_closed_blocks_every_level(self) -> None:
        """闸门关：low / critical / forbidden 一律 allowed=False。"""
        for key in ("fread", "timing.xy", "registry_version"):
            decision = evaluate_writeback(
                key, 1.0, _GOOD_EVIDENCE,
                policy=_policy("auto"), actuation=_GATE_CLOSED, qubit="<QUBIT_ID>",
            )
            self.assertFalse(decision["allowed"], key)

    def test_critical_requires_manual_confirm_never_allowed(self) -> None:
        decision = evaluate_writeback(
            "timing.xy", 22e-6, _GOOD_EVIDENCE,
            policy=_policy("auto"), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertEqual(decision["level"], "critical")
        self.assertFalse(decision["allowed"])
        self.assertTrue(decision["requires_confirm"])
        self.assertIn("confirm", decision["reason"])

    def test_forbidden_never_allowed(self) -> None:
        for key in ("registry_version", "system.clock", "totally_unknown"):
            decision = evaluate_writeback(
                key, 1.0, _GOOD_EVIDENCE,
                policy=_policy("auto"), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
            )
            self.assertEqual(decision["level"], "forbidden", key)
            self.assertFalse(decision["allowed"], key)
            self.assertFalse(decision["requires_confirm"], key)

    def test_qubit_not_in_allowlist_is_forbidden(self) -> None:
        decision = evaluate_writeback(
            "fread", 1.0, _GOOD_EVIDENCE,
            policy=_policy("auto"), actuation=_GATE_OPEN, qubit="q_other",
        )
        self.assertEqual(decision["level"], "forbidden")
        self.assertFalse(decision["allowed"])
        self.assertIn("qubit_not_allowed", decision["reason"])

    def test_low_evidence_missing_or_below_threshold_blocks(self) -> None:
        missing = evaluate_writeback(
            "fread", 1.0, {}, policy=_policy("auto"),
            actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertFalse(missing["allowed"])
        self.assertIn("evidence_missing", missing["reason"])

        poor = evaluate_writeback(
            "fread", 1.0, {"r2": 0.5, "contrast": 0.4}, policy=_policy("auto"),
            actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertFalse(poor["allowed"])
        self.assertIn("evidence_below_threshold", poor["reason"])

    def test_candidate_value_missing_blocks(self) -> None:
        decision = evaluate_writeback(
            "fread", None, _GOOD_EVIDENCE,
            policy=_policy("auto"), actuation=_GATE_OPEN, qubit="<QUBIT_ID>",
        )
        self.assertFalse(decision["allowed"])
        self.assertIn("candidate_value_missing", decision["reason"])

    def test_default_config_mode_is_shadow(self) -> None:
        """入库默认必须最保守：读实际配置文件守卫。"""
        path = SERVER_ROOT / "config" / "writeback_policy.json"
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual(str(cfg.get("mode")), "shadow")


class TestPreviewEndpointIntegration(unittest.TestCase):
    """预览端点追加分级字段，但不改变 action / writable 既有语义。"""

    def test_preview_adds_fields_without_changing_action(self) -> None:
        service = object.__new__(QuantumService)
        candidates = [
            {
                "key": "fread", "proposed": 5.1e9, "action": "write",
                "quality": _GOOD_EVIDENCE, "reasons": [], "unique_key": "u1",
            },
            {
                "key": "timing.xy", "proposed": 22e-6, "action": "manual",
                "quality": _GOOD_EVIDENCE, "reasons": ["high_risk"], "unique_key": "u2",
            },
        ]
        with mock.patch.object(service, "_writeback_collect",
                               return_value=(candidates, {}, [], {}, {}, "<QUBIT_ID>")), \
             mock.patch.object(service, "_actuation_flags", return_value=_GATE_CLOSED), \
             mock.patch.object(service, "_audit_writeback_candidate"):
            resp = service._handle_qubit_registry_writeback_preview({"name": "<QUBIT_ID>"})

        low, critical = resp["candidates"]
        self.assertEqual(low["level"], "low")
        self.assertFalse(low["allowed"])  # shadow 默认 + 闸门关
        self.assertEqual(critical["level"], "critical")
        self.assertTrue(critical["requires_confirm"])
        # 既有字段语义不变：action / writable 仍按原逻辑
        self.assertEqual(low["action"], "write")
        self.assertEqual(critical["action"], "manual")
        self.assertEqual(resp["writable"], [low])
        self.assertEqual(resp["count"], 2)
        self.assertTrue(resp["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
