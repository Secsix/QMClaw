"""真机单比特全流程调控编排器（server/services/quantum_service/real_tuneup_runner.py）。

与 demo_runner.py 的边界（红线，务必分清）
------------------------------------------------
* demo 走 ``backend=qiskit`` 模拟 + **演练证据通道**；本模块走**真机**
  （不传 backend → :3003 ``/execute``，写 DataVault + 落 RunRecord）。
* demo 没指标时用模拟回退补值；本模块**绝不补值** —— 缺就是缺，标 degraded，
  状态图停在真实位置（不把"没测"画成"测过"）。
* demo 标 ``source=demo/script``；本模块**不改 source** —— 真机证据由
  ``state_evidence.evidence_from_records`` 从成功 + 有 dataset 的 RunRecord 台账自动推导，
  ``/qubit/state`` 会随每步执行推进；本模块每步只拍一次状态快照供前端实时显示。
* 每步出图：真机 experiment 节点按红线 ``do_plot=False`` 不产图，所以本模块在每步拿到
  ``dataset_id`` 后主动调 analysis_service ``/plot/vendor/fitdata``（lqcs env 子进程）。
  工具按实验分派：XEB → ``px.XEB``（厂商 XEB 保真度衰减曲线），其余 → 厂商
  ``qter.fitData``（T1 自动补 zpa、IQraw 自动抬标题，都在子进程 runner 里处理），
  把真图挂到阶段 ``plot_path``；绝不把 raw 散点冒充厂商图。
* 全程留痕：job 落盘 ``data/tuneup_reports/``；每个 workflow 自带 RunRecord；
  每次 fitData 出图在 analysis_service 侧也有审计。

写闸门：真机执行走 quantum_service ``/execute`` 的 ``allow_execute`` 闸门（开发阶段
按 AGENTS.md 的临时授权打开）。本模块**不自行开关闸门**，闸门关时 /execute 返回
read_only，编排器把该阶段标 failed 并在 notes 里写明原因，不伪造指标。
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import demo_runner
from ..common.analysis_nodes import analysis_block, analysis_plan, metric_summary

SERVER_ROOT = Path(__file__).resolve().parents[2]
SERVICES_CONFIG = SERVER_ROOT / "config" / "services.json"
REPORT_DIR = SERVER_ROOT / "data" / "tuneup_reports"

WORKFLOW_HTTP_TIMEOUT = 60.0
STAGE_WAIT_TIMEOUT = 900.0          # 单阶段等待上限（spectroscopy/xeb 可能跑很久）
FITDATA_TIMEOUT = 180.0             # 厂商绘图子进程（lqcs env）超时

#: 每阶段用哪个厂商绘图工具。XEB 数据集名匹配不到 fitFuncList，必须用 px.XEB；
#: 其余阶段交给 qter.fitData（runner 内按数据集名选择拟合器/T1 zpa/IQraw 标题）。
PLOT_TOOL_BY_STAGE: Dict[str, str] = {
    "xeb": "px",
}

#: 完整单比特序列（goal 验收的 10 步）。参数来自
#: ``server/data/workflows/examples/single_qubit_tuneup_18.qwf``（硬件核对过的口径）。
#: ``args`` 里的扫描区间是**器件相关**的，换机器必须改。
STAGES: List[Dict[str, Any]] = [
    {"key": "s21", "title": "S21 找腔", "fn": "sq.s21",
     "args": "args { update false }", "timeout": 180, "wanted": ("freq_locked",)},
    {"key": "zpa", "title": "ZPA sweet spot", "fn": "sq.s21_zpa2d",
     "args": "", "timeout": 300, "wanted": ("zpa_point",)},
    {"key": "spectroscopy", "title": "Spectroscopy 找 f10", "fn": "sq.spectroscopy",
     "args": "args { freq range 4.0 3.0 -0.002  update false }", "timeout": 900,
     "wanted": ("freq_locked",)},
    {"key": "iqraw", "title": "IQraw 态区分", "fn": "sq.iqraw",
     "args": "", "timeout": 180, "wanted": ("contrast",)},
    {"key": "pipulse", "title": "PiPulse f10 微调", "fn": "sq.pidf",
     "args": "", "timeout": 300, "wanted": ("freq_locked",)},
    {"key": "piampfine", "title": "PiAmpFine 幅度精调", "fn": "sq.piamp",
     "args": "args { amp 2 }", "timeout": 300, "wanted": ("amp_calibrated",)},
    {"key": "alphafine", "title": "AlphaFine 频率精调", "fn": "sq.ramsey_df",
     "args": "args { update false }", "timeout": 300, "wanted": ("freq_locked",)},
    {"key": "ramsey", "title": "Ramsey T2*", "fn": "sq.ramsey_t2",
     "args": "", "timeout": 300, "wanted": ("t2_star_us",)},
    {"key": "t1", "title": "T1", "fn": "sq.t1",
     "args": "args { zpa 0.0  delay range 0 60000 4000 }", "timeout": 300,
     "wanted": ("t1_us",)},
    {"key": "xeb", "title": "XEB 门保真度", "fn": "sq.xeb",
     "args": 'args { gate "reference" }', "timeout": 900,
     "wanted": ("xeb_gate_fidelity",)},
]

_JOBS: Dict[str, Dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()


def _log(msg: str) -> None:
    print(f"[real_tuneup] {msg}", flush=True)


def _service_base(name: str, default_port: int) -> str:
    """从 config/services.json 读服务基地址（不写死个人机器路径/端口）。"""
    host, port = "127.0.0.1", default_port
    try:
        conf = json.loads(SERVICES_CONFIG.read_text(encoding="utf-8"))
        entry = (conf.get("services") or {}).get(name) or {}
        host = str(entry.get("host") or host)
        port = int(entry.get("port") or port)
    except Exception as exc:  # noqa: BLE001
        _log(f"读 services.json 的 {name} 失败（用默认 {host}:{port}）：{exc}")
    return f"http://{host}:{port}"


def workflow_base() -> str:
    return _service_base("workflow", 3008)


def analysis_base() -> str:
    return _service_base("analysis", 3004)


def qwf_text(stage: Dict[str, Any], qubit: str) -> str:
    """为一个阶段生成 QWF 文本（measure + 可选 analyze/assert + say）。

    分析节点与阈值口径和 ``server/tools/measurement_loop.py`` 共用
    ``services/common/analysis_nodes.py``：只为「有分析 kind 且判据真源有条目」的
    阶段追加 ``analyze``（宿主的 analyze 执行器接管）+ ``assert ... else continue``
    （阈值是生成时从 ``lab_criteria.json`` 取的快照），并把本次指标写进 say 结论。

    断言用 continue：质量差不 halt 后续步骤，否则序列在第 4 步就断 —— q2ld3 当前
    XY 驱动无效导致 contrast 低，这是已知问题，不能让它挡住整条链路验证。
    """
    fn = str(stage["fn"])
    plan = analysis_plan(fn)
    if plan.get("reason") == "no_criteria_entry":
        _log(f"阶段 {stage['key']}（{fn}）不生成分析节点：{plan.get('detail')}")
    extra = analysis_block("m", plan, analysis_alias="a", gate_alias="g")
    if extra:
        extra = "\n" + extra
    summary = metric_summary(plan, analysis_alias="a")
    conclusion = f"｜{summary}" if summary else ""
    note = f"真机全流程调控 step {stage['key']}：{stage['title']}"
    return (
        f'workflow tuneup_{stage["key"]} {{\n'
        f'  meta {{\n'
        f'    name        "tuneup_{stage["key"]}"\n'
        f'    description "{note}"\n'
        f'    tags        ["tuneup", "real-machine"]\n'
        f'  }}\n'
        f'  env {{ qubit "{qubit}" }}\n'
        f'  budget {{ max_wall 30m  max_writes 12  max_datasets 6 }}\n'
        f'  measure as m {{ fn {stage["fn"]}  qubit $env.qubit'
        f' {stage["args"]}  timeout {stage["timeout"]}  note "{note}" }}'
        f'{extra}\n'
        f'  say "{note} 完成{conclusion}"\n'
        f'}}\n'
    )


def vendor_plot(
    dataset_num: int,
    session_path: Optional[List[str]] = None,
    stage_key: Optional[str] = None,
    tool: Optional[str] = None,
) -> Dict[str, Any]:
    """调 analysis_service 的厂商绘图端点，返回 {image_url, fit_metrics, source}。

    ``tool="px"`` 用于 XEB（runner 里执行 px.XEB），其余用 ``fitdata``。
    兼容旧调用名 ``fitdata_plot``（保留在下方）。
    ``session_path`` 必传真机当次 DataVault session（默认 session 是历史 q2ld3
    金标准，拿真机新数据集去读会 DatasetNotFound）；从 LabRAD 客户端读当前 session。
    """
    url = f"{analysis_base()}/plot/vendor/fitdata"
    chosen = tool or PLOT_TOOL_BY_STAGE.get(str(stage_key or "").lower(), "fitdata")
    payload: Dict[str, Any] = {"dataset_num": dataset_num, "tool": chosen}
    if session_path:
        payload["session_path"] = session_path
    result = demo_runner._http_json(url, payload, timeout=FITDATA_TIMEOUT)  # noqa: SLF001
    if not isinstance(result, dict) or not result.get("success"):
        raise RuntimeError(f"厂商绘图失败（{chosen}）：{result}")
    return result


def fitdata_plot(dataset_num: int, session_path: Optional[List[str]] = None) -> Dict[str, Any]:
    """兼容旧名：始终用 qter.fitData 出图（新代码请用 vendor_plot 按阶段分派）。"""
    return vendor_plot(dataset_num, session_path=session_path, tool="fitdata")


def _current_session(service: Any) -> Optional[List[str]]:
    """从 quantum_service 的 LabRAD 客户端读当前 DataVault session（只读）。"""
    try:
        labrad = getattr(service, "_labrad", None)
        path = getattr(labrad, "session_path", None) if labrad is not None else None
        if not path:
            return None
        if isinstance(path, str):
            return [s for s in path.split("/") if s]
        return [str(s) for s in path if str(s)]
    except Exception as exc:  # noqa: BLE001
        _log(f"读当前 session 失败：{exc}")
        return None


def _dataset_ids_of(run: Dict[str, Any]) -> List[int]:
    """从 workflow status 的节点里收集 dataset_id（去重、保序、只留正整数）。"""
    ids: List[int] = []
    for node in run.get("nodes") or []:
        for candidate in (
            node.get("dataset_id"),
            (node.get("result") or {}).get("dataset_id") if isinstance(node.get("result"), dict) else None,
        ):
            try:
                value = int(str(candidate).strip())
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in ids:
                ids.append(value)
    return ids


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def save_job(job: Dict[str, Any]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{job['job_id']}.json"
    path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    job["report_path"] = str(path)


def normalize_params(params: Dict[str, Any]) -> Dict[str, Any]:
    qubit = str((params or {}).get("qubit") or "q2ld3").strip() or "q2ld3"
    keys = (params or {}).get("stages")
    selected: List[str] = []
    if isinstance(keys, str) and keys.strip().lower() != "all":
        selected = [k.strip() for k in keys.split(",") if k.strip()]
    elif isinstance(keys, (list, tuple)):
        selected = [str(k).strip() for k in keys if str(k).strip()]
    stages = [s for s in STAGES if not selected or s["key"] in selected]
    if not stages:
        stages = list(STAGES)
    try:
        timeout = float((params or {}).get("stage_timeout") or STAGE_WAIT_TIMEOUT)
    except (TypeError, ValueError):
        timeout = STAGE_WAIT_TIMEOUT
    return {
        "qubit": qubit,
        "stages": stages,
        "stage_keys": [s["key"] for s in stages],
        "stage_timeout": timeout,
        "dry_run": bool((params or {}).get("dry_run")),   # 软件链路验证用，不碰真机
    }


def start_job(service: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    normalized = normalize_params(params)
    job_id = f"tuneup_{time.strftime('%Y%m%d_%H%M%S')}_{abs(hash((normalized['qubit'], time.time()))) % 10000:04d}"
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "created_at": _now(),
        "updated_at": _now(),
        "params": normalized,
        "stages": [],
        "states": {},
        "report_path": None,
    }
    for stage in normalized["stages"]:
        job["stages"].append({
            "key": stage["key"], "title": stage["title"], "fn": stage["fn"],
            "wanted": list(stage["wanted"]),
            "status": "pending", "started_at": None, "finished_at": None,
        })
    with _JOBS_LOCK:
        _JOBS[job_id] = job
    save_job(job)
    threading.Thread(target=_run_job, args=(service, job), name=f"tuneup-{job_id}", daemon=True).start()
    _log(f"作业 {job_id} 已启动：{len(job['stages'])} 步，qubit={normalized['qubit']}，dry_run={normalized['dry_run']}")
    return {
        "success": True, "job_id": job_id, "status": "running",
        "steps": len(job["stages"]), "params": normalized,
        "stage_titles": [s["title"] for s in normalized["stages"]],
    }


def _run_stage(service: Any, stage_def: Dict[str, Any], stage: Dict[str, Any], job: Dict[str, Any]) -> None:
    qubit = job["params"]["qubit"]
    dry_run = job["params"]["dry_run"]
    notes: List[str] = []
    try:
        text = qwf_text(stage_def, qubit)
        # backend 不传 = 真机（demo_runner 传 "qiskit" 才是模拟）。
        wid, _started = demo_runner.submit_workflow(
            text, qubit, dry_run=dry_run, timeout=WORKFLOW_HTTP_TIMEOUT,
        )
        notes.append(f"QWF 已提交（workflowId={wid}，backend={'dry-run' if dry_run else '真机'}）")
        stage["workflow_id"] = wid
        run = demo_runner.wait_workflow(
            wid, timeout=float(job["params"]["stage_timeout"]),
        )
        status = str(run.get("status") or "")
        stage["run_status"] = status
        metrics = demo_runner.collect_metrics(run)
        plots = demo_runner.collect_plot_paths(run)
        digest = demo_runner.node_digest(run)
        stage["metrics"] = metrics
        stage["node_digest"] = digest or None
        stage["workflow_metrics"] = dict(metrics)
        if digest:
            notes.append(f"节点执行：{digest}")
        err = demo_runner.run_error_of(run)
        if err:
            notes.append(f"运行报错：{err}")

        # 真机每步出图：workflow 自带的 plotPath 优先；没有就用 dataset_id 调厂商工具。
        # 按阶段分派：XEB → px.XEB，其余 → qter.fitData（不做一刀切）。
        plot_path = plots[0] if plots else None
        dataset_ids = _dataset_ids_of(run)
        stage["dataset_ids"] = dataset_ids
        session = _current_session(service)
        stage["session_path"] = session
        plot_tool = PLOT_TOOL_BY_STAGE.get(stage["key"].lower(), "fitdata")
        stage["plot_tool"] = plot_tool
        if dataset_ids:
            for ds in dataset_ids:
                try:
                    fit = vendor_plot(ds, session_path=session, stage_key=stage["key"])
                    if fit.get("image_url"):
                        plot_path = fit["image_url"]
                        stage["fit_metrics"] = fit.get("fit_metrics") or {}
                        stage["fit_source"] = fit.get("source")
                        notes.append(f"{plot_tool} 厂商真图：dataset {ds} → {plot_path}")
                        break
                except Exception as exc:  # noqa: BLE001 —— 单张图失败不拖垮阶段
                    notes.append(f"dataset {ds} 的 {plot_tool} 出图失败：{exc}")
        stage["plot_path"] = plot_path

        # 状态推进：真机靠 RunRecord 台账自动推导（/qubit/state 读台账）；
        # 这里只记录本步想要的证据键，缺的标出来，不补值。
        wanted = list(stage.get("wanted") or [])
        have = set(metrics) | set(stage.get("fit_metrics") or {})
        stage["evidence_missing"] = [k for k in wanted if k not in have]
        stage["degraded"] = bool(stage["evidence_missing"])
        if stage["evidence_missing"]:
            notes.append("本次指标缺这些证据键（不补值）：" + ", ".join(stage["evidence_missing"]))

        stage["status"] = "done" if status in ("completed", "needs_human") else "failed"
        if status not in ("completed", "needs_human"):
            notes.append(f"运行未走完（{status}），本步标 failed")
    except Exception as exc:  # noqa: BLE001 —— 单步失败不该拖垮整条序列
        stage["status"] = "failed"
        stage["error"] = str(exc)
        notes.append(f"阶段失败：{exc}")
    stage["notes"] = notes


def _run_job(service: Any, job: Dict[str, Any]) -> None:
    for stage in job["stages"]:
        if job.get("cancel_requested"):
            stage["status"] = "skipped"
            stage["notes"] = ["作业已取消"]
            continue
        stage["status"] = "running"
        stage["started_at"] = _now()
        save_job(job)
        stage_def = next((s for s in STAGES if s["key"] == stage["key"]), None)
        if stage_def is None:
            stage["status"] = "failed"
            stage["notes"] = [f"未知阶段 {stage['key']}"]
        else:
            _run_stage(service, stage_def, stage, job)
        stage["finished_at"] = _now()
        try:
            # demo_runner._snapshot_states 读 job["params"]["qubits"]（列表）；
            # 全流程编排是单比特 job（params["qubit"]），这里给一份兼容 shim，
            # 避免把原 job 塞进去触发 KeyError('qubits')。
            shim = {"params": {"qubits": [job["params"]["qubit"]]}}
            snap = demo_runner._snapshot_states(service, shim)  # noqa: SLF001
            stage["state_after"] = {"qubits": snap.get("qubits") or {}, "pair": snap.get("pair") or {}}
        except Exception as exc:  # noqa: BLE001
            stage["state_after"] = {"error": str(exc)}
        job["updated_at"] = _now()
        save_job(job)
        _log(f"作业 {job['job_id']} 阶段 {stage['key']} → {stage['status']}")

    failed = [s for s in job["stages"] if s["status"] == "failed"]
    job["status"] = "completed" if not failed else "completed_with_errors"
    job["failed_steps"] = len(failed)
    job["updated_at"] = _now()
    save_job(job)
    _log(f"作业 {job['job_id']} 结束：{job['status']}（失败 {len(failed)}）")


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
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
    with _JOBS_LOCK:
        jobs = list(_JOBS.values())
    jobs.sort(key=lambda j: j.get("created_at") or "", reverse=True)
    return [
        {"job_id": j.get("job_id"), "status": j.get("status"),
         "created_at": j.get("created_at"), "steps": len(j.get("stages") or [])}
        for j in jobs[: max(1, int(limit or 20))]
    ]
