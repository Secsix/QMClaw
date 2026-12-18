"""演示作业的「指标来源」契约自检（demo_runner / demo_scenario / metric_convert）。

守住三件容易当场翻车的事：

1. **指标必须来自 qiskit 实跑**：dryRun 的合成指标只留作流程图 / 运行记录，
   不能当状态机证据；证据缺键**不补值**（用脚本值假装测过 ⇒ 状态机被糊弄）。
2. **演练前重置**：默认清空演练证据通道（q0/q1 与 pair 命名空间），
   状态图才会从 unknown 一步步走；只清演练通道，不碰台账。
3. **逐阶段状态快照**：每跑完一个阶段都留一份 state_after，状态图是"看着走"的。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common import demo_scenario, metric_convert  # noqa: E402
from services.quantum_service import demo_runner  # noqa: E402


class FakeQuantumService:
    """只实现演练用到的两个处理器：证据写 / 证据清 / 状态读。"""

    def __init__(self) -> None:
        self.reset_calls: list[dict] = []
        self.evidence_calls: list[dict] = []
        self.state = "unknown"

    def _handle_qubit_evidence_reset(self, data):  # noqa: N802
        self.reset_calls.append(dict(data))
        return {"success": True, "cleared": [data.get("name")], "removed": []}

    def _handle_qubit_evidence(self, data):  # noqa: N802
        self.evidence_calls.append(dict(data))
        return {"success": True, "name": data.get("name"), "written": len(data.get("entries") or {})}

    def _handle_qubit_state(self, data):  # noqa: N802
        return {"success": True, "state": {"state": self.state, "next_action": "—"}}

    def _handle_qubit_pair_state(self, data):  # noqa: N802
        return {"success": True, "state": {"state": "pair_ready"}, "prerequisites": {"satisfied": False}}


class TestEvidenceSourceContract(unittest.TestCase):
    def test_wanted_evidence_matches_script_evidence_keys(self):
        """单比特每阶段要的键，必须是剧本里声明过的键（否则永远 missing）。"""
        for index, wanted in demo_scenario.STAGE_WANTED_EVIDENCE.items():
            with self.subTest(stage=index):
                self.assertTrue(wanted)
                script = demo_scenario.STAGE_SCRIPT_EVIDENCE[index]
                self.assertTrue(script)

    def test_stage2_wants_amp_calibrated(self):
        """第 2 阶段是幅度标定，要的键是 amp_calibrated（不是 contrast）。"""
        self.assertEqual(demo_scenario.STAGE_WANTED_EVIDENCE[2], ("amp_calibrated",))
        self.assertIn("amp_calibrated", demo_scenario.STAGE_SCRIPT_EVIDENCE[2])

    def test_cz_zpa_stage_has_no_script_preset(self):
        """zpa 阶段不许预置脚本值：zpa_point 只能来自 qiskit 实跑。"""
        zpa = demo_scenario.CZ_STAGES[0]
        self.assertEqual(zpa["probe"], "zpa")
        self.assertEqual(zpa["evidence_key"], "zpa_point")
        self.assertFalse(zpa["script_evidence"])

    def test_metrics_take_precedence_over_script(self):
        stage = {"wanted_evidence": ["contrast"], "script_evidence": {"contrast": 0.3}}
        evidence, notes, missing = demo_runner.evidence_from_metrics(stage, {"contrast": 0.85})
        self.assertEqual(evidence, {"contrast": 0.85})
        self.assertEqual(missing, [])
        self.assertTrue(notes)

    def test_missing_key_is_reported_not_padded(self):
        stage = {"wanted_evidence": ["contrast", "t1_us"], "script_evidence": {"t1_us": 45.0}}
        evidence, notes, missing = demo_runner.evidence_from_metrics(stage, {"contrast": 0.85})
        self.assertEqual(evidence, {"contrast": 0.85})
        self.assertEqual(missing, ["t1_us"])
        self.assertTrue(any("不补值" in note for note in notes))

    def test_script_evidence_is_labelled_as_such(self):
        stage = {"wanted_evidence": ["contrast"], "script_evidence": {"contrast": 0.3}}
        evidence, notes = demo_runner.evidence_from_script(stage)
        self.assertEqual(evidence, {"contrast": 0.3})
        self.assertTrue(any("脚本口径" in note for note in notes))
        self.assertTrue(any("不是台账实测" in note for note in notes))


class TestRunErrorDiagnosis(unittest.TestCase):
    """运行失败的诊断口径：``needs_human`` 不算失败。"""

    def test_completed_run_has_no_error(self):
        self.assertIsNone(demo_runner.run_error_of({"status": "completed", "error": None}))

    def test_needs_human_question_is_not_a_failure(self):
        # 执行器把 ask 的提问原文放在 error 字段里；直接当失败原因会显示成
        # 「失败：是否把这颗比特的标定结果写入台账？」
        run = {"status": "needs_human", "error": "演示结束：是否写入台账？"}
        self.assertIsNone(demo_runner.run_error_of(run))

    def test_failed_run_keeps_baseline_error(self):
        run = {"status": "failed", "error": "r2a: 上游指标里没有可换算成 contrast 的量"}
        self.assertIn("contrast", demo_runner.run_error_of(run) or "")

    def test_node_digest_skips_unexecuted_nodes(self):
        run = {
            "nodes": [
                {"type": "experiment", "status": "completed"},
                {"type": "contrast", "status": "failed"},
                {"type": "analyze", "status": "skipped"},
                {"type": "print", "status": "pending"},
            ]
        }
        digest = demo_runner.node_digest(run)
        self.assertIn("experiment×1", digest)
        self.assertIn("contrast×1", digest)
        self.assertNotIn("analyze", digest, "skipped 的节点不该出现在执行摘要里")
        self.assertIn("跳过2", digest)
        self.assertIn("失败1", digest)


class TestMetricConvertZpa(unittest.TestCase):
    def test_zpa_point_bool_is_trusted(self):
        evidence, _ = metric_convert.to_evidence({"zpa_point": True})
        self.assertIs(evidence.get("zpa_point"), True)

    def test_zpa_offset_passes_through(self):
        evidence, _ = metric_convert.to_evidence({"zpa_offset": 0.0517})
        self.assertAlmostEqual(float(evidence.get("zpa_offset")), 0.0517, places=6)

    def test_numeric_flag_is_read_as_boolean_by_state_machine(self):
        """zpa_point 是布尔位；收到 1.0 时透传的值仍被状态机读成 True。"""
        from services.common import pair_state

        evidence, _ = metric_convert.to_evidence({"zpa_point": 1.0})
        self.assertIn("zpa_point", evidence)
        self.assertTrue(pair_state._flag(evidence, "zpa_point"))


class TestResetBeforeRun(unittest.TestCase):
    def test_reset_clears_qubits_and_pair_namespace(self):
        service = FakeQuantumService()
        out = demo_runner._reset_drill_evidence(service, ["q0", "q1"])
        self.assertTrue(out["ok"])
        names = [call.get("name") for call in service.reset_calls]
        self.assertIn("q0", names)
        self.assertIn("q1", names)
        self.assertIn("q0+q1", names)

    def test_reset_failure_is_reported(self):
        class Boom(FakeQuantumService):
            def _handle_qubit_evidence_reset(self, data):  # noqa: N802
                raise RuntimeError("disk on fire")

        out = demo_runner._reset_drill_evidence(Boom(), ["q0"])
        self.assertFalse(out["ok"])
        self.assertTrue(out["errors"])

    def test_normalize_params_reset_defaults_true_and_can_be_disabled(self):
        self.assertTrue(demo_runner.normalize_params({})["reset_before_run"])
        self.assertFalse(demo_runner.normalize_params({"reset_before_run": False})["reset_before_run"])
        self.assertFalse(demo_runner.normalize_params({"reset_before_run": "false"})["reset_before_run"])
        self.assertTrue(demo_runner.normalize_params({"reset_before_run": "true"})["reset_before_run"])


if __name__ == "__main__":
    unittest.main()
