"""工作流节点的运行期后端分派 —— 2026-12-01。

对应上游 OpenQWF B1（运行期后端路由）在宿主侧的落地：
DSL 的 ``backend "qiskit"`` / IR 顶层 ``backend {name "qiskit"}`` /
请求级 ``backend "qiskit"`` 三种写法都要能选到 qiskit 分派，
而没声明任何后端的节点必须**一字不变**地走原来的 lqcs 真机路径。

覆盖：

1. ``_effective_backend`` 的优先级：节点级 > workflow.settings > context > lqcs；
2. ``_execute_via_http`` 遇到 ``qiskit`` 走 ``qiskit_channel.execute``；
3. ``_execute_via_http`` 遇到未知后端直接失败（不静默回落真机）；
4. 没声明后端时不碰 qiskit 通道（lqcs 路径零回归）。

跑法：
    python -m pytest tests/test_workflow_backend_dispatch.py -v
    python -m unittest tests.test_workflow_backend_dispatch -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from services.workflow_service.server import Workflow, WorkflowNode, WorkflowService  # noqa: E402


def _node(config=None):
    return WorkflowNode(id="n1", type="experiment", config=dict(config or {}), depends=[])


def _workflow(settings=None, context=None, node_config=None):
    wf = Workflow(id="w1", name="w1")
    wf.settings = dict(settings or {})
    wf.context = dict(context or {})
    wf.nodes["n1"] = _node(node_config)
    return wf


class TestEffectiveBackend(unittest.TestCase):
    """后端名解析顺序。"""

    def setUp(self):
        self.svc = WorkflowService.__new__(WorkflowService)  # 不跑 BaseService.__init__

    def test_default_is_lqcs(self):
        wf = _workflow()
        self.assertEqual(self.svc._effective_backend(wf.nodes["n1"], wf), "lqcs")

    def test_context_backend_used(self):
        wf = _workflow(context={"backend": "qiskit"})
        self.assertEqual(self.svc._effective_backend(wf.nodes["n1"], wf), "qiskit")

    def test_settings_backend_beats_context(self):
        wf = _workflow(settings={"backend": "lqcs"}, context={"backend": "qiskit"})
        self.assertEqual(self.svc._effective_backend(wf.nodes["n1"], wf), "lqcs")

    def test_node_backend_beats_settings(self):
        wf = _workflow(settings={"backend": "lqcs"}, node_config={"backend": "qiskit"})
        self.assertEqual(self.svc._effective_backend(wf.nodes["n1"], wf), "qiskit")

    def test_case_insensitive(self):
        wf = _workflow(node_config={"backend": " Qiskit "})
        self.assertEqual(self.svc._effective_backend(wf.nodes["n1"], wf), "qiskit")

    def test_workflow_optional(self):
        self.assertEqual(self.svc._effective_backend(_node({}), None), "lqcs")


class TestExecuteDispatch(unittest.TestCase):
    """_execute_via_http 的分派行为。"""

    def setUp(self):
        self.svc = WorkflowService.__new__(WorkflowService)
        self.svc._quantum_service_url = "http://localhost:3003"

    def test_qiskit_routes_to_channel(self):
        wf = _workflow(node_config={"backend": "qiskit"})
        sentinel = {"status": "success", "source": "sim"}
        with mock.patch("services.workflow_service.qiskit_channel.execute",
                        return_value=sentinel) as ch:
            out = self.svc._execute_via_http(wf.nodes["n1"], {}, workflow=wf)
        self.assertIs(out, sentinel)
        self.assertTrue(ch.called)

    def test_unknown_backend_fails(self):
        wf = _workflow(node_config={"backend": "bogus"})
        out = self.svc._execute_via_http(wf.nodes["n1"], {}, workflow=wf)
        self.assertEqual(out.get("status"), "failed")
        self.assertIn("bogus", out.get("error", ""))

    def test_lqcs_path_untouched(self):
        """没声明后端时不该碰 qiskit 通道（lqcs 路径零回归）。"""
        wf = _workflow()
        with mock.patch("services.workflow_service.qiskit_channel.execute") as ch:
            # lqcs 分支会去打 HTTP，这里只验证"没走 qiskit 通道"，
            # 抛异常也算通过。
            try:
                self.svc._execute_via_http(wf.nodes["n1"], {}, workflow=wf)
            except Exception:
                pass
        self.assertFalse(ch.called)


if __name__ == "__main__":
    unittest.main()
