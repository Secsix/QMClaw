"""演示编排器采集实验图像的自检。

演示时每一步都要出图（用户 2026-11-30 反馈：运行记录里没有实验图像）。
图的来源是同一阶段另跑一次 qiskit 模拟实验（workflow dryRun 只给合成指标、不出图），
所以这里守住两条：

1. 单比特阶段的 QWF 函数 → 模拟实验 kind 的映射齐全（漏一个，那一步就没图）；
2. 编排器把模拟实验的 `plot_path` 带到阶段结果里（前端靠这个字段渲染缩略图）。

不联网、不起服务：模拟实验用假实现顶替。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.quantum_service import demo_runner  # noqa: E402
from services.quantum_service.experiments import base as exp_base  # noqa: E402
from services.quantum_service import experiments as exp_pkg  # noqa: E402


class _FakeService:
    """只实现编排器用到的那条证据写路径。"""

    def __init__(self) -> None:
        self.written: list = []

    def _handle_qubit_evidence(self, payload):  # noqa: SLF001 —— 同包内同一条写路径
        self.written.append(payload)
        return {"success": True, "name": payload.get("name"), "written": list(payload.get("entries") or {})}


def _fake_run_experiment(_service, request, backend="qiskit"):
    return {
        "result": exp_base.ExperimentResult(
            ok=True,
            kind=request.kind,
            backend=backend,
            status="ok",
            metrics={"f10": 0.0},
            plot_path=f"/plots/qiskit_sim_{request.kind}_fake.png",
            run_id="run_fake",
        )
    }


class TestSimKindMapping(unittest.TestCase):
    def test_every_single_stage_fn_has_a_sim_kind(self) -> None:
        from services.common import demo_scenario

        for spec in demo_scenario.STAGE_EXPERIMENTS.values():
            fn = spec["fn"]
            with self.subTest(fn=fn):
                self.assertIn(fn, demo_runner.SIM_KIND_BY_FN)

    def test_sim_kinds_do_not_keep_sq_prefix(self) -> None:
        for fn, kind in demo_runner.SIM_KIND_BY_FN.items():
            with self.subTest(fn=fn):
                self.assertFalse(kind.startswith("sq."))


class TestPlotPathCollection(unittest.TestCase):
    def setUp(self) -> None:
        self._original = exp_pkg.run_experiment
        exp_pkg.run_experiment = _fake_run_experiment  # type: ignore[assignment]
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        exp_pkg.run_experiment = self._original  # type: ignore[assignment]

    def test_qubit_stage_carries_plot_path(self) -> None:
        stage = {
            "index": 1,
            "title": "扫频找 f10",
            "fn": "sq.spectroscopy",
            "qubits": ["q0"],
            "script_evidence": {"freq_locked": True},
            "evidence_key": None,
        }
        job = {"params": {"mode": "script", "ttl_s": 60.0}}
        result = demo_runner._run_qubit_stage(_FakeService(), stage, job)  # noqa: SLF001
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["plot_path"], "/plots/qiskit_sim_spectroscopy_fake.png")
        self.assertIn("f10", result["sim_metrics"])

    def test_pair_stage_carries_plot_path(self) -> None:
        stage = {
            "index": 7,
            "title": "相位锁定",
            "fn": "cz.dcz",
            "qubits": ["q0", "q1"],
            "coupler": "c2",
            "probe": "phase",
            "evidence_key": "cphase",
            "script_evidence": {"cphase": 3.14159},
        }
        job = {"params": {"mode": "run", "ttl_s": 60.0, "coupler": "c2"}}

        def _pair_run(_service, request, backend="qiskit"):
            return {
                "result": exp_base.ExperimentResult(
                    ok=True,
                    kind=request.kind,
                    backend=backend,
                    status="ok",
                    metrics={"cphase": 3.14},
                    plot_path="/plots/qiskit_sim_cz.dcz_fake.png",
                    run_id="run_fake",
                )
            }

        exp_pkg.run_experiment = _pair_run  # type: ignore[assignment]
        result = demo_runner._run_pair_stage(_FakeService(), stage, job)  # noqa: SLF001
        self.assertEqual(result["plot_path"], "/plots/qiskit_sim_cz.dcz_fake.png")


if __name__ == "__main__":
    unittest.main()
