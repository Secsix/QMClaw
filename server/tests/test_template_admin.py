# -*- coding: utf-8 -*-
"""Tier2 模板库管理写端点单测（t24）。

覆盖：
* 重新启用 retired 模板幂等（enable=False 反向 retire）；
* 有界编辑：白名单字段生效、非法字段/越界取值显式拒绝（400 语义）；
* 硬删除二次确认：confirm + expect_fingerprint 不匹配拒绝，删除后 list 不再出现；
* 三步全部写审计账本（原子写、线程锁，落 template_admin_audit.json）；
* 老模板（缺 schema v2 字段）可读、操作后补齐默认值；
* 只读定位/审计账本与模板库实例文件严格分离（不碰 state_machine.json）。

用测试临时目录隔离模板实例与审计账本；不启服务、不碰真机写闸门。
"""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

try:  # 直接跑文件与作为包导入两种方式都要能用
    from tests.tempdirs import make_temp_dir  # noqa: F401
except ImportError:  # pragma: no cover - 直接 python tests/xxx.py 时
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))

from services.common import template_admin as adm
from services.common import template_store as ts
from services.common import templates as tpl
from services.common.tier3_evidence import template_fingerprint


def _template(template_id="T-1", status="retired", fn="sq.piamp", **kwargs):
    body = {
        "id": template_id,
        "edge": "a->b",
        "action": {"fn": fn, "params": {"shots": 100}},
        "scope": "qubit",
        "status": status,
        "source": "loop",
    }
    body.update(kwargs)
    return body


class _Env(unittest.TestCase):
    """每个用例一套隔离的模板实例 + 审计账本。"""

    def setUp(self):
        self.tmp = make_temp_dir(prefix="template-admin-")
        self.store_path = os.path.join(self.tmp, "templates.json")
        self.audit_path = os.path.join(self.tmp, "template_admin_audit.json")
        self.store = ts.TemplateStore(path=self.store_path, machine={"edges": [], "templates": []})
        self.audit = adm.TemplateAdminAudit(path=self.audit_path)
        self.admin = adm.TemplateAdmin(store=self.store, audit=self.audit)

    def _seed(self, *templates):
        self.store.save({"templates": [tpl.normalize_template(t) for t in templates]})

    def _audit_entries(self):
        with open(self.audit_path, "r", encoding="utf-8") as handle:
            return json.load(handle)["entries"]

    def _instance_ids(self):
        return [t["id"] for t in self.store.instances()]


class TestEnable(_Env):
    def test_enable_retired_template(self):
        self._seed(_template(status="retired"))
        result = self.admin.enable(template_id="T-1", enabled=True)
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertEqual(result["status"], "normal")
        self.assertEqual(self.store.instances()[0]["status"], "normal")

    def test_enable_idempotent(self):
        self._seed(_template(status="retired"))
        first = self.admin.enable(template_id="T-1", enabled=True)
        second = self.admin.enable(template_id="T-1", enabled=True)
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])

    def test_enable_by_fingerprint(self):
        old = self._seed(_template(status="retired")) or None
        tmpl = tpl.normalize_template(_template(status="retired"))
        fp = template_fingerprint(tmpl)
        result = self.admin.enable(fingerprint=fp, enabled=True, now=12.0)
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.instances()[0]["status"], "normal")
        self.assertEqual(self.store.instances()[0]["re_enabled_at"], 12.0)

    def test_disable_again(self):
        self._seed(_template(status="normal"))
        result = self.admin.enable(template_id="T-1", enabled=False, now=5.0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "retired")

    def test_invalid_enabled(self):
        self._seed(_template(status="retired"))
        result = self.admin.enable(template_id="T-1", enabled="yes")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_enabled")
        self.assertEqual(self.store.instances()[0]["status"], "retired")

    def test_not_found(self):
        self._seed()
        result = self.admin.enable(template_id="missing")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "template_not_found")


