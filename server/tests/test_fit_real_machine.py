"""真机 /fit 取数与口径的单测（2026-12-18 返工轮）。

守住三件事：

1. **真机裸号能取到数**：``dataset_id`` 是裸号（``5210``）时，
   ``analysis_service`` 先直读厂商 DataVault（``series_source``），
   取不到再回落离线库（``日期_编号``，如 ``<SESSION_ID>``）；
2. **口径不错**：列按 ``lab_criteria.json`` 选（``P1 | X`` 才是 T1 的 y，
   ``P1 | I`` 是固定基线），``delay`` 从 ns 换算成 µs；
3. **不报伪值**：Ramsey 拟合出窗外外推值要标注，XEB 拟合退化时不出保真度。

这些测试全部离线：DataVault 用临时目录里的合成 HDF5 冒充，不碰真机。
"""

from __future__ import annotations

import math
import shutil
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

#: 临时目录放在仓库内（_local/artifacts/ 下，git 忽略），
#: 避免受控沙箱禁止删除系统 TEMP 目录导致用例假失败。
_TMP_ROOT = Path(__file__).resolve().parents[2] / "_local" / "artifacts" / "tmp_tests"


@contextmanager
def tmp_dir():
    """在仓库内建一个一次性目录。

    不用 ``tempfile.mkdtemp``：它在 Windows 上会收紧 DACL，
    受控沙箱下随后写不进这个目录；改用普通 ``os.mkdir``。
    """
    import os
    import uuid

    _TMP_ROOT.mkdir(parents=True, exist_ok=True)
    path = _TMP_ROOT / f"case_{uuid.uuid4().hex[:8]}"
    os.mkdir(path)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)

import numpy as np

from services.analysis_service import fitting, series_source


# ── 合成 DataVault ────────────────────────────────────────────────────────


def _write_datavault_hdf5(path: Path, columns: dict, nrows: int | None = None):
    """写一个最小可读的 DataVault HDF5（列名写在 attrs，值放在 f0..fN）。"""
    import h5py

    labels = list(columns.keys())
    if nrows is None:
        nrows = len(next(iter(columns.values())))
    dtype = np.dtype([(f"f{i}", "f8") for i in range(len(labels))])
    data = np.zeros(nrows, dtype=dtype)
    for i, label in enumerate(labels):
        data[f"f{i}"] = np.asarray(columns[label], dtype=float)
    with h5py.File(path, "w") as f:
        # 真机 DataVault 里 /DataVault 是**复合数据集**（列名写在 attrs，
        # 值放在 dtype 字段 f0..fN），不是组。
        ds = f.create_dataset("DataVault", data=data)
        dep = 0
        for i, label in enumerate(labels):
            if i == 0:
                ds.attrs["Independent0.label"] = label
                continue
            ds.attrs[f"Dependent{dep}.label"] = label
            dep += 1
        ds.attrs["Creation Time"] = 0.0
    return path


def _t1_like_columns(t1_ns: float = 27800.0):
    delay_ns = np.linspace(0.0, 40000.0, 41)
    baseline = np.full_like(delay_ns, 0.1)
    decay = 0.9 * np.exp(-delay_ns / t1_ns) + 0.1
    return {"delay": delay_ns, "P1 | I": baseline, "P1 | X": decay}


# ── series_source ─────────────────────────────────────────────────────────


