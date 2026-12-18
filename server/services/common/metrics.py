"""指标判定的唯一入口（QMClaw Architecture Roadmap §2.5 Metric Registry）。

设计原则：
* **阈值不在本模块写死** —— 全部来自 `config/lab_criteria.json`（指标唯一真源）。
* 本模块只做三件事：取阈值 → 判 verdict → 给下一步建议。
* 纯函数、无 IO 副作用（除了读 json），可离线单测。

用法：
    from services.common.metrics import evaluate, evaluate_contrast
    evaluate("contrast", 0.765)
    evaluate_contrast(0.28)          # -> {"verdict": "weak_but_usable", ...}
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_ROOT = os.path.dirname(os.path.dirname(_HERE))  # .../server
DEFAULT_CRITERIA_PATH = os.path.join(SERVER_ROOT, "config", "lab_criteria.json")

_CACHE: Dict[str, Dict[str, Any]] = {}


def load_criteria(path: Optional[str] = None) -> Dict[str, Any]:
    """读取 lab_criteria.json（带进程内缓存，path 不同则分开缓存）。"""
    target = os.path.abspath(path or DEFAULT_CRITERIA_PATH)
    cached = _CACHE.get(target)
    if cached is None:
        with open(target, "r", encoding="utf-8") as fh:
            cached = json.load(fh)
        _CACHE[target] = cached
    return cached


def metric_def(criteria: Dict[str, Any], name: str) -> Dict[str, Any]:
    metrics = criteria.get("metrics") or {}
    if name not in metrics:
        raise KeyError(
            "未知指标 %r；可用指标：%s" % (name, ", ".join(sorted(metrics.keys())))
        )
    return metrics[name]


def _result(
    metric: str,
    value: Any,
    verdict: str,
    thresholds: Dict[str, Any],
    ok: bool,
    next_step: str,
    criteria: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "metric": metric,
        "value": value,
        "verdict": verdict,
        "ok": bool(ok),
        "thresholds": thresholds,
        "next_step": next_step,
        "criteria_version": criteria.get("version"),
    }


def contrast_from_p1(p1_i: float, p1_x: float) -> float:
    """contrast = |P(1|prep X) - P(1|prep I)|（lab_criteria.metrics.contrast.definition）。"""
    return abs(float(p1_x) - float(p1_i))


def evaluate_contrast(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "contrast")
    th = d.get("thresholds") or {}
    v = float(value)
    unusable = float(th.get("unusable", 0.2))
    weak = float(th.get("weak_but_usable", 0.4))
    good = float(th.get("good", 0.7))
    semantics = d.get("threshold_semantics") or {}
    if v < unusable:
        verdict, ok, nxt = "unusable", False, semantics.get("unusable", "")
    elif v < weak:
        verdict, ok, nxt = "weak_but_usable", True, semantics.get("weak_but_usable", "")
    else:
        verdict, ok, nxt = "good", True, semantics.get("good", "")
    return _result("contrast", v, verdict, th, ok, nxt, criteria)


def evaluate_snr_readout(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """读出 SNR（sep/sigma）单列判据 —— 与 contrast **分开**判定，不参与 contrast 判级。

    口径与阈值全部来自 ``lab_criteria.json`` 的 ``metrics.snr_readout``（唯一真源），
    本函数不写死任何数值。分界依据见该条目的 ``calibration_basis``。
    """
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "snr_readout")
    th = d.get("thresholds") or {}
    v = float(value)
    unusable = float(th.get("unusable", 1.0))
    good = float(th.get("good", 2.0))
    semantics = d.get("threshold_semantics") or {}
    if v < unusable:
        verdict, ok, nxt = "unusable", False, semantics.get("unusable", "")
    elif v < good:
        verdict, ok, nxt = "weak_but_usable", True, semantics.get("weak_but_usable", "")
    else:
        verdict, ok, nxt = "good", True, semantics.get("good", "")
    return _result("snr_readout", v, verdict, th, ok, nxt, criteria)


def evaluate_dmu_sig(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "dmu_sig")
    th = d.get("thresholds") or {}
    v = float(value)
    alive = float(th.get("alive", 1.5))
    ambiguous = float(th.get("ambiguous", 0.5))
    if v >= alive:
        verdict, ok, nxt = "alive", True, "无监督判据通过；用 contrast 复核"
    elif v >= ambiguous:
        verdict, ok, nxt = "ambiguous", False, "接近门槛，建议延长采样或加驱动"
    else:
        verdict, ok, nxt = "no_response", False, "疑似无可见跃迁：先用 /qubit/probe_transition 扫频"
    return _result("dmu_sig", v, verdict, th, ok, nxt, criteria)


def evaluate_t1(value_us: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "t1")
    th = d.get("thresholds") or {}
    v = float(value_us)
    min_us = float(th.get("min_us", 20.0))
    ok = v >= min_us
    verdict = "good" if ok else "too_short"
    nxt = "" if ok else "T1 偏短：检查读出误判与 π 脉冲幅度"
    return _result("t1", v, verdict, th, ok, nxt, criteria)


def evaluate_t2_star(value_us: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "t2_star")
    th = d.get("thresholds") or {}
    v = float(value_us)
    min_us = float(th.get("min_us", 1.0))
    ok = v >= min_us
    verdict = "good" if ok else "too_short"
    nxt = "" if ok else "T2* 偏短：检查 detuning 与脉冲带宽"
    return _result("t2_star", v, verdict, th, ok, nxt, criteria)


def evaluate_xeb(
    p: Optional[float] = None,
    gate_fidelity: Optional[float] = None,
    criteria: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "xeb")
    th = d.get("thresholds") or {}
    min_p = float(th.get("min_p", 0.99))
    min_gf = float(th.get("min_gate_fidelity", 0.99))
    problems = []
    if p is not None and float(p) < min_p:
        problems.append("p=%.4f < %.4f" % (float(p), min_p))
    if gate_fidelity is not None and float(gate_fidelity) < min_gf:
        problems.append("gate_fidelity=%.4f < %.4f" % (float(gate_fidelity), min_gf))
    ok = not problems
    verdict = "good" if ok else "poor"
    nxt = "" if ok else "门保真度不足：" + "；".join(problems)
    return _result("xeb", {"p": p, "gate_fidelity": gate_fidelity}, verdict, th, ok, nxt, criteria)


# ── pair scope（双比特 CZ）判据：cphase / cz_leakage / cz_gate_fidelity ────────
# 设计稿 §8.4：三条判据与单比特判据放在同一份 lab_criteria.json，由同一套程序判定；
# 但口径各自独立（尤其 cz_gate_fidelity 与单比特 xeb.gate_fidelity 不是一回事）。


def evaluate_cphase(value_rad: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """条件相位与 π 的偏差是否在容差内（pair scope 用）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cphase")
    th = d.get("thresholds") or {}
    v = float(value_rad)
    target = float(th.get("target", 3.14159))
    tol = float(th.get("tolerance_rad", 0.05))
    resid = abs(v - target)
    ok = resid <= tol
    verdict = "locked" if ok else "off_target"
    nxt = "" if ok else "相位偏离 π 超过 %.3f rad：回到幅度×时长交替迭代（自环 phase_locked--self--alt）" % tol
    out = _result("cphase", v, verdict, th, ok, nxt, criteria)
    out["residual_rad"] = round(resid, 6)
    out["target"] = target
    out["tolerance_rad"] = tol
    return out


