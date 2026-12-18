"""生成侧分析节点登记表：实验 fn → 分析产物指标 + lab_criteria.json 真源阈值。

QWF 文本里 ``analyze <dataset> as <name>``（canonical 是 ``read ... { mode fit }``）
编译成 ``analyze`` 节点，由部署侧 workflow_service 的 analyze 执行器接管
（``server/services/workflow_service/server.py`` 的 analysis/analyze 分支）：
它按上游实验的 ``experiment_type`` 选拟合器，把 fit 指标写进节点 ``metrics``。
四个生成侧入口（measurement_loop / real_tuneup_runner / demo_scenario / qwf_gen）
里前两个以前只发 measure+say，运行记录 metrics 恒 null；本模块让它们按同一份
登记表补上分析节点，口径只有一处，不各写各的。

阈值不写在分析节点里，而在紧随其后的 ``assert``（宿主的 quality_gate）里——
DSL 的 assert 阈值本身只是字面量（``workflow_service/server.py`` 的
``_exec_quality_gate``），所以本模块在**生成时**从 ``config/lab_criteria.json``
取一份快照拼进 DSL 文本，避免与判据真源漂移。

只登记「有分析 kind 且判据真源里有对应条目」的实验。名单外的**故意不生成**
分析节点：

* 没有分析 kind（``sq.pidf`` / ``sq.set_pi`` / ``sq.allxy`` / ``sq.pulse_shape`` /
  全部 ``cz.*``）：拟合器会报未知 kind，节点失败后下游全部 SKIPPED；
* 有分析 kind 但判据真源没有对应指标（``sq.spectroscopy`` 给 f10/fwhm、
  ``sq.s21`` 给 f10/fwhm、``sq.piamp`` 给 pi_amplitude、``sq.t2_echo`` 给
  t2_echo_us、``sq.s21_zpa2d`` 是二维数据）：拿不到阈值，宁可不加也不猜默认值；
* ``sq.drag_calibrate``：判据 ``drag_delta.max_abs`` 的口径是「alpha 与最优 alpha
  的偏差绝对值」，而 ``_fit_drag`` 产出的是抛物线顶点的 alpha 本身——同名不同义，
  直接比会把达标数据判失败，所以本轮**只补分析节点、不加 quality_gate**。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

#: 实验 fn（不带调用括号）→ 分析产物与判据档位。
#:
#: ``field``：analysis_service 拟合结果里的指标键（会被 analyze 执行器写进
#: ``metrics``）；``metric`` + ``level``：``lab_criteria.json`` 里的指标名与
#: 阈值档（``resolve_threshold()`` 取到的就是生成时快照）；``operator``：assert
#: 用的比较符。``metric`` 为 None 表示只记录指标、不做判据（见模块 docstring）。
ANALYSIS_SPECS: Dict[str, Dict[str, Any]] = {
    "sq.iqraw": {
        "field": "contrast",
        "unit": "",
        "metric": "contrast",
        "level": "unusable",          # 0.2：不可用下限
        "operator": ">=",
    },
    "sq.t1": {
        "field": "t1_us",
        "unit": " us",
        "metric": "t1",
        "level": "min_us",            # 20.0 us
        "operator": ">=",
    },
    "sq.ramsey_df": {
        "field": "t2_star_us",
        "unit": " us",
        "metric": "t2_star",
        "level": "min_us",            # 1.0 us
        "operator": ">=",
    },
    "sq.ramsey_t2": {
        "field": "t2_star_us",
        "unit": " us",
        "metric": "t2_star",
        "level": "min_us",
        "operator": ">=",
    },
    "sq.ramsey": {
        "field": "t2_star_us",
        "unit": " us",
        "metric": "t2_star",
        "level": "min_us",
        "operator": ">=",
    },
    "sq.xeb": {
        "field": "xeb_gate_fidelity",
        "unit": "",
        "metric": "xeb",
        "level": "min_gate_fidelity",  # 0.99
        "operator": ">=",
    },
    "sq.drag_calibrate": {
        "field": "drag_delta",
        "unit": "",
        "metric": None,               # 判据是残差口径，拟合顶点不能直接比
        "level": None,
        "operator": None,
    },
}

#: 有分析 kind、但判据真源没有对应指标，因此**故意跳过**分析节点的实验。
#: 生成侧在日志里点名，省得以后有人以为漏了。
SKIPPED_ANALYSIS_FNS = {
    "sq.spectroscopy": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.spectroscopy_iq": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.spectroscopy_auto": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.pulsed_spec": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.s21": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.s21_dis": "拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目",
    "sq.piamp": "拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目",
    "sq.time_rabi": "拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目",
    "sq.rabi": "拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目",
    "sq.t2_echo": "拟合产物是 t2_echo_us，lab_criteria.json 没有对应指标条目",
    "sq.spinecho_t2": "拟合产物是 t2_echo_us，lab_criteria.json 没有对应指标条目",
    "sq.s21_zpa2d": "二维扫描，analysis_service 没有对应拟合器",
}


def bare_fn(fn: Any) -> str:
    """``sq.t1(delay=1)`` → ``sq.t1``；``cz.dcz`` 原样返回。"""
    text = str(fn or "").strip()
    if "(" in text:
        text = text.split("(", 1)[0]
    return text.strip()


def _fmt_number(value: float) -> str:
    """阈值写成 DSL 数值字面量：0.2 → "0.2"，20.0 → "20.0"。"""
    return repr(float(value))


def analysis_plan(fn: Any) -> Dict[str, Any]:
    """某实验该不该带分析节点；带的话阈值快照是多少。

    返回字典（不抛异常）：

    * ``supported``：False 表示不生成分析节点；
    * ``reason``：跳过原因（``no_analysis_kind`` / ``no_criteria_entry`` /
      ``criteria_error``），供调用方打印日志；
    * ``field`` / ``unit`` / ``gated`` / ``operator`` / ``threshold`` /
      ``criteria_ref``：生成 DSL 与结论文字要用的东西。
    """
    name = bare_fn(fn)
    out: Dict[str, Any] = {
        "fn": name,
        "supported": False,
        "field": None,
        "unit": "",
        "gated": False,
        "operator": None,
        "threshold": None,
        "criteria_ref": None,
        "reason": "no_analysis_kind",
        "detail": "",
    }
    spec = ANALYSIS_SPECS.get(name)
    if spec is None:
        if name in SKIPPED_ANALYSIS_FNS:
            out["reason"] = "no_criteria_entry"
        out["detail"] = SKIPPED_ANALYSIS_FNS.get(
            name, "该实验没有对应的分析 kind，不生成分析节点")
        return out

    out.update(supported=True, field=spec["field"], unit=spec.get("unit", ""),
               gated=False, reason="", detail="")
    metric: Optional[str] = spec.get("metric")
    if not metric:
        out["detail"] = "判据口径与拟合产物不同名同义，只记录指标、不加 quality_gate"
        return out

    # 阈值一律来自判据真源（生成时快照），不在本模块或调用方写死数值。
    from .metrics import resolve_threshold

    resolved = resolve_threshold(metric, str(spec["level"]))
    if resolved.get("value") is None:
        out.update(
            supported=False,
            reason="criteria_error",
            detail=str(resolved.get("error") or "lab_criteria.json 取不到阈值"),
        )
        return out
    out.update(
        gated=True,
        operator=spec["operator"],
        threshold=float(resolved["value"]),
        criteria_ref=str(resolved.get("ref") or ""),
    )
    return out


def analysis_block(
    measure_alias: str,
    plan: Dict[str, Any],
    *,
    analysis_alias: str = "a1",
    gate_alias: str = "g1",
    indent: str = "  ",
) -> str:
    """生成分析节点（+可选判据）的 DSL 文本块；``plan`` 不支持时返回空串。

    ``analyze`` 是文本前端对 ``read ... { mode fit }`` 的规范写法
    （``vendor/OpenQWF/qwf/textdsl/parser.py``）；这里显式写 ``command``，
    让分析节点声明"要拟合"，实际模型由 analysis_service 按 kind 决定。
    """
    if not plan.get("supported"):
        return ""
    lines = [
        f'{indent}analyze {measure_alias} as {analysis_alias} '
        '{ command "qter.fitData(do_plot=False)" }'
    ]
    if plan.get("gated"):
        lines.append(
            f"{indent}assert {analysis_alias}.{plan['field']} {plan['operator']} "
            f"{_fmt_number(plan['threshold'])} else continue as {gate_alias}"
        )
    return "\n".join(lines)


def metric_summary(plan: Dict[str, Any], *, analysis_alias: str = "a1") -> str:
    """结论文字里引用本次分析指标的那一段（key=value + 判据出处）。"""
    if not plan.get("supported") or not plan.get("field"):
        return ""
    ref = f"${{{analysis_alias}.{plan['field']}}}"
    text = f"{plan['field']}={ref}{plan.get('unit') or ''}"
    if plan.get("gated"):
        text += (
            f"（判据 {plan['field']} {plan['operator']} {_fmt_number(plan['threshold'])}"
            f"，来自 lab_criteria.json {plan['criteria_ref']}）"
        )
    else:
        text += "（只记录，无同义判据）"
    return text
