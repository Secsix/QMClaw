"""pair scope 的**声明式引擎 vs legacy 引擎**一致性测试（parity）。

背景：``server/config/state_machine.json`` 的 ``scopes.pair.engine`` 已从
``legacy`` 切成 ``config`` —— 状态判定改由 ``pair_states[*].when`` 表达式驱动
（``services/common/state_expr.py``），不再由 ``pair_state.derive_pair_state``
里手写的链式递进决定。

红线（``services/common/state_expr.py`` 文件头）：**声明式结果必须与 legacy
逐条一致**，否则不允许把 scope 的 engine 从 legacy 改成 config。
这个文件就是守着这条红线的。

两条路径的差别只在「选哪个状态」：
* legacy：Python 里手写的链式递进（zpa ∧ cphase ∧ frame ∧ leakage ∧ fidelity）；
* 声明式：结构表里累积式写法的 ``when`` 表达式（复刻同一条链）。

reasons / metrics / missing / next_action 走同一份实现
（``pair_state._pair_evidence_eval``），所以这里逐字段比对。
"""
from __future__ import annotations

import unittest

from services.common.pair_state import (
    PAIR_STATES,
    derive_pair_state,
    derive_pair_state_declarative,
    pair_prerequisites,
)
from services.common.state_machine import load_state_machine, scope_specs


def _prereq(*states: str):
    return pair_prerequisites(
        [{"qubit": "q%d" % i, "state": s} for i, s in enumerate(states)]
    )


def _ready():
    return _prereq("amp_calibrated", "state_discriminated")


def _not_ready():
    return _prereq("amp_calibrated", "freq_locked")


class TestPairEngineParity(unittest.TestCase):
    """同一组证据下，legacy 与声明式必须给出同一个结论。"""

    def _assert_same(self, evidence, prerequisites=None, expected_state=None):
        pre = _ready() if prerequisites is None else prerequisites
        legacy = derive_pair_state(evidence, prerequisites=pre)
        declared = derive_pair_state_declarative(evidence, prerequisites=pre)
        for field in (
            "scope",
            "state",
            "state_index",
            "description",
            "reasons",
            "missing",
            "missing_detail",
            "next_action",
            "metrics",
            "criteria_version",
            "ready",
        ):
            self.assertEqual(legacy[field], declared[field], "字段 %r 不一致" % field)
        self.assertEqual(legacy["prerequisites"], declared["prerequisites"])
        if expected_state is not None:
            self.assertEqual(legacy["state"], expected_state)
            self.assertEqual(declared["state"], expected_state)
        return declared

    def test_empty_evidence_is_pair_ready(self):
        self._assert_same({}, expected_state="pair_ready")

    def test_zpa_only(self):
        self._assert_same({"zpa_point": True}, expected_state="cz_point_found")

    def test_zpa_plus_cphase(self):
        self._assert_same(
            {"zpa_point": True, "cphase": 3.14}, expected_state="phase_locked"
        )

    def test_plus_frame_residual(self):
        self._assert_same(
            {"zpa_point": True, "cphase": 3.14, "frame_residual_rad": 0.01},
            expected_state="frame_corrected",
        )

    def test_plus_leakage(self):
        self._assert_same(
            {
                "zpa_point": True,
                "cphase": 3.14,
                "frame_residual_rad": 0.01,
                "cz_leakage": 0.003,
            },
            expected_state="leakage_bounded",
        )

    def test_plus_gate_fidelity(self):
        self._assert_same(
            {
                "zpa_point": True,
                "cphase": 3.14,
                "frame_residual_rad": 0.01,
                "cz_leakage": 0.003,
                "cz_gate_fidelity": 0.995,
            },
            expected_state="gate_verified",
        )

    def test_cphase_off_target_does_not_advance(self):
        self._assert_same(
            {"zpa_point": True, "cphase": 2.0}, expected_state="cz_point_found"
        )

    def test_frame_residual_over_tolerance_does_not_advance(self):
        # 0.2 rad 远超 cphase 的 tolerance_rad（0.05）
        self._assert_same(
            {"zpa_point": True, "cphase": 3.14, "frame_residual_rad": 0.2},
            expected_state="phase_locked",
        )

    def test_leakage_over_limit_does_not_advance(self):
        self._assert_same(
            {
                "zpa_point": True,
                "cphase": 3.14,
                "frame_residual_rad": 0.01,
                "cz_leakage": 0.5,
            },
            expected_state="frame_corrected",
        )

    def test_fidelity_below_bound_does_not_advance(self):
        self._assert_same(
            {
                "zpa_point": True,
                "cphase": 3.14,
                "frame_residual_rad": 0.01,
                "cz_leakage": 0.003,
                "cz_gate_fidelity": 0.5,
            },
            expected_state="leakage_bounded",
        )

    def test_prerequisite_failure_caps_at_pair_ready(self):
        full = {
            "zpa_point": True,
            "cphase": 3.14,
            "frame_residual_rad": 0.01,
            "cz_leakage": 0.003,
            "cz_gate_fidelity": 0.995,
        }
        declared = self._assert_same(full, prerequisites=_not_ready())
        self.assertEqual(declared["state"], "pair_ready")
        self.assertIn("prerequisites", declared["missing"])
        self.assertIn("封顶", "".join(declared["reasons"]))
        self.assertFalse(declared["ready"])

    def test_zpa_string_truthy_is_accepted(self):
        # legacy 的 _flag 认 "found"，state_expr.flag 不认 ⇒ 声明式路径先归一
        result = self._assert_same(
            {"zpa_point": "found", "cphase": 3.14}, expected_state="phase_locked"
        )
        self.assertIn("zpa_point=True", "".join(result["reasons"]))

    def test_missing_zpa_does_not_skip_levels(self):
        # 其余证据齐全但没有 zpa_point：链路不跳级
        self._assert_same(
            {
                "cphase": 3.14,
                "frame_residual_rad": 0.01,
                "cz_leakage": 0.003,
                "cz_gate_fidelity": 0.995,
            },
            expected_state="pair_ready",
        )

    def test_leakage_alone_is_not_enough(self):
        self._assert_same(
            {"zpa_point": True, "cz_leakage": 0.003}, expected_state="cz_point_found"
        )


class TestPairConfigIsDeclarative(unittest.TestCase):
    """结构表侧：pair scope 已切声明式，且六态都写了 when。"""

    def test_scope_engine_is_config(self):
        machine = load_state_machine()
        specs = scope_specs(machine)
        self.assertEqual(specs["pair"]["engine"], "config")

    def test_every_pair_state_has_when(self):
        machine = load_state_machine()
        states = machine.get("pair_states") or {}
        for name in PAIR_STATES:
            body = states.get(name) or {}
            self.assertIn("when", body, "pair 状态 %r 缺 when 表达式" % name)
            self.assertTrue(body.get("next_action"), "pair 状态 %r 缺 next_action" % name)

    def test_state_table_still_exposes_legacy_contract(self):
        from services.common.state_machine import state_table_extended

        table = state_table_extended(scope="pair")
        self.assertEqual(table["scope"], "pair")
        self.assertEqual(len(table["states"]), len(PAIR_STATES))
        self.assertEqual(table["prerequisite_state"], "amp_calibrated")
        self.assertIn("dsl_support", table["execution"])


if __name__ == "__main__":
    unittest.main()