def frame_tolerance_rad(criteria: Optional[Dict[str, Any]] = None) -> float:
    """动力学相位残差的容差口径（rad）。

    frame 与 cphase **共用同一容差**（pair scope 的口径约定）。
    读取顺序：``metrics.cphase.thresholds.tolerance_rad``（现行写法）→
    ``metrics.cphase.tolerance_rad``（旧写法）→ 0.05 兜底。
    """
    criteria = criteria or load_criteria()
    cphase = ((criteria.get("metrics") or {}).get("cphase") or {})
    raw = (cphase.get("thresholds") or {}).get("tolerance_rad")
    if raw is None:
        raw = cphase.get("tolerance_rad")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.05


def evaluate_frame_residual(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """补偿后的动力学相位残差是否达标（pair scope）。

    残差是「相对 0 的偏移」，不是「离 π 多远」：``|残差| <= tolerance_rad`` 才算已补偿。
    返回字段与 legacy 判定逐字一致（``ok`` / ``verdict`` / ``residual_rad`` / ``tolerance_rad``），
    保证声明式引擎与 legacy 的 metrics 输出可逐条比对。
    """
    criteria = criteria or load_criteria()
    v = float(value)
    tol = frame_tolerance_rad(criteria)
    ok = abs(v) <= tol
    return {
        "ok": ok,
        "verdict": "corrected" if ok else "uncorrected",
        "residual_rad": abs(v),
        "tolerance_rad": tol,
    }


def evaluate_cz_leakage(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """漏到 |2> 能级的占比是否在上界内（上界越小越好）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cz_leakage")
    th = d.get("thresholds") or {}
    v = float(value)
    max_leakage = float(th.get("max_leakage", 0.01))
    ok = v <= max_leakage
    verdict = "bounded" if ok else "too_leaky"
    nxt = "" if ok else "泄漏 %.4f 超上界 %.4f：重选低泄漏工作点（回退边 leakage_bounded -> cz_point_found）" % (
        v,
        max_leakage,
    )
    return _result("cz_leakage", v, verdict, th, ok, nxt, criteria)


def evaluate_cz_gate_fidelity(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """CZ 门保真度是否达下界（与单比特 xeb.gate_fidelity 是两个口径）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cz_gate_fidelity")
    th = d.get("thresholds") or {}
    v = float(value)
    min_fidelity = float(th.get("min_fidelity", 0.98))
    ok = v >= min_fidelity
    verdict = "verified" if ok else "degraded"
    nxt = "" if ok else "CZ 门保真度 %.4f 低于 %.4f：退回相位标定（回退边 gate_verified -> phase_locked）" % (
        v,
        min_fidelity,
    )
    return _result("cz_gate_fidelity", v, verdict, th, ok, nxt, criteria)


def evaluate_bell_fidelity(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Bell 态保真度是否达下界（pair scope：|Φ+⟩ 的 P00+P11）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "bell_fidelity")
    th = d.get("thresholds") or {}
    v = float(value)
    min_fidelity = float(th.get("min_fidelity", 0.80))
    ok = v >= min_fidelity
    verdict = "verified" if ok else "degraded"
    nxt = "" if ok else "Bell 保真度 %.4f 低于 %.4f：先修两比特制备（回到 pair_calibrated）" % (
        v,
        min_fidelity,
    )
    return _result("bell_fidelity", v, verdict, th, ok, nxt, criteria)


def evaluate_cz_fidelity(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """CZ 门保真度（裸口径，未扣 reference）是否达下界。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cz_fidelity")
    th = d.get("thresholds") or {}
    v = float(value)
    min_fidelity = float(th.get("min_fidelity", 0.90))
    ok = v >= min_fidelity
    verdict = "verified" if ok else "degraded"
    nxt = "" if ok else "CZ 保真度 %.4f 低于 %.4f：退回相位标定" % (v, min_fidelity)
    return _result("cz_fidelity", v, verdict, th, ok, nxt, criteria)


def evaluate_cz_parity(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """两比特 parity（理想 ±1，取绝对值）是否在下界之上。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cz_parity")
    th = d.get("thresholds") or {}
    v = abs(float(value))
    parity_min = float(th.get("parity_min", 0.50))
    ok = v >= parity_min
    verdict = "correlated" if ok else "uncorrelated"
    nxt = "" if ok else "parity %.4f 低于 %.4f：两比特门没建立关联，回到工作点重选" % (v, parity_min)
    return _result("cz_parity", v, verdict, th, ok, nxt, criteria)


def evaluate_cz_refsub(
    pauli_error: Optional[float] = None,
    gate_fidelity: Optional[float] = None,
    criteria: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """CZ 同轮 reference 扣减口径：e_CZ = (e_cycle - e_ref) / (1 - e_ref)。

    value 可以是标量（当作 pauli_error），也可以是 {"pauli_error":..., "gate_fidelity":...}。
    """
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "cz_refsub")
    th = d.get("thresholds") or {}
    max_e = float(th.get("max_pauli_error_refsub", 0.025))
    target_f = float(th.get("target_gate_fidelity", 0.98))
    problems = []
    if pauli_error is not None and float(pauli_error) > max_e:
        problems.append("e_CZ=%.4f > %.4f" % (float(pauli_error), max_e))
    if gate_fidelity is not None and float(gate_fidelity) < target_f:
        problems.append("F_avg=%.4f < %.4f" % (float(gate_fidelity), target_f))
    ok = not problems
    verdict = "good" if ok else "poor"
    nxt = "" if ok else "CZ 扣减口径不达标：" + "；".join(problems)
    out = _result(
        "cz_refsub",
        {"pauli_error": pauli_error, "gate_fidelity": gate_fidelity},
        verdict, th, ok, nxt, criteria,
    )
    return out


def evaluate_drag_delta(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """DRAG 系数偏差是否在容差内（pulse scope 的第一级判据）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "drag_delta")
    th = d.get("thresholds") or {}
    v = abs(float(value))
    max_abs = float(th.get("max_abs", 0.05))
    ok = v <= max_abs
    verdict = "tuned" if ok else "off_target"
    nxt = "" if ok else "DRAG 偏差 %.4f 超过 %.4f：重标 alpha（自环 drag_tuned--self--drag）" % (v, max_abs)
    return _result("drag_delta", v, verdict, th, ok, nxt, criteria)


def evaluate_single_qubit_fidelity(value: float, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """单比特门保真度是否达下界（pulse scope 的第二级判据）。"""
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "single_qubit_fidelity")
    th = d.get("thresholds") or {}
    v = float(value)
    min_fidelity = float(th.get("min_fidelity", 0.999))
    ok = v >= min_fidelity
    verdict = "verified" if ok else "degraded"
    nxt = "" if ok else "单比特保真度 %.4f 低于 %.4f：回到 DRAG 重标（回退 drag_tuned）" % (v, min_fidelity)
    return _result("single_qubit_fidelity", v, verdict, th, ok, nxt, criteria)


def evaluate_s21_dip(value: Any, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """读出腔 S21 谷判据：谷够深（<= min_depth_db）且频偏不超（<= max_offset_from_fread_mhz）。

    value 可以是标量（当作 depth_db），也可以是 dict：
    ``{"depth_db":..., "offset_from_fread_mhz":...}``，或分析服务的原始键
    ``{"amp_amp0_min":..., "fread_meas_amp0":..., "fread_ref":...}``（此时按 argmin 幅度当深度、
    测量频率与参考频率之差当频偏）。阈值全部来自 lab_criteria.json，本模块不写死。
    """
    criteria = criteria or load_criteria()
    d = metric_def(criteria, "s21_dip")
    th = d.get("thresholds") or {}
    min_depth = float(th.get("min_depth_db", -20.0))
    max_offset = float(th.get("max_offset_from_fread_mhz", 5.0))

    def _f(v: Any) -> Optional[float]:
        if v is None or isinstance(v, bool):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    depth_db: Optional[float] = None
    offset: Optional[float] = None
    if isinstance(value, dict):
        depth_db = _f(value.get("depth_db", value.get("depth", value.get("amp_amp0_min", value.get("amp_min")))))
        offset = _f(value.get("offset_from_fread_mhz", value.get("offset_mhz", value.get("offset"))))
        if offset is None and value.get("fread_ref") is not None:
            measured = _f(value.get("fread_meas_amp0", value.get("fread_meas")))
            ref = _f(value.get("fread_ref"))
            if measured is not None and ref is not None:
                offset = abs(measured - ref)
    else:
        depth_db = _f(value)

    problems: List[str] = []
    if depth_db is None:
        problems.append("缺 dip 深度 depth_db")
    elif depth_db > min_depth:
        problems.append("dip 深度 %.2f dB 不够（需 <= %.2f dB）" % (depth_db, min_depth))
    if offset is not None and offset > max_offset:
        problems.append("读出腔频偏 %.2f MHz 超过 %.2f MHz" % (offset, max_offset))
    ok = not problems
    verdict = "good" if ok else "poor"
    nxt = "" if ok else "S21 谷判据不达标：" + "；".join(problems)
    return _result(
        "s21_dip",
        {"depth_db": depth_db, "offset_from_fread_mhz": offset},
        verdict, th, ok, nxt, criteria,
    )


def evaluate_curve_points(
    metric: str, value: Any, criteria: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """曲线类证据（zpa_curve / t1_by_zpa）的有效点数是否够。value 可为数字或 {"points": n}。"""
    criteria = criteria or load_criteria()
    name = str(metric).strip()
    d = metric_def(criteria, name)
    th = d.get("thresholds") or {}
    if isinstance(value, dict):
        raw = value.get("points", value.get("n"))
        if raw is None:
            raw = value.get("value")
    else:
        raw = value
    v = float(raw)
    min_points = float(th.get("min_points", 5))
    ok = v >= min_points
    verdict = "mapped" if ok else "insufficient"
    nxt = "" if ok else "%s 只有 %d 个有效点（需 >= %d）：补测（自环重扫）" % (name, int(v), int(min_points))
    return _result(name, v, verdict, th, ok, nxt, criteria)


def evaluate(metric: str, value: Any, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """按指标名分发。value 语义：标量（contrast/dmu_sig/t1/t2_star）或 xeb 的 dict。"""
    criteria = criteria or load_criteria()
    name = str(metric).strip()
    if name == "contrast":
        return evaluate_contrast(value, criteria)
    if name == "dmu_sig":
        return evaluate_dmu_sig(value, criteria)
    if name in ("snr_readout", "readout_snr"):
        return evaluate_snr_readout(value, criteria)
    if name == "t1":
        return evaluate_t1(value, criteria)
    if name == "t2_star":
        return evaluate_t2_star(value, criteria)
    if name == "xeb":
        if isinstance(value, dict):
            return evaluate_xeb(value.get("p"), value.get("gate_fidelity"), criteria)
        return evaluate_xeb(value, None, criteria)
    if name == "cphase":
        return evaluate_cphase(value, criteria)
    if name in ("frame_residual", "frame_residual_rad"):
        # frame 残差没有独立的判据条目：容差借 cphase 的（见 frame_tolerance_rad）
        return evaluate_frame_residual(value, criteria)
    if name == "cz_leakage":
        return evaluate_cz_leakage(value, criteria)
    if name == "cz_gate_fidelity":
        return evaluate_cz_gate_fidelity(value, criteria)
    if name == "bell_fidelity":
        return evaluate_bell_fidelity(value, criteria)
    if name == "cz_fidelity":
        return evaluate_cz_fidelity(value, criteria)
    if name == "cz_parity":
        return evaluate_cz_parity(value, criteria)
    if name == "cz_refsub":
        if isinstance(value, dict):
            return evaluate_cz_refsub(value.get("pauli_error"), value.get("gate_fidelity"), criteria)
        return evaluate_cz_refsub(value, None, criteria)
    # 宿主 qiskit CZ 模拟产出的原始指标名 → 上面的判据名
    if name in ("cz_gate_fidelity_avg", "cz_fidelity_refsub"):
        return evaluate_cz_gate_fidelity(value, criteria)
    if name == "cz_error_refsub":
        return evaluate_cz_refsub(value, None, criteria)
    if name in ("bell_parity", "cz_parity_ref", "cz_parity_refsub", "parity_z", "parity_x"):
        return evaluate_cz_parity(value, criteria)
    if name == "leakage":
        return evaluate_cz_leakage(value, criteria)
    if name == "drag_delta":
        return evaluate_drag_delta(value, criteria)
    if name == "single_qubit_fidelity":
        return evaluate_single_qubit_fidelity(value, criteria)
    if name in ("zpa_curve", "t1_by_zpa"):
        return evaluate_curve_points(name, value, criteria)
    if name == "s21_dip":
        return evaluate_s21_dip(value, criteria)
    raise KeyError("未知指标 %r；可用指标：%s" % (name, ", ".join(sorted((criteria.get("metrics") or {}).keys()))))


# ── 阈值档位解析（阶段 4：让 goal 判定引用 Metric Registry 而不是硬编码）────────
# 每个指标的"档位别名" → lab_criteria.json 里的 thresholds 键。
# 别名让调用方可以说 "min / target / good" 这种人话，registry 仍是唯一真源。
THRESHOLD_ALIASES: Dict[str, Dict[str, str]] = {
    "contrast": {
        "min": "unusable", "usable": "unusable", "unusable": "unusable",
        "weak": "weak_but_usable", "weak_but_usable": "weak_but_usable",
        "target": "good", "good": "good",
    },
    "dmu_sig": {
        "min": "ambiguous", "ambiguous": "ambiguous",
        "target": "alive", "alive": "alive",
    },
    "snr_readout": {
        "min": "unusable", "unusable": "unusable",
        "weak": "weak_but_usable", "weak_but_usable": "weak_but_usable",
        "target": "good", "good": "good",
    },
    "t1": {"min": "min_us", "min_us": "min_us"},
    "t2_star": {"min": "min_us", "min_us": "min_us"},
    "xeb": {
        "min": "min_p", "min_p": "min_p",
        "gate": "min_gate_fidelity", "min_gate_fidelity": "min_gate_fidelity",
    },
    "s21_dip": {
        "min": "min_depth_db", "min_depth_db": "min_depth_db",
        "offset": "max_offset_from_fread_mhz",
        "max_offset_from_fread_mhz": "max_offset_from_fread_mhz",
    },
    "cphase": {
        "target": "target", "tolerance": "tolerance_rad", "tolerance_rad": "tolerance_rad",
    },
    "cz_leakage": {"max": "max_leakage", "max_leakage": "max_leakage"},
    "cz_gate_fidelity": {"min": "min_fidelity", "min_fidelity": "min_fidelity"},
    "bell_fidelity": {"min": "min_fidelity", "min_fidelity": "min_fidelity"},
    "cz_fidelity": {"min": "min_fidelity", "min_fidelity": "min_fidelity"},
    "cz_parity": {"min": "parity_min", "parity_min": "parity_min"},
    "cz_refsub": {
        "max": "max_pauli_error_refsub", "max_pauli_error_refsub": "max_pauli_error_refsub",
        "target": "target_gate_fidelity", "target_gate_fidelity": "target_gate_fidelity",
    },
    "drag_delta": {"max": "max_abs", "max_abs": "max_abs", "min": "max_abs"},
    "single_qubit_fidelity": {"min": "min_fidelity", "min_fidelity": "min_fidelity"},
    "zpa_curve": {"min": "min_points", "min_points": "min_points"},
    "t1_by_zpa": {"min": "min_points", "min_points": "min_points"},
}

# 绑定里的指标名 → lab_criteria 里的指标名（goal.success.criteria 可省，用这个推）
CRITERIA_NAME_ALIASES: Dict[str, str] = {
    "contrast": "contrast",
    "dmu_sig": "dmu_sig",
    "snr": "dmu_sig",
    "snr_readout": "snr_readout",
    "readout_snr": "snr_readout",
    "t1": "t1",
    "t1_us": "t1",
    "t2": "t2_star",
    "t2_us": "t2_star",
    "t2_star": "t2_star",
    "xeb": "xeb",
    "xeb_p": "xeb",
    "p": "xeb",
    "gate_fidelity": "xeb",
    "s21_dip": "s21_dip",
    "depth_db": "s21_dip",
    "cphase": "cphase",
    "cz_leakage": "cz_leakage",
    "cz_gate_fidelity": "cz_gate_fidelity",
    # 两比特（pair scope）：宿主 qiskit 模拟产出的名字 → lab_criteria 里的指标名
    "bell_fidelity": "bell_fidelity",
    "bell_parity": "cz_parity",
    "parity_z": "cz_parity",
    "parity_x": "cz_parity",
    "cz_parity": "cz_parity",
    "cz_parity_ref": "cz_parity",
    "cz_parity_refsub": "cz_parity",
    "cz_fidelity": "cz_fidelity",
    "cz_fidelity_refsub": "cz_gate_fidelity",
    "cz_gate_fidelity_avg": "cz_gate_fidelity",
    "cz_refsub": "cz_refsub",
    "cz_error_refsub": "cz_refsub",
    "leakage": "cz_leakage",
    "drag_delta": "drag_delta",
    "alpha": "drag_delta",
    "single_qubit_fidelity": "single_qubit_fidelity",
    "one_qubit_fidelity": "single_qubit_fidelity",
    "zpa_curve": "zpa_curve",
    "zpa_points": "zpa_curve",
    "t1_by_zpa": "t1_by_zpa",
    "t1_zpa": "t1_by_zpa",
}


def metric_lookup_candidates(name: Any) -> List[str]:
    """给定一个请求的指标名，返回在上游结果里可能对应的原始键（按优先级）。

    工作流里写的是 registry 名（如 `cz_gate_fidelity`），但后端产出的可能是
    同义的原始名（如宿主 qiskit CZ 的 `cz_gate_fidelity_avg` / `cz_fidelity_refsub`）。
    """
    text = str(name or "").strip()
    if text.startswith("$"):
        text = text[1:]
    if "." in text:
        text = text.split(".", 1)[1]
    text = text.strip()
    canonical = criteria_metric_name(text)
    out: List[str] = []
    for key in (text, canonical):
        if key and key not in out:
            out.append(key)
    # 与 canonical 同组的其它原始名（按别名表反查）
    for alias, target in CRITERIA_NAME_ALIASES.items():
        if target == canonical and alias not in out:
            out.append(alias)
    return out


def criteria_metric_name(ref: Any) -> str:
    """`$c1.contrast` / `T1_us` → registry 里的指标名（`contrast` / `t1`）。"""
    text = str(ref or "").strip()
    if text.startswith("$"):
        text = text[1:]
    tail = text.split(".", 1)[1] if "." in text else text
    tail = tail.strip()
    if tail in CRITERIA_NAME_ALIASES:
        return CRITERIA_NAME_ALIASES[tail]
    # 大小写不敏感：`T1_us` / `t1_us` 都归到 `t1`
    return CRITERIA_NAME_ALIASES.get(tail.lower(), tail)


def available_levels(metric: str, criteria: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """某个指标在 registry 里有哪些档位（人可读）。"""
    criteria = criteria or load_criteria()
    name = str(metric or "").strip()
    metrics = criteria.get("metrics") or {}
    if name not in metrics:
        return {"metric": name, "levels": [], "error": "未知指标 %r" % name}
    thresholds = metrics[name].get("thresholds") or {}
    return {
        "metric": name,
        "levels": sorted(thresholds.keys()),
        "aliases": sorted(THRESHOLD_ALIASES.get(name, {}).keys()),
        "error": None,
    }


def resolve_threshold(
    metric: str,
    level: str = "min",
    criteria: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """按指标名 + 档位取出 registry 里的阈值。

    返回 {metric, level, threshold_key, value, ref, source, error}；
    取不到时 value=None 且 error 说明原因（不抛异常——goal 校验要的是诊断不是崩）。
    """
    criteria = criteria or load_criteria()
    name = str(metric or "").strip()
    out: Dict[str, Any] = {
        "metric": name,
        "level": str(level or "min"),
        "threshold_key": None,
        "value": None,
        "ref": None,
        "source": "lab_criteria.json",
        "error": None,
    }
    metrics = criteria.get("metrics") or {}
    if name not in metrics:
        out["error"] = "未知指标 %r；可用指标：%s" % (
            name, ", ".join(sorted(metrics.keys())))
        return out
    thresholds = metrics[name].get("thresholds") or {}
    key = THRESHOLD_ALIASES.get(name, {}).get(out["level"], out["level"])
    if key not in thresholds:
        out["error"] = "指标 %r 没有阈值档 %r（可用：%s）" % (
            name, key, ", ".join(sorted(thresholds.keys())))
        return out
    out["threshold_key"] = key
    out["value"] = thresholds[key]
    out["ref"] = "%s.%s" % (name, key)
    return out


def evaluate_all(
    evidence: Dict[str, Any], criteria: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """批量判定一批证据里的所有已知指标（缺项跳过）。"""
    criteria = criteria or load_criteria()
    out: Dict[str, Any] = {}
    for name, value in (evidence or {}).items():
        if value is None:
            continue
        try:
            out[name] = evaluate(name, value, criteria)
        except KeyError:
            continue
    return out
