# -*- coding: utf-8 -*-
"""模板回写闭环的单测（B 块：G3 → 回写 → promoted → G1 自动命中）。

背景：机制层的模板库一直缺一条「写」的路子 —— 模板只能出厂时手写，
实测成功率没人回写，于是 Router 的 G1 永远命中不了，每轮都落 G3 问人。

这一组测试把闭环钉死：

1. **回写原语**（``TemplateStore.record_run``）：同「边 + 动作 + 参数」幂等落在同一条
   模板上；已有模板的观测计数**不清零**；连续 3 次成功 ⇒ ``promoted``；失败 ⇒ 记失败。
2. **服务端写入口**（``POST /qubit/templates/write``）：参数校验 + 真的落盘。
3. **端到端**：回写 3 次成功 ⇒ 模板 promoted ⇒ ``router.route()`` 判 **G1 accept**
   （对照：只回写 1 次仍是 G3）。
4. **驾驭层回写口径**（``measurement_loop._writeback_template``）：
   成功且有指标 ⇒ success=True；失败 ⇒ success=False；状态不明 ⇒ 不记。

跑法：
    python -m unittest tests.test_template_writeback -v
"""
from __future__ import annotations

import copy
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))
if str(_SERVER_DIR / "tools") not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR / "tools"))

try:  # 直接跑文件与作为包导入两种方式都要能用
    from tests.tempdirs import make_temp_dir
except ImportError:  # pragma: no cover - 直接 python tests/xxx.py 时
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from tempdirs import make_temp_dir

from services.common.router import route  # noqa: E402
from services.common.state_machine import load_state_machine  # noqa: E402
from services.common.template_store import TemplateStore  # noqa: E402

import measurement_loop as ml  # noqa: E402

NOW = 1_000_000.0
EDGE = "unknown->freq_locked"
FN = "sq.spectroscopy"


def _tmp_dir(prefix: str) -> str:
    return make_temp_dir(prefix)


def _machine():
    return copy.deepcopy(load_state_machine())


def _record(state="unknown", qubit="q0"):
    return {
        "qubit": qubit,
        "scope": {"type": "qubit", "qubits": [qubit], "coupler": None},
        "state": state,
        "state_index": 0,
        "state_version": "1.0.0",
        "criteria_version": "1.0.0",
        "evidence": {},
        "conflicts": [],
        "reasons": [],
        "missing": [],
        "decided_at": NOW - 10.0,
        "expires_at": None,
    }


def _env():
    return {
        "actuation": {"allow_execute": True, "allow_set_params": True},
        "now": NOW,
    }