class TestUpdateScope(_Env):
    def test_update_applicability_and_params(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(
            template_id="T-1",
            changes={
                "applicability": {"chip": "qchip", "qubits": ["<QUBIT_ID>", "q0"], "scope": "qubit"},
                "param_defaults": {"shots": 1024},
                "param_ranges": {"shots": {"min": 100, "max": 4096}},
            },
            now=9.0,
        )
        self.assertTrue(result["ok"])
        item = self.store.instances()[0]
        self.assertEqual(item["applicability"]["chip"], "qchip")
        self.assertEqual(item["applicability"]["qubits"], ["<QUBIT_ID>", "q0"])
        self.assertEqual(item["param_defaults"]["shots"], 1024)
        self.assertEqual(item["param_ranges"]["shots"], {"min": 100.0, "max": 4096.0})
        # 编辑时间只进审计账本（不写进模板，避免指纹无谓变化导致删除确认失败）
        self.assertEqual(self._audit_entries()[0]["created_at"], 9.0)

    def test_reject_unknown_top_level_field(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(template_id="T-1", changes={"status": "promoted"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "unsupported_fields")
        self.assertEqual(self.store.instances()[0]["status"], "normal")

    def test_reject_unknown_applicability_field(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(
            template_id="T-1", changes={"applicability": {"foobar": "x"}}
        )
        self.assertFalse(result["ok"])
        self.assertIn("unsupported", result["error"])

    def test_reject_non_scalar_default(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(
            template_id="T-1", changes={"param_defaults": {"nested": {"a": 1}}}
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_param_defaults")

    def test_reject_bad_range(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(
            template_id="T-1", changes={"param_ranges": {"shots": {"min": 9, "max": 1}}}
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_param_ranges")

    def test_range_list_form(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(
            template_id="T-1", changes={"param_ranges": {"shots": [10, 20]}}
        )
        self.assertTrue(result["ok"])
        self.assertEqual(
            self.store.instances()[0]["param_ranges"]["shots"], {"min": 10.0, "max": 20.0}
        )

    def test_old_template_readable_and_backfilled(self):
        old = {
            "id": "OLD-1", "edge": "a->b", "action": {"fn": "sq.t1", "params": {}},
            "status": "normal", "source": "loop",
        }
        self.store.save({"templates": [old]})
        result = self.admin.update_scope(
            template_id="OLD-1", changes={"param_defaults": {"shots": 800}}
        )
        self.assertTrue(result["ok"])
        item = self.store.instances()[0]
        self.assertEqual(item["schema_version"], tpl.SCHEMA_VERSION)
        self.assertEqual(item["param_defaults"]["shots"], 800)

    def test_invalid_changes_type(self):
        self._seed(_template(status="normal"))
        result = self.admin.update_scope(template_id="T-1", changes=["bad"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_changes")

    def test_not_found(self):
        self._seed()
        result = self.admin.update_scope(template_id="missing", changes={"param_defaults": {}})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "template_not_found")


class TestDelete(_Env):
    def test_delete_requires_confirm(self):
        self._seed(_template(status="normal"))
        result = self.admin.delete(template_id="T-1", expect_fingerprint="whatever")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "confirm_required")
        self.assertIn("T-1", self._instance_ids())

    def test_delete_requires_fingerprint(self):
        self._seed(_template(status="normal"))
        result = self.admin.delete(template_id="T-1", confirm=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "fingerprint_required")
        self.assertIn("T-1", self._instance_ids())

    def test_fingerprint_mismatch_rejected(self):
        self._seed(_template(status="normal"))
        result = self.admin.delete(
            template_id="T-1", confirm=True, expect_fingerprint="deadbeef"
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "fingerprint_mismatch")
        self.assertIn("T-1", self._instance_ids())

    def test_delete_removes_from_list_and_audits(self):
        tmpl = tpl.normalize_template(_template(status="normal"))
        fp = template_fingerprint(tmpl)
        self._seed(tmpl)
        result = self.admin.delete(
            template_id="T-1", confirm=True, expect_fingerprint=fp, now=3.0
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["deleted"])
        self.assertNotIn("T-1", self._instance_ids())

        entries = self._audit_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["operation"], "delete")
        self.assertEqual(entries[0]["fingerprint"], fp)
        self.assertEqual(entries[0]["before"]["id"], "T-1")
        self.assertFalse(entries[0]["result"]["ok"] is False)  # 删前就记为 ok

    def test_delete_missing_template(self):
        self._seed()
        result = self.admin.delete(
            template_id="missing", confirm=True, expect_fingerprint="x"
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "template_not_found")


class TestAudit(_Env):
    def test_all_three_operations_audited_with_before_snapshot(self):
        self._seed(_template(status="retired"))
        enable = self.admin.enable(template_id="T-1", enabled=True)
        edit = self.admin.update_scope(
            template_id="T-1", changes={"param_defaults": {"shots": 256}}
        )
        # 指纹随内容合法变化（enable 去 retired 元数据、edit 改参数）；
        # 审计里的指纹必须等于**该步操作前快照**的指纹，且删除用最新指纹可通过。
        fp_latest = template_fingerprint(tpl.normalize_template(self.store.instances()[0]))
        self.admin.delete(template_id="T-1", confirm=True, expect_fingerprint=fp_latest)

        entries = self._audit_entries()
        self.assertEqual([e["operation"] for e in entries], ["enable", "update_scope", "delete"])
        for entry in entries:
            self.assertEqual(entry["before"]["id"], "T-1")
            self.assertIn("created_at", entry)
        self.assertEqual(
            entries[0]["fingerprint"],
            template_fingerprint(tpl.normalize_template(_template(status="retired"))),
        )
        self.assertEqual(entries[1]["fingerprint"], template_fingerprint(enable["template"]))
        self.assertEqual(entries[2]["fingerprint"], template_fingerprint(edit["template"]))
        self.assertEqual(entries[2]["fingerprint"], fp_latest)
        self.assertEqual(entries[0]["before"]["status"], "retired")
        self.assertEqual(entries[2]["before"]["status"], "normal")

    def test_invalid_operations_not_audited(self):
        self._seed(_template(status="normal"))
        self.admin.update_scope(template_id="T-1", changes={"status": "promoted"})
        self.admin.delete(template_id="T-1", confirm=False)
        self.assertFalse(os.path.exists(self.audit_path))

    def test_audit_failure_does_not_break_operation(self):
        self._seed(_template(status="retired"))
        with mock.patch.object(self.audit, "append", side_effect=RuntimeError("audit down")):
            result = self.admin.enable(template_id="T-1", enabled=True)
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.instances()[0]["status"], "normal")

    def test_audit_list_readonly(self):
        self._seed(_template(status="retired"))
        self.admin.enable(template_id="T-1", enabled=True)
        listed = self.audit.list(limit=10)
        self.assertTrue(listed["ok"])
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["entries"][0]["operation"], "enable")


class TestCatalogFingerprintHandshake(_Env):
    """前端流程闭环：目录条目里的 fingerprint 必须能直接用于硬删除二次确认。"""

    def test_catalog_fingerprint_usable_for_delete(self):
        from services.common import template_catalog as cat

        self._seed(_template(status="normal"))
        entry = cat.normalize_step(self.store.instances()[0])
        self.assertTrue(entry.get("fingerprint"))

        result = self.admin.delete(
            template_id=entry["id"], confirm=True, expect_fingerprint=entry["fingerprint"]
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["deleted"])
        self.assertNotIn("T-1", self._instance_ids())

    def test_catalog_fingerprint_matches_store_instance(self):
        from services.common import template_catalog as cat

        self._seed(_template(status="normal"))
        instance = self.store.instances()[0]
        entry = cat.normalize_step(instance)
        self.assertEqual(entry["fingerprint"], template_fingerprint(instance))


class TestServerEndpoints(_Env):
    """端点层：非法参数显式 400 语义，成功返回 success=True。"""

    def setUp(self):
        super().setUp()
        # 用内存构造的假 handler 调用真实端点方法，避免起服务
        from services.common import errors

        self.errors = errors
        from services.quantum_service.server import QuantumService

        self.handler = object.__new__(QuantumService)
        self.handler._template_admin = lambda: self.admin

    def test_enable_endpoint(self):
        self._seed(_template(status="retired"))
        result = self.handler._handle_qubit_template_enable({"template_id": "T-1", "enabled": True})
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "normal")

    def test_update_scope_endpoint_invalid_field_is_400(self):
        self._seed(_template(status="normal"))
        result = self.handler._handle_qubit_template_update_scope(
            {"template_id": "T-1", "changes": {"status": "promoted"}}
        )
        self.assertFalse(result["success"])
        self.assertEqual(result["http_status"], 400)

    def test_delete_endpoint_bad_fingerprint_is_400(self):
        tmpl = tpl.normalize_template(_template(status="normal"))
        self._seed(tmpl)
        result = self.handler._handle_qubit_template_delete(
            {"template_id": "T-1", "confirm": True, "expect_fingerprint": "nope"}
        )
        self.assertFalse(result["success"])
        self.assertEqual(result["http_status"], 400)
        self.assertIn("T-1", self._instance_ids())

    def test_not_found_endpoint_is_404(self):
        self._seed()
        result = self.handler._handle_qubit_template_enable({"template_id": "missing"})
        self.assertFalse(result["success"])
        self.assertEqual(result["http_status"], 404)


if __name__ == "__main__":
    unittest.main()
