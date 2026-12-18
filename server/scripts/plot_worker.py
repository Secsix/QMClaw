"""
server/scripts/plot_worker.py — 常驻 lqcs 环境绘图 worker（消除出图冷启动延迟）

背景：analysis_service 跑在 base 解释器（无 lqms）；旧路径每次 /plot/vendor/fitdata
都新起一个 lqcs 子进程，而 `from lqms.data_process import ...` 内部 import torch
实测要 ~4.77s，占整次出图 5.5s 的 85%。本 worker 在 lqcs env 启动时一次性预
import lqms/torch，之后通过 stdin/stdout JSON 行长连接复用，单次出图只付
labrad_connect + loadDataset + savefig（目标 <0.3s）。

启动（analysis_service 负责 spawn，cwd=server/，env PYTHONPATH 含 server/）：
    <lqcs-env-python> -u server/scripts/plot_worker.py

  <lqcs-env-python> 由本机配置给出，不写死在代码里：优先 config/system.json 的
  lqcs.lqcs_env_python，其次环境变量 QMCLAW_LQCS_PYTHON（见 lqcs_gateway 同名约定）。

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

# stdout 只留给协议；供应商 print 全部改道 stderr。
# 注意：不能用 sys.stdout = sys.stderr —— base_service 的异步日志线程独占 stderr.buffer，
# worker 里 lqms/vendor 的 print 走 sys.stderr 可能抢同一把缓冲锁并卡住；
# 直接重定向到 os fd 2，绕开 Python 层缓冲。
_PROTO_OUT = sys.stdout
sys.stdout = open(os.dup(2), "w", encoding="utf-8", buffering=1)

os.environ.setdefault("MPLBACKEND", "Agg")

# fitdata_runner.py 同目录，Python 直接以脚本启动时会把该目录放进 sys.path；
# 保险起见显式补一次（与 fitdata_runner 自身的 _SERVER_DIR 处理一致）。
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))


def _send(payload: dict) -> None:
    """向协议 stdout 写一行紧凑 JSON 并立即 flush。"""
    _PROTO_OUT.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    _PROTO_OUT.flush()


def _preload() -> None:
    """启动时预热 lqms/torch —— 延迟的大头在这里，之后每次请求都不再付。

    除 import 外还画一张 1x1 dummy 图：matplotlib 字体缓存 / Agg 渲染后端
    第一次 savefig 实测要 ~0.2s，预热后把它从首张正式图里移走。
    """
    import torch  # noqa: F401  lqms.data_process 内部也会 import，显式预热更明确
    from lqms.data_process import dataAnalysisCore as dc  # noqa: F401
    from lqms.data_process import QubitUpdater, fitFuncList  # noqa: F401
    from lqms.data_process.xeb import process_xeb as px  # noqa: F401
    from services.common.config import labrad_connect  # noqa: F401

    import fitdata_runner  # noqa: F401  绘图核心（含 px.XEB / T1 zpa / IQraw 标题分支）

    import matplotlib.pyplot as plt
    import tempfile

    with tempfile.TemporaryDirectory(prefix="qmclaw-plot-warmup-") as td:
        fig, ax = plt.subplots(figsize=(2, 2))
        ax.plot([0, 1], [0, 1])
        fig.savefig(Path(td) / "warmup.png", dpi=150)
        plt.close(fig)


def _handle(req: dict) -> dict:
    cmd = str(req.get("cmd") or "plot").strip().lower()
    req_id = req.get("id")
    if cmd == "ping":
        return {"id": req_id, "success": True, "pong": True}
    if cmd != "plot":
        return {"id": req_id, "success": False, "error": f"未知 worker 命令: {cmd}"}

    # 去掉协议字段，剩下就是 fitdata_runner.run_plot_request 的 req
    plot_req = {k: v for k, v in req.items() if k not in {"id", "cmd"}}
    try:
        import fitdata_runner

        result = fitdata_runner.run_plot_request(plot_req)
    except Exception as exc:  # noqa: BLE001 - 单请求失败不能杀死常驻 worker
        result = {
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-2000:],
        }
    return {"id": req_id, **result}


def main() -> None:
    try:
        _preload()
    except Exception as exc:  # noqa: BLE001 - 预加载失败也回报一次，让上层降级
        _send({"ready": False, "error": f"{type(exc).__name__}: {exc}",
               "traceback": traceback.format_exc()[-2000:]})
        return

    _send({"ready": True, "pid": os.getpid()})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("请求必须是 JSON 对象")
        except Exception as exc:  # noqa: BLE001
            _send({"id": None, "success": False, "error": f"无效请求 JSON: {exc}"})
            continue
        _send(_handle(req))


if __name__ == "__main__":
    main()
