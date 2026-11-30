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
) -> Tuple[str, Dict[str, Any]]:
    """parse_qwf → run_ir，返回 ``(workflow_id, started)``。"""
    root = (base or workflow_base()).rstrip("/")
    parsed = _http_json(f"{root}/workflows/parse_qwf", {"text": text}, timeout=timeout)
    if not parsed.get("ok"):
        raise RuntimeError(f"parse_qwf 失败：{parsed.get('error') or parsed}")
    ir = parsed.get("ir") or {}
    started = _http_json(
        f"{root}/workflows/run_ir",
        {"ir": ir, "context": {"qubit": qubit}, "dryRun": bool(dry_run)},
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


# ── 证据换算 ───────────────────────────────────────────────────────────────


def _to_evidence(metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """把实验 metrics 换算成状态机证据键（口径统一走 services.common.metric_convert）。"""
    from ..common.metric_convert import to_evidence

    return to_evidence(metrics)


def decide_evidence(stage: Dict[str, Any], metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """决定这一阶段写什么证据：能换算就换算，换算不出来就用脚本口径（并说清楚）。"""
    script = dict(stage.get("script_evidence") or {})
    wanted = list(script)
    notes: List[str] = []
    if metrics:
        derived, derived_notes = _to_evidence(metrics)
        notes.extend(derived_notes)
        picked = {key: derived[key] for key in wanted if key in derived}
        if picked:
            missing = [key for key in wanted if key not in picked]
            if missing:
                notes.append("本次运行的 metrics 里缺这些键，用脚本口径补齐：" + ", ".join(missing))
                for key in missing:
                    picked[key] = script[key]
            return picked, notes
        notes.append("本次运行没有可换算的状态机指标")
    notes.append("采用脚本口径（演练值，不是台账实测）")
    return script, notes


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
    """单比特阶段：提交 QWF（dryRun 演练）→ 换算指标 → 写演练证据。

    另外在同一阶段用 qiskit 模拟后端跑一遍同族实验取图（dryRun 不出图）。
    """
    from .experiments import ExperimentRequest, run_experiment

    qubit = stage["qubits"][0]
    mode = job["params"]["mode"]
    notes: List[str] = []
    metrics: Dict[str, Any] = {}
    workflow_id: Optional[str] = None
    run_status: Optional[str] = None
    plot_path: Optional[str] = None

    if mode == "run":
        try:
            workflow_id, _started = submit_workflow(
                stage["qwf"],
                qubit,
                base=job["params"].get("workflow_base"),
                dry_run=True,
            )
            run = wait_workflow(
                workflow_id,
                base=job["params"].get("workflow_base"),
                timeout=float(job["params"].get("workflow_timeout") or WORKFLOW_WAIT_TIMEOUT),
            )
            run_status = str(run.get("status") or "")
            metrics = collect_metrics(run)
            notes.append(
                f"QWF 已提交（workflowId={workflow_id}，dryRun 演练不碰硬件），运行状态 {run_status or '未知'}"
            )
        except Exception as exc:  # noqa: BLE001 —— 后端不可用不该让整条演示挂掉
            notes.append(f"QWF 提交/运行未成功：{exc}")
    else:
        notes.append("script 模式：不提交 QWF，直接用脚本口径证据")

    # 演练阶段还要出图：workflow dryRun 只给合成指标、不出图（上游门面在 vendor 里改不动），
    # 所以同一个实验再在本进程用 qiskit 模拟后端跑一遍取图。图是模拟数据，不是台账实测。
    sim_metrics: Dict[str, Any] = {}
    kind = SIM_KIND_BY_FN.get(str(stage.get("fn") or ""))
    if kind:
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
            if result.ok:
                plot_path = result.plot_path
                sim_metrics = dict(result.metrics or {})
                notes.append(f"同族模拟实验 {kind} 已出图（qiskit 模拟，不是台账实测）")
            else:
                notes.append(f"模拟实验 {kind} 未成功：{result.error or result.status}")
        except Exception as exc:  # noqa: BLE001 —— 出图失败不该让整条演示挂掉
            notes.append(f"模拟实验 {kind} 未成功：{exc}")

    # dryRun 没给出可换算的指标时，退回同族模拟实验的指标（口径仍是模拟值）
    if not metrics and sim_metrics:
        metrics = dict(sim_metrics)
        notes.append("workflow 演练没有给出指标，改用同族模拟实验的指标换算")

    evidence, ev_notes = decide_evidence(stage, metrics)
    notes.extend(ev_notes)
    source = "demo" if mode == "run" else "script"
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
        "sim_metrics": sim_metrics,
        "plot_path": plot_path,
        "workflow_id": workflow_id,
        "run_status": run_status,
    }


def _run_pair_stage(service: Any, stage: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """CZ 阶段：用 qiskit 模拟后端跑 cz.dcz，指标写进 pair 命名空间的演练证据。"""
    from .experiments import ExperimentRequest, run_experiment

    pair = list(stage["qubits"])
    coupler = stage.get("coupler") or job["params"].get("coupler")
    probe = stage.get("probe") or "full"
    notes: List[str] = []
    metrics: Dict[str, Any] = {}
    source = "sim"
    plot_path: Optional[str] = None

    if probe == "zpa":
        # 模拟后端没有 DCZ 零点扫描（cz_nodes），按脚本口径标记，不假装测过
        evidence = dict(stage.get("script_evidence") or {})
        source = "script"
        notes.append(stage.get("note") or "CZ 零点扫描需要真机，演示按脚本口径标记。")
        run_id = None
    else:
        request = ExperimentRequest(
            kind="cz.dcz",
            qubits=tuple(pair),
            params={"probe": probe, "phase_points": CZ_PHASE_POINTS},
            do_plot=False,
            coupler=coupler,
            report_dataset=False,
        )
        outcome = run_experiment(service, request, backend="qiskit")
        result = outcome["result"] if isinstance(outcome, dict) else outcome
        if not result.ok:
            raise RuntimeError(f"CZ 模拟执行失败：{result.error or result.status}")
        metrics = dict(result.metrics or {})
        plot_path = result.plot_path
        run_id = result.run_id
        derived, derived_notes = _to_evidence(metrics)
        notes.extend(derived_notes)
        key = stage.get("evidence_key")
        if key not in derived:
            raise RuntimeError(f"CZ 指标里没有 {key}（拿到 {sorted(derived)}）")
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
        "sim_metrics": metrics if source == "sim" else {},
        "plot_path": plot_path,
        "workflow_id": None,
        "run_status": "qiskit_completed" if probe != "zpa" else None,
    }


def _pair_key(qubits: List[str]) -> str:
    """pair 证据的命名空间（与 services/common/pair_state.py 的 pair_name 一致）。"""
    try:
        from ..common.pair_state import pair_name

        return pair_name(tuple(qubits))
    except Exception:  # noqa: BLE001
        return "+".join(qubits)


# ── 状态快照 ───────────────────────────────────────────────────────────────


def _snapshot_states(service: Any, job: Dict[str, Any]) -> None:
    """跑完后记一份比特状态与 pair 状态快照（前端直接显示）。"""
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

    job["states"] = {"qubits": qubit_states, "pair": pair_state}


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
    }


def start_job(service: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    """起一个演示作业（后台线程跑），立刻返回 job 摘要。"""
    normalized = normalize_params(params)
    qubits = normalized["qubits"]
    plan = build_scenario(tuple(qubits), normalized["coupler"], normalized["stages"])
    if not plan:
        return {"success": False, "error": "没有可跑的阶段（检查 qubits / stages）"}

    job_id = f"demo_{time.strftime('%Y%m%d_%H%M%S')}_{abs(hash((tuple(qubits), normalized['stages'], time.time()))) % 10000:04d}"
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "created_at": _now(),
        "updated_at": _now(),
        "params": normalized,
        "plan_labels": scenario_labels(plan),
        "stages": [],
        "states": {},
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
