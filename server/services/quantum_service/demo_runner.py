# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""控制台演示剧本的编排器（server/services/quantum_service/demo_runner.py）。

一条演示 = 一串阶段（阶段定义见 ``services/common/demo_scenario.py``）：

* **单比特阶段**：把 QWF 交给 workflow_service（:3008）跑（dryRun 演练，不碰硬件），
  把返回的 metrics 换算成状态机认的证据键，写进「演练证据」通道（写在比特名下）。
* **CZ 阶段**：在本进程用 qiskit 模拟后端跑 ``cz.dcz``，probe 决定取哪类证据
  （phase / frame / leakage / fidelity），指标标 ``source=sim``，
  写进 pair 命名空间（``q0+q1``）的演练证据。
* 每跑完一个阶段就落一次状态快照（比特状态 + pair 状态），
  前端「演示进度」直接读这些快照。

红线：本模块**只写演练证据通道**；不改配置、不碰 vendor/OpenQWF、不开关硬件写闸门，
也**不把模拟结果说成台账实测**（CZ 指标一律 source=sim，脚本口径一律 source=script/demo）。
"""
from __future__ import annotations
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from ..common.demo_scenario import build_scenario, scenario_labels
DEFAULT_COUPLER = 'c2'
DEFAULT_QUBITS: Tuple[str, ...] = ('q0', 'q1')
WORKFLOW_HTTP_TIMEOUT = 60.0
WORKFLOW_WAIT_TIMEOUT = 180.0
CZ_PHASE_POINTS = 9
SIM_KIND_BY_FN: Dict[str, str] = {'sq.spectroscopy': 'spectroscopy', 'sq.piamp': 'piamp', 'sq.iqraw': 'iqraw', 'sq.t1': 't1', 'sq.ramsey_df': 'ramsey_df', 'sq.xeb': 'xeb'}
_JOBS: Dict[str, Dict[str, Any]] = {}

def _log(msg: str) -> None:
    pass

def workflow_base() -> str:
    """workflow_service 的基地址（读 config/services.json，拿不到就退回默认端口）。"""
    pass

def _http_json(url: str, payload: Optional[Dict[str, Any]]=None, timeout: float=30.0) -> Any:
    pass

def submit_workflow(text: str, qubit: str, *, base: Optional[str]=None, timeout: float=WORKFLOW_HTTP_TIMEOUT, dry_run: bool=True, backend: Optional[str]=None) -> Tuple[str, Dict[str, Any]]:
    """parse_qwf → run_ir，返回 ``(workflow_id, started)``。

    ``backend="qiskit"`` 会让宿主 workflow_service 把实验/读出/分析节点改走
    本地 qiskit 通道（``server/services/workflow_service/qiskit_channel.py``），
    这样在没有真机的机器上也能**真跑**整条剧本（dryRun 只给合成指标，演示不用）。
    """
    pass

def wait_workflow(workflow_id: str, *, base: Optional[str]=None, timeout: float=WORKFLOW_WAIT_TIMEOUT, poll: float=1.0) -> Dict[str, Any]:
    """轮询到终态（completed / failed / cancelled …），超时抛 TimeoutError。"""
    pass

def collect_metrics(run: Dict[str, Any]) -> Dict[str, Any]:
    """从运行节点里收集数值型 metrics。"""
    pass

def collect_plot_paths(run: Dict[str, Any]) -> List[str]:
    """从运行节点里收集实验图像路径（去重、保序）。

    qiskit 通道的实验节点把图放在 ``result.plotPath``（同时进 ``artifacts.plot``），
    这里两处都认，保证宿主换结构时也不至于丢图。
    """
    pass
_UNEXECUTED_NODE_STATES = {'skipped', 'pending', 'queued', 'waiting', ''}

def run_error_of(run: Dict[str, Any]) -> Optional[str]:
    """这次运行真正的**失败原因**（拿不到就 None）。

    执行器把 `needs_human` 的"停下来等人"也塞在基线的 `error` 字段里，
    内容就是 `ask` 节点的提问原文。直接当失败原因显示会在界面上变成
    "失败：是否把这颗比特…"，把设计行为报成故障。
    """
    pass

def node_digest(run: Dict[str, Any]) -> str:
    """把节点执行情况压成一行（``experiment×2/contrast×2/...``），给人看覆盖率。

    **只数真的跑过的节点**：早期版本把所有节点（含 ``skipped``）都计入，于是
    "第二节点就 failed、后面全 skip"的 workflow 也会显示成
    ``experiment×2／contrast×2／analyze×1…``，把故障藏了起来。
    现在被跳过的节点单独记一笔（``跳过 N``），失败的也单独标出来。
    """
    pass

def _to_evidence(metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """把实验 metrics 换算成状态机证据键（口径统一走 services.common.metric_convert）。"""
    pass

def evidence_from_metrics(stage: Dict[str, Any], metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """从**本次运行的指标**换算证据。

    返回 ``(evidence, notes, missing)``：

    * ``evidence`` —— 换算得出来的证据键（只写这些）；
    * ``missing`` —— 换算不出来的键（**不补值**，由调用方标 degraded）；
    * ``notes`` —— 给人看的说明。

    这里**绝不**用脚本口径的值补缺键：状态机图要停在真实位置，
    补出来的键会把「还没测」画成「已经测过」。
    """
    pass

def evidence_from_script(stage: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """脚本口径证据（仅用于 mode="script"：明确标成演练值，不是台账实测）。"""
    pass

def write_evidence(service: Any, name: str, values: Dict[str, Any], *, source: str, note: str, ttl_s: float, run_id: Optional[str]=None) -> Dict[str, Any]:
    """写演练证据（走 quantum_service 的证据通道，和 HTTP 入口同一条路）。"""
    pass

def _run_qubit_stage(service: Any, stage: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """单比特阶段：QWF 通过宿主 qiskit 通道**真跑**（dryRun=False）→ 指标换算证据 → 写演练证据。

    指标、图像都取自这一次 workflow 运行（``backend=qiskit``：实验节点在宿主里
    改走 :3003 ``/qiskit/run``，read/analyze 节点从上游指标本地换算）。只有
    workflow 完全没给指标/图时才回退成"单条本进程模拟实验"，并在 notes 里说明。
    """
    pass

def _single_sim_fallback(service: Any, stage: Dict[str, Any], qubit: str, reason: Optional[str]=None) -> Tuple[Dict[str, Any], Optional[str], List[str]]:
    """兜底：在本进程用 qiskit 跑一条同族实验，返回 ``(metrics, plot_path, notes)``。

    ``reason`` 是 QWF 那一路的失败原文，兜底说明里要带上 —— 否则报告里只看到
    一句“兜底”，看不出为什么兜底。
    """
    pass

def _run_pair_stage(service: Any, stage: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """CZ 阶段：QWF 通过 qiskit 通道真跑（标定 + 复测），指标写进 pair 命名空间的演练证据。

    走不通时回退成一条直接调用的 ``cz.dcz`` 模拟实验；两条路径的证据都标
    ``source=sim`` —— 模拟后端算得再准也不是台账真机实测。
    """
    pass

def _pair_key(qubits: List[str]) -> str:
    """pair 证据的命名空间（与 services/common/pair_state.py 的 pair_name 一致）。"""
    pass

def _snapshot_states(service: Any, job: Dict[str, Any]) -> Dict[str, Any]:
    """记一份比特状态与 pair 状态快照（前端直接显示）。

    每跑完一个阶段就调一次，让状态图能看着一步步走，而不是最后才动。
    返回值同时挂到 job["states"]（最后一次快照）。
    """
    pass

def _reset_drill_evidence(service: Any, qubits: List[str]) -> Dict[str, Any]:
    """演练前清空**演练证据通道**（q0/q1 与 pair 命名空间）。

    只清 evidence_store（演练通道），不碰台账；这样状态图才会从 unknown
    一步步走，而不是一上来就在上一轮的终态。复用 quantum_service 的
    ``/qubit/evidence/reset`` 处理器，行为与前端按钮一致。
    """
    pass

def _now() -> str:
    pass

def save_job(job: Dict[str, Any]) -> None:
    """把作业快照落盘（server/data/demo_reports/<job_id>.json）。"""
    pass

def _as_bool(value: Any, default: bool=True) -> bool:
    """把请求里的开关值解析成 bool（容错：字符串 "false"/"0"/"off" 都算 False）。"""
    pass

def normalize_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """校验/补齐演示参数。"""
    pass

def start_job(service: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    """起一个演示作业（后台线程跑），立刻返回 job 摘要。"""
    pass

def _run_job(service: Any, job: Dict[str, Any]) -> None:
    """后台线程：按顺序跑阶段。"""
    pass

def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    """取作业快照（内存里没有就尝试读盘）。"""
    pass

def list_jobs(limit: int=20) -> List[Dict[str, Any]]:
    """列出最近的作业（内存优先，其次读盘）。"""
    pass
