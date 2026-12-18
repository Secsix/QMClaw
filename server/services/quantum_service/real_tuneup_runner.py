# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""真机单比特全流程调控编排器（server/services/quantum_service/real_tuneup_runner.py）。

与 demo_runner.py 的边界（红线，务必分清）
------------------------------------------------
* demo 走 ``backend=qiskit`` 模拟 + **演练证据通道**；本模块走**真机**
  （不传 backend → :3003 ``/execute``，写 DataVault + 落 RunRecord）。
* demo 没指标时用模拟回退补值；本模块**绝不补值** —— 缺就是缺，标 degraded，
  状态图停在真实位置（不把"没测"画成"测过"）。
* demo 标 ``source=demo/script``；本模块**不改 source** —— 真机证据由
  ``state_evidence.evidence_from_records`` 从成功 + 有 dataset 的 RunRecord 台账自动推导，
  ``/qubit/state`` 会随每步执行推进；本模块每步只拍一次状态快照供前端实时显示。
* 每步出图：真机 experiment 节点按红线 ``do_plot=False`` 不产图，所以本模块在每步拿到
  ``dataset_id`` 后主动调 analysis_service ``/plot/vendor/fitdata``（lqcs env 子进程）。
  工具按实验分派：XEB → ``px.XEB``（厂商 XEB 保真度衰减曲线），其余 → 厂商
  ``qter.fitData``（T1 自动补 zpa、IQraw 自动抬标题，都在子进程 runner 里处理），
  把真图挂到阶段 ``plot_path``；绝不把 raw 散点冒充厂商图。
* 全程留痕：job 落盘 ``data/tuneup_reports/``；每个 workflow 自带 RunRecord；
  每次 fitData 出图在 analysis_service 侧也有审计。

写闸门：真机执行走 quantum_service ``/execute`` 的 ``allow_execute`` 闸门（开发阶段
按 AGENTS.md 的临时授权打开）。本模块**不自行开关闸门**，闸门关时 /execute 返回
read_only，编排器把该阶段标 failed 并在 notes 里写明原因，不伪造指标。
"""
from __future__ import annotations
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from . import demo_runner
from ..common.analysis_nodes import analysis_block, analysis_plan, metric_summary
WORKFLOW_HTTP_TIMEOUT = 60.0
STAGE_WAIT_TIMEOUT = 900.0
FITDATA_TIMEOUT = 180.0
PLOT_TOOL_BY_STAGE: Dict[str, str] = {'xeb': 'px'}
STAGES: List[Dict[str, Any]] = [{'key': 's21', 'title': 'S21 找腔', 'fn': 'sq.s21', 'args': 'args { update false }', 'timeout': 180, 'wanted': ('freq_locked',)}, {'key': 'zpa', 'title': 'ZPA sweet spot', 'fn': 'sq.s21_zpa2d', 'args': '', 'timeout': 300, 'wanted': ('zpa_point',)}, {'key': 'spectroscopy', 'title': 'Spectroscopy 找 f10', 'fn': 'sq.spectroscopy', 'args': 'args { freq range 4.0 3.0 -0.002  update false }', 'timeout': 900, 'wanted': ('freq_locked',)}, {'key': 'iqraw', 'title': 'IQraw 态区分', 'fn': 'sq.iqraw', 'args': '', 'timeout': 180, 'wanted': ('contrast',)}, {'key': 'pipulse', 'title': 'PiPulse f10 微调', 'fn': 'sq.pidf', 'args': '', 'timeout': 300, 'wanted': ('freq_locked',)}, {'key': 'piampfine', 'title': 'PiAmpFine 幅度精调', 'fn': 'sq.piamp', 'args': 'args { amp 2 }', 'timeout': 300, 'wanted': ('amp_calibrated',)}, {'key': 'alphafine', 'title': 'AlphaFine 频率精调', 'fn': 'sq.ramsey_df', 'args': 'args { update false }', 'timeout': 300, 'wanted': ('freq_locked',)}, {'key': 'ramsey', 'title': 'Ramsey T2*', 'fn': 'sq.ramsey_t2', 'args': '', 'timeout': 300, 'wanted': ('t2_star_us',)}, {'key': 't1', 'title': 'T1', 'fn': 'sq.t1', 'args': 'args { zpa 0.0  delay range 0 60000 4000 }', 'timeout': 300, 'wanted': ('t1_us',)}, {'key': 'xeb', 'title': 'XEB 门保真度', 'fn': 'sq.xeb', 'args': 'args { gate "reference" }', 'timeout': 900, 'wanted': ('xeb_gate_fidelity',)}]
_JOBS: Dict[str, Dict[str, Any]] = {}

def _log(msg: str) -> None:
    pass

def _service_base(name: str, default_port: int) -> str:
    """从 config/services.json 读服务基地址（不写死个人机器路径/端口）。"""
    pass

def workflow_base() -> str:
    pass

def analysis_base() -> str:
    pass

def qwf_text(stage: Dict[str, Any], qubit: str) -> str:
    """为一个阶段生成 QWF 文本（measure + 可选 analyze/assert + say）。

    分析节点与阈值口径和 ``server/tools/measurement_loop.py`` 共用
    ``services/common/analysis_nodes.py``：只为「有分析 kind 且判据真源有条目」的
    阶段追加 ``analyze``（宿主的 analyze 执行器接管）+ ``assert ... else continue``
    （阈值是生成时从 ``lab_criteria.json`` 取的快照），并把本次指标写进 say 结论。

    断言用 continue：质量差不 halt 后续步骤，否则序列在第 4 步就断 —— <QUBIT_ID> 当前
    XY 驱动无效导致 contrast 低，这是已知问题，不能让它挡住整条链路验证。
    """
    pass

def vendor_plot(dataset_num: int, session_path: Optional[List[str]]=None, stage_key: Optional[str]=None, tool: Optional[str]=None) -> Dict[str, Any]:
    """调 analysis_service 的厂商绘图端点，返回 {image_url, fit_metrics, source}。

    ``tool="px"`` 用于 XEB（runner 里执行 px.XEB），其余用 ``fitdata``。
    兼容旧调用名 ``fitdata_plot``（保留在下方）。
    ``session_path`` 必传真机当次 DataVault session（默认 session 是历史 <QUBIT_ID>
    金标准，拿真机新数据集去读会 DatasetNotFound）；从 LabRAD 客户端读当前 session。
    """
    pass

def fitdata_plot(dataset_num: int, session_path: Optional[List[str]]=None) -> Dict[str, Any]:
    """兼容旧名：始终用 qter.fitData 出图（新代码请用 vendor_plot 按阶段分派）。"""
    pass

def _current_session(service: Any) -> Optional[List[str]]:
    """从 quantum_service 的 LabRAD 客户端读当前 DataVault session（只读）。"""
    pass

def _dataset_ids_of(run: Dict[str, Any]) -> List[int]:
    """从 workflow status 的节点里收集 dataset_id（去重、保序、只留正整数）。"""
    pass

def _now() -> str:
    pass

def save_job(job: Dict[str, Any]) -> None:
    pass

def normalize_params(params: Dict[str, Any]) -> Dict[str, Any]:
    pass

def start_job(service: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    pass

def _run_stage(service: Any, stage_def: Dict[str, Any], stage: Dict[str, Any], job: Dict[str, Any]) -> None:
    pass

def _run_job(service: Any, job: Dict[str, Any]) -> None:
    pass

def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    pass

def list_jobs(limit: int=20) -> List[Dict[str, Any]]:
    pass
