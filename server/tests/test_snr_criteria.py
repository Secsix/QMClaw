"""SNR 单列判据（lab_criteria v1.5.0）单测。

要点：
- 阈值来自 ``lab_criteria.json`` 的 ``metrics.snr_readout``，函数里不写死；
- SNR 判级与 contrast 判级**互相独立**；
- 既有 contrast 判据（0.2 / 0.4 / 0.7）**未被改动**。

用 ``python -m pytest server/tests/test_snr_criteria.py -q`` 跑。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SERVER_DIR = _REPO_ROOT / "server"
for _candidate in (str(_SERVER_DIR), str(_REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from services.common.metrics import (  # noqa: E402
    evaluate,
    evaluate_contrast,
    evaluate_snr_readout,
    load_criteria,
)

CRITERIA_PATH = _SERVER_DIR / "config" / "lab_criteria.json"


def _criteria_doc():
    return json.loads(CRITERIA_PATH.read_text(encoding="utf-8"))


def test_criteria_version_is_1_5_0():
    doc = _criteria_doc()
    assert doc["version"] == "1.5.0"
    assert doc["updated"] == "2026-12-12"


def test_contrast_thresholds_unchanged():
    """既有 contrast 判据不许被这次改动带动。"""
    doc = _criteria_doc()
    th = doc["metrics"]["contrast"]["thresholds"]
    assert th["unusable"] == 0.2
    assert th["weak_but_usable"] == 0.4
    assert th["good"] == 0.7


def test_snr_thresholds_present_with_basis():
    doc = _criteria_doc()
    snr = doc["metrics"]["snr_readout"]
    assert snr["thresholds"]["unusable"] == 1.0
    assert snr["thresholds"]["good"] == 2.0
    # 阈值必须有依据：样本量 + 来源 + 理由
    basis = snr["calibration_basis"]
    assert basis["sample_count"] > 0
    assert basis["source"]
    assert basis["rationale"]
    assert basis["distribution"]


def test_evaluate_snr_readout_bands():
    criteria = load_criteria()
    assert evaluate_snr_readout(0.5, criteria)["verdict"] == "unusable"
    assert evaluate_snr_readout(0.99, criteria)["verdict"] == "unusable"
    assert evaluate_snr_readout(1.0, criteria)["verdict"] == "weak_but_usable"
    assert evaluate_snr_readout(1.9, criteria)["verdict"] == "weak_but_usable"
    assert evaluate_snr_readout(2.0, criteria)["verdict"] == "good"
    assert evaluate_snr_readout(3.4, criteria)["verdict"] == "good"


def test_evaluate_snr_readout_uses_criteria_not_hardcoded():
    """给一份改过阈值的 criteria，函数必须跟着变（证明阈值不写死）。"""
    custom = {"version": "test", "metrics": {"snr_readout": {"thresholds": {"unusable": 0.5, "good": 1.0}}}}
    assert evaluate_snr_readout(0.4, custom)["verdict"] == "unusable"
    assert evaluate_snr_readout(0.6, custom)["verdict"] == "weak_but_usable"
    assert evaluate_snr_readout(1.2, custom)["verdict"] == "good"


def test_evaluate_dispatch_routes_snr_to_snr_readout():
    criteria = load_criteria()
    assert evaluate("snr_readout", 2.5, criteria)["verdict"] == "good"
    assert evaluate("readout_snr", 0.5, criteria)["verdict"] == "unusable"


def test_snr_and_contrast_are_independent():
    """同一数值在两套判据下可以给出不同 verdict（证明是两条独立判据）。"""
    criteria = load_criteria()
    # contrast 0.75 → good；snr 0.5 → unusable
    assert evaluate_contrast(0.75, criteria)["verdict"] == "good"
    assert evaluate_snr_readout(0.5, criteria)["verdict"] == "unusable"
    # 反向：contrast 0.1 → unusable；snr 2.5 → good
    assert evaluate_contrast(0.1, criteria)["verdict"] == "unusable"
    assert evaluate_snr_readout(2.5, criteria)["verdict"] == "good"


def test_snr_result_carries_thresholds_and_version():
    criteria = load_criteria()
    out = evaluate_snr_readout(1.5, criteria)
    assert out["metric"] == "snr_readout"
    assert out["thresholds"]["unusable"] == 1.0
    assert out["thresholds"]["good"] == 2.0
    assert out["criteria_version"] == "1.5.0"


def test_dmu_sig_alias_still_points_to_dmu_sig():
    """加 SNR 判据不能把既有 "snr" 别名改道。"""
    from services.common.metrics import CRITERIA_NAME_ALIASES

    assert CRITERIA_NAME_ALIASES.get("snr") == "dmu_sig"
    assert CRITERIA_NAME_ALIASES.get("snr_readout") == "snr_readout"


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0, 2.0, 5.0])
def test_evaluate_snr_readout_matches_evaluate_dispatch(value):
    criteria = load_criteria()
    assert evaluate_snr_readout(value, criteria)["verdict"] == evaluate(
        "snr_readout", value, criteria
    )["verdict"]
