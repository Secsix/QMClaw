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
    {"dataset_num": 4, "session": ["", "LQHL", "test", "20251103_LD_SQ"],
     "output": "D:/qmclaw/web/public/plots/xxx.png",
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

# 子进程由 lqcs env 解释器直接跑脚本，sys.path 不含 server 目录；
# 手动补上，才能 import services.common.config（与 qiskit_backend 设 PYTHONPATH 同理）。
_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

os.environ.setdefault("MPLBACKEND", "Agg")
import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt

try:
    import numpy as np
except ImportError:  # 只影响 2D 自绘分支；1D 厂商路径不依赖 numpy
    np = None


def _plot_t1_zpa_2d(arr, dataset_name: str, output: Path, session: list) -> tuple[dict, str]:
    """用真实二维 T1/ZPA 数据自绘：turbo 热力图 + 逐 zpa 指数拟合曲线。

    数据布局（LabRAD DataVault 2D T1）：col0=zpa、col1=delay(ns)、
    col2=P1|I、col3=P1|X（最后一个 dependent 列为 T1 信号 P1|X）。
    厂商 ``qter.fitData`` 的 2D T1 拟合器依赖外部 InfoBase 文件，缺失时抛
    ``AttributeError: 'NoneType' object has no attribute 'zpa2freq'``，
    因此这里直接按手册 p28/p53 的口径自绘 2D 图，数据全部来自真实数据集。
    """
    from scipy.optimize import curve_fit

    a = np.asarray(arr, dtype=float)
    zpas = np.unique(a[:, 0])
    delays = np.unique(a[:, 1])
    ycol = a.shape[1] - 1  # 最后一个 dependent 列 = P1|X

    # 组装 heat[zpa_idx, delay_idx]，缺失点留 NaN
    zi = {float(v): i for i, v in enumerate(zpas)}
    di = {float(v): i for i, v in enumerate(delays)}
    heat = np.full((len(zpas), len(delays)), np.nan)
    for row in a:
        try:
            heat[zi[float(row[0])], di[float(row[1])]] = float(row[ycol])
        except (KeyError, IndexError, ValueError):
            continue

    def expdec(t, A, tau, B):
        return A * np.exp(-t / tau) + B

    # 逐 zpa 拟合 P1 = A*exp(-t/T1) + B（手册 §能量弛豫，p53）
    taus = np.full(len(zpas), np.nan)
    rms = np.full(len(zpas), np.nan)
    for i in range(len(zpas)):
        y = heat[i]
        t = delays
        valid = np.isfinite(y)
        if valid.sum() < 5:
            continue
        t, y = t[valid], y[valid]
        # 用首/末各 2 点估计初值，避免噪声把初值带偏
        y0, yinf = float(np.mean(y[:2])), float(np.mean(y[-2:]))
        A0 = abs(y0 - yinf)
        if A0 < 0.05:  # 没有可分辨的衰减信号（纯噪声/平线）不参与拟合
            continue
        try:
            popt, _ = curve_fit(
                expdec, t, y, p0=[A0, 30000.0, yinf],
                bounds=([0, 1000, -1], [2, 200000, 2]), maxfev=20000,
            )
            tau = float(popt[1])
            rms_i = float(np.sqrt(np.mean((expdec(t, *popt) - y) ** 2)))
            # 收敛质量门槛：T1 不贴拟合边界、振幅够大、残差不过大
            if 1200 < tau < 190000 and popt[0] > 0.05 and rms_i < 0.08:
                taus[i] = tau
                rms[i] = rms_i
        except Exception:  # noqa: BLE001 - 单个 zpa 拟合失败不影响整图
            continue

    good = np.isfinite(taus) & (taus >= 1000) & (taus <= 200000)
    metrics = {
        "fit_type": "T1 (ZPA 2D)",
        "zpa_points": int(len(zpas)),
        "delay_points": int(len(delays)),
        "fit_success": int(good.sum()),
        "T1_median_us": float(np.median(taus[good])) if good.any() else None,
        "T1_p10_us": float(np.percentile(taus[good], 10)) if good.any() else None,
        "T1_p90_us": float(np.percentile(taus[good], 90)) if good.any() else None,
        "T1_at_zpa0_us": None,
        "T1_at_zpa0_rms": None,
    }
    # 手册 f10-zpa/T1-zpa 扫描关心 sweet spot (zpa≈0) 的 T1，单独报出
    zero_idx = int(np.argmin(np.abs(zpas)))
    if np.isfinite(taus[zero_idx]):
        metrics["T1_at_zpa0_us"] = float(taus[zero_idx])
        metrics["T1_at_zpa0_rms"] = float(rms[zero_idx])
    metrics = {k: v for k, v in metrics.items() if v is not None}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))
    # 手册 p28：2D 图使用 turbo 色图 + colorbar
    mesh = ax1.pcolormesh(zpas, delays, heat.T, cmap="turbo", shading="auto")
    fig.colorbar(mesh, ax=ax1, label="P1 | X")
    ax1.set_xlabel("ZPA (V)")
    ax1.set_ylabel("delay (ns)")
    ax1.set_title("T1 (ZPA 2D) — P1|X heatmap")
    if good.any():
        ax2.plot(zpas[good], taus[good], "o-", ms=3, lw=1.2, color="tab:blue")
        ax2.set_ylim(0, max(float(np.nanmax(taus[good])) * 1.1, 1))
    ax2.set_xlabel("ZPA (V)")
    ax2.set_ylabel(r"T1 ($\mu$s)")
    ax2.set_title("T1 (ZPA 2D) — T1 vs ZPA")
    ax2.grid(alpha=0.3)
    fig.suptitle(dataset_name or f"dataset T1 (ZPA 2D)", fontsize=11)
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=150, bbox_inches="tight")
    return metrics, "T1 (ZPA 2D)  ·  real vendor data, per-zpa exp fit (lqcs env)"


