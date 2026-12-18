# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/qiskit_runner.py — 独立解释器里的 qiskit 执行器

量子服务跑在 `lqcs` 环境（那儿有 `lqms`，是真机 LabRAD 的唯一出路），
而 qiskit 按部署约定装在**另一个** conda 环境里。两个环境缺的是彼此，
没法靠"换一个解释器跑整个服务"解决 —— 那样真机路径就废了。

所以这里提供一条**跨解释器**的窄通道：

    服务进程 ──(stdin: JSON)──> qiskit 环境的 python
             <──(argv[1] 临时文件: JSON)──

用法：config/system.json → qiskit.python_executable 指向 qiskit 环境的解释器，
qiskit_backend 就自动改走子进程；不配则进程内直接跑（qiskit 装在服务环境里时用）。

**为什么结果走文件而不是 stdout**：`python -m services.quantum_service.qiskit_runner`
会先执行包的 `__init__.py`，那一串 import 里就有会打印东西的模块
（实测 `MemoryStore: Initialized at ...` 就是这么来的）。
stdout 上只要多一行非 JSON，父进程就没法解析了。走文件就彻底免疫。

**为什么不用常驻 worker**：常驻 worker 能省掉每次约 1.6s 的 import 开销
（实测 `import qiskit + qiskit_aer` ≈ 1.6s），但要处理进程存活、
僵尸回收、崩溃重启等一堆边界情况。现在用的是**每次请求起一个子进程**：
无状态、崩了不影响服务、超时可以直接杀掉（线程做不到）。
等实际用起来嫌慢了再换常驻 worker。
"""
from __future__ import annotations
import io
import json
import os
import sys
import traceback
from typing import Any, Optional

def _json_default(obj: Any) -> Any:
    """numpy 标量/数组之类 JSON 化不了的东西，转成 Python 原生类型。"""
    pass

def _emit(result: Dict[str, Any], out_path: Optional[str]) -> None:
    """把结果 JSON 写出去。

    有 out_path 就写文件（父进程指定的临时文件）；没有就退回 stdout，
    方便手工调试时直接 `echo '{...}' | python qiskit_runner.py` 看输出。
    """
    pass

def main() -> int:
    pass
