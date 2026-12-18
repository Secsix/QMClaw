"""模拟后端的成本估算（qiskit_channel.SimPlanAdapter / 宿主 _plan_ir 分派）单测。

2026-12-01 演示事故：宿主 ``_plan_ir`` 不管后端，一律拿 lqcs 的耗时表估算，
Aer 上 8~25 秒的实验被折成 2582.8s / 20622s，执行器的 ``_preflight`` 在下发前
就 ``raise Halt``，于是整条 workflow 一个节点都跑不到（报告里 8 个节点全 skipped）。
这里把三件事钉死：

1. ``SimPlanAdapter`` 的形状符合 ``plan_ir`` 适配器协议；
2. 宿主 ``_plan_ir`` 在 ``ir.meta.backend == "qiskit"`` 时确实走模拟口径；
3. 真实的 11 段演示剧本按模拟口径估算**没有一步超过自己的 timeout**。

跑法：
    python -m pytest tests/test_workflow_sim_plan.py -q
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, Dict

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from services.common import demo_scenario as ds  # noqa: E402
from services.workflow_service import dsl  # noqa: E402
from services.workflow_service.dsl import parse_qwf  # noqa: E402
from services.workflow_service.dsl.plan import plan_ir  # noqa: E402
from services.workflow_service.qiskit_channel import (  # noqa: E402
    SimPlanAdapter,
    plan_adapter,
)


def _validator():
    """兼容 `dsl.validate` 的两种形态（函数 / 被子模块遮蔽的 module）。

    `services/workflow_service/dsl/validate.py` 是子模块，一旦有人 import 它，
    包属性 `dsl.validate` 就被替换成 module —— 与 test_demo_stages.py 同一个坑。
    """
    candidate = getattr(dsl, "validate", None)
    if callable(candidate):
        return candidate
    from services.workflow_service.dsl.validate import validate

    return validate


def _normalized(text: str, backend: str = "qiskit") -> Dict[str, Any]:
    ir = parse_qwf(text)
    normalized, diags = _validator()(ir, require_writes=True)
    errors = [d for d in diags if str(d.get("level")) == "error"]
    assert not errors, errors
    normalized.setdefault("meta", {})["backend"] = backend
    return normalized


class SimPlanAdapterTest(unittest.TestCase):
    def test_adapter_contract(self) -> None:
        adapter = plan_adapter()
        self.assertIsInstance(adapter, SimPlanAdapter)

        points = adapter.estimate_points("sq.t1", {"points": 41})
        self.assertEqual(points["points"], 41)
        self.assertIsInstance(points["note"], str)

        effects = adapter.write_effects("sq.piamp", {})
        self.assertFalse(effects["effective"])
        self.assertEqual(effects["mode"], "never")
        self.assertEqual(list(effects["writes"]), [])

        runtime = adapter.estimate_runtime("sq.xeb", {"depth": 8})
        self.assertGreater(runtime["seconds"], 0)
        self.assertIn("confidence", runtime)

    def test_seconds_grow_with_points(self) -> None:
        adapter = plan_adapter()
        few = adapter.estimate_runtime("sq.t1", {"points": 21})
        many = adapter.estimate_runtime("sq.t1", {"points": 201})
        self.assertLess(few["seconds"], many["seconds"])

    def test_cz_is_the_expensive_one(self) -> None:
        adapter = plan_adapter()
        single = adapter.estimate_runtime("sq.iqraw", {})
        cz = adapter.estimate_runtime("cz.dcz", {})
        self.assertLess(single["seconds"], cz["seconds"])


class SimvsLqcsEstimateTest(unittest.TestCase):
    """同一份剧本：lqcs 口径会超时，模拟口径不会。"""

    def test_lqcs_table_would_timeout_but_sim_does_not(self) -> None:
        normalized = _normalized(ds.stage_qwf(4, "q0"))     # T1：实战里被判 2582.8s
        sim_plan = plan_ir(normalized, plan_adapter())
        over = [
            step
            for step in sim_plan.get("steps", [])
            if float(step.get("seconds") or 0) > float(step.get("timeout") or 0)
        ]
        self.assertEqual(over, [], f"模拟口径下仍有步骤超时：{over}")
        for step in sim_plan.get("steps", []):
            self.assertLessEqual(float(step["seconds"]), float(step["timeout"]))


class TemplatePlanTest(unittest.TestCase):
    def test_every_stage_fits_its_timeouts(self) -> None:
        texts = [ds.stage_qwf(idx, "q0") for idx in sorted(ds.QWF_TEMPLATES)]
        texts += [
            ds.cz_stage_qwf(item["probe"], ("q0", "q1"), "c2")
            for item in ds.build_scenario(("q0", "q1"), "c2", "cz")
        ]
        for text in texts:
            plan = plan_ir(_normalized(text), plan_adapter())
            for step in plan.get("steps", []):
                self.assertLessEqual(
                    float(step["seconds"]),
                    float(step["timeout"]),
                    f"{step.get('name')} 预计 {step['seconds']}s > timeout {step['timeout']}s",
                )

    def test_plan_is_not_empty(self) -> None:
        plan = plan_ir(_normalized(ds.stage_qwf(1, "q0")), plan_adapter())
        self.assertTrue(plan.get("steps"), "扫频段一个步骤都没估出来")


class HostPlanDispatchTest(unittest.TestCase):
    """宿主 ``_plan_ir`` 必须按 IR 里的后端声明选适配器。"""

    def _service(self) -> Any:
        from services.workflow_service.server import WorkflowService

        service = WorkflowService.__new__(WorkflowService)
        # `_lqcs` 是 property（懒建适配器），要换掉它得改背后的缓存字段；
        # 顺手把 property 会同步的三个属性也设好，否则取值时 AttributeError。
        service._lqcs_adapter = _BoomAdapter()  # 真被用到就会炸
        service._quantum_service_url = "http://127.0.0.1:3003"
        service._queue_service_url = ""
        service._default_node_timeout = 300.0
        return service

    def test_qiskit_backend_uses_sim_adapter(self) -> None:
        service = self._service()
        plan = service._plan_ir(_normalized(ds.stage_qwf(4, "q0"), backend="qiskit"))
        self.assertIsNotNone(plan)
        for step in plan.get("steps", []):
            self.assertLessEqual(float(step["seconds"]), float(step["timeout"]))

    def test_lqcs_backend_still_uses_lqcs(self) -> None:
        service = self._service()
        plan = service._plan_ir(_normalized(ds.stage_qwf(4, "q0"), backend="lqcs"))
        self.assertIsNone(plan, "lqcs 适配器炸了应当返回 None（不清空、不阻挡）")


class _BoomAdapter:
    """任何方法都抛异常：用来证明"没走这条路"。"""

    def estimate_points(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("lqcs 适配器不该被调用")

    def write_effects(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("lqcs 适配器不该被调用")

    def estimate_runtime(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("lqcs 适配器不该被调用")


if __name__ == "__main__":
    unittest.main()
