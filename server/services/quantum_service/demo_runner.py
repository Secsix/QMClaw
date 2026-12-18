"""控制台演示剧本的编排器（server/services/quantum_service/demo_runner.py）。

一条演示 = 一串阶段（阶段定义见 ``services/common/demo_scenario.py``）：

* **单比特阶段**：把 QWF 交给 workflow_service（:3008）跑（dryRun 演练，不碰硬件），
  把返回的 metrics 换算成状态机认的证据键，写进「演练证据」通道（写在比特名下）。
* **CZ 阶段**：在本进程用 qiskit 模拟后端跑 ``cz.dcz``，probe 决定取哪类证据
  （phase / frame / leakage / fidelity），指标标 ``source=sim``，
  写进 pair 命名空间（``q0+q1``）的演练证据。
* 每跑完一个阶段就落一次状态快照（比特状态 + pair 状态），
  前端「演示进度」直接读这些快照。

红线：本模块**只写演练证据通道**；不改配置、不碰 vendor/OpenQWF、不开关硬件写闸门，
也**不把模拟结果说成台账实测**（CZ 指标一律 source=sim，脚本口径一律 source=script/demo）。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..common.demo_scenario import build_scenario, scenario_labels

SERVER_ROOT = Path(__file__).resolve().parents[2]
SERVICES_CONFIG = SERVER_ROOT / "config" / "services.json"
REPORT_DIR = SERVER_ROOT / "data" / "demo_reports"

#: 演练证据默认有效期（秒）——与 tools/demo_control_console.py 保持一致
DEFAULT_TTL_S = 8 * 3600.0
#: 默认耦合器（真机上的耦合器名，演示用）
DEFAULT_COUPLER = "c2"
#: 默认演示比特
DEFAULT_QUBITS: Tuple[str, ...] = ("q0", "q1")
#: workflow_service 的单次 HTTP 超时（秒）
WORKFLOW_HTTP_TIMEOUT = 60.0
#: workflow_service 的单阶段等待上限（秒）
WORKFLOW_WAIT_TIMEOUT = 180.0
#: CZ 模拟的相位扫描点数（与 state_machine.json 的 CZ 边参数一致）
CZ_PHASE_POINTS = 9
#: 单比特阶段的 QWF 函数 → qiskit 模拟后端的实验 kind。
#: 演练阶段除了走 workflow dryRun（换指标、留运行记录），还要另跑一次同族模拟实验
#: 出图；dryRun 只给合成指标、不出图，所以图的来源是这个映射。
SIM_KIND_BY_FN: Dict[str, str] = {
    "sq.spectroscopy": "spectroscopy",
    "sq.piamp": "piamp",
    "sq.iqraw": "iqraw",
    "sq.t1": "t1",
    "sq.ramsey_df": "ramsey_df",
    "sq.xeb": "xeb",
}

_JOBS: Dict[str, Dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()


def _log(msg: str) -> None:
    print(f"[demo_runner] {msg}", flush=True)


# ── 配置 / HTTP ────────────────────────────────────────────────────────────


def workflow_base() -> str:
    """workflow_service 的基地址（读 config/services.json，拿不到就退回默认端口）。"""
    host, port = "localhost", 3008
    try:
        raw = SERVICES_CONFIG.read_text(encoding="utf-8")
        conf = json.loads(raw)
        entry = (conf.get("services") or {}).get("workflow") or {}
        host = str(entry.get("host") or host)
        port = int(entry.get("port") or port)
    except Exception as exc:  # noqa: BLE001 —— 配置读不到不该让演示整个挂掉
        _log(f"读 services.json 失败（用默认 {host}:{port}）：{exc}")
    return f"http://{host}:{port}"


def _http_json(url: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Any:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:  # 4xx/5xx 也可能带 JSON 说明
        body = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{url} → HTTP {exc.code}: {body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{url} 连不上：{exc.reason}") from exc
    try:
        return json.loads(body) if body else {}
    except json.JSONDecodeError:
        raise RuntimeError(f"{url} 返回的不是 JSON：{body[:300]}")


# ── workflow 侧：提交 / 轮询 / 取指标 ───────────────────────────────────────


def submit_workflow(
    text: str,
    qubit: str,
    *,
    base: Optional[str] = None,
    timeout: float = WORKFLOW_HTTP_TIMEOUT,
    dry_run: bool = True,
    backend: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """parse_qwf → run_ir，返回 ``(workflow_id, started)``。

    ``backend="qiskit"`` 会让宿主 workflow_service 把实验/读出/分析节点改走
    本地 qiskit 通道（``server/services/workflow_service/qiskit_channel.py``），
    这样在没有真机的机器上也能**真跑**整条剧本（dryRun 只给合成指标，演示不用）。
    """
    root = (base or workflow_base()).rstrip("/")
    parsed = _http_json(f"{root}/workflows/parse_qwf", {"text": text}, timeout=timeout)
    if not parsed.get("ok"):
        raise RuntimeError(f"parse_qwf 失败：{parsed.get('error') or parsed}")
    ir = parsed.get("ir") or {}
    context: Dict[str, Any] = {"qubit": qubit}
    if backend:
        context["backend"] = backend
    started = _http_json(
        f"{root}/workflows/run_ir",
        {"ir": ir, "context": context, "dryRun": bool(dry_run), "backend": backend or ""},
        timeout=timeout,
    )
    if not started.get("ok"):
        raise RuntimeError(f"run_ir 失败：{started.get('error') or started}")
    workflow_id = started.get("workflowId") or started.get("id") or (ir.get("id") or "")
    return str(workflow_id), started


def wait_workflow(
    workflow_id: str,
    *,
    base: Optional[str] = None,
    timeout: float = WORKFLOW_WAIT_TIMEOUT,
    poll: float = 1.0,
) -> Dict[str, Any]:
    """轮询到终态（completed / failed / cancelled …），超时抛 TimeoutError。"""
    root = (base or workflow_base()).rstrip("/")
    deadline = time.time() + max(1.0, timeout)
    last: Dict[str, Any] = {}
    while time.time() < deadline:
        last = _http_json(f"{root}/workflows/status", {"workflowId": workflow_id}, timeout=timeout)
        status = str(last.get("status") or "").lower()
        if status in ("completed", "failed", "cancelled", "aborted", "error", "needs_human"):
            return last
        time.sleep(poll)
    raise TimeoutError(f"等待运行 {workflow_id} 超时（{timeout:.0f}s），最后状态：{last.get('status')}")


def collect_metrics(run: Dict[str, Any]) -> Dict[str, Any]:
    """从运行节点里收集数值型 metrics。"""
    metrics: Dict[str, Any] = {}
    for node in run.get("nodes") or []:
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        for key, value in (result.get("metrics") or {}).items():
            if key not in metrics and isinstance(value, (int, float, bool)):
                metrics[key] = value
    return metrics


def collect_plot_paths(run: Dict[str, Any]) -> List[str]:
    """从运行节点里收集实验图像路径（去重、保序）。

    qiskit 通道的实验节点把图放在 ``result.plotPath``（同时进 ``artifacts.plot``），
    这里两处都认，保证宿主换结构时也不至于丢图。
    """
    paths: List[str] = []
    for node in run.get("nodes") or []:
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        artifacts = result.get("artifacts") if isinstance(result.get("artifacts"), dict) else {}
        for candidate in (result.get("plotPath"), artifacts.get("plot")):
            text = str(candidate or "").strip()
            if text and text not in paths:
                paths.append(text)
    return paths


#: 这些状态说明节点**没有真的执行过**（被跳过 / 还没轮到 / 没有状态）。
_UNEXECUTED_NODE_STATES = {"skipped", "pending", "queued", "waiting", ""}


def run_error_of(run: Dict[str, Any]) -> Optional[str]:
    """这次运行真正的**失败原因**（拿不到就 None）。

    执行器把 `needs_human` 的"停下来等人"也塞在基线的 `error` 字段里，
    内容就是 `ask` 节点的提问原文。直接当失败原因显示会在界面上变成
    "失败：是否把这颗比特…"，把设计行为报成故障。
    """
    status = str((run or {}).get("status") or "").strip().lower()
    if status in ("completed", "needs_human"):
        return None
    text = str((run or {}).get("error") or "").strip()
    return text or None


def node_digest(run: Dict[str, Any]) -> str:
    """把节点执行情况压成一行（``experiment×2/contrast×2/...``），给人看覆盖率。

    **只数真的跑过的节点**：早期版本把所有节点（含 ``skipped``）都计入，于是
    "第二节点就 failed、后面全 skip"的 workflow 也会显示成
    ``experiment×2／contrast×2／analyze×1…``，把故障藏了起来。
    现在被跳过的节点单独记一笔（``跳过 N``），失败的也单独标出来。
    """
    counts: Dict[str, int] = {}
    skipped = 0
    failed = 0
    for node in run.get("nodes") or []:
        ntype = str(node.get("type") or node.get("nodeType") or "").strip()
        if not ntype:
            continue
        state = str(node.get("status") or "").strip().lower()
        if state in _UNEXECUTED_NODE_STATES:
            skipped += 1
            continue
        counts[ntype] = counts.get(ntype, 0) + 1
        if state in ("failed", "error", "timeout", "cancelled", "aborted"):
            failed += 1
    parts = [f"{k}×{v}" for k, v in counts.items()]
    if skipped:
        parts.append(f"跳过{skipped}")
    if failed:
        parts.append(f"失败{failed}")
    return "／".join(parts)


# ── 证据换算 ───────────────────────────────────────────────────────────────


def _to_evidence(metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """把实验 metrics 换算成状态机证据键（口径统一走 services.common.metric_convert）。"""
    from ..common.metric_convert import to_evidence

    return to_evidence(metrics)


def evidence_from_metrics(
    stage: Dict[str, Any],
    metrics: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """从**本次运行的指标**换算证据。

    返回 ``(evidence, notes, missing)``：

    * ``evidence`` —— 换算得出来的证据键（只写这些）；
    * ``missing`` —— 换算不出来的键（**不补值**，由调用方标 degraded）；
    * ``notes`` —— 给人看的说明。

    这里**绝不**用脚本口径的值补缺键：状态机图要停在真实位置，
    补出来的键会把「还没测」画成「已经测过」。
    """
    wanted = list(stage.get("wanted_evidence") or [])
    notes: List[str] = []
    if not metrics:
        notes.append("本次运行没有可换算的状态机指标")
        return {}, notes, list(wanted)

    derived, derived_notes = _to_evidence(metrics)
    notes.extend(derived_notes)
    picked = {key: derived[key] for key in wanted if key in derived}
    missing = [key for key in wanted if key not in picked]
    if missing:
        notes.append(
            "本次运行的指标里换算不出这些键（不补值，状态会停在真实位置）：" + ", ".join(missing)
        )
    return picked, notes, missing


def evidence_from_script(stage: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """脚本口径证据（仅用于 mode="script"：明确标成演练值，不是台账实测）。"""
    script = dict(stage.get("script_evidence") or {})
    return script, ["采用脚本口径（演练值，不是台账实测）"]


def write_evidence(
    service: Any,
    name: str,
    values: Dict[str, Any],
    *,
    source: str,
    note: str,
    ttl_s: float,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """写演练证据（走 quantum_service 的证据通道，和 HTTP 入口同一条路）。"""
    if not values:
        return {"success": False, "reason": "没有证据可写"}
    result = service._handle_qubit_evidence(  # noqa: SLF001 —— 同包内复用同一条写路径
        {
            "name": name,
            "entries": values,
            "source": source,
            "ttl_s": ttl_s,
            "note": note,
            "run_id": run_id,
        }
    )
    return {
        "success": bool(result.get("success")),
        "name": result.get("name") or name,
        "written": result.get("written") or [],
        "path": result.get("path"),
        "error": result.get("error"),
    }


# ── 阶段执行 ───────────────────────────────────────────────────────────────


def _run_qubit_stage(service: Any, stage: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """单比特阶段：QWF 通过宿主 qiskit 通道**真跑**（dryRun=False）→ 指标换算证据 → 写演练证据。

    指标、图像都取自这一次 workflow 运行（``backend=qiskit``：实验节点在宿主里
    改走 :3003 ``/qiskit/run``，read/analyze 节点从上游指标本地换算）。只有
    workflow 完全没给指标/图时才回退成"单条本进程模拟实验"，并在 notes 里说明。
    """
    qubit = stage["qubits"][0]
    mode = job["params"]["mode"]
    base = job["params"].get("workflow_base")
    wait_s = float(job["params"].get("workflow_timeout") or WORKFLOW_WAIT_TIMEOUT)
    notes: List[str] = []
    metrics: Dict[str, Any] = {}
    workflow_id: Optional[str] = None
    run_status: Optional[str] = None
    plot_paths: List[str] = []
    node_digest_text = ""
    run_error: Optional[str] = None
    fell_back = False

    if mode == "run":
        try:
            workflow_id, _started = submit_workflow(
                stage["qwf"],
                qubit,
                base=base,
                dry_run=False,
                backend="qiskit",
            )
            notes.append(
                f"QWF 已提交（workflowId={workflow_id}，backend=qiskit：实验节点改走宿主 qiskit 通道真跑）"
            )
            run = wait_workflow(workflow_id, base=base, timeout=wait_s)
            run_status = str(run.get("status") or "")
            run_error = run_error_of(run)
            metrics = collect_metrics(run)
            plot_paths = collect_plot_paths(run)
            digest = node_digest(run)
            node_digest_text = digest
            if digest:
                notes.append(f"节点执行：{digest}")
            notes.append(
                f"运行状态 {run_status or '未知'}｜数值指标 {len(metrics)} 个｜图像 {len(plot_paths)} 张"
            )
            if run_error:
                # 只说"运行未走完"没法查原因（用户 2026-12-01 反馈），把基线的
                # error 原文带进 notes，报告与前端都能直接看到。
                notes.append(f"运行报错：{run_error}")
            if run_status == "needs_human":
                notes.append("末尾 ask 节点停在 needs_human：演示到此等人拍板（不是失败）")
            elif run_status not in ("completed", "needs_human"):
                notes.append(f"运行未走完（{run_status}）：证据只按已拿到的指标写，缺的不补")
        except Exception as exc:  # noqa: BLE001 —— 后端不可用不该让整条演示挂掉
            notes.append(f"QWF 提交/运行未成功：{exc}")
    else:
        notes.append("script 模式：不提交 QWF，直接用脚本口径证据")

    if mode == "run" and not metrics:
        # 兜底：workflow 一个指标都没给（服务没重启到带 qiskit 通道的版本等），
        # 就用本进程单条模拟实验把图和指标补上，并在 notes 里标注来源。
        fell_back = True
        fb_metrics, fb_plot, fb_notes = _single_sim_fallback(
            service, stage, qubit, reason=run_error
        )
        notes.extend(fb_notes)
        metrics = fb_metrics
        if fb_plot:
            plot_paths = plot_paths or [fb_plot]
    elif mode == "script":
        # script 模式不提交 QWF，但演示每一步都要出图（用户 2026-11-30 反馈）：
        # 证据值仍用脚本口径，图和 sim_metrics 用本进程单条模拟实验补上。
        fell_back = True
        fb_metrics, fb_plot, fb_notes = _single_sim_fallback(
            service, stage, qubit, reason="script 模式不跑 QWF"
        )
        notes.extend(fb_notes)
        metrics = fb_metrics
        if fb_plot:
            plot_paths = plot_paths or [fb_plot]

    missing: List[str] = []
    if mode == "run":
        evidence, ev_notes, missing = evidence_from_metrics(stage, metrics)
        source = "demo"
    else:
        evidence, ev_notes = evidence_from_script(stage)
        source = "script"
    notes.extend(ev_notes)
    written = write_evidence(
        service,
        qubit,
        evidence,
        source=source,
        note=f"演示阶段 {stage['index']}：{stage['title']}（source={source}，非台账实测）",
        ttl_s=float(job["params"].get("ttl_s") or DEFAULT_TTL_S),
        run_id=workflow_id,
    )
    return {
        "status": "done",
        "evidence": evidence,
        "evidence_source": source,
        "evidence_write": written,
        "notes": notes,
        "metrics": metrics,
        "sim_metrics": metrics if fell_back else {},
        "workflow_metrics": {} if fell_back else dict(metrics),
        "evidence_missing": missing,
        "degraded": bool(missing),
        "plot_path": plot_paths[0] if plot_paths else None,
        "plot_paths": plot_paths,
        "node_digest": node_digest_text or None,
        "workflow_id": workflow_id,
        "run_status": run_status,
        "run_error": run_error,
    }


def _single_sim_fallback(
    service: Any,
    stage: Dict[str, Any],
    qubit: str,
    reason: Optional[str] = None,
) -> Tuple[Dict[str, Any], Optional[str], List[str]]:
    """兜底：在本进程用 qiskit 跑一条同族实验，返回 ``(metrics, plot_path, notes)``。

    ``reason`` 是 QWF 那一路的失败原文，兜底说明里要带上 —— 否则报告里只看到
    一句“兜底”，看不出为什么兜底。
    """
    from .experiments import ExperimentRequest, run_experiment

    notes: List[str] = []
    kind = SIM_KIND_BY_FN.get(str(stage.get("fn") or ""))
    if not kind:
        return {}, None, ["兜底模拟实验：该阶段没有对应的 qiskit 实验词表项，跳过"]
    try:
        request = ExperimentRequest(
            kind=kind,
            qubits=(qubit,),
            params={},
            do_plot=False,
            report_dataset=False,
        )
        outcome = run_experiment(service, request, backend="qiskit")
        result = outcome["result"] if isinstance(outcome, dict) else outcome
        if not result.ok:
            return {}, None, [f"兜底模拟实验 {kind} 未成功：{result.error or result.status}"]
        notes.append(
            f"兜底：本次 QWF 未产生任何指标（原因见上{'：' + reason if reason else ''}），"
            f"改用本进程单条模拟实验 {kind} 取图取指标（图仅一张）"
        )
        return dict(result.metrics or {}), result.plot_path, notes
    except Exception as exc:  # noqa: BLE001 —— 兜底失败不该让整条演示挂掉
        return {}, None, [f"兜底模拟实验 {kind} 未成功：{exc}"]


def _run_pair_stage(service: Any, stage: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """CZ 阶段：QWF 通过 qiskit 通道真跑（标定 + 复测），指标写进 pair 命名空间的演练证据。

    走不通时回退成一条直接调用的 ``cz.dcz`` 模拟实验；两条路径的证据都标
    ``source=sim`` —— 模拟后端算得再准也不是台账真机实测。
    """
    from .experiments import ExperimentRequest, run_experiment

    pair = list(stage["qubits"])
    coupler = stage.get("coupler") or job["params"].get("coupler")
    probe = stage.get("probe") or "full"
    base = job["params"].get("workflow_base")
    wait_s = float(job["params"].get("workflow_timeout") or WORKFLOW_WAIT_TIMEOUT)
    notes: List[str] = []
    metrics: Dict[str, Any] = {}
    plot_paths: List[str] = []
    workflow_id: Optional[str] = None
    run_status: Optional[str] = None
    run_error: Optional[str] = None
    run_id: Optional[str] = None
    node_digest_text = ""
    source = "sim"

    qwf = stage.get("qwf")
    if qwf:
        try:
            workflow_id, _started = submit_workflow(
                qwf,
                pair[0],
                base=base,
                dry_run=False,
                backend="qiskit",
            )
            run = wait_workflow(workflow_id, base=base, timeout=wait_s)
            run_status = str(run.get("status") or "")
            run_error = run_error_of(run)
            metrics = collect_metrics(run)
            plot_paths = collect_plot_paths(run)
            digest = node_digest(run)
            node_digest_text = digest
            if digest:
                notes.append(f"节点执行：{digest}")
            notes.append(
                f"CZ 阶段 QWF（workflowId={workflow_id}，probe={probe}）运行状态 {run_status or '未知'}"
                f"｜指标 {len(metrics)} 个｜图像 {len(plot_paths)} 张"
            )
            if run_error:
                notes.append(f"运行报错：{run_error}")
            run_id = workflow_id
        except Exception as exc:  # noqa: BLE001
            notes.append(f"CZ 阶段 QWF 未跑通：{exc}")

    if not metrics:
        if probe == "zpa":
            params = {"probe": probe}
        else:
            params = {"probe": probe, "phase_points": CZ_PHASE_POINTS}
        request = ExperimentRequest(
            kind="cz.dcz",
            qubits=tuple(pair),
            params=params,
            do_plot=False,
            coupler=coupler,
            report_dataset=False,
        )
        outcome = run_experiment(service, request, backend="qiskit")
        result = outcome["result"] if isinstance(outcome, dict) else outcome
        if not result.ok:
            raise RuntimeError(f"CZ 模拟执行失败：{result.error or result.status}")
        metrics = dict(result.metrics or {})
        if result.plot_path:
            plot_paths = plot_paths or [result.plot_path]
        run_id = result.run_id
        run_status = result.status
        notes.append(
            "兜底：改用本进程单条 cz.dcz 模拟实验（本次 QWF 没给指标"
            + ("，原因：%s" % run_error if run_error else "")
            + "）"
        )

    derived, derived_notes = _to_evidence(metrics)
    notes.extend(derived_notes)
    key = stage.get("evidence_key")
    missing: List[str] = []
    if key not in derived:
        missing = [str(key)]
        evidence: Dict[str, Any] = {}
        notes.append(f"CZ 指标里换算不出 {key}（拿到 {sorted(derived)}）：不补值，状态会停在真实位置")
    else:
        evidence = {key: derived[key]}
        notes.append(f"指标来自 qiskit 模拟（probe={probe}，source=sim），不是台账实测")

    pair_key = _pair_key(pair)
    written = write_evidence(
        service,
        pair_key,
        evidence,
        source=source,
        note=f"演示阶段 {stage['index']}：{stage['title']}（source={source}，非台账实测）",
        ttl_s=float(job["params"].get("ttl_s") or DEFAULT_TTL_S),
        run_id=run_id,
    )
    return {
        "status": "done",
        "evidence": evidence,
        "evidence_source": source,
        "evidence_write": written,
        "notes": notes,
        "metrics": metrics,
        "sim_metrics": metrics,
        "workflow_metrics": {},
        "evidence_missing": missing,
        "degraded": bool(missing),
        "plot_path": plot_paths[0] if plot_paths else None,
        "plot_paths": plot_paths,
        "node_digest": node_digest_text or None,
        "workflow_id": workflow_id,
        "run_status": run_status or "qiskit_completed",
        "run_error": run_error,
    }


def _pair_key(qubits: List[str]) -> str:
    """pair 证据的命名空间（与 services/common/pair_state.py 的 pair_name 一致）。"""
    try:
        from ..common.pair_state import pair_name

        return pair_name(tuple(qubits))
    except Exception:  # noqa: BLE001
        return "+".join(qubits)


# ── 状态快照 ───────────────────────────────────────────────────────────────


def _snapshot_states(service: Any, job: Dict[str, Any]) -> Dict[str, Any]:
    """记一份比特状态与 pair 状态快照（前端直接显示）。

    每跑完一个阶段就调一次，让状态图能看着一步步走，而不是最后才动。
    返回值同时挂到 job["states"]（最后一次快照）。
    """
    qubits: List[str] = list(job["params"]["qubits"])
    qubit_states: Dict[str, Any] = {}
    for qubit in qubits:
        try:
            response = service._handle_qubit_state({"name": qubit})  # noqa: SLF001
            qubit_states[qubit] = {
                "state": (response.get("state") or {}).get("state")
                if isinstance(response.get("state"), dict)
                else response.get("state"),
                "ok": bool(response.get("success", True)),
            }
        except Exception as exc:  # noqa: BLE001
            qubit_states[qubit] = {"state": None, "ok": False, "error": str(exc)}

    pair_state: Dict[str, Any] = {}
    if len(qubits) >= 2:
        try:
            response = service._handle_qubit_pair_state({"qubits": qubits[:2]})  # noqa: SLF001
            state = response.get("state")
            pair_state = {
                "state": state.get("state") if isinstance(state, dict) else state,
                "prerequisites": response.get("prerequisites"),
                "ok": bool(response.get("success", True)),
            }
        except Exception as exc:  # noqa: BLE001
            pair_state = {"state": None, "ok": False, "error": str(exc)}

    snapshot = {"qubits": qubit_states, "pair": pair_state}
    job["states"] = snapshot
    return snapshot


def _reset_drill_evidence(service: Any, qubits: List[str]) -> Dict[str, Any]:
    """演练前清空**演练证据通道**（q0/q1 与 pair 命名空间）。

    只清 evidence_store（演练通道），不碰台账；这样状态图才会从 unknown
    一步步走，而不是一上来就在上一轮的终态。复用 quantum_service 的
    ``/qubit/evidence/reset`` 处理器，行为与前端按钮一致。
    """
    targets: List[str] = [str(q) for q in qubits if str(q)]
    if len(targets) >= 2:
        targets.append(_pair_key(targets[:2]))
    cleared: List[str] = []
    errors: List[str] = []
    for name in targets:
        try:
            response = service._handle_qubit_evidence_reset({"name": name})  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
            continue
        if response.get("success"):
            cleared.append(name)
        else:
            errors.append(f"{name}: {response.get('error') or response}")
    return {"cleared": cleared, "errors": errors, "ok": not errors}


# ── 作业（job）管理 ────────────────────────────────────────────────────────


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def save_job(job: Dict[str, Any]) -> None:
    """把作业快照落盘（server/data/demo_reports/<job_id>.json）。"""
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        path = REPORT_DIR / f"{job['job_id']}.json"
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        job["report_path"] = str(path)
    except Exception as exc:  # noqa: BLE001 —— 落盘失败不该让演示失败
        _log(f"作业报告落盘失败：{exc}")


def _as_bool(value: Any, default: bool = True) -> bool:
    """把请求里的开关值解析成 bool（容错：字符串 "false"/"0"/"off" 都算 False）。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("0", "false", "no", "off", "none", ""):
        return False
    if text in ("1", "true", "yes", "on"):
        return True
    return default


