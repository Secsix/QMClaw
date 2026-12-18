# -*- coding: utf-8 -*-
"""Tier2 模板库 schema v2 + 检索升级 + 存量迁移的单测（B2）。

覆盖任务 t13 五类要求：
* 老模板可读（v1 模板自动补 v2 字段，语义不变）
* 迁移幂等（第二次跑 ``changed_count == 0``）
* 检索排序（fn 命中优先 → 成功率 → 最近成功 → 具体度 → id）
* 区间匹配（参数越界淘汰）
* 未命中返回（明确 ``hit=False / reason=no_match``，不强凑）
"""

from __future__ import annotations

import unittest

from services.common import templates as tpl


def _tpl(id, fn="sq.t1", edge="e", success=0, failure=0, **kwargs):
    body = {
        "id": id,
        "edge": edge,
        "action": {"fn": fn, "params": {}},
        "prior_success_rate": 0.6,
        "observed": {"success": success, "failure": failure},
    }
    body.update(kwargs)
    return body


class TestBackwardCompat(unittest.TestCase):
    """老模板（schema v1）可读：缺字段补默认值，既有语义字段原样保留。"""

    def test_v1_template_gets_v2_fields(self):
        old = _tpl("T1", success=4, failure=1, scope="qubit",
                   action={"fn": "sq.t1", "params": {"shots": 100}})
        out = tpl.normalize_template(old)
        self.assertEqual(out["schema_version"], tpl.SCHEMA_VERSION)
        self.assertEqual(out["applicability"], {"chip": None, "qubits": [], "scope": "qubit"})
        self.assertEqual(out["preconditions"], {"states": [], "evidence": [], "min_samples": 0})
        self.assertEqual(out["param_defaults"], {"shots": 100})
        self.assertEqual(out["param_ranges"], {})
        self.assertEqual(out["effect_stats"]["success_count"], 4)
        self.assertEqual(out["effect_stats"]["failure_count"], 1)
        # 语义字段未被改写
        self.assertEqual(out["edge"], "e")
        self.assertEqual(out["action"]["params"], {"shots": 100})
        self.assertEqual(out["observed"], {"success": 4, "failure": 1})

    def test_normalize_v2_is_idempotent(self):
        once = tpl.normalize_template(_tpl("T1"))
        self.assertEqual(tpl.normalize_template(once), once)

    def test_explicit_v2_values_preserved(self):
        custom = _tpl("T1",
                      applicability={"chip": "chipA", "qubits": ["q0"], "scope": "qubit"},
                      param_ranges={"shots": {"min": 100, "max": 1000}},
                      preconditions={"states": ["freq_locked"], "min_samples": 3},
                      effect_stats={"last_success_at": 123.0})
        out = tpl.normalize_template(custom)
        self.assertEqual(out["applicability"]["chip"], "chipA")
        self.assertEqual(out["applicability"]["qubits"], ["q0"])
        self.assertEqual(out["param_ranges"]["shots"], {"min": 100.0, "max": 1000.0})
        self.assertEqual(out["preconditions"]["states"], ["freq_locked"])
        self.assertEqual(out["preconditions"]["min_samples"], 3)
        self.assertEqual(out["effect_stats"]["last_success_at"], 123.0)

    def test_legacy_chip_qubit_and_precondition_are_read(self):
        old = _tpl("T1", chip="chipA", qubit="q2", precondition="freq_locked")
        out = tpl.normalize_template(old)
        self.assertEqual(out["applicability"]["chip"], "chipA")
        self.assertEqual(out["applicability"]["qubits"], ["q2"])
        self.assertEqual(out["preconditions"]["states"], ["freq_locked"])


class TestMigration(unittest.TestCase):
    """存量迁移：backfill_templates / backfill_template 幂等。"""

    def test_backfill_reports_changed_fields(self):
        old = _tpl("T1")
        result = tpl.backfill_template(old)
        self.assertIn("schema_version", result["changed"])
        self.assertIn("applicability", result["changed"])
        self.assertIn("effect_stats", result["changed"])
        self.assertEqual(result["template"]["schema_version"], 2)

    def test_backfill_is_idempotent(self):
        once = tpl.backfill_template(_tpl("T1"))
        twice = tpl.backfill_template(once["template"])
        self.assertEqual(twice["changed"], [])
        self.assertEqual(twice["template"], once["template"])

    def test_batch_backfill_counts_presence(self):
        items = [_tpl("A"), _tpl("B", applicability={"chip": "chipA"})]
        report = tpl.backfill_templates(items)
        self.assertEqual(report["count"], 2)
        self.assertEqual(report["changed_count"], 2)
        self.assertEqual(report["field_presence"]["applicability"], 1)
        self.assertEqual(report["field_presence"]["effect_stats"], 0)

    def test_batch_backfill_second_run_no_changes(self):
        report = tpl.backfill_templates([_tpl("A"), _tpl("B")])
        second = tpl.backfill_templates(report["templates"])
        self.assertEqual(second["changed_count"], 0)


