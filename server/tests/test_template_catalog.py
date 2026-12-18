# -*- coding: utf-8 -*-
"""统一模板目录（workflow .qwf 序列 + Tier2 单步模板）的只读单测。

覆盖 ``services/common/template_catalog.py``：

* 两形态投影与算子口径（sequence 只给摘要+路径，step 平铺 schema v2 14 字段）；
* 筛选（kind / chip / qubit / scope / keyword）与分页（limit<=200）；
* 空库、脏数据、缺失字段回退；
* **只读**：聚合过程中对 ``TemplateStore`` 写方法零调用、不碰 ``.qwf``。

不启服务、不写盘，全部为纯函数与内存数据。
"""

from __future__ import annotations

import unittest
from unittest import mock

try:  # 直接跑文件与作为包导入两种方式都要能用
    from tests.tempdirs import make_temp_dir  # noqa: F401  (保持与其它测试一致)
except ImportError:  # pragma: no cover - 直接 python tests/xxx.py 时
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))

from services.common import template_catalog as cat
from services.common import template_store as ts


def _seq(id_, title, *, source="saved", updated="2026-12-01T10:00:00",
         node_count=3, tags=None, path=None):
    return {
        "id": id_,
        "title": title,
        "source": source,
        "version": 2,
        "updatedAt": updated,
        "size": 512,
        "nodeCount": node_count,
        "description": title + " 说明",
        "tags": tags or [],
        "path": path or (id_ + ".qwf"),
    }


def _step(id_, fn, *, edge="unknown->freq_locked", chip=None, qubits=None,
          scope="qubit", success=3, failure=1, last_success=1000.0):
    return {
        "id": id_,
        "edge": edge,
        "action": {"fn": fn, "params": {"qubit": "$qubit"}},
        "scope": scope,
        "applicability": {"chip": chip, "qubits": qubits or [], "scope": scope},
        "param_defaults": {"qubit": "$qubit"},
        "observed": {"success": success, "failure": failure},
        "effect_stats": {"success_count": success, "failure_count": failure,
                         "last_success_at": last_success, "last_failure_at": None},
        "status": "active",
        "source": "loop",
    }


class TestSequenceNormalization(unittest.TestCase):
    def test_summary_only_no_step_parsing(self):
        entry = cat.normalize_sequence(_seq("wf_a", "T1 全流程", node_count=7))
        self.assertEqual(entry["kind"], "sequence")
        self.assertEqual(entry["id"], "wf_a")
        self.assertEqual(entry["name"], "T1 全流程")
        self.assertEqual(entry["stats"]["node_count"], 7)
        self.assertEqual(entry["path"], "wf_a.qwf")
        # 序列条目不解析内部步骤：不存在 steps/nodes 明细
        self.assertNotIn("steps", entry)
        self.assertNotIn("nodes", entry)

    def test_updated_at_to_epoch(self):
        entry = cat.normalize_sequence(_seq("wf_a", "A", updated="2026-12-01T10:00:00"))
        self.assertIsInstance(entry["updated_at"], float)

    def test_broken_updated_at_is_none(self):
        raw = _seq("wf_a", "A")
        raw["updatedAt"] = "not-a-time"
        self.assertIsNone(cat.normalize_sequence(raw)["updated_at"])

    def test_missing_fields_default(self):
        entry = cat.normalize_sequence({})
        self.assertEqual(entry["kind"], "sequence")
        self.assertEqual(entry["name"], "workflow")
        self.assertEqual(entry["params"], {})
        self.assertEqual(entry["stats"]["node_count"], 0)
        self.assertIsNone(entry["updated_at"])


class TestStepNormalization(unittest.TestCase):
    def test_reuses_schema_v2_fields(self):
        entry = cat.normalize_step(_step("t1", "sq.t1", chip="chip30"))
        self.assertEqual(entry["kind"], "step")
        for key in ("id", "edge", "action", "scope", "applicability",
                    "preconditions", "param_defaults", "param_ranges",
                    "prior_success_rate", "observed", "effect_stats",
                    "success_rate", "status", "source"):
            self.assertIn(key, entry, "schema v2 字段缺失: " + key)
        self.assertEqual(entry["applicability"]["chip"], "chip30")
        self.assertEqual(entry["stats"]["success_count"], 3)
        self.assertEqual(entry["stats"]["last_success_at"], 1000.0)

    def test_old_template_missing_fields_falls_back(self):
        entry = cat.normalize_step({"id": "old", "action": {"fn": "sq.rabi"}})
        self.assertEqual(entry["kind"], "step")
        self.assertEqual(entry["applicability"]["qubits"], [])
        self.assertIsNone(entry["applicability"]["chip"])
        self.assertEqual(entry["stats"]["success_count"], 0)
        self.assertIsNone(entry["updated_at"])

    def test_bad_applicability_type(self):
        entry = cat.normalize_step({"id": "x", "action": {"fn": "sq.t1"},
                                    "applicability": "garbage"})
        self.assertEqual(entry["applicability"]["qubits"], [])