class TestSeriesSource(unittest.TestCase):
    def test_kind_from_vendor_experiment_names(self):
        self.assertEqual(series_source.kind_from_exp("Ramsey df"), "ramsey_df")
        self.assertEqual(series_source.kind_from_exp("XEB reference"), "xeb")
        self.assertEqual(series_source.kind_from_exp("T1"), "t1")
        self.assertEqual(series_source.kind_from_exp("IQraw"), "iqraw")
        self.assertEqual(series_source.kind_from_exp("PiPulse df"), "piamp")
        self.assertEqual(series_source.kind_from_exp("S21zpa2d"), "s21_zpa2d")

    def test_file_name_wins_over_mismatched_stage_name(self):
        # 真机 run 里 alphafine 这一步实际落的是 Ramsey df 数据集
        self.assertEqual(series_source.resolve_kind("alphafine", "Ramsey df"), "ramsey_df")
        self.assertEqual(series_source.resolve_kind("t1", "T1"), "t1")
        self.assertEqual(series_source.resolve_kind("ramsey", "Ramsey"), "ramsey")

    def test_load_series_picks_lab_criteria_columns_and_converts_ns(self):
        with tmp_dir() as tmp:
            path = Path(tmp) / "05215 - <QUBIT_ID>%c T1.hdf5"
            _write_datavault_hdf5(path, _t1_like_columns())
            series = series_source.load_series(path, kind="alphafine")
        self.assertEqual(series["x_label"], "delay")
        self.assertEqual(series["y_label"], "P1 | X")
        self.assertAlmostEqual(float(np.max(series["x"])), 40.0, places=6)  # ns → µs
        self.assertAlmostEqual(float(series["fixed_offset"]), 0.1, places=6)
        self.assertTrue(any("ns" in note for note in series["unit_notes"]))

    def test_load_series_t1_recovers_lab_criteria_tau(self):
        with tmp_dir() as tmp:
            path = Path(tmp) / "05215 - <QUBIT_ID>%c T1.hdf5"
            _write_datavault_hdf5(path, _t1_like_columns())
            series = series_source.load_series(path, kind="t1")
            result = fitting.analyse(
                "t1",
                {"x": series["x"], "y": series["y"]},
                fixed_offset=series["fixed_offset"],
            )
        self.assertTrue(result["ok"], result.get("reason"))
        self.assertAlmostEqual(result["metrics"]["t1_us"], 27.8, delta=1.0)

    def test_xeb_aggregates_by_depth_m(self):
        m = np.repeat(np.array([10.0, 30.0, 50.0]), 4)
        k = np.tile(np.array([0.0, 1.0, 2.0, 3.0]), 3)
        p1 = np.tile(np.array([0.4, 0.5, 0.6, 0.7]), 3)
        with tmp_dir() as tmp:
            path = Path(tmp) / "05216 - <QUBIT_ID>%c XEB reference.hdf5"
            _write_datavault_hdf5(path, {"k": k, "m": m, "P0": 1 - p1, "P1": p1})
            series = series_source.load_series(path, kind="xeb")
        self.assertEqual(series["x_label"], "m")
        self.assertEqual(list(series["x"]), [10.0, 30.0, 50.0])

    def test_find_dataset_file_by_bare_number(self):
        with tmp_dir() as tmp:
            root = Path(tmp)
            folder = root / "<LAB_ID>.dir" / "test.dir" / "<SESSION_ID>.dir"
            folder.mkdir(parents=True)
            target = folder / "05210 - <QUBIT_ID>%c IQraw.hdf5"
            target.write_bytes(b"")
            found = series_source.find_dataset_file(
                ["<LAB_ID>", "test", "<SESSION_ID>"], "5210", root=str(root)
            )
        self.assertIsNotNone(found)
        self.assertEqual(found.name, "05210 - <QUBIT_ID>%c IQraw.hdf5")


# ── 伪值抑制 ──────────────────────────────────────────────────────────────


class TestPseudoValueSuppression(unittest.TestCase):
    def test_ramsey_marks_extrapolation_beyond_scan_window(self):
        # 真值 T2*=60µs，但只扫到 20µs → 拟合值必然是窗外外推
        x = np.linspace(0.0, 20.0, 120)
        y = 0.8 * np.exp(-x / 60.0) * np.cos(2 * np.pi * 0.05 * x) + 0.5
        result = fitting.analyse("ramsey_df", np.column_stack([x, y]))
        self.assertTrue(result["ok"])
        warnings = " ".join(result.get("warnings") or [])
        self.assertIn("外推", warnings)
        self.assertLessEqual(result["metrics"]["t2_star_scan_window_us"], 20.0)

    def test_ramsey_inside_window_has_no_extrapolation_warning(self):
        x = np.linspace(0.0, 200.0, 120)
        y = 0.8 * np.exp(-x / 120.0) * np.cos(2 * np.pi * 0.02 * x) + 0.5
        result = fitting.analyse("ramsey_df", np.column_stack([x, y]))
        self.assertTrue(result["ok"])
        self.assertNotIn("外推", " ".join(result.get("warnings") or []))

    def test_xeb_degenerate_fit_outputs_no_fidelity(self):
        rng = np.random.default_rng(3)
        x = np.repeat(np.array([10.0, 30.0, 50.0, 70.0]), 5)
        y = 0.47 + rng.normal(0.0, 0.02, x.size)
        result = fitting.analyse("xeb", np.column_stack([x, y]))
        self.assertTrue(result["ok"])
        self.assertEqual(result.get("metrics"), {})
        self.assertNotIn("xeb_gate_fidelity", result.get("metrics") or {})
        self.assertIn("退化", " ".join(result.get("warnings") or []))

    def test_xeb_real_decay_still_reports_fidelity(self):
        x = np.linspace(0, 60, 40)
        y = 0.85 * np.power(0.995, x) + 0.5
        result = fitting.analyse("xeb", np.column_stack([x, y]))
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["metrics"]["xeb_p"], 0.995, delta=0.002)


# ── 端点接线 ──────────────────────────────────────────────────────────────