def normalize_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """校验/补齐演示参数。"""
    qubits: List[str] = []
    raw_qubits = params.get("qubits")
    if isinstance(raw_qubits, str):
        raw_qubits = [raw_qubits]
    if isinstance(raw_qubits, (list, tuple)):
        qubits = [str(q).strip() for q in raw_qubits if str(q).strip()]
    if not qubits and params.get("qubit"):
        qubits = [str(params["qubit"]).strip()]
    if not qubits:
        qubits = list(DEFAULT_QUBITS)

    mode = str(params.get("mode") or "run").strip().lower()
    if mode not in ("run", "script"):
        mode = "run"

    stages = str(params.get("stages") or "all").strip().lower()
    if stages not in ("all", "single", "cz"):
        stages = "all"

    try:
        ttl_s = float(params.get("ttl_s") or DEFAULT_TTL_S)
    except (TypeError, ValueError):
        ttl_s = DEFAULT_TTL_S

    try:
        workflow_timeout = float(params.get("workflow_timeout") or WORKFLOW_WAIT_TIMEOUT)
    except (TypeError, ValueError):
        workflow_timeout = WORKFLOW_WAIT_TIMEOUT

    return {
        "qubits": qubits,
        "coupler": str(params.get("coupler") or DEFAULT_COUPLER).strip() or DEFAULT_COUPLER,
        "mode": mode,
        "stages": stages,
        "ttl_s": ttl_s,
        "workflow_timeout": workflow_timeout,
        "workflow_base": params.get("workflow_base"),
        # 演练前是否清空演练证据通道（默认清：状态图要从头演一遍）。
        # 只清演练通道（evidence_store），不碰台账。
        "reset_before_run": _as_bool(params.get("reset_before_run"), True),
    }


