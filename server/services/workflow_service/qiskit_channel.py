"""qiskit 通道：让 workflow 的实验/读出/分析节点在**没有真机**的机器上真跑。

为什么需要这一层
----------------
宿主 ``WorkflowService`` 的 experiment / contrast 节点最终都走
``_run_quantum_job`` → lqcs 适配器 ``submit_and_wait`` → ``POST /execute``。
那条路请求体里不带 ``_force_backend``，所以在 ``mode=auto`` 且 LabRAD 未连接的
演示机上，它一定被 quantum_service 的写闸门 / degraded 分支挡下：流程只会
"跑了一遍但什么也没测"。

quantum_service 侧其实早就有真正的执行通道：``POST /qiskit/run`` 用 qiskit/Aer
在本机跑实验（**写闸门豁免、不受 mode 影响**），返回 metrics / data / plotPath。
本模块就是把这个通道接到 workflow 节点语义上：

* ``experiment`` —— 真跑 qiskit 实验，返回 metrics + plotPath + 一个合成的
  ``dataset_id``（qiskit 没有真机数据集编号，但 read/analyze 节点按契约要一个
  正整数才能往下走）；
* ``contrast``（DSL 的 ``read``）—— 不再去硬件上重新读出，而是拿上游 experiment
  的 metrics 经 ``services.common.metric_convert.to_evidence`` 换算成 ``contrast``；
* ``analyze`` —— 同样按统一口径换算（``t1_us`` / ``t2_star_us`` /
  ``xeb_gate_fidelity`` …），不依赖 analysis_service ``/fit``（演示机上 :3004 是
  degraded 的）。

三条不变式
----------
1. **只有模拟**：所有结果的 ``source`` 都是 ``"sim"``，且 ``simulated=True``。
   演示流程写证据时据此标 ``source="sim"``，绝不能被当成真机实测。
2. **缺就是缺**：换算不出来就返回 ``failed`` 并写清原因，不补默认值
   （口径唯一真源是 ``services/common/metric_convert.py``）。
3. **形状要对**：节点结果必须带 ``dataset_id`` / ``metrics`` / ``plotPath``，
   且不能带 ``error`` 键或 ``success=False`` —— 否则上游 ``wrap_result``
   会把节点判成失败，后续节点连锁 SKIPPED。
"""
from __future__ import annotations

import itertools
import json
import threading
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

#: quantum_service 的 qiskit 执行端点（本机默认端口 3003）
DEFAULT_QISKIT_URL = "http://localhost:3003/qiskit/run"

#: 默认超时（秒）：一次 t1/xeb 在 Aer 上是秒级，给 300s 与宿主默认节点超时一致
DEFAULT_TIMEOUT = 300.0

#: 本模块接管的节点类型（其余节点原路走宿主既有实现）
HANDLED_NODE_TYPES = ("experiment", "contrast", "analysis", "analyze")

#: 合成数据集编号起点。真机台账里的数据集号是正的小整数，这里从一个明显不同的
#: 区间开始，看报表就能一眼分辨"这是模拟产出的占位编号"。
SIM_DATASET_BASE = 900001

_dataset_counter = itertools.count(SIM_DATASET_BASE)
_dataset_lock = threading.Lock()

#: DSL 的 ``fn`` → qiskit 实验注册名。
#:
#: 两个别名（``sq.ramsey_df`` / ``sq.spectroscopy_iq``）与 quantum_service 的
#: ``QISKIT_EXPERIMENT_ALIASES`` 保持一致：DSL 侧沿用厂商写法，落到 qiskit 时改名。
KIND_BY_FN: Dict[str, str] = {
    "sq.spectroscopy": "spectroscopy",
    "sq.spectroscopy_iq": "pulsed_spec",
    "sq.pulsed_spec": "pulsed_spec",
    "sq.piamp": "piamp",
    "sq.iqraw": "iqraw",
    "sq.single_shot": "single_shot",
    "sq.t1": "t1",
    "sq.ramsey": "ramsey",
    "sq.ramsey_df": "ramsey",
    "sq.xeb": "xeb",
    "sq.allxy": "allxy",
    "sq.swap": "swap",
    "sq.s21": "s21",
    "sq.s21_dis": "s21_dis",
    "sq.drag_calibrate": "drag_calibrate",
    "cz.dcz": "cz.dcz",
}


