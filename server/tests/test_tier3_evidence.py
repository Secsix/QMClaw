# -*- coding: utf-8 -*-
"""Tier3（大模型生成）→ Tier2（模板库）证据账单测（B3 / t15）。

覆盖：
* 指纹稳定性（键序 / 空格 / 运行期元数据不影响）
* 聚合正确（使用次数 / 成功次数 / 成功率 / 连续成功 / 最近使用）
* 达阈值出「建议入库」「建议淘汰」提醒
* 未达阈值不出提醒
* **只读不写模板库**（mock 断言 TemplateStore 写方法零调用）
* 持久化幂等 / 提醒标记 / 查询过滤
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from services.common import tier3_evidence as ev


def _tpl(id="LLM-1", fn="sq.piamp", edge="a->b", **kwargs):
    body = {
        "id": id,
        "edge": edge,
        "action": {"fn": fn, "params": {"shots": 100}},
        "scope": "qubit",
        "source": "llm",
    }
    body.update(kwargs)
    return body


def _entry(fp, success, *, at=1.0, run_id="run-x", **kwargs):
    body = {
        "id": "EV-%s-%s" % (fp, int(at * 1000)),
        "fingerprint": fp,
        "fn": "sq.piamp",
        "edge": "a->b",
        "chip": "qchip",
        "qubit": "<QUBIT_ID>",
        "scope": "qubit",
        "source": "llm",
        "run_id": run_id,
        "success": success,
        "status": "success" if success else "failed",
        "created_at": at,
    }
    body.update(kwargs)
    return body


class TestFingerprint(unittest.TestCase):
    """指纹稳定：同一份生成模板，不同键序 / 空格 / 运行期元数据 → 同一指纹。"""

    def test_key_order_and_whitespace_irrelevant(self):
        a = {"action": {"fn": "sq.piamp", "params": {"shots": 100}}, "edge": "a->b"}
        b = {"edge": "a->b", "action": {"params": {"shots": 100}, "fn": "sq.piamp"}}
        self.assertEqual(ev.template_fingerprint(a), ev.template_fingerprint(b))

    def test_runtime_metadata_ignored(self):
        base = _tpl()
        variant = dict(base)
        variant.update({
            "status": "promoted", "observed": {"success": 99, "failure": 0},
            "success_rate": 0.99, "schema_version": 2, "history": [{"x": 1}],
        })
        self.assertEqual(ev.template_fingerprint(base), ev.template_fingerprint(variant))

    def test_different_content_different_fingerprint(self):
        self.assertNotEqual(
            ev.template_fingerprint(_tpl(fn="sq.piamp")),
            ev.template_fingerprint(_tpl(fn="sq.t1")),
        )

    def test_explicit_fingerprint_respected(self):
        self.assertEqual(ev.template_fingerprint({"fingerprint": "custom123"}), "custom123")

    def test_normalize_entry_success_outcome(self):
        self.assertTrue(ev.normalize_entry(_tpl(), success=True)["success"])
        self.assertFalse(ev.normalize_entry(_tpl(), success=False)["success"])
        self.assertTrue(ev.normalize_entry(_tpl(), status="completed")["success"])
        self.assertFalse(ev.normalize_entry(_tpl(), status="timeout")["success"])
        self.assertIsNone(ev.normalize_entry(_tpl(), success=None, status="unknown")["success"])


class TestAggregation(unittest.TestCase):
    """聚合：使用次数 / 成功次数 / 成功率 / 连续成功失败 / 最近使用。"""

    def test_stats_correct(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [
            _entry(fp, True, at=1.0), _entry(fp, True, at=2.0),
            _entry(fp, False, at=3.0), _entry(fp, True, at=4.0),
        ]
        agg = ev.aggregate(entries)
        item = agg["aggregates"][fp]
        self.assertEqual(item["uses"], 4)
        self.assertEqual(item["successes"], 3)
        self.assertEqual(item["failures"], 1)
        self.assertEqual(item["success_rate"], 0.75)
        self.assertEqual(item["consecutive_success"], 1)
        self.assertEqual(item["consecutive_failure"], 0)
        self.assertEqual(item["last_used_at"], 4.0)
        self.assertEqual(item["last_success_at"], 4.0)

    def test_consecutive_failure_streak(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=1.0)] + [_entry(fp, False, at=t) for t in (2.0, 3.0, 4.0)]
        item = ev.aggregate(entries)["aggregates"][fp]
        self.assertEqual(item["consecutive_failure"], 3)
        self.assertEqual(item["consecutive_success"], 0)

    def test_none_outcome_ignored_in_streak(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=1.0), _entry(fp, None, at=2.0), _entry(fp, True, at=3.0)]
        item = ev.aggregate(entries)["aggregates"][fp]
        self.assertEqual(item["uses"], 3)
        self.assertEqual(item["successes"], 2)
        self.assertEqual(item["consecutive_success"], 2)


class TestSuggestions(unittest.TestCase):
    """达阈值出建议、未达不出；建议不写模板库。"""

    def test_promote_suggestion_at_threshold(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=float(i)) for i in range(5)]  # 5 连成
        result = ev.aggregate(entries)
        kinds = [s["kind"] for s in result["suggestions"]]
        self.assertIn(ev.REMINDER_PROMOTE, kinds)
        s = next(s for s in result["suggestions"] if s["kind"] == ev.REMINDER_PROMOTE)
        self.assertEqual(s["fingerprint"], fp)
        self.assertEqual(s["status"], ev.REMINDER_PENDING)
        self.assertEqual(s["evidence"]["consecutive_success"], 5)
        self.assertIn("入库", s["reason"])

    def test_promote_needs_both_streak_and_samples(self):
        fp = ev.template_fingerprint(_tpl())
        # 3 连成但只有 3 条样本（< min_samples=5）→ 不出
        entries = [_entry(fp, True, at=float(i)) for i in range(3)]
        self.assertEqual(ev.aggregate(entries)["suggestions"], [])
        # 5 条样本但最后只连成 1 次 → 不出「建议入库」（连续失败会走建议淘汰，另一条规则）
        entries = [_entry(fp, True, at=0.0)] + [_entry(fp, False, at=float(i)) for i in range(1, 5)]
        kinds = [s["kind"] for s in ev.aggregate(entries)["suggestions"]]
        self.assertNotIn(ev.REMINDER_PROMOTE, kinds)

    def test_demote_suggestion_at_threshold(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=0.0)] + [_entry(fp, False, at=float(i)) for i in range(1, 4)]
        result = ev.aggregate(entries)
        kinds = [s["kind"] for s in result["suggestions"]]
        self.assertIn(ev.REMINDER_DEMOTE, kinds)
        s = next(s for s in result["suggestions"] if s["kind"] == ev.REMINDER_DEMOTE)
        self.assertEqual(s["evidence"]["consecutive_failure"], 3)

    def test_demote_not_at_two_failures(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, False, at=1.0), _entry(fp, False, at=2.0)]
        self.assertEqual(ev.aggregate(entries)["suggestions"], [])

    def test_custom_thresholds(self):
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=float(i)) for i in range(2)]
        result = ev.aggregate(entries, thresholds={"promote_consecutive_success": 2, "promote_min_samples": 2})
        self.assertEqual(len(result["suggestions"]), 1)
        self.assertEqual(result["thresholds"]["promote_min_samples"], 2)

    def test_no_write_to_template_store(self):
        """核心红线：聚合 + 达阈值都不碰模板库（mock 断言写方法零调用）。"""
        fp = ev.template_fingerprint(_tpl())
        entries = [_entry(fp, True, at=float(i)) for i in range(8)]
        import services.common.template_store as ts

        with mock.patch.object(ts.TemplateStore, "upsert") as upsert, \
             mock.patch.object(ts.TemplateStore, "record_outcome") as outcome, \
             mock.patch.object(ts.TemplateStore, "retire") as retire, \
             mock.patch.object(ts.TemplateStore, "save") as save, \
             mock.patch.object(ts.TemplateStore, "_save_instances") as save_instances:
            result = ev.aggregate(entries, prior_templates=[_tpl()])
            self.assertTrue(any(s["kind"] == ev.REMINDER_PROMOTE for s in result["suggestions"]))
            for m in (upsert, outcome, retire, save, save_instances):
                m.assert_not_called()


class TestEvidenceStore(unittest.TestCase):
    """落盘器：记录 / 查询 / 标记 / 幂等，只写自己的账本文件。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tier3-ev-test-")
        self.path = os.path.join(self.tmp, "tier3_evidence.json")

    def test_record_query_and_mark(self):
        store = ev.Tier3EvidenceStore(path=self.path)
        tpl = _tpl()
        fp = ev.template_fingerprint(tpl)
        for i in range(5):
            out = store.record(tpl, success=True, run_id="run-%d" % i,
                               chip="qchip", qubit="<QUBIT_ID>", scope="qubit", now=float(i))
            self.assertTrue(out["ok"])
            self.assertTrue(out["written"])

        # 文件真的落盘了
        with open(self.path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(len(data["entries"]), 5)

        query = store.query()
        self.assertEqual(query["count"], 5)
        self.assertEqual(query["aggregates"][fp]["consecutive_success"], 5)
        promote = [s for s in query["suggestions"] if s["kind"] == ev.REMINDER_PROMOTE]
        self.assertEqual(len(promote), 1)
        sid = promote[0]["id"]

        # 标记已处理后查询仍只有 1 条建议，状态变成 acknowledged
        marked = store.mark(sid, ev.REMINDER_ACKNOWLEDGED)
        self.assertTrue(marked["ok"])
        query2 = store.query()
        self.assertEqual(len(query2["suggestions"]), 1)
        self.assertEqual(query2["suggestions"][0]["status"], ev.REMINDER_ACKNOWLEDGED)

    def test_record_dedupe_ignored_suggestion(self):
        store = ev.Tier3EvidenceStore(path=self.path)
        tpl = _tpl()
        fp = ev.template_fingerprint(tpl)
        for i in range(5):
            store.record(tpl, success=True, run_id="run-%d" % i, now=float(i))
        sid = store.query()["suggestions"][0]["id"]
        store.mark(sid, ev.REMINDER_IGNORED)
        # 再来一条成功，不应重新冒出同一条 pending 建议
        store.record(tpl, success=True, run_id="run-5", now=5.0)
        self.assertEqual(len(store.query()["suggestions"]), 1)
        self.assertEqual(store.query()["suggestions"][0]["status"], ev.REMINDER_IGNORED)

    def test_query_fingerprint_filter(self):
        store = ev.Tier3EvidenceStore(path=self.path)
        a, b = _tpl(fn="sq.piamp"), _tpl(fn="sq.t1")
        store.record(a, success=True, run_id="r1", now=1.0)
        store.record(b, success=True, run_id="r2", now=2.0)
        self.assertEqual(store.query(fingerprint=ev.template_fingerprint(a))["count"], 1)

    def test_unknown_outcome_not_recorded(self):
        store = ev.Tier3EvidenceStore(path=self.path)
        out = store.record(_tpl(), success=None, status="unknown")
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"], "unknown_outcome")
        self.assertEqual(store.query()["count"], 0)

    def test_store_write_never_touches_template_store(self):
        import services.common.template_store as ts

        with mock.patch.object(ts.TemplateStore, "upsert") as upsert, \
             mock.patch.object(ts.TemplateStore, "record_outcome") as outcome, \
             mock.patch.object(ts.TemplateStore, "retire") as retire, \
             mock.patch.object(ts.TemplateStore, "save") as save:
            store = ev.Tier3EvidenceStore(path=self.path)
            tpl = _tpl()
            for i in range(6):
                store.record(tpl, success=True, run_id="run-%d" % i, now=float(i))
            self.assertEqual(store.query()["count"], 6)
            for m in (upsert, outcome, retire, save):
                m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
