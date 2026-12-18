# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/qiskit_backend.py — qiskit 后端封装

量子服务里的**第三个后端**，和 `sq.*`（真机）、`offline_simulator`（离线合成）
并列，但**不是**仓库里另外两套同名抽象：

| 抽象 | 位置 | 和本模块的关系 |
|------|------|----------------|
| `backends.BackendInterface` | `server/backends/` | **无关**。那是 job_runner 用的插件协议，quantum_service 不走它 |
| `dsl.backends.BackendAdapter` | `services/workflow_service/dsl/backends/` | **无关**。那是 workflow DSL 的后端适配器，S7/S8 还没接线 |
| 本模块 | `services/quantum_service/qiskit_backend.py` | quantum_service 自己的 qiskit 入口 |

**为什么不复用 `backends/` 那套**：那套是"后端进程插件"协议（有 register /
init_backend / 任务队列 / Ray），而 qiskit 是在**服务进程内**同步执行的本地库。
硬套进来会为了一个本地库拖进一整套 Ray 任务队列，不划算。

**写闸门豁免**：真机路径的 `allow_execute` 闸门管的是"往实验室设备下发指令"。
qiskit 是纯本地模拟，**没有任何物理副作用**，所以不受闸门约束。
这一点必须显式写下来 —— 否则以后有人看到"execute 端点没查闸门"会当成漏洞。

**qiskit 是可选依赖**：本模块不 import qiskit（真正用到时才 import），
所以没装 qiskit 的机器上服务照样起得来，只是执行实验时返回明确的
"后端不可用"，而不是 HTTP 500。
"""
from __future__ import annotations
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Dict, List, Optional
from services.quantum_service.qiskit_experiments import BACKEND_NAME, UNIT_SYSTEM, QiskitRequest, QiskitUnavailable, coverage_report, get_spec, list_specs, run_experiment
DEFAULT_SHOTS = 2000
DEFAULT_SEED = 42
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MAX_SHOTS = 200000
DEFAULT_MAX_POINTS = 501
WRITE_GATE_EXEMPTION = 'qiskit 是纯本地模拟，无物理副作用，不受真机写闸门 (allow_execute / allow_set_params) 约束。'

def _config() -> Dict[str, Any]:
    """config/system.json 里的 qiskit 配置块。"""
    pass

def _version_of(dist: str) -> Optional[str]:
    pass

def _probe_interpreter(exe: Optional[str]) -> Dict[str, Any]:
    """探测某个解释器里有没有 qiskit。

    `exe` 为空表示"就用当前解释器"；否则起一个子进程去问它。
    """
    pass

def status() -> Dict[str, Any]:
    """可用性 / 版本 / 配置。**任何情况下都不抛异常。**

    没装 qiskit 时这里返回 `available: false` + 缺失原因 + 安装指引，
    前端据此把入口置灰，而不是弹一个看不懂的 500。

    配了 `qiskit.python_executable` 的话，探的是**那个**解释器 ——
    否则会出现"子进程明明能跑，health 却说不可用"的假阴性。
    """
    pass

def list_experiments() -> Dict[str, Any]:
    """实验目录 + 覆盖情况。**不需要装 qiskit**（目录是静态声明的）。"""
    pass

def _clamp(value: Any, lo: int, hi: int, default: int) -> int:
    pass

def _build_request(data: Dict[str, Any]) -> QiskitRequest:
    """把请求体转成 QiskitRequest，并做入参上限保护。

    **上限保护是同步执行的唯一有效防线**：超时只能事后发现，
    真正能挡住"shots=10^9"这种请求的是这里的钳位。
    """
    pass

def _plot_payload(outcome: Any, req: QiskitRequest, spec: Any) -> Dict[str, Any]:
    """转成和 `_generate_simulation_plot` 一致的绘图数据。

    多曲线 / 类别刻度 / 散点分组这三个字段是后加的：
    以前一个实验只能画「一条线 / 一片同色散点」，所以 s21_dis 的两条腔曲线
    只剩一条、allxy 的序列名只能塞进 extra、iqraw 的两簇看不出分群。
    字段为空时不下发，绘图侧按老协议走（单曲线 / 数值 x 轴）。
    """
    pass

def _run_circuit(data: Dict[str, Any], shots: int, seed: int) -> Dict[str, Any]:
    """跑一段 QASM2 线路（可选功能：`{"circuit": "OPENQASM 2.0; ..."}`）。

    只支持 QASM2 —— QASM3 的 importer 是另一个包（qiskit_qasm3_import），
    没有它的话 QASM3 会直接 import 失败。
    """
    pass

def run(data: Dict[str, Any]) -> Dict[str, Any]:
    """执行一次 qiskit 实验（或一段自定义线路），返回统一结果信封。

    **同步执行**，不排队、不走 Ray。Aer 是本地库，跑完就返回。

    执行位置取决于配置：
    - `config/system.json` 的 `qiskit.python_executable` **为空** → 进程内跑
      （要求 qiskit 装在服务自己的解释器里）
    - 配了且与服务解释器不同 → **子进程**跑（qiskit 装在另一个 conda 环境里）

    见 `qiskit_runner.py` 的协议说明。
    """
    pass

def _run_in_subprocess(data: Dict[str, Any], exe: str) -> Dict[str, Any]:
    """把请求转交给另一个 Python 环境里的 qiskit。"""
    pass

def run_in_process(data: Dict[str, Any]) -> Dict[str, Any]:
    """在**当前**解释器里执行一次 qiskit 实验（或一段自定义线路）。

    返回统一结果信封。**同步执行**，不排队、不走 Ray。
    """

    def _execute():
        pass
    pass
