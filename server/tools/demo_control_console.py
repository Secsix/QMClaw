# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""tools/demo_control_console.py — 测控控制台（/control）演示剧本（BACKLOG O8）。

一条命令把「状态转移 → QWF 流程图变化 → 每次实验的图」演出来：

  1. 按阶段提交一份 QWF（6 个阶段对齐状态机链路），workflow_service 真的跑实验；
  2. 把这次运行的 metrics 换算成状态机认的证据键（口径写在 ``metrics_to_evidence``）；
  3. 通过 ``POST /api/quantum/qubit/evidence`` 写进「演练证据」通道（source=manual，带 TTL）；
  4. 立刻 ``POST /api/quantum/qubit/state`` 打印「状态 A → 状态 B」，并把图像路径打出来。

为什么不是「跑完实验状态自己就动」：模拟后端（qiskit / offline_sim）产出的 metrics 键
（``T1`` 秒 / ``separation`` / ``SNR`` …）与状态机认的键（``contrast`` / ``T1_us`` / …）不是一套，
而且证据链要求「成功且带 dataset_ids」，模拟实验两条都不满足 —— 所以状态永远停在 unknown。
演练证据就是补这最后一公里，**真实台账证据仍然优先**（见 state_evidence.merge_drill_evidence）。

用法::

    python tools/demo_control_console.py --qubit q0             # 全流程
    python tools/demo_control_console.py --qubit q0 --stage 3   # 只演第 3 阶段
    python tools/demo_control_console.py --reset                # 清空演练证据
    python tools/demo_control_console.py --mode script          # 不依赖后端实验是否可跑

    # 双比特 CZ 全流程（单比特 6 态 ×2 比特 + CZ 5 态）
    python tools/demo_control_console.py --scope pair --qubits q0,q1 --coupler c2
    python tools/demo_control_console.py --scope pair --stages cz