def start_job(service: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    """起一个演示作业（后台线程跑），立刻返回 job 摘要。"""
    normalized = normalize_params(params)
    qubits = normalized["qubits"]
    plan = build_scenario(tuple(qubits), normalized["coupler"], normalized["stages"])
    if not plan:
        return {"success": False, "error": "没有可跑的阶段（检查 qubits / stages）"}

    job_id = f"demo_{time.strftime('%Y%m%d_%H%M%S')}_{abs(hash((tuple(qubits), normalized['stages'], time.time()))) % 10000:04d}"
    reset_result: Dict[str, Any] = {"ok": True, "cleared": [], "errors": []}
    if normalized.get("reset_before_run"):
        reset_result = _reset_drill_evidence(service, qubits)
        if not reset_result.get("ok"):
            return {
                "success": False,
                "error": "演练前重置演练证据失败：" + "；".join(reset_result.get("errors") or []),
                "reset": reset_result,
            }
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "created_at": _now(),
        "updated_at": _now(),
        "params": normalized,
        "plan_labels": scenario_labels(plan),
        "stages": [],
        "states": {},
        "reset": reset_result,
        "report_path": None,
    }
    for item in plan:
        stage = dict(item)
        stage.update({"status": "pending", "started_at": None, "finished_at": None})
        job["stages"].append(stage)

    with _JOBS_LOCK:
        _JOBS[job_id] = job
    save_job(job)

    thread = threading.Thread(target=_run_job, args=(service, job), name=f"demo-{job_id}", daemon=True)
    thread.start()
    return {"success": True, "job_id": job_id, "status": job["status"], "stages": len(job["stages"]),
            "params": normalized, "plan_labels": job["plan_labels"]}


