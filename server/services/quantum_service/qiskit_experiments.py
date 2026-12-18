# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/qiskit_experiments.py — Qiskit 实验目录与调度

**这个模块刻意不 import qiskit。**

量子服务跑在 `lqcs` 环境里，那个环境不一定装了 qiskit；就算没装，
服务也必须能正常起来（真机在线/离线模式跟 qiskit 无关）。
所以这里只放：

- 数据结构（请求 / 产物 / 实验声明）
- 实验目录（14 个实验的元数据 + 参数说明）
- 一个**懒加载**调度器：真正执行时才去 import `qiskit_circuits`

需要 qiskit 的线路构造与拟合全部在 `qiskit_circuits.py`。

**实验词表与真机共用**：`config/experiment_configs.json` 里的 14 个实验名
在 qiskit 后端里是**同名**的，agent / workflow / 前端不需要为 qiskit 另开一套命名。
`list_specs()` 会把两个来源交叉起来，让调用方一眼看出
"这个实验真机上能不能做"（`available`）和"qiskit 里是原生态还是等效模型"
（`approximation`）。

**单位制**：qiskit 里 ħ=1，时间/频率都是无量纲的。有物理单位的量
（T1/T2/µs/Hz）靠入参里的先验换算，产出的结果统一打上
`unit_system: "qiskit_normalized"` 标记，防止被当成真机标定值误用。
"""
from __future__ import annotations
import importlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
UNIT_SYSTEM = 'qiskit_normalized'
BACKEND_NAME = 'qiskit'
_IMPL_MODULE = 'qiskit_circuits'

class QiskitUnavailable(RuntimeError):
    """qiskit 后端不可用（没装 / 装坏了 / 版本不对）。

    调用方应当把它翻译成**明确的用户错误**（而不是 HTTP 500），
    因为这不是服务故障，是"这台机器没配这个后端"。
    """

@dataclass
class QiskitRequest:
    """一次 qiskit 执行请求。"""
    experiment: str
    qubit: str = ''
    shots: int = 2000
    seed: int = 42

    @property
    def qubit_list(self) -> List[str]:
        """有效比特列表：`qubits` 优先，否则退回单数的 `qubit`。"""
        pass

    def p(self, name: str, default: Any) -> Any:
        """取参数；没传或为空时用默认值。"""
        pass

    def pf(self, name: str, default: float) -> float:
        """取浮点参数，非法值退回默认。"""
        pass

    def pi(self, name: str, default: int) -> int:
        """取正整数参数，非法值退回默认。"""
        pass

@dataclass
class ExperimentOutcome:
    """一个实验跑完之后的产物。"""
    xlabel: str = 'X'
    ylabel: str = 'Y'
    plot_type: str = 'line'

@dataclass
class ExperimentSpec:
    """一个实验的声明：能力要**声明**，而不是靠调用失败来发现。"""
    name: str
    title: str
    approximation: str
    description: str
    impl: str = ''
EXPERIMENT_REGISTRY: Dict[str, ExperimentSpec] = {}

def _register(spec: ExperimentSpec) -> None:
    pass

def _experiment_configs() -> Dict[str, Any]:
    """读 config/experiment_configs.json（词表与 metricsToExtract 的唯一真源）。"""
    pass

def list_specs() -> List[Dict[str, Any]]:
    """列出全部实验的声明（供 GET /qiskit/experiments）。

    把 qiskit 侧的声明和真机侧 experiment_configs.json 交叉起来：
    - `approximation`  : qiskit 里是原生态(exact)还是等效模型(model)
    - `available`      : 真机上这个实验能不能做（sq_nodes 有没有对应函数）
    - `metrics`        : 该实验会产出的指标名（与真机 metricsToExtract 同名）
    """
    pass

def supported_experiments() -> List[str]:
    """qiskit 后端支持的实验名（与真机词表同名）。"""
    pass

def get_spec(name: str) -> Optional[ExperimentSpec]:
    pass

def coverage_report() -> Dict[str, Any]:
    """对照真机词表，报告 qiskit 后端的覆盖情况。

    这是个**该被测试盯住的不变量**：真机词表加了实验，
    qiskit 这边如果没跟上，覆盖报告里就会少一条。
    """
    pass

def run_experiment(req: QiskitRequest) -> ExperimentOutcome:
    """按实验名执行。未知实验名抛 KeyError；qiskit 不可用抛 QiskitUnavailable。"""
    pass