class TestRecordRun(unittest.TestCase):
    """回写原语：幂等、不清零、能晋退。"""

    def setUp(self) -> None:
        self.dir = _tmp_dir("qmclaw-tplwb-")
        self.path = os.path.join(self.dir, "templates.json")
        self.store = TemplateStore(path=self.path, machine=_machine())

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_three_successes_promote(self) -> None:
        for index in range(3):
            result = self.store.record_run(
                edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"},
                run_id=f"r{index}",
            )
            self.assertTrue(result["ok"], result)
        template = result["template"]
        self.assertEqual(template["status"], "promoted")
        self.assertEqual(template["observed"]["success"], 3)
        self.assertEqual(template["observed"]["failure"], 0)
        self.assertEqual(template["consecutive_success"], 3)
        self.assertGreaterEqual(template["success_rate"], 0.8)
        self.assertTrue(result["promoted"])
        self.assertEqual(result["transition"], "normal->promoted")

    def test_same_edge_and_fn_is_one_template(self) -> None:
        """同一「边 + 动作 + 参数」永远落在同一条模板上（幂等，不会越写越多）。"""
        for index in range(3):
            self.store.record_run(
                edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"}, run_id=f"r{index}"
            )
        instances = self.store.instances()
        self.assertEqual(len(instances), 1)
        self.assertEqual(instances[0]["observed"]["success"], 3)

    def test_observation_is_not_reset(self) -> None:
        """回写不能把已有观测清零（清零就永远攒不到 promoted）。"""
        self.store.record_run(edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"})
        self.store.record_run(edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"})
        result = self.store.record_run(edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"})
        self.assertEqual(result["template"]["observed"]["success"], 3)

    def test_failure_is_recorded(self) -> None:
        result = self.store.record_run(
            edge=EDGE, fn=FN, success=False, params={"qubit": "$qubit"}, run_id="bad"
        )
        template = result["template"]
        self.assertEqual(template["observed"]["failure"], 1)
        self.assertEqual(template["consecutive_failure"], 1)
        self.assertEqual(template["status"], "normal")

    def test_missing_edge_or_fn_rejected(self) -> None:
        self.assertFalse(self.store.record_run(edge="", fn=FN, success=True)["ok"])
        self.assertFalse(self.store.record_run(edge=EDGE, fn="", success=True)["ok"])

    def test_survives_reload(self) -> None:
        self.store.record_run(edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"})
        reread = TemplateStore(path=self.path, machine=_machine())
        self.assertEqual(len(reread.instances()), 1)
        self.assertEqual(reread.instances()[0]["observed"]["success"], 1)


class TestWriteEndpoint(unittest.TestCase):
    """服务端写入口：``POST /qubit/templates/write``。"""

    def setUp(self) -> None:
        from services.quantum_service.server import QuantumService

        self.dir = _tmp_dir("qmclaw-tplwb-svc-")
        self.path = os.path.join(self.dir, "templates.json")
        self.service = object.__new__(QuantumService)
        self.service._template_store = lambda: TemplateStore(path=self.path, machine=_machine())

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_write_lands_on_disk(self) -> None:
        result = self.service._handle_qubit_template_write(
            {"edge": EDGE, "fn": FN, "success": True, "params": {"qubit": "$qubit"}, "source": "loop"}
        )
        self.assertTrue(result["success"], result)
        self.assertEqual(result["template"]["edge"], EDGE)
        self.assertTrue(os.path.exists(self.path))

    def test_missing_success_is_validation_error(self) -> None:
        result = self.service._handle_qubit_template_write({"edge": EDGE, "fn": FN})
        self.assertFalse(result["success"])
        self.assertEqual(result["error_code"], "validation_error")

    def test_missing_edge_is_validation_error(self) -> None:
        result = self.service._handle_qubit_template_write({"fn": FN, "success": True})
        self.assertFalse(result["success"])
        self.assertEqual(result["error_code"], "validation_error")


class TestPromotedTemplateHitsG1(unittest.TestCase):
    """端到端：回写够次数 ⇒ Router 判 G1（不用再问人挑写法）。"""

    def setUp(self) -> None:
        self.dir = _tmp_dir("qmclaw-tplwb-e2e-")
        self.path = os.path.join(self.dir, "templates.json")
        self.machine = _machine()
        self.store = TemplateStore(path=self.path, machine=self.machine)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def _route(self):
        machine = copy.deepcopy(self.machine)
        machine["templates"] = self.store.merged(machine)
        return route(
            _record("unknown"),
            [{"fn": FN}],
            criteria={"version": "1.0.0"},
            history={},
            environment=_env(),
            machine=machine,
        )

    def test_one_write_still_asks_llm(self) -> None:
        """只成功过一次还不够 —— 稳定性没攒够，仍走 G3（交 LLM 在合法边内选）。"""
        self.store.record_run(edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"})
        result = self._route()
        self.assertEqual(result["branch"], "G3")
        self.assertEqual(result["decision"], "ask_llm")
        self.assertIsNone(result.get("chosen_action"))
        self.assertTrue(result["llm_task"]["allowed_edges"])

    def test_three_writes_hit_g1(self) -> None:
        for index in range(3):
            self.store.record_run(
                edge=EDGE, fn=FN, success=True, params={"qubit": "$qubit"}, run_id=f"r{index}"
            )
        result = self._route()
        self.assertEqual(result["decision"], "accept")
        self.assertEqual(result["branch"], "G1")
        self.assertEqual(result["chosen_action"]["fn"], FN)
        self.assertFalse(result["needs_human"])

    def test_failure_does_not_reach_g1(self) -> None:
        """回写里混着失败就不能升 promoted，G1 不会误命中。"""
        for index in range(3):
            self.store.record_run(
                edge=EDGE, fn=FN, success=index < 2, params={"qubit": "$qubit"}, run_id=f"r{index}"
            )
        result = self._route()
        self.assertEqual(result["branch"], "G3")


class TestLoopWriteback(unittest.TestCase):
    """驾驭层的回写口径（不碰网络，post_json 打桩）。"""

    def _plan(self):
        return {"fn": FN, "edge_id": EDGE, "params": {"qubit": "q0"}}

    def test_success_with_metrics_writes_success(self) -> None:
        captured = {}

        def fake_post_json(base, path, payload, timeout=30.0):
            captured["path"] = path
            captured["payload"] = payload
            return {"success": True, "template": {"id": "T-auto-x", "status": "promoted",
                                                 "success_rate": 0.9}}

        with mock.patch.object(ml, "post_json", fake_post_json):
            resp = ml._writeback_template(
                "http://x", self._plan(), {"run_status": "completed", "metrics": {"contrast": 0.9}},
                "q0",
            )
        self.assertIsNotNone(resp)
        self.assertEqual(captured["path"], "/api/quantum/qubit/templates/write")
        self.assertTrue(captured["payload"]["success"])
        self.assertEqual(captured["payload"]["edge"], EDGE)
        self.assertEqual(captured["payload"]["fn"], FN)

    def test_completed_without_metrics_is_not_counted(self) -> None:
        """跑了但没产出数据 ⇒ 不记（不把「跑了」当「成了」）。"""
        with mock.patch.object(ml, "post_json") as post:
            resp = ml._writeback_template(
                "http://x", self._plan(), {"run_status": "completed", "metrics": {}}, "q0"
            )
        self.assertIsNone(resp)
        post.assert_not_called()

    def test_failure_writes_failure(self) -> None:
        captured = {}

        def fake_post_json(base, path, payload, timeout=30.0):
            captured.update(payload)
            return {"success": True, "template": {"id": "T-auto-x", "status": "normal"}}

        with mock.patch.object(ml, "post_json", fake_post_json):
            ml._writeback_template(
                "http://x", self._plan(), {"run_status": "failed", "metrics": {}}, "q0"
            )
        self.assertFalse(captured["success"])

    def test_unknown_status_is_not_written(self) -> None:
        with mock.patch.object(ml, "post_json") as post:
            resp = ml._writeback_template(
                "http://x", self._plan(), {"run_status": "weird", "metrics": {}}, "q0"
            )
        self.assertIsNone(resp)
        post.assert_not_called()

    def test_gateway_down_does_not_break_the_round(self) -> None:
        def boom(base, path, payload, timeout=30.0):
            raise RuntimeError("connection refused")

        with mock.patch.object(ml, "post_json", boom):
            resp = ml._writeback_template(
                "http://x", self._plan(), {"run_status": "completed", "metrics": {"a": 1}}, "q0"
            )
        self.assertIsNone(resp)

    def test_template_params_keep_only_qubit_placeholder(self) -> None:
        """模板是跨比特复用的：只固化 $qubit 占位，不固化一次性数值参数。"""
        self.assertEqual(ml._template_params("q0"), {"qubit": "$qubit"})

    def test_render_args_skips_qubit(self) -> None:
        """measure 块已经 `qubit $env.qubit`；args 里再写一遍会重复绑定。"""
        rendered = ml.render_args({"qubit": "q0", "freq": [4.0, 3.0, -0.002]})
        self.assertNotIn("qubit", rendered)
        self.assertIn("freq", rendered)


if __name__ == "__main__":
    unittest.main()