class TestCatalogFilter(unittest.TestCase):
    def setUp(self):
        self.sequences = [
            _seq("wf_t1", "T1 序列", updated="2026-12-05T10:00:00", tags=["t1"]),
            _seq("wf_rabi", "Rabi 序列", updated="2026-12-01T10:00:00", tags=["rabi"]),
        ]
        self.steps = [
            _step("t_t1_q0", "sq.t1", chip="chip30", qubits=["q0"], last_success=2000.0),
            _step("t_rabi_q1", "sq.rabi", chip="chip40", qubits=["q1"], last_success=3000.0),
            _step("t_any", "sq.idle"),
        ]

    def test_both_kinds_aggregated(self):
        result = cat.build_catalog(self.sequences, self.steps)
        self.assertEqual(result["ok"], True)
        self.assertEqual(result["total"], 5)
        kinds = {item["kind"] for item in result["items"]}
        self.assertEqual(kinds, {"sequence", "step"})

    def test_sequence_first_then_updated_desc(self):
        result = cat.build_catalog(self.sequences, self.steps)
        items = result["items"]
        self.assertEqual(items[0]["id"], "wf_t1")   # 序列在前，更新更晚
        self.assertEqual(items[1]["id"], "wf_rabi")
        self.assertEqual(items[2]["kind"], "step")  # 单步在后，按 last_success 降序
        self.assertEqual(items[2]["id"], "t_rabi_q1")
        self.assertEqual(items[3]["id"], "t_t1_q0")

    def test_filter_kind(self):
        result = cat.build_catalog(self.sequences, self.steps, kind="step")
        self.assertEqual(result["total"], 3)
        self.assertTrue(all(i["kind"] == "step" for i in result["items"]))

    def test_filter_chip(self):
        result = cat.build_catalog(self.sequences, self.steps, chip="chip30")
        ids = [i["id"] for i in result["items"]]
        # sequence 无 chip 声明 → 视作不限，保留；step 只有 chip30 那条
        self.assertIn("wf_t1", ids)
        self.assertIn("t_t1_q0", ids)
        self.assertNotIn("t_rabi_q1", ids)

    def test_filter_qubit(self):
        result = cat.build_catalog(self.sequences, self.steps, qubit="q1")
        ids = [i["id"] for i in result["items"]]
        self.assertIn("t_rabi_q1", ids)
        self.assertNotIn("t_t1_q0", ids)

    def test_filter_scope(self):
        result = cat.build_catalog(
            [], [_step("s_q", "sq.t1", scope="qubit"),
                 _step("s_p", "sq.cz", scope="pair")],
            scope="pair")
        self.assertEqual([i["id"] for i in result["items"]], ["s_p"])

    def test_filter_keyword_matches_id_name_fn(self):
        by_name = cat.build_catalog(self.sequences, self.steps, keyword="Rabi")
        self.assertEqual({i["id"] for i in by_name["items"]}, {"wf_rabi", "t_rabi_q1"})
        by_fn = cat.build_catalog(self.sequences, self.steps, keyword="sq.idle")
        self.assertEqual([i["id"] for i in by_fn["items"]], ["t_any"])

    def test_pagination(self):
        result = cat.build_catalog(self.sequences, self.steps, limit=2, offset=1)
        self.assertEqual(result["total"], 5)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["offset"], 1)

    def test_limit_clamped_to_200(self):
        result = cat.build_catalog([], [self.steps[0]], limit=9999)
        self.assertEqual(result["limit"], cat.MAX_LIMIT)

    def test_bad_limit_falls_back(self):
        result = cat.build_catalog([], self.steps, limit="abc")
        self.assertEqual(result["limit"], cat.DEFAULT_LIMIT)

    def test_unknown_kind_does_not_empty(self):
        result = cat.build_catalog(self.sequences, self.steps, kind="bogus")
        self.assertEqual(result["total"], 5)

    def test_empty_library(self):
        result = cat.build_catalog([], [])
        self.assertEqual(result["ok"], True)
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["items"], [])

    def test_dirty_entries_do_not_crash(self):
        result = cat.build_catalog([None, "junk"], [None, 42, {"id": "ok"}])
        self.assertTrue(result["ok"])
        # None/junk 仍会投影成带默认值的条目；关键是不抛异常
        self.assertGreaterEqual(result["total"], 1)


class TestReadOnly(unittest.TestCase):
    def test_catalog_never_calls_template_store_writes(self):
        readers = {
            "sequence_reader": lambda: [_seq("wf_a", "A")],
            "step_reader": lambda: [_step("t1", "sq.t1")],
        }
        patchers = [mock.patch.object(ts.TemplateStore, name)
                    for name in ("save", "_save_instances", "upsert",
                                 "record_outcome", "retire", "reset")]
        mocks = [p.start() for p in patchers]
        try:
            result = cat.load_catalog(**readers)
            self.assertTrue(result["ok"])
            self.assertEqual(result["total"], 2)
        finally:
            for p in patchers:
                p.stop()
        for m, name in zip(mocks, ("save", "_save_instances", "upsert",
                                   "record_outcome", "retire", "reset")):
            self.assertFalse(m.called, "catalog 不应调用 TemplateStore." + name)

    def test_default_readers_are_read_only_entrypoints(self):
        """默认读取器只碰 qwf_store.list_workflows 与 TemplateStore.merged。"""
        with mock.patch("services.workflow_service.qwf_store.list_workflows",
                        return_value=[_seq("wf_a", "A")]) as lst, \
                mock.patch.object(ts.TemplateStore, "merged",
                                  return_value=[_step("t1", "sq.t1")]) as merged, \
                mock.patch.object(ts.TemplateStore, "save") as save:
            result = cat.load_catalog()
            self.assertTrue(lst.called)
            self.assertTrue(merged.called)
            self.assertFalse(save.called)
            self.assertEqual(result["total"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