class TestMatchTemplates(unittest.TestCase):
    """检索升级：范围过滤 + 参数区间 + 排序 + 明确未命中。"""

    def test_fn_match_takes_priority(self):
        items = [
            _tpl("other-fn", fn="sq.t2", success=20),  # 高成功率但 fn 不符
            _tpl("exact-fn", fn="sq.t1", success=1),
        ]
        result = tpl.match_templates(items, fn="sq.t1")
        self.assertTrue(result["hit"])
        self.assertEqual(result["template"]["id"], "exact-fn")

    def test_success_rate_then_recency_then_id(self):
        low = _tpl("low", success=1, failure=9)
        high = _tpl("high", success=9, failure=1,
                    effect_stats={"last_success_at": 100.0})
        newer = _tpl("newer", success=9, failure=1,
                     effect_stats={"last_success_at": 200.0})
        result = tpl.match_templates([low, high, newer])
        self.assertEqual([m["template"]["id"] for m in result["matches"]],
                         ["newer", "high", "low"])

    def test_param_range_filters_out_of_range(self):
        good = _tpl("good", param_ranges={"shots": {"min": 100, "max": 1000}})
        result = tpl.match_templates([good], params={"shots": 500})
        self.assertTrue(result["hit"])
        self.assertEqual(result["template"]["id"], "good")
        outside = tpl.match_templates([good], params={"shots": 5000})
        self.assertFalse(outside["hit"])
        self.assertEqual(outside["reason"], "no_match")
        self.assertTrue(any("param_out_of_range" in r["reason"] for r in outside["rejected"]))

    def test_applicability_filters(self):
        chip_only = _tpl("chipA", applicability={"chip": "chipA"})
        result = tpl.match_templates([chip_only], chip="chipB")
        self.assertFalse(result["hit"])
        self.assertEqual(result["reason"], "no_match")
        self.assertTrue(tpl.match_templates([chip_only], chip="chipA")["hit"])
        # 未声明适用范围的模板 = 通用，任何 chip/qubit/scope 都能命中
        generic = _tpl("generic")
        self.assertTrue(tpl.match_templates([generic], chip="chipB", qubit="q9", scope="pair")["hit"])

    def test_scope_and_qubit_filters(self):
        scoped = _tpl("pair", applicability={"scope": "pair", "qubits": ["q0", "q1"]})
        self.assertTrue(tpl.match_templates([scoped], scope="pair", qubit="q1")["hit"])
        self.assertFalse(tpl.match_templates([scoped], scope="qubit", qubit="q1")["hit"])
        self.assertFalse(tpl.match_templates([scoped], scope="pair", qubit="q2")["hit"])

    def test_no_match_returns_empty_not_forced(self):
        result = tpl.match_templates([_tpl("A", edge="e1")], edge="e2")
        self.assertFalse(result["hit"])
        self.assertIsNone(result["template"])
        self.assertEqual(result["reason"], "no_match")

    def test_empty_library_reason(self):
        result = tpl.match_templates([])
        self.assertEqual(result["reason"], "empty_library")
        self.assertFalse(result["hit"])

    def test_retired_template_excluded(self):
        retired = _tpl("retired", status="retired")
        result = tpl.match_templates([retired])
        self.assertFalse(result["hit"])
        self.assertTrue(tpl.match_templates([retired], include_retired=True)["hit"])

    def test_edge_none_only_mode(self):
        on_edge = _tpl("on-edge", edge="e1")
        no_edge = _tpl("no-edge", edge="")
        result = tpl.match_templates([on_edge, no_edge], edge_mode="none_only")
        self.assertTrue(result["hit"])
        self.assertEqual(result["template"]["id"], "no-edge")


class TestEffectStatsUpdate(unittest.TestCase):
    """apply_outcome 同步维护 effect_stats。"""

    def test_success_updates_count_and_time(self):
        template = tpl.normalize_template(_tpl("T1"))
        updated = tpl.apply_outcome(template, True, now=123.0, run_id="r1")
        self.assertEqual(updated["effect_stats"]["success_count"], 1)
        self.assertEqual(updated["effect_stats"]["last_success_at"], 123.0)
        self.assertEqual(updated["effect_stats"]["failure_count"], 0)

    def test_failure_updates_count_and_time(self):
        template = tpl.normalize_template(_tpl("T1"))
        updated = tpl.apply_outcome(template, False, now=200.0, run_id="r1")
        self.assertEqual(updated["effect_stats"]["failure_count"], 1)
        self.assertEqual(updated["effect_stats"]["last_failure_at"], 200.0)

    def test_no_mutation_of_input(self):
        template = tpl.normalize_template(_tpl("T1"))
        snapshot = dict(template["effect_stats"])
        tpl.apply_outcome(template, True, now=1.0)
        self.assertEqual(template["effect_stats"], snapshot)


if __name__ == "__main__":
    unittest.main()