def _service(offline_provider=None):
    from services.analysis_service.server import AnalysisService

    svc = object.__new__(AnalysisService)
    svc._default_dpi = 80
    svc._offline_provider = offline_provider
    svc._session_path = None
    return svc


class _StubOfflineProvider:
    """最小离线库替身：只实现 OfflineDataLab 用到的两个方法。"""

    def __init__(self, dataset_id: str, x, y):
        self.dataset_id = dataset_id
        self._x = list(x)
        self._y = list(y)

    def get_dataset(self, dataset_id: str):
        if dataset_id != self.dataset_id:
            return None
        return SimpleNamespace(
            id=dataset_id,
            name="00001 - <QUBIT_ID>%c S21.hdf5",
            qubit="<QUBIT_ID>",
            experiment_type="s21",
            date="20251103",
            file_path="stub.hdf5",
        )

    def load_hdf5_data(self, file_path: str):
        return {"data": {"x": self._x, "y": self._y}}


class TestFitEndpointWiring(unittest.TestCase):
    def test_bare_number_is_read_from_datavault(self):
        with tmp_dir() as tmp:
            root = Path(tmp)
            folder = root / "<LAB_ID>.dir" / "test.dir" / "<SESSION_ID>.dir"
            folder.mkdir(parents=True)
            _write_datavault_hdf5(
                folder / "05215 - <QUBIT_ID>%c T1.hdf5", _t1_like_columns()
            )
            svc = _service()
            with mock.patch.object(series_source, "vault_root", lambda root=None: Path(tmp)):
                x, y, meta = svc._series_for(
                    {
                        "dataset_id": "5215",
                        "kind": "t1",
                        "session_path": ["<LAB_ID>", "test", "<SESSION_ID>"],
                    }
                )
        self.assertEqual(meta["source"], "datavault")
        self.assertAlmostEqual(float(np.max(x)), 40.0, places=6)  # ns → µs
        self.assertAlmostEqual(meta["fixed_offset"], 0.1, places=6)

    def test_bare_number_fit_reports_source_and_t1(self):
        with tmp_dir() as tmp:
            root = Path(tmp)
            folder = root / "<LAB_ID>.dir" / "test.dir" / "<SESSION_ID>.dir"
            folder.mkdir(parents=True)
            _write_datavault_hdf5(
                folder / "05215 - <QUBIT_ID>%c T1.hdf5", _t1_like_columns()
            )
            svc = _service()
            with mock.patch.object(series_source, "vault_root", lambda root=None: Path(tmp)):
                payload = svc.handle_request(
                    "POST",
                    "/fit",
                    {
                        "dataset_id": "5215",
                        "kind": "t1",
                        "session_path": ["<LAB_ID>", "test", "<SESSION_ID>"],
                    },
                    {},
                )
        self.assertTrue(payload["success"], payload.get("error"))
        self.assertEqual(payload["data_source"], "datavault")
        self.assertAlmostEqual(payload["metrics"]["t1_us"], 27.8, delta=1.0)

    def test_falls_back_to_offline_library(self):
        stub = _StubOfflineProvider("<SESSION_ID>", list(range(40)), list(range(40)))
        svc = _service(offline_provider=stub)
        with tmp_dir() as tmp:
            with mock.patch.object(series_source, "vault_root", lambda root=None: Path(tmp)):
                x, y, meta = svc._series_for({"dataset_id": "<SESSION_ID>"})
        self.assertEqual(meta["source"], "offline")
        self.assertEqual(len(x), 40)

    def test_missing_dataset_reports_both_sources(self):
        stub = _StubOfflineProvider("<SESSION_ID>", [1, 2], [1, 2])
        svc = _service(offline_provider=stub)
        with tmp_dir() as tmp:
            with mock.patch.object(series_source, "vault_root", lambda root=None: Path(tmp)):
                with self.assertRaises(Exception) as ctx:
                    svc._series_for({"dataset_id": "9999"})
        message = str(ctx.exception)
        self.assertIn("DataVault", message)
        self.assertIn("离线库", message)

    def test_offline_provider_keeps_prefixed_ids(self):
        from services.common.offline_data_provider import OfflineDataProvider

        with tmp_dir() as tmp:
            root = Path(tmp)
            date_dir = root / "20251103.dir"
            date_dir.mkdir()
            (date_dir / "00001 - <QUBIT_ID>%c S21.hdf5").write_bytes(b"")
            provider = OfflineDataProvider(str(root))
            provider.load()
            found = provider.get_dataset("<SESSION_ID>")
        self.assertIsNotNone(found)
        self.assertEqual(found.id, "<SESSION_ID>")


if __name__ == "__main__":
    unittest.main()

