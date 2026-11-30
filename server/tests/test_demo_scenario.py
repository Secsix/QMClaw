"""控制台「单比特 → CZ」演示剧本（demo_scenario / demo_runner）的静态自检。

不联网、不起服务：只守住三块会当场翻车的逻辑：

1. 剧本结构：17 阶段（单比特 6 态 × 2 比特 + CZ 5 态）、阶段范围 all/single/cz；
2. 剧本里的证据键必须与 `services.common.pair_state` 认的键一致，
   否则 CZ 跑完了 pair 状态还是停在 pair_ready；
3. 编排器的纯函数：证据口径选择（能换算用换算、换算不出用脚本口径）、
   指标收集、参数归一、pair 命名空间。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.common import demo_scenario, pair_state  # noqa: E402
from services.quantum_service import demo_runner  # noqa: E402


class TestScenarioShape(unittest.TestCase):
    def test_single_stages_six(self) -> None:
        self.assertEqual(sorted(demo_scenario.STAGE_EXPERIMENTS), [1, 2, 3, 4, 5, 6])
        self.assertEqual(sorted(demo_scenario.STAGE_TITLES), [1, 2, 3, 4, 5, 6])
        self.assertEqual(sorted(demo_scenario.STAGE_SCRIPT_EVIDENCE), [1, 2, 3, 4, 5, 6])
        self.assertEqual(sorted(demo_scenario.SINGLE_TARGET_STATES), [1, 2, 3, 4, 5, 6])

    def test_cz_stages_five(self) -> None:
        self.assertEqual(len(demo_scenario.CZ_STAGES), 5)
        probes = [item["probe"] for item in demo_scenario.CZ_STAGES]
        self.assertEqual(probes, ["zpa", "phase", "frame", "leakage", "fidelity"])

    def test_cz_evidence_keys_are_pair_known(self) -> None:
        known = set(pair_state.PAIR_EVIDENCE_SOURCES)
        for item in demo_scenario.CZ_STAGES:
            with self.subTest(stage=item["id"]):
                self.assertIn(item["evidence_key"], known)

    def test_zpa_stage_runs_on_sim_backend(self) -> None:
        """模拟后端能算 zpa（扫耦合器相位旋钮实测条件相位曲线），不再走脚本口径。"""
        zpa = demo_scenario.CZ_STAGES[0]
        self.assertEqual(zpa["probe"], "zpa")
        self.assertEqual(zpa["source"], "sim")
        self.assertEqual(zpa["evidence_key"], "zpa_point")
        # 脚本口径必须留空：zpa_point 只能来自 qiskit 实跑，不能预设
        self.assertFalse(zpa["script_evidence"])

    def test_other_cz_stages_are_sim(self) -> None:
        for item in demo_scenario.CZ_STAGES[1:]:
            with self.subTest(stage=item["id"]):
                self.assertEqual(item["source"], "sim")

    def test_build_scenario_all_is_seventeen(self) -> None:
        plan = demo_scenario.build_scenario(("q0", "q1"), "c2", "all")
        self.assertEqual(len(plan), 17)
        self.assertEqual([item["index"] for item in plan], list(range(1, 18)))
        scopes = [item["scope"] for item in plan]
        self.assertEqual(scopes.count("qubit"), 12)
        self.assertEqual(scopes.count("pair"), 5)

    def test_build_scenario_single_is_twelve(self) -> None:
        plan = demo_scenario.build_scenario(("q0", "q1"), "c2", "single")
        self.assertEqual(len(plan), 12)
        self.assertTrue(all(item["scope"] == "qubit" for item in plan))

    def test_build_scenario_cz_is_five(self) -> None:
        plan = demo_scenario.build_scenario(("q0", "q1"), "c2", "cz")
        self.assertEqual(len(plan), 5)
        self.assertTrue(all(item["scope"] == "pair" for item in plan))
        for item in plan:
            self.assertEqual(item["fn"], "cz.dcz")
            self.assertEqual(item["coupler"], "c2")
            self.assertEqual(item["qubits"], ["q0", "q1"])

    def test_cz_needs_two_qubits(self) -> None:
        plan = demo_scenario.build_scenario(("q0",), "c2", "cz")
        self.assertEqual(plan, [])

    def test_stage_qwf_fills_qubit(self) -> None:
        text = demo_scenario.stage_qwf(1, "q3")
        self.assertNotIn("__QUBIT__", text)
        self.assertIn("q3", text)

    def test_scenario_labels_align_with_plan(self) -> None:
        plan = demo_scenario.build_scenario(("q0", "q1"), "c2", "all")
        labels = demo_scenario.scenario_labels(plan)
        self.assertEqual(len(labels), len(plan))


class TestRunnerPureFunctions(unittest.TestCase):
    def test_normalize_params_defaults(self) -> None:
        params = demo_runner.normalize_params({})
        self.assertEqual(params["mode"], "run")
        self.assertEqual(params["stages"], "all")
        self.assertEqual(params["coupler"], demo_runner.DEFAULT_COUPLER)
        self.assertEqual(len(params["qubits"]), 2)

    def test_normalize_params_rejects_bad_mode_and_stages(self) -> None:
        params = demo_runner.normalize_params({"mode": "xxx", "stages": "yyy"})
        self.assertEqual(params["mode"], "run")
        self.assertEqual(params["stages"], "all")

    def test_normalize_params_accepts_single_qubit_string(self) -> None:
        params = demo_runner.normalize_params({"qubit": "q5"})
        self.assertEqual(params["qubits"], ["q5"])

    def test_collect_metrics_takes_numeric_only(self) -> None:
        run = {
            "nodes": [
                {"result": {"metrics": {"contrast": 0.8, "label": "x"}}},
                {"result": {"metrics": {"t1_us": 45.0}}},
            ]
        }
        metrics = demo_runner.collect_metrics(run)
        self.assertEqual(metrics, {"contrast": 0.8, "t1_us": 45.0})

    def test_collect_metrics_empty(self) -> None:
        self.assertEqual(demo_runner.collect_metrics({}), {})

    def test_evidence_from_metrics_prefers_real_metrics(self) -> None:
        stage = {"wanted_evidence": ["contrast"]}
        evidence, notes, missing = demo_runner.evidence_from_metrics(stage, {"contrast": 0.85})
        self.assertEqual(evidence, {"contrast": 0.85})
        self.assertEqual(missing, [])
        self.assertTrue(notes)

    def test_evidence_from_metrics_does_not_pad_missing_keys(self) -> None:
        """缺键不补：状态机要停在真实位置，不能用脚本值假装测过。"""
        stage = {"wanted_evidence": ["contrast", "t1_us"]}
        evidence, notes, missing = demo_runner.evidence_from_metrics(stage, {"contrast": 0.85})
        self.assertEqual(evidence, {"contrast": 0.85})
        self.assertEqual(missing, ["t1_us"])
        self.assertTrue(any("不补值" in note for note in notes))

    def test_evidence_from_metrics_without_metrics_is_all_missing(self) -> None:
        stage = {"wanted_evidence": ["freq_locked"]}
        evidence, notes, missing = demo_runner.evidence_from_metrics(stage, {})
        self.assertEqual(evidence, {})
        self.assertEqual(missing, ["freq_locked"])

    def test_evidence_from_script_is_labelled(self) -> None:
        stage = {"script_evidence": {"freq_locked": True}}
        evidence, notes = demo_runner.evidence_from_script(stage)
        self.assertEqual(evidence, {"freq_locked": True})
        self.assertTrue(any("脚本口径" in note for note in notes))

    def test_pair_key_matches_pair_state(self) -> None:
        self.assertEqual(demo_runner._pair_key(["q0", "q1"]), pair_state.pair_name(("q0", "q1")))

    def test_start_job_rejects_empty_plan(self) -> None:
        outcome = demo_runner.start_job(object(), {"qubits": ["q0"], "stages": "cz"})
        self.assertFalse(outcome.get("success"))
        self.assertIn("error", outcome)


if __name__ == "__main__":
    unittest.main()
