"""services/common/writeback_rollback.py — A3 写后变坏判定（纯函数，可离线单测）

只做判定：给定写前/写后指标与 A2 交叉信任结果，判断「指标是否变坏」。
不写 registry、不调厂商库、不发网络、不启停服务；回退动作由调用方复用现有
``/qwf/rollback`` 链路执行（本模块只给结论和证据摘要）。

变坏（degraded=True）的任一条件：
1. A2 交叉判断 ``trust.trusted=False``（证据不足/模拟来源 → 不许在真机留未知状态）；
2. 写后读数缺失或非数值（fail-closed：读不到就不能说「没变坏」）；
3. 关键指标低于策略最小值（r2/contrast/t1_us，来自 writeback_policy.json 的 criteria）；
4. 关键指标相对写前恶化超过 ``max_degradation_rel``（默认 20%）；
5. 显式传入的写入参数（param_before/param_after）按参数类型命中分档阈值
   （见 server/config/writeback_thresholds.json；timing.*/discriminator.* 永不回滚）。

「三种条件同时满足才回滚」（真写成功 + 判定 degraded + policy.mode=auto）的编排在
server.py 的 ``_writeback_post_write_check`` 里，本模块不碰它。

阈值表配置化：``load_thresholds_config()`` 读 server/config/writeback_thresholds.json
并叠加同目录 .local.json（本机私有，不入库）；文件缺失/损坏时回落到本文件内置的同款
默认值（不放宽阈值 = fail-closed），并在结果里标 ``threshold_source=default``。
无法归类到任何档位的参数按默认相对 20% 处理，同样标 ``threshold_source=default``。

指标名兼容 A2 的别名表（T1/readout_fidelity/fit_r2 等）。任一条件命中即返回
``degraded=True`` 并给出人可读的 reason（列全部命中项），不做「自动放行」。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .writeback_trust import METRIC_ALIASES, _metric as _trust_metric, _number as _trust_number

DEFAULT_MAX_DEGRADATION_REL = 0.20
TRACKED_METRICS = ("r2", "contrast", "t1_us")

# 内置默认阈值表（与 server/config/writeback_thresholds.json 保持一致）。
# 文件缺失/损坏时用这份同款严格默认值，绝不「无阈值放行」。
DEFAULT_THRESHOLDS_CONFIG: Dict[str, Any] = {
    "default": {"relative": 0.20},
    "tiers": [
        {
            "name": "frequency_flux",
            "prefixes": ["fread", "f10", "f21", "freq", "flux"],
            "mode": "abs_then_rel",
            "absolute": 0.5,
            "relative": 0.01,
            "unit": "MHz",
        },
        {
            "name": "amplitude_pipulse",
            "prefixes": ["amp", "PiGate.amp", "PiHalf.amp", "ReadIn.power"],
            "mode": "relative",
            "relative": 0.10,
        },
        {
            "name": "t1_t2",
            "prefixes": ["t1", "T1", "t2", "T2"],
            "mode": "relative",
            "relative": 0.20,
        },
        {
            "name": "readout_alpha",
            "prefixes": ["alpha", "PiGate.alpha", "PiHalf.alpha", "readout"],
            "mode": "relative",
            "relative": 0.10,
        },
    ],
    "never_rollback": ["discriminator."],
    "report_only": ["timing."],
}


# ---------------------------------------------------------------------------
# 阈值配置加载（文件 → local 覆盖 → 内置默认 fail-closed）
# ---------------------------------------------------------------------------

def _server_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _load_json_dict(path: Path) -> Dict[str, Any]:
    try:
        if not path.exists():
            return {}
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001 - 配置损坏按缺省处理（fail-closed）
        return {}
    return data if isinstance(data, dict) else {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        current = out.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            out[key] = _deep_merge(current, value)
        else:
            out[key] = value
    return out


def load_thresholds_config() -> Dict[str, Any]:
    """读 writeback_thresholds.json，叠加同目录 .local.json（本机私有，不入库）。

    文件缺失/损坏/结构异常时回落到 ``DEFAULT_THRESHOLDS_CONFIG``（与用户拍板档位表
    完全一致的同款严格值），并标 ``_config_source='default'``；有文件时填齐全缺键，
    标 ``_config_source='file'|'local'``。绝不因读不到配置就放宽阈值。
    """
    config_dir = _server_dir() / "config"
    base = _load_json_dict(config_dir / "writeback_thresholds.json")
    local = _load_json_dict(config_dir / "writeback_thresholds.local.json")
    if not base or not isinstance(base.get("tiers"), list):
        out = dict(DEFAULT_THRESHOLDS_CONFIG)
        out["_config_source"] = "default"
        return out
    merged = _deep_merge(base, local) if local else dict(base)
    if not isinstance(merged.get("tiers"), list):
        merged["tiers"] = DEFAULT_THRESHOLDS_CONFIG["tiers"]
    out = _deep_merge(DEFAULT_THRESHOLDS_CONFIG, merged)
    out["_config_source"] = "local" if local else "file"
    return out


def _prefixes(value: Any) -> Tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(p) for p in value if str(p))


def _match_prefix(key: str, prefixes: Iterable[str]) -> Optional[str]:
    """最长前缀优先匹配；返回命中的前缀，未命中返回 None。"""
    best = None
    for prefix in sorted((str(p) for p in prefixes if str(p)), key=len, reverse=True):
        if key.startswith(prefix) and (best is None or len(prefix) > len(best)):
            best = prefix
    return best


def _classify_param(key: str, config: Mapping[str, Any]) -> Tuple[str, Optional[Mapping[str, Any]], str, bool]:
    """按 key 前缀分档 → (档位名, 档位配置, threshold_source, 是否禁止回滚)。

    never_rollback / report_only 前缀优先于所有数值档位：先挡住再谈阈值。
    """
    key = str(key or "").strip()
    if not key:
        return "empty", None, "default", True
    if _match_prefix(key, _prefixes(config.get("never_rollback"))) is not None:
        return "never_rollback", None, "never_rollback", True
    if _match_prefix(key, _prefixes(config.get("report_only"))) is not None:
        return "report_only", None, "report_only", True
    tiers = [t for t in (config.get("tiers") or []) if isinstance(t, Mapping)]
    # 长前缀档位优先（例如 PiGate.amp 不应被裸 amp 抢走）。
    tiers.sort(key=lambda t: max((len(p) for p in _prefixes(t.get("prefixes"))), default=0), reverse=True)
    for tier in tiers:
        if _match_prefix(key, _prefixes(tier.get("prefixes"))) is not None:
            return str(tier.get("name") or "tier"), tier, str(tier.get("name") or "tier"), False
    default = config.get("default") if isinstance(config.get("default"), Mapping) else {}
    return "default", default, "default", False


def evaluate_parameter_thresholds(
    before: Optional[Mapping[str, Any]] = None,
    after: Optional[Mapping[str, Any]] = None,
    config: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """按参数键前缀/类型分档判断写后参数是否变坏（纯判定，不碰硬件）。

    Args:
        before/after: 调用方在同请求里带的写前/写后参数读数（字典）。只在两边都存在
                      且为数值时比较；读不到按 fail-closed 判「缺读数」。
        config: ``load_thresholds_config()`` 的结果；None 时用内置默认表。

    Returns:
        {"degraded", "reason", "config_source", "results":[{key,tier,
         threshold_source,mode,before,after,abs_delta,rel_delta,absolute_limit,
         relative_limit,triggered_by,triggered_first,passed,report_only,
         never_rollback,detail}]}。passed=True 表示「该项不构成回滚理由」。
    """
    before = before if isinstance(before, Mapping) else {}
    after = after if isinstance(after, Mapping) else {}
    cfg = config if isinstance(config, Mapping) else DEFAULT_THRESHOLDS_CONFIG
    source = str(cfg.get("_config_source") or ("default" if cfg is DEFAULT_THRESHOLDS_CONFIG else "configured"))

    results: List[Dict[str, Any]] = []
    keys = sorted({str(k) for k in before} | {str(k) for k in after})
    for key in keys:
        tier_name, tier, threshold_source, no_rollback = _classify_param(key, cfg)
        b = _trust_number(before.get(key)) if key in before else None
        a = _trust_number(after.get(key)) if key in after else None
        abs_delta = abs(a - b) if (b is not None and a is not None) else None
        denom = max(abs(b), 1e-12) if b is not None else 1e-12
        rel_delta = (abs_delta / denom) if abs_delta is not None else None
        mode = str((tier or {}).get("mode") or "relative")

        def _limit(name: str) -> Optional[float]:
            raw = (tier or {}).get(name)
            return _trust_number(raw)

        absolute_limit = _limit("absolute")
        relative_limit = _limit("relative")
        if relative_limit is None and tier_name == "default":
            relative_limit = _trust_number((cfg.get("default") or {}).get("relative"))
        if relative_limit is None:
            relative_limit = DEFAULT_MAX_DEGRADATION_REL

        triggered: List[str] = []
        if abs_delta is None or rel_delta is None:
            triggered.append("missing_readback")
        else:
            if mode in ("abs_then_rel", "rel_then_abs", "absolute", "both") and absolute_limit is not None:
                if abs_delta > absolute_limit:
                    triggered.append("absolute")
            if mode != "absolute" and rel_delta > relative_limit:
                triggered.append("relative")
        # 触发顺序：abs_then_rel 先 abs；rel_then_abs 先 rel；其余按出现顺序。
        if mode == "rel_then_abs":
            order = {"relative": 0, "absolute": 1}
            triggered.sort(key=lambda x: order.get(x, 2))
        triggered_first = triggered[0] if triggered and triggered[0] != "missing_readback" else None

        if no_rollback:
            passed = True  # timing.* / discriminator.* 只报告，永不作为回滚理由
            detail = (
                f"{key}: {tier_name} 只报告/永不回滚"
                + (f"（abs={abs_delta:g}, rel={rel_delta:.1%}）" if rel_delta is not None else "（读数缺失）")
            )
        else:
            passed = not bool(triggered)
            detail = (
                f"{key}: tier={tier_name} source={threshold_source} mode={mode}"
                + (f" abs={abs_delta:g}/{absolute_limit:g}" if absolute_limit is not None else "")
                + (f" rel={rel_delta:.1%}/{relative_limit:.1%}" if rel_delta is not None else " 读数缺失")
                + ("；命中=" + ",".join(triggered) if triggered else "；未超阈值")
            )

        results.append({
            "key": key,
            "tier": tier_name,
            "threshold_source": threshold_source,
            "mode": mode,
            "before": b,
            "after": a,
            "abs_delta": abs_delta,
            "rel_delta": rel_delta,
            "absolute_limit": absolute_limit,
            "relative_limit": relative_limit,
            "triggered_by": triggered,
            "triggered_first": triggered_first,
            "passed": passed,
            "report_only": tier_name in ("report_only", "never_rollback"),
            "never_rollback": tier_name == "never_rollback",
            "detail": detail,
        })

    failed = [r for r in results if not r["passed"]]
    degraded = bool(failed)
    return {
        "degraded": degraded,
        "reason": (
            "parameter_thresholds_ok" if not degraded else "parameter_thresholds_degraded: " + "; ".join(
                r["detail"] for r in failed
            )
        ),
        "config_source": source,
        "results": results,
    }


# ---------------------------------------------------------------------------
# A3 主判定
# ---------------------------------------------------------------------------

def evaluate_post_write(
    metrics_before: Optional[Mapping[str, Any]] = None,
    metrics_after: Optional[Mapping[str, Any]] = None,
    thresholds: Optional[Mapping[str, Any]] = None,
    trust: Optional[Mapping[str, Any]] = None,
    max_degradation_rel: float = DEFAULT_MAX_DEGRADATION_REL,
    tracked_metrics: Iterable[str] = TRACKED_METRICS,
    param_before: Optional[Mapping[str, Any]] = None,
    param_after: Optional[Mapping[str, Any]] = None,
    thresholds_config: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """写后指标是否变坏（纯判定）。

    Args:
        metrics_before: 写前指标（只读摘要，允许缺字段）。
        metrics_after: 写后轻量核验读数；None/空/非数值一律视为「读数缺失」→ 变坏。
        thresholds: 策略下限，如 {"r2_min":0.9,"contrast_min":0.7,"t1_min_us":50}；
                    键名与 writeback_policy.json 的 criteria 一致。
        trust: A2 ``evaluate_trust`` 的输出；trusted=False 或缺失 → 变坏。
        max_degradation_rel: 相对写前允许的最大恶化比例（0.20 = 最多恶化 20%）。
        tracked_metrics: 参与判定的指标名（默认 r2/contrast/t1_us）。
        param_before/param_after: 可选，写入参数的写前/写后读数（调用方同请求带入）。
                                  仅当两者均为 dict 时才启用分档阈值判定。
        thresholds_config: 可选，``load_thresholds_config()`` 的结果；None 用内置默认表。

    Returns:
        {"degraded", "reason", "checks":[{name,passed,detail}], "readings": {...},
         "thresholds": {...}, "max_degradation_rel": float, "parameter_thresholds": {...},
         "threshold_source": str, "threshold_sources": {key: source}}
         其中 checks.passed=True 表示「该项没变坏」。
    """
    before = metrics_before if isinstance(metrics_before, Mapping) else {}
    after = metrics_after if isinstance(metrics_after, Mapping) else {}
    thresholds = thresholds if isinstance(thresholds, Mapping) else {}
    tracked: List[str] = [str(m) for m in tracked_metrics]

    checks: List[Dict[str, Any]] = []
    readings: Dict[str, Dict[str, Any]] = {}

    def _add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    # 1) A2 交叉信任：证据不可信 → 不许把「没变坏」当成结论。
    trusted = bool(trust.get("trusted")) if isinstance(trust, Mapping) else False
    _add(
        "a2_trust",
        trusted,
        f"trust.trusted={trusted}; reason={trust.get('reason') if isinstance(trust, Mapping) else '<missing>'}",
    )

    # 2~4) 逐指标：写后读数 → 策略下限 → 相对写前恶化。
    missing: List[str] = []
    for name in tracked:
        b = _trust_metric(before, name)
        a = _trust_metric(after, name)
        readings[name] = {"before": b, "after": a}

        # 下限键名：r2_min / contrast_min / t1_min_us / t1_us_min（策略文件兼容）。
        floor_keys = {
            "contrast": ("contrast_min",),
            "t1_us": ("t1_min_us", "t1_us_min"),
        }.get(name, (f"{name}_min",))
        floor = None
        for key in floor_keys:
            if key in thresholds:
                try:
                    floor = float(thresholds[key])
                    break
                except (TypeError, ValueError):
                    continue

        if a is None:
            missing.append(name)
            _add(f"readback:{name}", False, "写后读数缺失/非数值（fail-closed）")
            continue
        _add(f"readback:{name}", True, f"{name}_after={a:g}")

        if floor is not None and a < floor:
            _add(f"policy_floor:{name}", False, f"{name}_after={a:g} < min={floor:g}")
        else:
            _add(f"policy_floor:{name}", True,
                 f"{name}_after={a:g} >= min={floor:g}" if floor is not None
                 else f"{name}: 无策略下限")

        if b is None:
            # 写前指标缺失：无法证明「变好」，但不算恶化证据；A2 trust 已兜底。
            _add(f"relative:{name}", True, f"{name}_before 缺失，跳过相对比较")
            continue
        denom = max(abs(b), 1e-12)
        rel_worse = (b - a) / denom  # >0 表示变差
        if rel_worse > max_degradation_rel:
            _add(f"relative:{name}", False,
                 f"{name} {b:g}->{a:g} 恶化 {rel_worse:.1%} > {max_degradation_rel:.1%}")
        else:
            _add(f"relative:{name}", True,
                 f"{name} {b:g}->{a:g} 变化 {rel_worse:+.1%}（阈值 {max_degradation_rel:.1%}）")

    if missing:
        _add("readback_complete", False, "缺失写后读数: " + ",".join(missing))
    else:
        _add("readback_complete", True, "全部关键指标读数齐全")

    # 5) 写入参数按类型分档阈值（可选：调用方在同请求里带 param_before/param_after）。
    param_report: Dict[str, Any] = {
        "degraded": False, "reason": "parameter_thresholds_skipped",
        "config_source": "n/a", "results": [],
    }
    if isinstance(param_before, Mapping) and isinstance(param_after, Mapping):
        param_report = evaluate_parameter_thresholds(param_before, param_after, thresholds_config)
        for r in param_report["results"]:
            _add(f"param:{r['key']}", r["passed"], r["detail"])

    threshold_sources = {r["key"]: r["threshold_source"] for r in param_report["results"]}
    if not threshold_sources:
        aggregate_source = "n/a"
    elif "default" in threshold_sources.values():
        aggregate_source = "default"
    else:
        aggregate_source = "tier"

    failed = [c for c in checks if not c["passed"]]
    degraded = bool(failed)
    reason = ("post_write_ok" if not degraded else "post_write_degraded: " + "; ".join(
        f"{c['name']}({c['detail']})" for c in failed
    ))
    return {
        "degraded": degraded,
        "reason": reason,
        "checks": checks,
        "readings": readings,
        "thresholds": dict(thresholds),
        "max_degradation_rel": float(max_degradation_rel),
        "parameter_thresholds": param_report,
        "threshold_source": aggregate_source,
        "threshold_sources": threshold_sources,
    }
