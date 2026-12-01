"""`qiskit_channel` 单测 —— workflow 实验节点在无真机机器上真跑（qiskit/Aer）。

覆盖口径：

1. **只有模拟** —— 节点结果都带 ``source="sim"`` / ``simulated=True``，
   且形状满足上游 ``wrap_result`` 契约（有 ``dataset_id``/``metrics``/``plotPath``，
   没有 ``error`` 键、没有 ``success=False``），否则节点会被判失败、后续连锁 SKIPPED；
2. **真跑** —— experiment 节点真的把请求打到 quantum_service ``/qiskit/run``，
   并把返回的 metrics / plotPath 带回来；合成数据集号从 900001 起单调递增；
3. **read 不上硬件** —— contrast 节点用上游实验 metrics 经 ``metric_convert``
   换算（separation/SNR → contrast），缺指标就 failed，绝不补默认值；
4. **analyze 本地换算** —— 不依赖 analysis_service ``/fit``（演示机上它是 degraded）；
5. **宿主分派** —— ``workflow.context["backend"] == "qiskit"`` 时才接管，
   否则父类原路径不变。

跑法：
    python -m unittest tests.test_workflow_qiskit_channel -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from services.workflow_service import qiskit_channel as qc  # noqa: E402


class FakeNode:
    def __init__(self, node_type="experiment", config=None, depends=None, node_id="n1"):
        self.id = node_id
        self.type = node_type
        self.config = dict(config or {})
        self.depends = list(depends or [])


def _completed(metrics, plot="/plots/qiskit_sim_t1_1.png"):
    return {
        "status": "qiskit_completed",
        "backend": "qiskit",
        "metrics": dict(metrics),
        "plotPath": plot,
        "stdout": "[QISKIT] ok",
    }


class ExperimentKindTest(unittest.TestCase):
    def test_known_fns(self):
        self.assertEqual(qc.experiment_kind("sq.t1"), "t1")
        self.assertEqual(qc.experiment_kind("sq.iqraw"), "iqraw")
        self.assertEqual(qc.experiment_kind("cz.dcz"), "cz.dcz")

    def test_dsl_alias_matches_quantum_service(self):
        # DSL 侧沿用厂商写法，落到 qiskit 必须换成注册名
        self.assertEqual(qc.experiment_kind("sq.ramsey_df"), "ramsey")
        self.assertEqual(qc.experiment_kind("sq.spectroscopy_iq"), "pulsed_spec")

    def test_unknown_returns_none(self):
        self.assertIsNone(qc.experiment_kind(""))
        self.assertIsNone(qc.experiment_kind("sq.not_an_experiment_xyz"))


class SimDatasetTest(unittest.TestCase):
    def test_monotonic_and_above_base(self):
        first = qc.next_sim_dataset()
        second = qc.next_sim_dataset()
        self.assertGreaterEqual(first, qc.SIM_DATASET_BASE)
        self.assertEqual(second, first + 1)


class RunExperimentTest(unittest.TestCase):
    def test_payload_and_result_shape(self):
        calls = {}

        def fake_post(url, payload, timeout=qc.DEFAULT_TIMEOUT):
            calls["url"] = url
            calls["payload"] = payload
            return _completed({"T1": 4.955e-05})

        with mock.patch.object(qc, "_post_json", side_effect=fake_post):
            out = qc.run_experiment({"fn": "sq.t1", "qubit": "q0", "params": {"points": 21}}, {})

        self.assertEqual(calls["url"], qc.DEFAULT_QISKIT_URL)
        self.assertEqual(calls["payload"]["experiment"], "t1")
        self.assertEqual(calls["payload"]["qubit"], "q0")
        self.assertEqual(calls["payload"]["qubits"], ["q0"])
        self.assertEqual(calls["payload"]["params"], {"points": 21})

        self.assertEqual(out["status"], "completed")
        self.assertNotIn("error", out)
        self.assertNotIn("success", out)
        self.assertEqual(out["metrics"], {"T1": 4.955e-05})
        self.assertEqual(out["plotPath"], "/plots/qiskit_sim_t1_1.png")
        self.assertGreaterEqual(out["dataset_id"], qc.SIM_DATASET_BASE)
        self.assertEqual(out["source"], "sim")
        self.assertTrue(out["simulated"])
        self.assertEqual(out["backend"], "qiskit")
        self.assertEqual(out["experiment_type"], "t1")

    def test_qubits_list_passed_through(self):
        seen = {}

        def fake_post(url, payload, timeout=qc.DEFAULT_TIMEOUT):
            seen.update(payload)
            return _completed({"cz_gate_fidelity_avg": 0.995})

        with mock.patch.object(qc, "_post_json", side_effect=fake_post):
            qc.run_experiment({"fn": "cz.dcz", "qubit": "q0",
                               "qubits": ["q0", "q1"], "params": {"probe": "full"}}, {})
        self.assertEqual(seen["experiment"], "cz.dcz")
        self.assertEqual(seen["qubits"], ["q0", "q1"])

    def test_status_not_completed_is_failed(self):
        with mock.patch.object(qc, "_post_json",
                               return_value={"status": "qiskit_error", "error": "未知实验 'x'"}):
            out = qc.run_experiment({"fn": "sq.t1", "qubit": "q0"}, {})
        self.assertEqual(out["status"], "failed")
        self.assertIn("未知实验", out["error"])

    def test_http_exception_is_failed(self):
        with mock.patch.object(qc, "_post_json", side_effect=OSError("connection refused")):
            out = qc.run_experiment({"fn": "sq.t1", "qubit": "q0"}, {})
        self.assertEqual(out["status"], "failed")
        self.assertIn("connection refused", out["error"])

    def test_unknown_fn_fails_without_http(self):
        with mock.patch.object(qc, "_post_json") as post:
            out = qc.run_experiment({"fn": "sq.whatever_xyz", "qubit": "q0"}, {})
        post.assert_not_called()
        self.assertEqual(out["status"], "failed")

    def test_missing_qubit_fails(self):
        with mock.patch.object(qc, "_post_json") as post:
            out = qc.run_experiment({"fn": "sq.t1"}, {})
        post.assert_not_called()
        self.assertEqual(out["status"], "failed")


class RunContrastTest(unittest.TestCase):
    def _ctx(self, metrics, dataset=900001):
        return {"c1": {"status": "completed", "dataset_id": dataset, "metrics": dict(metrics)}}

    def test_conversion_from_separation(self):
        node = FakeNode("contrast", {"kind": "IQraw", "threshold": 0.4}, depends=["c1"])
        out = qc.run_contrast(node, node.config, self._ctx({"separation": 1.4142}))
        self.assertEqual(out["status"], "completed")
        self.assertAlmostEqual(out["contrast"], 0.7071, places=4)
        self.assertTrue(out["passed"])          # 0.707 > 0.4
        self.assertEqual(out["dataset_id"], 900001)
        self.assertEqual(out["source"], "sim")
        self.assertNotIn("error", out)

    def test_conversion_from_snr(self):
        node = FakeNode("contrast", {"threshold": 0.5}, depends=["c1"])
        out = qc.run_contrast(node, node.config, self._ctx({"SNR": 4.0}))
        self.assertAlmostEqual(out["contrast"], 0.2, places=6)
        self.assertFalse(out["passed"])

    def test_missing_upstream_metrics_fails(self):
        node = FakeNode("contrast", {}, depends=["c1"])
        out = qc.run_contrast(node, node.config, {"c1": {"status": "completed"}})
        self.assertEqual(out["status"], "failed")
        self.assertIn("metrics", out["error"])

    def test_unconvertible_metrics_fails_without_default(self):
        node = FakeNode("contrast", {}, depends=["c1"])
        out = qc.run_contrast(node, node.config, self._ctx({"unrelated": 1.0}))
        self.assertEqual(out["status"], "failed")
        self.assertNotIn("contrast", out)


class RunAnalyzeTest(unittest.TestCase):
    def test_t1_converted_to_evidence_key(self):
        node = FakeNode("analyze", {"kind": "t1"}, depends=["c1"])
        out = qc.run_analyze(node, node.config,
                             {"c1": {"dataset_id": 900002, "metrics": {"T1": 4.955e-05}}})
        self.assertEqual(out["status"], "completed")
        self.assertAlmostEqual(out["metrics"]["t1_us"], 49.55, places=1)
        self.assertEqual(out["dataset_id"], 900002)
        self.assertEqual(out["source"], "sim")
        self.assertNotIn("error", out)

    def test_no_metrics_fails(self):
        node = FakeNode("analyze", {}, depends=[])
        out = qc.run_analyze(node, node.config, {})
        self.assertEqual(out["status"], "failed")


class ExecuteDispatchTest(unittest.TestCase):
    def test_unhandled_type_returns_none(self):
        node = FakeNode("print", {}, node_id="p1")
        self.assertIsNone(qc.execute(node, {}))

    def test_dispatch_by_type(self):
        node = FakeNode("contrast", {"threshold": 0.1}, depends=["c1"], node_id="r1")
        with mock.patch.object(qc, "run_contrast", return_value={"status": "completed"}) as fn:
            out = qc.execute(node, {"c1": {"metrics": {"separation": 1.0}}})
        self.assertEqual(out, {"status": "completed"})
        fn.assert_called_once()


class HostDispatchTest(unittest.TestCase):
    """宿主 ``_execute_via_http`` 的 qiskit 分派：只在 context 标记时接管。"""

    def _host(self):
        from services.workflow_service import server as wf_server
        svc = object.__new__(wf_server.WorkflowService)
        # 非 qiskit 路径会用到这些属性；qiskit 路径不应触碰它们
        svc._quantum_service_url = "http://127.0.0.1:3999"
        return wf_server, svc

    def test_qiskit_context_routes_to_channel(self):
        wf_server, svc = self._host()
        node = wf_server.WorkflowNode(id="c1", type="contrast",
                                      config={"threshold": 0.4}, depends=["e1"])
        workflow = wf_server.Workflow(id="wf1", name="t", nodes={"c1": node},
                                      context={"backend": "qiskit"})
        context = {"e1": {"dataset_id": 900001, "metrics": {"separation": 1.4142}}}
        out = wf_server.WorkflowService._execute_via_http(svc, node, context, workflow=workflow)
        self.assertEqual(out["status"], "completed")
        self.assertAlmostEqual(out["contrast"], 0.7071, places=4)

    def test_no_backend_marker_keeps_old_path(self):
        wf_server, svc = self._host()
        node = wf_server.WorkflowNode(id="c1", type="contrast",
                                      config={"qubit": "q0"}, depends=["e1"])
        workflow = wf_server.Workflow(id="wf1", name="t", nodes={"c1": node}, context={})
        context = {"e1": {"dataset_id": 7}}
        # 没有 backend 标记 ⇒ 不进 qiskit 通道，仍走老的 _run_quantum_job（lcqs/真机）
        with mock.patch.object(qc, "execute") as qc_execute, \
                mock.patch.object(wf_server.WorkflowService, "_run_quantum_job",
                                  return_value={"status": "completed", "dataset_id": 7}) as run_job:
            out = wf_server.WorkflowService._execute_via_http(svc, node, context,
                                                             workflow=workflow)
        qc_execute.assert_not_called()
        run_job.assert_called_once()
        self.assertEqual(out["status"], "completed")


if __name__ == "__main__":
    unittest.main()
