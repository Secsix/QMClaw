# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""qiskit 通道：让 workflow 的实验/读出/分析节点在**没有真机**的机器上真跑。

为什么需要这一层
----------------
宿主 ``WorkflowService`` 的 experiment / contrast 节点最终都走
``_run_quantum_job`` → lqcs 适配器 ``submit_and_wait`` → ``POST /execute``。
那条路请求体里不带 ``_force_backend``，所以在 ``mode=auto`` 且 LabRAD 未连接的
演示机上，它一定被 quantum_service 的写闸门 / degraded 分支挡下：流程只会
"跑了一遍但什么也没测"。

quantum_service 侧其实早就有真正的执行通道：``POST /qiskit/run`` 用 qiskit/Aer
在本机跑实验（**写闸门豁免、不受 mode 影响**），返回 metrics / data / plotPath。
本模块就是把这个通道接到 workflow 节点语义上：

* ``experiment`` —— 真跑 qiskit 实验，返回 metrics + plotPath + 一个合成的
  ``dataset_id``（qiskit 没有真机数据集编号，但 read/analyze 节点按契约要一个
  正整数才能往下走）；
* ``contrast``（DSL 的 ``read``）—— 不再去硬件上重新读出，而是拿上游 experiment
  的 metrics 经 ``services.common.metric_convert.to_evidence`` 换算成 ``contrast``；
* ``analyze`` —— 同样按统一口径换算（``t1_us`` / ``t2_star_us`` /
  ``xeb_gate_fidelity`` …），不依赖 analysis_service ``/fit``（演示机上 :3004 是
  degraded 的）。

三条不变式
----------
1. **只有模拟**：所有结果的 ``source`` 都是 ``"sim"``，且 ``simulated=True``。
   演示流程写证据时据此标 ``source="sim"``，绝不能被当成真机实测。
2. **缺就是缺**：换算不出来就返回 ``failed`` 并写清原因，不补默认值
   （口径唯一真源是 ``services/common/metric_convert.py``）。
3. **形状要对**：节点结果必须带 ``dataset_id`` / ``metrics`` / ``plotPath``，
   且不能带 ``error`` 键或 ``success=False`` —— 否则上游 ``wrap_result``
   会把节点判成失败，后续节点连锁 SKIPPED。
"""
from __future__ import annotations
import itertools
import json
import threading
import urllib.request
from typing import Any, Dict, List, Optional, Tuple
DEFAULT_QISKIT_URL = 'http://localhost:3003/qiskit/run'
DEFAULT_TIMEOUT = 300.0
HANDLED_NODE_TYPES = ('experiment', 'contrast', 'analysis', 'analyze')
SIM_DATASET_BASE = 900001
KIND_BY_FN: Dict[str, str] = {'sq.spectroscopy': 'spectroscopy', 'sq.spectroscopy_iq': 'pulsed_spec', 'sq.pulsed_spec': 'pulsed_spec', 'sq.piamp': 'piamp', 'sq.iqraw': 'iqraw', 'sq.single_shot': 'single_shot', 'sq.t1': 't1', 'sq.ramsey': 'ramsey', 'sq.ramsey_df': 'ramsey', 'sq.xeb': 'xeb', 'sq.allxy': 'allxy', 'sq.swap': 'swap', 'sq.s21': 's21', 'sq.s21_dis': 's21_dis', 'sq.drag_calibrate': 'drag_calibrate', 'cz.dcz': 'cz.dcz'}

def _log(msg: str) -> None:
    """带前缀的日志（与 server.py 的 ``_log`` 同前缀，方便按服务筛）。"""
    pass

def _post_json(url: str, payload: Dict[str, Any], timeout: float=DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """POST 一个 JSON 并解析 JSON 响应（单测直接替换本函数）。"""
    pass

def experiment_kind(fn: str) -> Optional[str]:
    """DSL 的 ``fn``（``sq.t1`` / ``cz.dcz``）→ qiskit 实验名；认不出返回 None。"""
    pass

def next_sim_dataset() -> int:
    """分配一个合成数据集编号（单进程递增，便于在报表里追踪是哪一次模拟）。"""
    pass

def _num(value: Any) -> Optional[float]:
    pass

def _evidence_from_metrics(metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """运行指标 → 证据键（口径统一走 ``services.common.metric_convert``）。"""
    pass

def _qubit_of(config: Dict[str, Any], context: Dict[str, Any]) -> str:
    pass

def run_experiment(config: Dict[str, Any], context: Dict[str, Any], *, url: str=DEFAULT_QISKIT_URL, timeout: float=DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """experiment 节点：在 qiskit/Aer 上真跑一次，返回节点结果。"""
    pass

def _upstream_results(node: Any, context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """沿 ``node.depends`` 收集上游节点结果（只取 dict）。"""
    pass

def _upstream_metrics(node: Any, context: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[int]]:
    """找最近一个带 metrics 的上游实验结果，返回 ``(metrics, dataset_id)``。"""
    pass

def run_contrast(node: Any, config: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """contrast（``read``）节点：用上游实验的 metrics 换算对比度，不再上硬件重读。"""
    pass

def run_analyze(node: Any, config: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """analyze 节点：本地按统一口径换算（不依赖 analysis_service ``/fit``）。"""
    pass
SIM_SECONDS: Dict[str, float] = {'iqraw': 6.0, 'spectroscopy': 8.0, 'pulsed_spec': 8.0, 'piamp': 8.0, 't1': 10.0, 'ramsey': 12.0, 'xeb': 25.0, 'allxy': 12.0, 'single_shot': 6.0, 'swap': 20.0, 's21': 10.0, 's21_dis': 12.0, 'drag_calibrate': 20.0, 'cz.dcz': 15.0}
SIM_SECONDS_DEFAULT = 15.0
SIM_POINTS_DEFAULT = 51

class SimPlanAdapter:
    """给 ``vendor/OpenQWF/qwf/plan.py`` 用的**模拟后端**适配器。

    vendor 只按协议取三个方法（见 ``plan.py:104-124``）：

    * ``estimate_points(fn, params)`` —— 扫描点数；
    * ``write_effects(fn, params)`` —— 会不会改硬件参数；
    * ``estimate_runtime(fn, params)`` —— 预计耗时。

    模拟后端不写任何硬件参数，点数与耗时都按请求本身估算。
    """

    def estimate_points(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def write_effects(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def estimate_runtime(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        pass

def plan_adapter() -> SimPlanAdapter:
    """给宿主 ``_plan_ir`` 用的适配器工厂（测试可直接替换本函数）。"""
    pass

def execute(node: Any, context: Dict[str, Any], *, url: str=DEFAULT_QISKIT_URL, timeout: float=DEFAULT_TIMEOUT) -> Optional[Dict[str, Any]]:
    """按节点类型分派；不归本模块管的类型返回 ``None``（调用方原路走）。"""
    pass