红线：本脚本只写「演练证据」与提交 QWF，不改任何配置、不碰 vendor、不开关硬件写闸门。
"""
from __future__ import annotations
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple
DEFAULT_BASE = 'http://localhost:3002'
DEFAULT_TIMEOUT = 180.0
METRIC_ALIASES = {'contrast': ('contrast', 'separation', 'SNR'), 't1_us': ('t1_us', 'T1_us', 'T1'), 't2_star_us': ('t2_star_us', 'T2_us', 'T2'), 'xeb_gate_fidelity': ('xeb_gate_fidelity', 'gate_fidelity')}

def _request(url: str, payload: Optional[Dict[str, Any]]=None, timeout: float=30.0) -> Any:
    pass

def post_json(base: str, path: str, payload: Dict[str, Any], timeout: float=30.0) -> Any:
    pass

def get_json(base: str, path: str, timeout: float=30.0) -> Any:
    pass
QWF_TEMPLATES: Dict[int, str] = {1: '# 演示第 1 阶段：扫频找 f10\nworkflow demo01_spectroscopy {\n  meta {\n    name        "demo01_spectroscopy"\n    description "扫频找 f10（状态机第一步：freq_locked）"\n    tags        ["demo", "spectroscopy"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     5m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as s1 {\n    fn      sq.spectroscopy\n    qubit   $env.qubit\n    timeout 120\n    note    "演示：扫频，找到 f10 才算频率锁定"\n  }\n  say "spectroscopy 完成：数据集 ${s1.dataset}"\n}\n', 2: '# 演示第 2 阶段：幅度扫描标定 pi 脉冲\nworkflow demo02_piamp {\n  meta {\n    name        "demo02_piamp"\n    description "幅度扫描标定 π 脉冲（amp_calibrated）"\n    tags        ["demo", "piamp"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     8m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as s2 {\n    fn      sq.piamp\n    qubit   $env.qubit\n    timeout 300\n    note    "演示：幅度扫描，最优幅度即 π 脉冲幅度"\n  }\n  say "piamp 完成：数据集 ${s2.dataset}"\n}\n', 3: '# 演示第 3 阶段：iqraw 测态区分度（contrast）\nworkflow demo03_iqraw {\n  meta {\n    name        "demo03_iqraw"\n    description "iqraw 测态区分度（state_discriminated）"\n    tags        ["demo", "iqraw", "contrast"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     5m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as c3 {\n    fn      sq.iqraw\n    qubit   $env.qubit\n    timeout 120\n    note    "演示：只重写 discriminator，不动 f10 / 幅度"\n  }\n  say "iqraw 完成：数据集 ${c3.dataset}（区分度由实验指标给出，脚本不做二次分析）"\n}\n', 4: '# 演示第 4 阶段：T1（相干时间的一半证据）\nworkflow demo04_t1 {\n  meta {\n    name        "demo04_t1"\n    description "测 T1（coherence_measured 的一半）"\n    tags        ["demo", "t1"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     90m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as s4 {\n    fn      sq.t1\n    qubit   $env.qubit\n    timeout 4200\n    note    "演示：T1 必须固定 zpa 才是 1D 时间扫描"\n  }\n  say "T1 完成：数据集 ${s4.dataset}"\n}\n', 5: '# 演示第 5 阶段：Ramsey 测 T2*\nworkflow demo05_ramsey {\n  meta {\n    name        "demo05_ramsey"\n    description "Ramsey 测 T2*（与 T1 一起达标 → coherence_measured）"\n    tags        ["demo", "ramsey", "t2"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     10m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as s5 {\n    fn      sq.ramsey_df\n    qubit   $env.qubit\n    timeout 300\n    note    "演示：Ramsey 自由演化，拟合 T2*"\n  }\n  say "Ramsey 完成：数据集 ${s5.dataset}"\n}\n', 6: '# 演示第 6 阶段：XEB 门保真度\nworkflow demo06_xeb {\n  meta {\n    name        "demo06_xeb"\n    description "XEB 门保真度（characterized 的最后一环）"\n    tags        ["demo", "xeb"]\n  }\n  env {\n    qubit "__QUBIT__"\n  }\n  budget {\n    max_wall     40m\n    max_writes   2\n    max_datasets 2\n  }\n  measure as s6 {\n    fn      sq.xeb\n    qubit   $env.qubit\n    timeout 1500\n    note    "演示：随机化基准，得到门保真度"\n  }\n  say "XEB 完成：数据集 ${s6.dataset}"\n}\n'}
STAGE_SCRIPT_EVIDENCE: Dict[int, Dict[str, Any]] = {1: {'freq_locked': True}, 2: {'contrast': 0.3}, 3: {'contrast': 0.85}, 4: {'t1_us': 45.0}, 5: {'t2_star_us': 32.0}, 6: {'xeb_gate_fidelity': 0.995}}
STAGE_TITLES: Dict[int, str] = {1: '扫频找 f10', 2: '幅度扫描（π 脉冲）', 3: 'iqraw 态区分度', 4: 'T1', 5: 'Ramsey T2*', 6: 'XEB 门保真度'}

def stage_qwf(stage: int, qubit: str) -> str:
    """取某阶段的 QWF 文本（把 ``__QUBIT__`` 换成真比特）。"""
    pass

def metrics_to_evidence(metrics: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """把一次运行的 metrics 换算成状态机认的证据键。

    真正的口径在 ``server/services/common/metric_convert.py``（微服务 ``POST /metrics/convert``
    用的是同一份实现）—— 这里只是 import 过来，脚本与微服务不会各算一套。
    """
    pass

def decide_stage_evidence(stage: int, metrics: Optional[Dict[str, Any]], mode: str='run', run_ok: bool=True) -> Tuple[Dict[str, Any], List[str], str]:
    """决定本阶段写什么证据。返回 ``(evidence, notes, reason)``。

    ``run`` 模式：优先用这次运行换算出的值；运行时若没有可用数值（模拟后端不支持该函数、
    或节点失败），退回脚本内置的口径值，``reason`` 说明为什么。
    """
    pass

def submit_qwf(base: str, text: str, qubit: str, timeout: float) -> Tuple[str, Dict[str, Any]]:
    """parse_qwf → run_ir，返回 ``(workflow_id, ir)``。"""
    pass

def wait_run(base: str, workflow_id: str, timeout: float, poll: float=2.0) -> Dict[str, Any]:
    """轮询到终态（completed / failed / cancelled），超时抛 TimeoutError。"""
    pass

def collect_metrics(run: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """从运行节点里收集 metrics 与图像路径。"""
    pass

def read_state(base: str, qubit: str, timeout: float) -> Dict[str, Any]:
    pass

def state_name(response: Dict[str, Any]) -> str:
    pass

def write_evidence(base: str, qubit: str, values: Dict[str, Any], ttl_s: float, note: str, run_id: str, timeout: float, source: str='manual') -> Dict[str, Any]:
    pass

def _fmt_seconds(seconds: float) -> str:
    pass

def run_stage(base: str, qubit: str, stage: int, mode: str, ttl_s: float, timeout: float, submit: bool) -> Dict[str, Any]:
    pass

def submit_pair_scenario(base: str, qubits: List[str], coupler: str, stages: str='all', mode: str='run', ttl_s: float=DEFAULT_TTL_S, timeout: float=30.0) -> str:
    """提交「单比特 → CZ」剧本作业，返回 job_id。"""
    pass

def wait_pair_scenario(base: str, job_id: str, timeout: float=900.0, poll: float=3.0) -> Dict[str, Any]:
    """轮询 CZ 剧本作业到终态，返回作业对象。"""
    pass

def run_pair_demo(base: str, qubits: List[str], coupler: str, stages: str='all', mode: str='run', ttl_s: float=DEFAULT_TTL_S, timeout: float=900.0) -> Dict[str, Any]:
    """跑一遍「单比特 6 态 ×2 + CZ 5 态」剧本并打印看板。"""
    pass

def main(argv: Optional[List[str]]=None) -> int:
    pass
