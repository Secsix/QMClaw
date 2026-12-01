"""演示剧本（demo_scenario）的复合性单测 —— 每阶段都要是"多实验 + 多节点"。

用户反馈（m05174）：演练跑出来的流程图**只有一个实验**，看不到分支和循环。
所以这里直接盯剧本文本与 IR：单比特 6 段各至少两个 experiment 节点，并且
宿主支持的节点类型在整条演示里都要出现至少一次；``ask`` 必须在最后
（它返回 needs_human，会终止其后所有节点）。

跑法：
    python -m pytest tests/test_demo_scenario_composite.py -q
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from services.common import demo_scenario as ds  # noqa: E402

#: 宿主 ``_execute_node`` 支持的节点类型（剧本应尽量全铺开）
EXPECTED_TYPES = {
    "experiment",
    "contrast",
    "analyze",
    "quality_gate",
    "print",
    "notify",
    "adjust_params",
    "decision",
    "image_analysis",
    "image_classification",
    "ask",
}


def _flatten(stmts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for stmt in stmts or []:
        out.append(stmt)
        for key in ("then", "else", "body"):
            if isinstance(stmt.get(key), list):
                out.extend(_flatten(stmt[key]))
    return out


def _op_to_type(stmt: Dict[str, Any]) -> str:
    op = str(stmt.get("op") or "")
    if op == "say" and str(stmt.get("channel") or "") == "notify":
        return "notify"
    return {
        "measure": "experiment",
        "read": "contrast",
        "analyze": "analyze",
        "assert": "quality_gate",
        "say": "print",
        "apply": "adjust_params",
        "decide": "decision",
        "vlm": "image_analysis",
        "classify": "image_classification",
        "ask": "ask",
    }.get(op, op)


class ScenarioShapeTest(unittest.TestCase):
    def test_every_single_qubit_stage_has_multiple_experiments(self) -> None:
        for stage in sorted(ds.QWF_TEMPLATES):
            text = ds.stage_qwf(stage, "q0")
            self.assertGreaterEqual(
                text.count("measure as"), 2, f"阶段 {stage} 只有一个实验，流程图仍会退化成单条"
            )

    def test_templates_cover_all_node_types(self) -> None:
        from qwf.textdsl.parser import parse as parse_dsl  # vendor（子模块）里的解析器

        seen: set = set()
        for stage in sorted(ds.QWF_TEMPLATES):
            program = parse_dsl(ds.stage_qwf(stage, "q0"))
            pipeline = program["pipeline"] if isinstance(program, dict) else program.pipeline
            for stmt in _flatten(pipeline):
                seen.add(_op_to_type(stmt))
        missing = EXPECTED_TYPES - seen
        self.assertFalse(missing, f"这些节点类型一次都没出现在剧本里：{sorted(missing)}")

    def test_ask_stage_is_last(self) -> None:
        # ask 一定 needs_human，会终止其后节点 ⇒ 只能放在演示的最后阶段、最后一句。
        # 注意：``compile.node_type_for`` 对 ask 一律给 "llm"，真实类型要问 ``build_node``。
        from qwf.compile import build_node
        from qwf.textdsl.parser import parse as parse_dsl

        pipeline = parse_dsl(ds.stage_qwf(6, "q0"))["pipeline"]
        last = build_node(pipeline[-1], "n_last")
        self.assertEqual(last["type"], "ask")
        self.assertTrue(last["config"].get("blocking", True))

    def test_classify_never_halts_the_stage(self) -> None:
        # 演示机 :3007 模型未加载，classify 必然失败 ⇒ 必须 onError continue
        for stage in sorted(ds.QWF_TEMPLATES):
            text = ds.stage_qwf(stage, "q0")
            if "classify " in text:
                self.assertIn("onError continue", text, f"阶段 {stage} 的 classify 会把整段判失败")


class CzScenarioTest(unittest.TestCase):
    def test_cz_stages_have_two_experiments_and_real_names(self) -> None:
        plan = ds.build_scenario(("q0", "q1"), "c2", "cz")
        self.assertEqual(len(plan), 5)
        for item in plan:
            self.assertTrue(item["qwf"], f"{item['id']} 没有 QWF，流程图会缺这一段")
            self.assertEqual(item["qwf"].count("measure as"), 2)
            self.assertIn("q0", item["qwf"])
            self.assertIn("q1", item["qwf"])
            self.assertIn("c2", item["qwf"])
            self.assertNotIn("__Q0__", item["qwf"])

    def test_cz_evidence_stays_simulated(self) -> None:
        for item in ds.build_scenario(("q0", "q1"), "c2", "cz"):
            self.assertEqual(item["source"], "sim")

    def test_full_plan_has_17_stages(self) -> None:
        plan = ds.build_scenario(("q0", "q1"), "c2", "all")
        self.assertEqual(len(plan), 17)
        self.assertTrue(all(item.get("qwf") for item in plan))


if __name__ == "__main__":
    unittest.main()
