# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
ANALYSIS_SPECS: Dict[str, Dict[str, Any]] = {'sq.iqraw': {'field': 'contrast', 'unit': '', 'metric': 'contrast', 'level': 'unusable', 'operator': '>='}, 'sq.t1': {'field': 't1_us', 'unit': ' us', 'metric': 't1', 'level': 'min_us', 'operator': '>='}, 'sq.ramsey_df': {'field': 't2_star_us', 'unit': ' us', 'metric': 't2_star', 'level': 'min_us', 'operator': '>='}, 'sq.ramsey_t2': {'field': 't2_star_us', 'unit': ' us', 'metric': 't2_star', 'level': 'min_us', 'operator': '>='}, 'sq.ramsey': {'field': 't2_star_us', 'unit': ' us', 'metric': 't2_star', 'level': 'min_us', 'operator': '>='}, 'sq.xeb': {'field': 'xeb_gate_fidelity', 'unit': '', 'metric': 'xeb', 'level': 'min_gate_fidelity', 'operator': '>='}, 'sq.drag_calibrate': {'field': 'drag_delta', 'unit': '', 'metric': None, 'level': None, 'operator': None}}
SKIPPED_ANALYSIS_FNS = {'sq.spectroscopy': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.spectroscopy_iq': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.spectroscopy_auto': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.pulsed_spec': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.s21': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.s21_dis': '拟合产物是 f10/fwhm，lab_criteria.json 没有对应指标条目', 'sq.piamp': '拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目', 'sq.time_rabi': '拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目', 'sq.rabi': '拟合产物是 pi_amplitude，lab_criteria.json 没有对应指标条目', 'sq.t2_echo': '拟合产物是 t2_echo_us，lab_criteria.json 没有对应指标条目', 'sq.spinecho_t2': '拟合产物是 t2_echo_us，lab_criteria.json 没有对应指标条目', 'sq.s21_zpa2d': '二维扫描，analysis_service 没有对应拟合器'}

def bare_fn(fn: Any) -> str:
    """``sq.t1(delay=1)`` → ``sq.t1``；``cz.dcz`` 原样返回。"""
    pass

def _fmt_number(value: float) -> str:
    """阈值写成 DSL 数值字面量：0.2 → "0.2"，20.0 → "20.0"。"""
    pass

def analysis_plan(fn: Any) -> Dict[str, Any]:
    """某实验该不该带分析节点；带的话阈值快照是多少。

    返回字典（不抛异常）：

    * ``supported``：False 表示不生成分析节点；
    * ``reason``：跳过原因（``no_analysis_kind`` / ``no_criteria_entry`` /
      ``criteria_error``），供调用方打印日志；
    * ``field`` / ``unit`` / ``gated`` / ``operator`` / ``threshold`` /
      ``criteria_ref``：生成 DSL 与结论文字要用的东西。
    """
    pass

def analysis_block(measure_alias: str, plan: Dict[str, Any], *, analysis_alias: str='a1', gate_alias: str='g1', indent: str='  ') -> str:
    """生成分析节点（+可选判据）的 DSL 文本块；``plan`` 不支持时返回空串。

    ``analyze`` 是文本前端对 ``read ... { mode fit }`` 的规范写法
    （``vendor/OpenQWF/qwf/textdsl/parser.py``）；这里显式写 ``command``，
    让分析节点声明"要拟合"，实际模型由 analysis_service 按 kind 决定。
    """
    pass

def metric_summary(plan: Dict[str, Any], *, analysis_alias: str='a1') -> str:
    """结论文字里引用本次分析指标的那一段（key=value + 判据出处）。"""
    pass
