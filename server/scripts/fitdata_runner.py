# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
server/scripts/fitdata_runner.py — 在 lqcs conda 环境里跑真实 qter.fitData

analysis_service 通常跑在 base 解释器（没有 lqms/labrad）。本脚本是子进程窄桥：
服务进程把请求写进一个 JSON 文件，用 lqcs env 的解释器跑本脚本，脚本连 DataVault、
调 QubitUpdater.fitData(do_plot=True) 出图，再把结果（含 metrics）写回另一个 JSON 文件。

**结果走文件而不是 stdout**：qter.fitData 本身会 print 拟合过程（"Fitting Function:..."），
stdout 会被污染，和 qiskit_runner.py 是同一个教训。

常驻 worker（消除每次冷启动 import lqms/torch 的 ~4.8s 延迟）复用本模块的
``run_plot_request()``：plot_worker.py 在 lqcs env 预 import 后进命令循环，
每个请求调一次这个函数，stdout 只留 JSON 行协议。

单发用法：
    python fitdata_runner.py <request.json> <result.json>

request.json:
    {"dataset_num": 4, "session": ["", "<LAB_ID>", "test", "<SESSION_ID>"],
     "output": "<PATH>",
     "tool": "fitdata" | "px", "plot_command": "多行厂商绘图命令"}
result.json:
    {"success": true, "image_path": "...", "metrics": {...}, ...}
"""
from __future__ import annotations
import ast
import json
import os
import sys
import traceback
from pathlib import Path
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
np = None

def _plot_t1_zpa_2d(arr, dataset_name: str, output: Path, session: list) -> tuple[dict, str]:
    """用真实二维 T1/ZPA 数据自绘：turbo 热力图 + 逐 zpa 指数拟合曲线。

    数据布局（LabRAD DataVault 2D T1）：col0=zpa、col1=delay(ns)、
    col2=P1|I、col3=P1|X（最后一个 dependent 列为 T1 信号 P1|X）。
    厂商 ``qter.fitData`` 的 2D T1 拟合器依赖外部 InfoBase 文件，缺失时抛
    ``AttributeError: 'NoneType' object has no attribute 'zpa2freq'``，
    因此这里直接按手册 p28/p53 的口径自绘 2D 图，数据全部来自真实数据集。
    """

    def expdec(t, A, tau, B):
        pass
    pass

def run_plot_request(req: dict) -> dict:
    """执行一次厂商绘图请求（单发 CLI 与常驻 worker 共用）。

    req: {"dataset_num": int, "session": [...], "output": str,
          "tool": "fitdata"|"px", "plot_command": str|None}
    """
    pass

def main() -> dict:
    """单发 CLI 入口：读请求 JSON 文件 → run_plot_request → 写结果 JSON 文件。"""
    pass
