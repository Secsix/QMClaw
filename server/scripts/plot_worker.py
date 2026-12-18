# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
server/scripts/plot_worker.py — 常驻 lqcs 环境绘图 worker（消除出图冷启动延迟）

背景：analysis_service 跑在 base 解释器（无 lqms）；旧路径每次 /plot/vendor/fitdata
都新起一个 lqcs 子进程，而 `from lqms.data_process import ...` 内部 import torch
实测要 ~4.77s，占整次出图 5.5s 的 85%。本 worker 在 lqcs env 启动时一次性预
import lqms/torch，之后通过 stdin/stdout JSON 行长连接复用，单次出图只付
labrad_connect + loadDataset + savefig（目标 <0.3s）。

启动（analysis_service 负责 spawn，cwd=server/，env PYTHONPATH 含 server/）：
    <PATH> -u server/scripts/plot_worker.py

通信协议（每行一个 JSON 对象，UTF-8）：
  启动握手  worker → service : {"ready": true, "pid": 12345}
  请求      service → worker : {"id": "a1b2", "cmd": "plot", "dataset_num": 58,
                                 "session": [...], "output": "...png",
                                 "tool": "px"|"fitdata", "plot_command": null}
  心跳      service → worker : {"id": "h1", "cmd": "ping"}
  响应      worker → service : {"id": "a1b2", "success": true, "source": ...,
                                 "metrics": {...}, ...}
                                （ping → {"id": "h1", "success": true, "pong": true}）

供应商库 fitData/px 会 print 到 stdout，所以启动时把 sys.stdout 改指向 stderr，
协议响应只写保留下来的真实 stdout（_PROTO_OUT）。这样供应商日志永远不会污染 JSON 行。

单请求出错不会退出 worker：捕获后返回 {"success": false, "error": ..., ...}。
analysis_service 侧负责超时/崩溃重启，并在 worker 不可用时降级回单发
fitdata_runner.py 子进程路径（见 _handle_plot_vendor_fitdata）。
"""
from __future__ import annotations
import json
import os
import sys
import traceback
from pathlib import Path

def _send(payload: dict) -> None:
    """向协议 stdout 写一行紧凑 JSON 并立即 flush。"""
    pass

def _preload() -> None:
    """启动时预热 lqms/torch —— 延迟的大头在这里，之后每次请求都不再付。

    除 import 外还画一张 1x1 dummy 图：matplotlib 字体缓存 / Agg 渲染后端
    第一次 savefig 实测要 ~0.2s，预热后把它从首张正式图里移走。
    """
    pass

def _handle(req: dict) -> dict:
    pass

def main() -> None:
    pass