def _log(msg: str) -> None:
    """带前缀的日志（与 server.py 的 ``_log`` 同前缀，方便按服务筛）。"""
    try:
        print(f"[workflow_service] [qiskit_channel] {msg}", flush=True)
    except Exception:  # pragma: no cover - 日志永远不该让流程失败
        pass


# ── HTTP ──────────────────────────────────────────────────────────────────────
def _post_json(url: str, payload: Dict[str, Any], timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """POST 一个 JSON 并解析 JSON 响应（单测直接替换本函数）。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw)
    except Exception as exc:
        raise ValueError(f"qiskit 服务返回非 JSON（{exc}）：{raw[:200]!r}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"qiskit 服务返回的不是对象：{raw[:200]!r}")
    return parsed


# ── 工具 ──────────────────────────────────────────────────────────────────────
def experiment_kind(fn: str) -> Optional[str]:
    """DSL 的 ``fn``（``sq.t1`` / ``cz.dcz``）→ qiskit 实验名；认不出返回 None。"""
    raw = str(fn or "").strip()
    if not raw:
        return None
    if raw in KIND_BY_FN:
        return KIND_BY_FN[raw]
    # 兜底：去掉命名空间后同名即认为可跑（新增实验只要 qiskit 侧注册过就能用）
    name = raw.split(".", 1)[1] if "." in raw else raw
    try:
        from ..quantum_service.qiskit_experiments import get_spec  # type: ignore
        if get_spec(name) is not None:
            return name
    except Exception:
        pass
    return None


def next_sim_dataset() -> int:
    """分配一个合成数据集编号（单进程递增，便于在报表里追踪是哪一次模拟）。"""
    with _dataset_lock:
        return next(_dataset_counter)


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _evidence_from_metrics(metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """运行指标 → 证据键（口径统一走 ``services.common.metric_convert``）。"""
    from ..common.metric_convert import to_evidence
    return to_evidence(metrics)


def _qubit_of(config: Dict[str, Any], context: Dict[str, Any]) -> str:
    qubit = config.get("qubit")
    if isinstance(qubit, str) and qubit and "{{" not in qubit:
        return qubit
    env = (context or {}).get("__env__") if isinstance(context, dict) else None
    if isinstance(env, dict) and isinstance(env.get("qubit"), str):
        return env["qubit"]
    return str(qubit or "")


# ── 节点执行 ──────────────────────────────────────────────────────────────────
def run_experiment(config: Dict[str, Any], context: Dict[str, Any],
                   *, url: str = DEFAULT_QISKIT_URL, timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """experiment 节点：在 qiskit/Aer 上真跑一次，返回节点结果。"""
    fn = str(config.get("fn") or "").strip()
    kind = experiment_kind(fn)
    if not kind:
        return {
            "status": "failed",
            "error": f"qiskit 通道不认识实验 {fn!r}（{len(KIND_BY_FN)} 个已知 fn）",
            "source": "sim",
        }
    qubit = _qubit_of(config, context)
    if not qubit:
        return {"status": "failed", "error": "experiment 节点缺 qubit", "source": "sim"}
    qubits = config.get("qubits")
    if isinstance(qubits, (list, tuple)) and qubits:
        qubits = [str(q) for q in qubits]
    else:
        qubits = [qubit]
    params = config.get("params")
    payload: Dict[str, Any] = {
        "experiment": kind,
        "qubit": qubit,
        "qubits": qubits,
        "params": dict(params) if isinstance(params, dict) else {},
    }
    shots = config.get("shots")
    if shots is not None:
        payload["shots"] = shots

    try:
        result = _post_json(url, payload, timeout=timeout)
    except Exception as exc:
        return {"status": "failed", "error": f"qiskit 执行失败: {type(exc).__name__}: {exc}",
                "source": "sim", "experiment_type": kind, "qubit": qubit}

    status = str(result.get("status") or "")
    if status != "qiskit_completed":
        reason = result.get("error") or status or "未知错误"
        return {"status": "failed", "error": f"qiskit 未完成（{status or 'no-status'}）：{reason}",
                "source": "sim", "experiment_type": kind, "qubit": qubit}

    metrics = result.get("metrics")
    metrics = dict(metrics) if isinstance(metrics, dict) else {}
    plot_path = result.get("plotPath")
    dataset = next_sim_dataset()
    _log(f"experiment {fn}→{kind} qubit={qubit} dataset={dataset} "
         f"metrics={sorted(metrics)[:6]} plot={plot_path}")
    out: Dict[str, Any] = {
        "status": "completed",
        "dataset_id": dataset,
        "dataset": dataset,
        "metrics": metrics,
        "experiment_type": kind,
        "qubit": qubit,
        "qubits": qubits,
        "backend": "qiskit",
        "simulated": True,
        "source": "sim",
        "stdout": str(result.get("stdout") or ""),
    }
    if plot_path:
        out["plotPath"] = plot_path
    return out


def _upstream_results(node: Any, context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """沿 ``node.depends`` 收集上游节点结果（只取 dict）。"""
    out: List[Dict[str, Any]] = []
    for dep_id in getattr(node, "depends", []) or []:
        item = (context or {}).get(dep_id)
        if isinstance(item, dict):
            out.append(item)
    return out


def _upstream_metrics(node: Any, context: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[int]]:
    """找最近一个带 metrics 的上游实验结果，返回 ``(metrics, dataset_id)``。"""
    for item in _upstream_results(node, context):
        metrics = item.get("metrics")
        if isinstance(metrics, dict) and metrics:
            dataset = item.get("dataset_id") or item.get("dataset")
            try:
                dataset = int(dataset) if dataset is not None else None
            except (TypeError, ValueError):
                dataset = None
            return metrics, dataset
    return None, None


def run_contrast(node: Any, config: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """contrast（``read``）节点：用上游实验的 metrics 换算对比度，不再上硬件重读。"""
    metrics, dataset = _upstream_metrics(node, context)
    if not metrics:
        return {
            "status": "failed",
            "error": "qiskit 通道的 read 节点拿不到上游实验指标（depends 里没有带 metrics 的结果）",
            "source": "sim",
        }
    evidence, notes = _evidence_from_metrics(metrics)
    contrast = _num(evidence.get("contrast"))
    if contrast is None:
        return {
            "status": "failed",
            "error": f"上游指标里没有可换算成 contrast 的量（现有键：{sorted(metrics)}）",
            "source": "sim",
            "metrics": metrics,
        }
    threshold = _num(config.get("threshold"))
    threshold = 0.2 if threshold is None else threshold
    snr = _num(metrics.get("SNR"))
    kind = str(config.get("kind") or "IQraw")
    out: Dict[str, Any] = {
        "status": "completed",
        "contrast": contrast,
        "value": contrast,
        "threshold": threshold,
        "passed": contrast >= threshold,
        "kind": kind,
        "qubit": _qubit_of(config, context),
        "metrics": {"contrast": contrast, "threshold": threshold,
                    "passed": contrast >= threshold, **({"snr": snr} if snr is not None else {})},
        "source": "sim",
        "simulated": True,
        "backend": "qiskit",
        "notes": notes,
        "stdout": f"[QISKIT] contrast={contrast:.4f}（阈值 {threshold:g}）",
    }
    if dataset is not None:
        out["dataset_id"] = dataset
    _log(f"read qubit={out['qubit']} contrast={contrast:.4f} dataset={dataset}")
    return out


def run_analyze(node: Any, config: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """analyze 节点：本地按统一口径换算（不依赖 analysis_service ``/fit``）。"""
    metrics, dataset = _upstream_metrics(node, context)
    if not metrics:
        return {
            "status": "failed",
            "error": "qiskit 通道的 analyze 节点拿不到上游实验指标",
            "source": "sim",
        }
    evidence, notes = _evidence_from_metrics(metrics)
    if not evidence:
        return {
            "status": "failed",
            "error": f"上游指标没有可换算的证据键（现有键：{sorted(metrics)}）",
            "source": "sim",
            "metrics": metrics,
        }
    out: Dict[str, Any] = {
        "status": "completed",
        "metrics": evidence,
        "raw_metrics": metrics,
        "notes": notes,
        "fit": {"engine": "metric_convert", "model": "unit-conversion", "params": {},
                "r2": _num(evidence.get("r_squared")), "warnings": []},
        "source": "sim",
        "simulated": True,
        "backend": "qiskit",
        "qubit": _qubit_of(config, context),
        "experiment_type": str(config.get("kind") or ""),
        "stdout": "[QISKIT] analyze 本地换算: " + ", ".join(f"{k}={v}" for k, v in evidence.items()),
    }
    if dataset is not None:
        out["dataset_id"] = dataset
    _log(f"analyze qubit={out['qubit']} evidence={sorted(evidence)}")
    return out


# ── 下发前成本估算（模拟后端口径）────────────────────────────────────────────
#
# 为什么需要它：执行器在**任何节点跑之前**先做一次 ``_preflight``
# （``vendor/OpenQWF/qwf/executor.py:976-995``），拿 ``svc._plan_ir(ir)`` 的计划逐条
# 判「预计耗时 > 语句 timeout」就 ``raise Halt``。宿主原来只有 lqcs 适配器的那张
# 耗时表（``sq.t1`` 折成 2582s、``cz.dcz`` 折成 20622s），用在 Aer 上必然误杀：
# 整条 run 一个节点都没跑就 failed，后续全 SKIPPED。
#
# 这里给模拟后端一张**实测口径**的表：每个实验在 Aer 上是秒级，点数是请求自己给的。
# 表里都是"本机实测的保守上界"，宁可报大不报小，但绝不能再报成小时级。

#: 各实验在 Aer 上的基准耗时（秒，含线路构建与采样）
SIM_SECONDS: Dict[str, float] = {
    "iqraw": 6.0,
    "spectroscopy": 8.0,
    "pulsed_spec": 8.0,
    "piamp": 8.0,
    "t1": 10.0,
    "ramsey": 12.0,
    "xeb": 25.0,
    "allxy": 12.0,
    "single_shot": 6.0,
    "swap": 20.0,
    "s21": 10.0,
    "s21_dis": 12.0,
    "drag_calibrate": 20.0,
    "cz.dcz": 15.0,
}

#: 认不出实验名时用的兜底耗时（秒）
SIM_SECONDS_DEFAULT = 15.0

#: 点数缺省值（与 qiskit 侧 `_build_request` 的钳位默认同量级）
SIM_POINTS_DEFAULT = 51


class SimPlanAdapter:
    """给 ``vendor/OpenQWF/qwf/plan.py`` 用的**模拟后端**适配器。

    vendor 只按协议取三个方法（见 ``plan.py:104-124``）：

    * ``estimate_points(fn, params)`` —— 扫描点数；
    * ``write_effects(fn, params)`` —— 会不会改硬件参数；
    * ``estimate_runtime(fn, params)`` —— 预计耗时。

    模拟后端不写任何硬件参数，点数与耗时都按请求本身估算。
    """

    def estimate_points(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        kind = experiment_kind(fn) or ""
        try:
            points = int((params or {}).get("points") or SIM_POINTS_DEFAULT)
        except (TypeError, ValueError):
            points = SIM_POINTS_DEFAULT
        return {
            "points": max(2, points),
            "note": f"qiskit 模拟：{kind or fn} 按请求点数执行（Aer 同步跑）",
            "defaults": [],
        }

    def write_effects(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "mode": "never",
            "writes": [],
            "effective": False,
            "reason": "qiskit 模拟不改任何硬件参数（结果只回传给调用方）",
        }

    def estimate_runtime(self, fn: str, params: Dict[str, Any]) -> Dict[str, Any]:
        kind = experiment_kind(fn) or ""
        base = SIM_SECONDS.get(kind, SIM_SECONDS_DEFAULT)
        try:
            points = int((params or {}).get("points") or SIM_POINTS_DEFAULT)
        except (TypeError, ValueError):
            points = SIM_POINTS_DEFAULT
        # 身上的耗时随点数线性增长，但斜率很缓（Aer 一次采样几十毫秒）
        seconds = round(base + max(0, points - 51) * 0.02, 1)
        return {"seconds": seconds, "adaptive": False, "confidence": "measured"}


def plan_adapter() -> SimPlanAdapter:
    """给宿主 ``_plan_ir`` 用的适配器工厂（测试可直接替换本函数）。"""
    return SimPlanAdapter()


def execute(node: Any, context: Dict[str, Any], *,
            url: str = DEFAULT_QISKIT_URL, timeout: float = DEFAULT_TIMEOUT) -> Optional[Dict[str, Any]]:
    """按节点类型分派；不归本模块管的类型返回 ``None``（调用方原路走）。"""
    node_type = str(getattr(node, "type", "") or "")
    if node_type not in HANDLED_NODE_TYPES:
        return None
    config = dict(getattr(node, "config", None) or {})
    if node_type == "experiment":
        return run_experiment(config, context, url=url, timeout=timeout)
    if node_type == "contrast":
        return run_contrast(node, config, context)
    return run_analyze(node, config, context)
