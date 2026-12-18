# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""scripts/start_group.py - 按"进程组"启动服务（端口税，路线图 §3 #6）

Usage:
    python scripts/start_group.py --list
    python scripts/start_group.py --group core --dry-run
    python scripts/start_group.py --group core

`core` 组（workflow :3008 + task_queue :3009）会在**同一个 Python 进程**里
各起一个 HTTP server（每服务一个线程），因此改 `dsl/` 或账本逻辑后只需重启
一次这个进程。端口号一个都不变，调用方无需改 URL。

为什么只合 `core`：`services/common/service_groups.py` 里逐条写了阻塞理由
（LabRAD/Ray 独占、import 副作用、线程池争用……）。不要把设备服务塞进来。

退出码：0 正常停止；1 启动/运行失败；2 用法或定义有问题（含不可合并的组）。
"""
from __future__ import annotations
import argparse
import importlib
import signal
import sys
import threading
import time
from pathlib import Path
from services.common.service_groups import GROUPS, SERVICE_ENTRYPOINTS, SERVICE_PORTS, describe_groups, plan_group

def build_service(name: str):
    """按登记表实例化服务对象（不启动）。"""
    pass

def print_groups() -> None:
    pass

def run_group(name: str, dry_run: bool=False) -> int:

    def _handle_signal(signum, _frame):
        pass
    pass

def main() -> int:
    pass