def _run_job(service: Any, job: Dict[str, Any]) -> None:
    """后台线程：按顺序跑阶段。"""
    job["status"] = "running"
    for stage in job["stages"]:
        if job.get("cancel_requested"):
            stage["status"] = "skipped"
            stage["notes"] = ["作业已被取消"]
            continue
        stage["status"] = "running"
        stage["started_at"] = _now()
        save_job(job)
        try:
            if stage["scope"] == "qubit":
                result = _run_qubit_stage(service, stage, job)
            else:
                result = _run_pair_stage(service, stage, job)
            stage.update(result)
        except Exception as exc:  # noqa: BLE001 —— 单个阶段失败不该拖垮整条演示
            stage["status"] = "failed"
            stage["error"] = str(exc)
            stage["notes"] = list(stage.get("notes") or []) + [f"阶段失败：{exc}"]
        stage["finished_at"] = _now()
        # 每跑完一个阶段就拍一次状态快照：状态图能看着一步步走
        try:
            snapshot = _snapshot_states(service, job)
            stage["state_after"] = {
                "qubits": snapshot.get("qubits") or {},
                "pair": snapshot.get("pair") or {},
            }
        except Exception as exc:  # noqa: BLE001
            stage["state_after"] = {"error": str(exc)}
        job["updated_at"] = _now()
        save_job(job)

    _snapshot_states(service, job)
    failed = [s for s in job["stages"] if s["status"] == "failed"]
    job["status"] = "completed" if not failed else "completed_with_errors"
    job["failed_stages"] = len(failed)
    job["updated_at"] = _now()
    save_job(job)
    _log(f"作业 {job['job_id']} 结束：{job['status']}（失败阶段 {len(failed)}）")


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    """取作业快照（内存里没有就尝试读盘）。"""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job:
        return job
    path = REPORT_DIR / f"{job_id}.json"
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        _log(f"读作业报告失败：{exc}")
    return None


def list_jobs(limit: int = 20) -> List[Dict[str, Any]]:
    """列出最近的作业（内存优先，其次读盘）。"""
    with _JOBS_LOCK:
        jobs = list(_JOBS.values())
    jobs.sort(key=lambda j: j.get("created_at") or "", reverse=True)
    return [
        {
            "job_id": job.get("job_id"),
            "status": job.get("status"),
            "created_at": job.get("created_at"),
            "params": job.get("params"),
            "stages": len(job.get("stages") or []),
        }
        for job in jobs[: max(1, int(limit or 20))]
    ]
