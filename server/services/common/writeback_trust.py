"""services/common/writeback_trust.py — A2 写入前指标交叉判断（纯函数，可离线单测）

目标：写入参数前，用「QWF 外指标」交叉校验证据是否可信，避免只凭实验自身指标
就写参数。本模块只判定、不执行任何写操作，不 import 厂商库、不碰写闸门实现。

证据摘要（takeaway from run / run 产物）结构约定 —— 全部由调用方传入，缺字段即
fail-closed（trusted=False，reason 写明缺什么），绝不用伪造/占位数据补齐：

- ``source``: str，run 的实际后端来源。仅 ``labrad``（或 ``lqcs``）为可信真机；
  ``qiskit`` / ``offline_sim`` / ``demo`` / ``fallback`` / 缺失 → 硬检查不通过。
- ``metrics``: dict，实验自身指标（至少 contrast / t1_us / r2 三者齐全）；
  每个指标必须落在物理合理区间（见 PHYSICAL_RANGES），否则硬检查不通过。
- ``recent_runs``: list[dict]，近 N 次同类实验的指标（至少 2 条，含本次），
  每条至少含 contrast / t1_us / r2；与本次的偏差超过阈值 → 一致性硬检查不通过。
- ``snapshots``: dict，写入前后寄存器快照（``before`` / ``after`` 或
  ``before_qwf`` / ``before_node`` 两种称呼），至少 1 个 dict；用于证明
  「前后快照差异」证据确实被采集（A3 回滚链路会进一步使用）。

输出：``{"trusted": bool, "score": float, "checks": [...], "reason": str}``
任一硬检查不通过 → trusted=False；score 为 0..1 的通过比例（仅诊断，不单独放行）。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

TRUSTED_SOURCES = ("labrad", "lqcs")
# 实验自身指标的物理合理区间（闭区间），超界视为证据不可信。
PHYSICAL_RANGES: Dict[str, Tuple[float, float]] = {
    "contrast": (0.0, 1.0),
    "t1_us": (0.0, 10000.0),
    "r2": (0.0, 1.0),
}
# 近 N 次同类实验一致性：核心指标相对偏差上限（相对值）。
RECENT_CONSISTENCY_MAX_REL = 0.25
MIN_RECENT_RUNS = 2
METRIC_ALIASES: Dict[str, Tuple[str, ...]] = {
    "contrast": ("contrast", "readout_contrast", "readout_fidelity"),
    "t1_us": ("t1_us", "T1", "t1", "T1_us"),
    "r2": ("r2", "r_squared", "rsquared", "fit_r2", "R2"),
}
SNAPSHOT_KEYS = ("before", "after", "before_qwf", "before_node")


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _metric(mapping: Mapping[str, Any], name: str) -> Optional[float]:
    for alias in METRIC_ALIASES[name]:
        if alias in mapping:
            return _number(mapping[alias])
    return None


def _check(name: str, passed: bool, detail: str) -> Dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


def evaluate_trust(
    evidence: Optional[Mapping[str, Any]] = None,
    min_recent_runs: int = MIN_RECENT_RUNS,
    max_rel_deviation: float = RECENT_CONSISTENCY_MAX_REL,
) -> Dict[str, Any]:
    """交叉判断本次 run 证据是否可信（只判定，不写、不连硬件、不打网络）。

    Args:
        evidence: run 证据摘要（结构见模块 docstring）。None / 非 dict 视为缺全部字段。
        min_recent_runs: 近 N 次同类实验最少条数（含本次），默认 2。
        max_rel_deviation: 一致性相对偏差上限，默认 0.25。

    Returns:
        {"trusted", "score", "checks":[{name,passed,detail}], "reason"}。
        任一硬检查不通过 → trusted=False；reason 列出所有失败检查名和原因。
    """
    evidence = evidence if isinstance(evidence, Mapping) else {}
    checks: List[Dict[str, Any]] = []

    # 硬检查 1：来源必须是真机（labrad / lqcs），模拟/离线/缺失一律不可信。
    source = str(evidence.get("source") or "").strip().lower()
    source_ok = source in TRUSTED_SOURCES
    checks.append(_check(
        "source_is_labrad",
        source_ok,
        f"source={source or '<missing>'!r}, 可信来源={list(TRUSTED_SOURCES)}"
        + ("" if source_ok else "（模拟/离线/缺失证据不得写入真机参数）"),
    ))

    # 硬检查 2：实验自身指标齐全且落在物理合理区间。
    metrics = evidence.get("metrics") if isinstance(evidence.get("metrics"), Mapping) else {}
    metric_values: Dict[str, float] = {}
    missing_metrics: List[str] = []
    out_of_range: List[str] = []
    for name, (low, high) in PHYSICAL_RANGES.items():
        value = _metric(metrics, name)
        if value is None:
            missing_metrics.append(name)
        elif not (low <= value <= high):
            out_of_range.append(f"{name}={value:g}∉[{low:g},{high:g}]")
        else:
            metric_values[name] = value
    metrics_ok = not missing_metrics and not out_of_range
    checks.append(_check(
        "metrics_physical_range",
        metrics_ok,
        ("metrics_ok: " + ",".join(f"{k}={v:g}" for k, v in metric_values.items()))
        if metrics_ok else (
            "missing=[" + ",".join(missing_metrics) + "]"
            + ("; " if missing_metrics and out_of_range else "")
            + ("out_of_range=[" + ",".join(out_of_range) + "]" if out_of_range else "")
        ),
    ))

    # 硬检查 3：近 N 次同类实验一致性（含本次），逐指标相对偏差不超过阈值。
    recent = evidence.get("recent_runs") if isinstance(evidence.get("recent_runs"), Sequence) else []
    recent = [r for r in recent if isinstance(r, Mapping)]
    if len(recent) < min_recent_runs:
        checks.append(_check(
            "recent_consistency",
            False,
            f"recent_runs 只有 {len(recent)} 条，至少需要 {min_recent_runs} 条（含本次）",
        ))
    elif not metric_values:
        checks.append(_check(
            "recent_consistency", False,
            "本次指标缺失或超界，无法做一致性比较",
        ))
    else:
        inconsistent: List[str] = []
        for i, run in enumerate(recent):
            for name, current in metric_values.items():
                other = _metric(run, name)
                if other is None:
                    inconsistent.append(f"run[{i}].{name}=<missing>")
                    continue
                denom = max(abs(current), abs(other), 1e-12)
                rel = abs(current - other) / denom
                if rel > max_rel_deviation:
                    inconsistent.append(f"run[{i}].{name}: rel={rel:.3f}>{max_rel_deviation:g}")
        checks.append(_check(
            "recent_consistency",
            not inconsistent,
            ("recent_runs 一致（N=" + str(len(recent)) + "）") if not inconsistent
            else "不一致: " + "; ".join(inconsistent),
        ))

    # 硬检查 4：前后快照差异证据确实被采集（不伪造、不占位）。
    snapshots = evidence.get("snapshots") if isinstance(evidence.get("snapshots"), Mapping) else {}
    present = [k for k in SNAPSHOT_KEYS if isinstance(snapshots.get(k), Mapping) and snapshots.get(k)]
    checks.append(_check(
        "snapshots_present",
        bool(present),
        "snapshots=" + (",".join(present) if present else "<missing>（缺少 before/after 快照证据）"),
    ))

    failed = [c for c in checks if not c["passed"]]
    trusted = not failed
    score = round(sum(1 for c in checks if c["passed"]) / len(checks), 4)
    reason = "all_checks_passed" if trusted else "untrusted: " + "; ".join(
        f"{c['name']}({c['detail']})" for c in failed
    )
    return {"trusted": trusted, "score": score, "checks": checks, "reason": reason}