def run_plot_request(req: dict) -> dict:
    """执行一次厂商绘图请求（单发 CLI 与常驻 worker 共用）。

    req: {"dataset_num": int, "session": [...], "output": str,
          "tool": "fitdata"|"px", "plot_command": str|None}
    """
    import re

    from lqms.data_process import dataAnalysisCore as dc, QubitUpdater, fitFuncList
    from services.common.config import labrad_connect

    # 常驻 worker 会连续处理多个请求：清掉上一张图的 figure，避免 savefig
    # 把旧 figure 一起带上、figure_count 虚高。单发 CLI 调用这里也无害。
    plt.close("all")

    dataset_num = int(req["dataset_num"])
    session = req.get("session") or ["", "LQHL", "test", "20251103_LD_SQ"]
    output = Path(req["output"])
    tool = str(req.get("tool") or "fitdata").strip().lower()
    plot_command = req.get("plot_command")  # 多行命令（import + 厂商绘图表达式）

    cxn = labrad_connect()
    try:
        data = dc.DataLab(session, cxn.data_vault, dv_type="data_vault")
        data.loadDataset(dataset_num)

        dataset_name = str(getattr(data, "dataset_name", "") or "")
        name_lower = dataset_name.lower()
        # XEB 数据集名匹配不到 fitFuncList，必须走 px.XEB（不是 fitData 的 raw 兜底）。
        use_px = tool in {"px", "px.xeb", "xeb"} or "xeb" in name_lower or (
            bool(plot_command) and "px.xeb" in str(plot_command).lower()
        )
        degraded = False
        metrics: dict = {}
        fitter_error: str = ""
        source_label = ""
        res = None  # 2D 自绘分支不产生厂商 fitData 返回值；后面统一 guard

        # T1 一维 vs 二维 ZPA 扫描判别：2D 数据有 4 列（col0=zpa,
        # col1=delay, col2=P1|I, col3=P1|X），1D 只有 3 列（delay + 两路读数）。
        # 不再依赖 dataset 名称/编号——同一比特的两个 T1 数据集画法不同。
        raw0 = getattr(data, "data", None)
        arr0 = np.asarray(raw0) if np is not None and raw0 is not None else None
        is_t1_zpa_2d = (
            not use_px and not plot_command
            and "t1" in name_lower
            and arr0 is not None and arr0.ndim == 2 and arr0.shape[1] >= 4
            and len(np.unique(arr0[:, 0])) > 1  # col0 是 zpa 独立轴，多值才是 2D 扫描
        )

        if is_t1_zpa_2d:
            try:
                metrics, source_label = _plot_t1_zpa_2d(arr0, dataset_name, output, session)
            except Exception as exc:  # noqa: BLE001
                fitter_error = f"{type(exc).__name__}: {exc}"
                print(f"T1 (ZPA 2D) 绘图失败，退化原始数据图：{fitter_error}", file=sys.stderr)
                plt.close("all")
                degraded = True
        elif use_px:
            # ── XEB：lqms.data_process.xeb.process_xeb (px.XEB) ─────────────
            try:
                from lqms.data_process.xeb import process_xeb as px

                if plot_command:
                    # 显式命令：import/赋值 exec，最后一句表达式 eval（收集结果）
                    namespace = {
                        "data": data, "plt": plt, "px": px, "np": __import__("numpy"),
                        "__builtins__": __builtins__,
                    }
                    tree = ast.parse(str(plot_command), "<plot-command>", "exec")
                    body = list(tree.body)
                    head = body[:-1] if body and isinstance(body[-1], ast.Expr) else body
                    if head:
                        exec(compile(ast.Module(body=head, type_ignores=[]), "<plot-command>", "exec"), namespace)
                    if body and isinstance(body[-1], ast.Expr):
                        expr = ast.Expression(body=body[-1].value)
                        ast.fix_missing_locations(expr)
                        res = eval(compile(expr, "<plot-command>", "eval"), namespace)
                    else:
                        res = None
                else:
                    res = px.XEB(data, [dataset_num], collect=True, do_plot=True)

                if isinstance(res, dict):
                    metrics = {k: float(v) for k, v in res.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                elif isinstance(res, tuple) and res and isinstance(res[0], dict):
                    metrics = {
                        str(k): float(v) for k, v in res[0].items()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                    }
                source_label = "px.XEB (lqms vendor, lqcs env)"
            except Exception as exc:  # noqa: BLE001
                fitter_error = f"{type(exc).__name__}: {exc}"
                print(f"px.XEB 失败，退化原始数据图：{fitter_error}", file=sys.stderr)
                plt.close("all")
                degraded = True
        else:
            # ── 其余实验：fitFuncList 决定是否有厂商拟合器 ──────────────────
            has_fitter = any(re.search(p, dataset_name) for p in fitFuncList)
            if has_fitter:
                try:
                    # 旧数据常缺 z pulse amplitude 参数，T1 拟合器会 KeyError；
                    # 用真实历史数据时补 0.0 是可接受的测量条件假设（见 nightly_calib.py）。
                    params = getattr(data, "parameters", None)
                    if isinstance(params, dict) and "z pulse amplitude" not in params:
                        params["z pulse amplitude"] = 0.0

                    qter = QubitUpdater(data, None)
                    if plot_command:
                        namespace = {
                            "data": data, "plt": plt, "qter": qter, "np": __import__("numpy"),
                            "__builtins__": __builtins__,
                        }
                        tree = ast.parse(str(plot_command), "<plot-command>", "exec")
                        body = list(tree.body)
                        head = body[:-1] if body and isinstance(body[-1], ast.Expr) else body
                        if head:
                            exec(compile(ast.Module(body=head, type_ignores=[]), "<plot-command>", "exec"), namespace)
                        if body and isinstance(body[-1], ast.Expr):
                            expr = ast.Expression(body=body[-1].value)
                            ast.fix_missing_locations(expr)
                            res = eval(compile(expr, "<plot-command>", "eval"), namespace)
                        else:
                            res = None
                    else:
                        res = qter.fitData(collect=True, do_plot=True)

                    # qter.fitData 返回 (variables_dict, ndarray)，按变量名抽指标
                    if (
                        isinstance(res, (tuple, list)) and len(res) >= 2
                        and isinstance(res[0], dict) and isinstance(res[0].get("variables"), (list, tuple))
                    ):
                        names = [str(pair[0]) for pair in res[0]["variables"] if isinstance(pair, (list, tuple)) and pair]
                        try:
                            values = np.asarray(res[1]).ravel()
                            for name, value in zip(names, values):
                                try:
                                    metrics[name] = float(value)
                                except (TypeError, ValueError):
                                    pass
                        except Exception:
                            pass

                    # IQraw 厂商图标题默认压在 axes 顶端、与子图叠在一起；
                    # 参考 nightly_calib.py:65-73，抬到 figure 顶部居中。
                    if "iqraw" in name_lower or "iq raw" in name_lower:
                        for text in plt.gcf().texts:
                            pos = text.get_position()
                            if pos and float(pos[1]) >= 0.90:
                                text.set_position((0.5, 1.02))
                                text.set_ha("center")
                                text.set_va("bottom")

                    source_label = "qter.fitData  ·  real vendor (lqcs env)"
                except Exception as exc:  # noqa: BLE001
                    fitter_error = f"{type(exc).__name__}: {exc}"
                    print(f"fitData 失败，退化原始数据图：{fitter_error}", file=sys.stderr)
                    plt.close("all")
                    degraded = True
            else:
                degraded = True

        if degraded:
            raw = getattr(data, "data", None)
            fig0, ax0 = plt.subplots()
            try:
                arr = np.asarray(raw)
                if arr.ndim >= 2 and arr.shape[1] >= 2:
                    for col in range(1, min(arr.shape[1], 6)):
                        ax0.plot(arr[:, 0], arr[:, col], linewidth=0.8, label=f"col{col}")
                    ax0.legend(fontsize=7)
                elif arr.ndim == 1:
                    ax0.plot(arr, linewidth=0.8)
            except Exception:
                ax0.text(0.5, 0.5, "raw data unavailable", ha="center")
            ax0.set_title(dataset_name or f"dataset {dataset_num}")

        figs = plt.get_fignums()
        if not figs:
            raise RuntimeError("绘图没有生成 figure（do_plot=True 未生效？）")

        fig = plt.figure(figs[-1])
        # 明确标注来源，避免把厂商真图和离线/模拟图混为一谈
        fig.text(
            0.99, 0.01,
            "raw data (no matching fitter)  ·  lqcs env" if degraded
            else (source_label or "qter.fitData  ·  real vendor (lqcs env)"),
            ha="right", va="bottom", fontsize=8, color="gray",
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, dpi=150, bbox_inches="tight")

        if degraded:
            return {
                "success": True,
                "source": "raw data plot (fitter unavailable, lqcs env)",
                "dataset_num": dataset_num,
                "dataset_name": dataset_name,
                "session": session,
                "image_path": str(output),
                "metrics": {
                    "fitter": "none",
                    "dataset_name": dataset_name,
                    "fitter_error": fitter_error or "no matching fitter for dataset name",
                },
                "figure_count": len(figs),
                "degraded": True,
            }

        # qter.fitData 返回 (variables_dict, ndarray)：
        # res[0]['variables'] = [('freq','GHz'), ('separation',''), ('SNR',''), ...]
        # res[1] = 对应数值的 (N,1) 数组。按变量名一一配对抽指标。
        if (
            isinstance(res, (tuple, list)) and len(res) >= 2
            and isinstance(res[0], dict) and isinstance(res[0].get("variables"), (list, tuple))
        ):
            names = [str(pair[0]) for pair in res[0]["variables"] if isinstance(pair, (list, tuple)) and pair]
            try:
                values = np.asarray(res[1]).ravel()
                for name, value in zip(names, values):
                    try:
                        metrics[name] = float(value)
                    except (TypeError, ValueError):
                        pass
            except Exception:
                pass

        return {
            "success": True,
            "source": source_label or "qter.fitData (lqcs env subprocess)",
            "dataset_num": dataset_num,
            "dataset_name": str(getattr(data, "dataset_name", "") or ""),
            "session": session,
            "image_path": str(output),
            "metrics": metrics,
            "figure_count": len(figs),
        }
    finally:
        try:
            cxn.disconnect()
        except Exception:
            pass


def main() -> dict:
    """单发 CLI 入口：读请求 JSON 文件 → run_plot_request → 写结果 JSON 文件。"""
    request_path = Path(sys.argv[1])
    result_path = Path(sys.argv[2])
    # utf-8-sig 同时兼容带/不带 BOM 的请求文件（PowerShell 写出来的常带 BOM）
    req = json.loads(request_path.read_text(encoding="utf-8-sig"))
    return run_plot_request(req)


if __name__ == "__main__":
    try:
        payload = main()
    except Exception as exc:  # noqa: BLE001 - 子进程把错误写回文件，不污染 stdout
        payload = {
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-2000:],
        }
    Path(sys.argv[2]).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
