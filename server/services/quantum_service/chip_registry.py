"""chip_registry.py — 芯片视图的只读数据聚合（四片网格拓扑 + 态区分）。

设计约束（2026-12-10 任务 t1）：
* 拓扑来自测控域 registry.sqlite 的 ``dirs`` 表（只读 URI），路径必须从
  ``services.common.config.load_system_config()['lqcs']['gateway']['registry_live']``
  取，不许写死本机路径。
* ``config/chip_topology.json`` 是人工校正通道：存在则覆盖/补齐 registry 推导结果；
  不存在时正常工作。
* 状态数据来自 ``data/run-records/*.jsonl`` 与 ``data/workflow-runs/*.json``。
  dryRun / 模拟来源的 contrast（典型 0.72 / 0.63 占位值）必须剔除。
* 判级唯一真源是 ``services.common.metrics.evaluate_contrast``，本模块不写死阈值。
* 全部函数只读：不连真机、不写 registry / run-records / 配置文件。任何 IO 异常
  就地转成结构化结果，绝不冒泡到调用方。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..common.config import load_system_config
from ..common.metrics import evaluate_contrast, evaluate_snr_readout
from ..common.runrecord import (
    RunRecordWriter,
    collapse_records,
    filter_records,
)

# 域名常量（不是判据阈值，四族是芯片视图的定义域）
FAMILIES: Tuple[str, ...] = ("ld", "lu", "rd", "ru")
FAMILY_LABELS: Dict[str, str] = {
    "ld": "LD",
    "lu": "LU",
    "rd": "RD",
    "ru": "RU",
}

QUBIT_RE = re.compile(r"^q(\d+)(ld|lu|rd|ru)(\d+)$")

# workflow-runs / RunRecord 里"模拟来源"的标记。只要 source 命中其中任一片段，
# 就认为不是实测证据，不进入态区分聚合。
_SIM_SOURCE_MARKERS = ("sim", "mock", "fake", "dry", "qiskit", "offline", "demo", "placeholder")

# 历史窗口：state 端点除"本轮"窗口外，额外保留最近 30 天的实测样本供历史对照。
HISTORY_DAYS = 30
# 单次最多扫多少条 RunRecord（与 /qubit/runs 同量级，防止大台账拖慢响应时间）
DEFAULT_SCAN_LIMIT = 5000

# ── 批次（B′）口径：用户 2026-12-12 拍板 ──────────────────────────────────────
# "本轮"= 标定批次：由 data/workflow-runs/*.json **实时派生**，不落盘、不写库、不建台账。
# 分组键 = (workflowName, session, startedAt 邻近 ≤ 30 分钟)；batch_id = 批次内最早 run 的 workflowId。
# 30 分钟阈值的依据（t45 实测）：同批相邻 run 间隔 4 分钟 ×29，跨批 ≥655 分钟 —— 有 20 倍余量。
# 不用 window=today 定义"本轮"：today 会把 12:00 与 23:00 两班混成一轮。
BATCH_GAP_SECONDS = 30 * 60

# 态区分节点里除了 contrast 之外的性质指标（只取写明的值，不猜不补、不填占位）。
# T1 / T2* / XEB / 门保真度另有出处，本模块不判级、不采集（见 t48 范围）。
PROPERTY_KEYS: Tuple[str, ...] = ("separation", "snr", "sigma", "p1_i", "p1_x", "shots")


# ─────────────────────────────────────────────────────────────────────────────
# 基础工具
# ─────────────────────────────────────────────────────────────────────────────


def parse_qubit_name(name: Any) -> Optional[Dict[str, Any]]:
    """解析 ``q<列><族><行>``；不合规则返回 None（不抛异常）。

    >>> parse_qubit_name("q2ld3") == {"name": "q2ld3", "family": "ld", "col": 2, "row": 3}
    True
    >>> parse_qubit_name("q2zz3") is None
    True
    """
    if not isinstance(name, str):
        return None
    match = QUBIT_RE.match(name.strip())
    if not match:
        return None
    col, family, row = match.groups()
    return {
        "name": match.group(0),
        "family": family,
        "col": int(col),
        "row": int(row),
    }


def _server_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _config_path() -> Path:
    return _server_dir() / "config" / "chip_topology.json"


def _as_epoch(value: Any) -> Optional[float]:
    """epoch 秒 / ISO 时间串 → float；认不出返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            # 不带时区的 ISO 串按本机时间解释（与 RunRecord 本机落盘口径一致）
            return parsed.replace(tzinfo=datetime.now().astimezone().tzinfo).timestamp()
        return parsed.timestamp()
    except Exception:
        return None


def _iso(value: float) -> str:
    """epoch 秒 → 本机时区 ISO 秒串（便于人核对 window）。"""
    try:
        return datetime.fromtimestamp(float(value)).isoformat(timespec="seconds")
    except Exception:
        return ""


def _is_simulated_source(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return bool(text) and any(marker in text for marker in _SIM_SOURCE_MARKERS)


def _record_time(record: Dict[str, Any]) -> Optional[float]:
    for key in ("finished_at", "started_at", "created_at"):
        epoch = _as_epoch(record.get(key))
        if epoch is not None:
            return epoch
    return None


def _verdict_of(contrast: float) -> Tuple[Optional[str], Optional[str]]:
    """调 metrics.evaluate_contrast 拿 verdict；失败返回 (None, 原因)。"""
    try:
        result = evaluate_contrast(contrast)
        return result.get("verdict"), None
    except Exception as exc:  # noqa: BLE001 - 判据文件损坏也不能让端点崩
        return None, f"evaluate_contrast 失败: {type(exc).__name__}: {exc}"


def _snr_verdict_of(snr: Any) -> Tuple[Optional[str], Optional[float], Optional[str]]:
    """读出 SNR 单列判级（唯一真源 metrics.evaluate_snr_readout）。

    返回 (verdict, snr 值, 错误原因)。SNR 判级**独立于** contrast 判级，
    不参与底色判定，只作为一列展示。
    """
    if snr is None:
        return None, None, None
    try:
        value = float(snr)
    except (TypeError, ValueError):
        return None, None, "snr 不是数值"
    try:
        result = evaluate_snr_readout(value)
        return result.get("verdict"), value, None
    except Exception as exc:  # noqa: BLE001 - 判据文件损坏也不能让端点崩
        return None, value, f"evaluate_snr_readout 失败: {type(exc).__name__}: {exc}"


def derive_edges(qubits: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同族 + 网格相邻（曼哈顿距离 1）推导边，每条边标 ``derived: true``。

    只对传入集合里真实存在的比特连边，不造占位节点；跨族 / 对角 / 重复边都不出。
    """
    positions: Dict[str, Dict[str, Any]] = {}
    for item in qubits:
        parsed = parse_qubit_name(item.get("name"))
        if not parsed:
            continue
        col = item.get("col", parsed["col"])
        row = item.get("row", parsed["row"])
        try:
            col, row = int(col), int(row)
        except (TypeError, ValueError):
            continue
        positions[parsed["name"]] = {
            "name": parsed["name"],
            "family": parsed["family"],
            "col": col,
            "row": row,
        }

    by_family: Dict[str, Dict[Tuple[int, int], str]] = {}
    for name, item in positions.items():
        by_family.setdefault(item["family"], {})[(item["col"], item["row"])] = name

    edges: List[Dict[str, Any]] = []
    for family in sorted(by_family):
        grid = by_family[family]
        for (col, row), name in sorted(grid.items()):
            # 只向右 / 向下连，保证每条边出现一次且顺序稳定
            for neighbor in ((col + 1, row), (col, row + 1)):
                other = grid.get(neighbor)
                if other:
                    edges.append({"a": name, "b": other, "derived": True})
    return edges


def _empty_chips() -> List[Dict[str, Any]]:
    return [
        {
            "family": family,
            "label": FAMILY_LABELS[family],
            "cols": 0,
            "rows": 0,
            "qubits": [],
            "edges": [],
        }
        for family in FAMILIES
    ]


def _refresh_extent(chip: Dict[str, Any]) -> None:
    """按实际比特更新 cols/rows；显式人工覆盖的值由调用方在之后写回。"""
    cols = [int(q.get("col", 0)) for q in chip.get("qubits", []) if _safe_int(q.get("col")) is not None]
    rows = [int(q.get("row", 0)) for q in chip.get("qubits", []) if _safe_int(q.get("row")) is not None]
    if cols:
        chip["cols"] = max(cols)
    if rows:
        chip["rows"] = max(rows)


def _safe_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 拓扑：registry 推导 + chip_topology.json 人工校正
# ─────────────────────────────────────────────────────────────────────────────


def registry_path_from_config() -> Optional[str]:
    """从 system.json + system.local.json 深合并结果取 registry_live 路径。"""
    try:
        cfg = load_system_config()
        path = ((cfg.get("lqcs") or {}).get("gateway") or {}).get("registry_live")
        return str(path).strip() or None
    except Exception:
        return None


def read_registry_qubit_names(registry_path: Optional[str] = None) -> List[str]:
    """只读扫 registry 的 dirs 表，返回匹配比特正则的名字。

    以 ``mode=ro`` URI 打开：锁库 / 文件不存在 / 表缺失都原样抛给
    :func:`load_topology` 统一转成结构化失败。本函数绝不写库。
    """
    path = registry_path or registry_path_from_config()
    if not path:
        raise FileNotFoundError("配置未提供 lqcs.gateway.registry_live")
    source = Path(path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"registry 不存在: {source}")
    # Windows 反斜杠不能出现在 URI 里；as_uri 给出 file:///C:/... 形式。
    uri = source.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=2.0)
    try:
        rows = connection.execute("SELECT name FROM dirs").fetchall()
    finally:
        connection.close()
    names: List[str] = []
    for (name,) in rows:
        parsed = parse_qubit_name(name)
        if parsed:
            names.append(parsed["name"])
    return names


def _apply_topology_config(
    chips: List[Dict[str, Any]], config_path: Path, warnings: List[str]
) -> bool:
    """把 chip_topology.json 叠加到 chips 上（原地修改）。返回是否真的改动了。

    支持两种写法：
    * ``{"chips": [{"family": "ld", "label": ..., "cols": ..., "rows": ...,
                    "qubits": [...], "remove_qubits": [...], "edges": [...]}]}``
    * ``{"ld": {"label": ..., "qubits": [...]}, ...}``（按族名直接索引）
    """
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except Exception as exc:  # noqa: BLE001 - 人工校正文件坏了也不能让端点崩
        warnings.append(f"chip_topology.json 读取失败: {type(exc).__name__}: {exc}")
        return False
    if not isinstance(raw, dict):
        warnings.append("chip_topology.json 顶层不是对象，已忽略")
        return False

    entries: List[Dict[str, Any]] = []
    raw_chips = raw.get("chips")
    if isinstance(raw_chips, list):
        entries.extend([c for c in raw_chips if isinstance(c, dict)])
    for family in FAMILIES:
        item = raw.get(family)
        if isinstance(item, dict):
            merged = dict(item)
            merged.setdefault("family", family)
            entries.append(merged)

    by_family = {chip["family"]: chip for chip in chips}
    changed = False
    for entry in entries:
        family = str(entry.get("family") or "").strip().lower()
        if family not in by_family:
            warnings.append(f"chip_topology.json 出现未知族 {family!r}，已忽略")
            continue
        chip = by_family[family]

        if entry.get("label"):
            chip["label"] = str(entry["label"])
            changed = True

        remove = set()
        for name in entry.get("remove_qubits") or []:
            parsed = parse_qubit_name(name)
            if parsed:
                remove.add(parsed["name"])
        if remove:
            before = len(chip["qubits"])
            chip["qubits"] = [q for q in chip["qubits"] if q["name"] not in remove]
            if len(chip["qubits"]) != before:
                changed = True
                # 删除比特后清理指向已不存在节点的悬空边，避免前端连线指向空洞。
                remaining = {q["name"] for q in chip["qubits"]}
                edges_before = len(chip.get("edges") or [])
                chip["edges"] = [
                    edge
                    for edge in (chip.get("edges") or [])
                    if str(edge.get("a") or "") in remaining
                    and str(edge.get("b") or "") in remaining
                ]
                if len(chip["edges"]) != edges_before:
                    changed = True

        index = {q["name"]: q for q in chip["qubits"]}
        for item in entry.get("qubits") or []:
            if not isinstance(item, dict):
                continue
            parsed = parse_qubit_name(item.get("name"))
            if not parsed or parsed["family"] != family:
                warnings.append(f"chip_topology.json 的比特 {item.get('name')!r} 与族 {family} 不符，已忽略")
                continue
            col = _safe_int(item.get("col"))
            row = _safe_int(item.get("row"))
            new = {
                "name": parsed["name"],
                "family": family,
                "col": parsed["col"] if col is None else col,
                "row": parsed["row"] if row is None else row,
            }
            if index.get(new["name"]) != new:
                index[new["name"]] = new
                changed = True
        if index:
            chip["qubits"] = [index[name] for name in sorted(index)]

        # 边：按无向对去重，人工边覆盖同键的推导边
        edge_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for edge in chip.get("edges") or []:
            a, b = str(edge.get("a") or ""), str(edge.get("b") or "")
            if a and b:
                edge_map[tuple(sorted((a, b)))] = dict(edge)
        for edge in entry.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            a, b = str(edge.get("a") or ""), str(edge.get("b") or "")
            if not a or not b:
                continue
            normalized = dict(edge)
            normalized["derived"] = bool(edge.get("derived", False))
            edge_map[tuple(sorted((a, b)))] = normalized
            changed = True
        if edge_map:
            chip["edges"] = [edge_map[key] for key in sorted(edge_map)]

        explicit_cols = _safe_int(entry.get("cols"))
        explicit_rows = _safe_int(entry.get("rows"))
        _refresh_extent(chip)
        if explicit_cols is not None:
            chip["cols"] = explicit_cols
            changed = True
        if explicit_rows is not None:
            chip["rows"] = explicit_rows
            changed = True

    return changed


def load_topology(
    registry_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """只读推导四片网格拓扑。

    返回 ``{ok, chips, source, warnings, reason}``：
    * 正常：``ok=True, source='registry'``（存在人工校正时 ``source='config'``）；
    * registry 打不开 / 锁库 / 文件不存在：``ok=False`` + ``reason``，
      ``chips=[]``，绝不抛异常。调用方应降级到 ``GET /qubits``。
    """
    warnings: List[str] = []
    try:
        names = read_registry_qubit_names(registry_path)
    except Exception as exc:  # noqa: BLE001 - 结构化失败是硬要求
        return {
            "ok": False,
            "chips": [],
            "source": "registry",
            "warnings": [f"registry 不可用: {type(exc).__name__}: {exc}"],
            "reason": f"{type(exc).__name__}: {exc}",
        }

    chips = _empty_chips()
    by_family = {chip["family"]: chip for chip in chips}
    for name in names:
        parsed = parse_qubit_name(name)
        if not parsed:
            continue
        chip = by_family[parsed["family"]]
        chip["qubits"].append(
            {
                "name": parsed["name"],
                "family": parsed["family"],
                "col": parsed["col"],
                "row": parsed["row"],
            }
        )
    for chip in chips:
        # 去重：registry 里同名目录理论上唯一，但人工校正前先收敛一次
        unique = {q["name"]: q for q in chip["qubits"]}
        chip["qubits"] = [unique[key] for key in sorted(unique)]
        _refresh_extent(chip)
        chip["edges"] = derive_edges(chip["qubits"])

    target = Path(config_path).expanduser() if config_path else _config_path()
    config_applied = False
    if target.exists():
        config_applied = _apply_topology_config(chips, target, warnings)
        if not config_applied:
            warnings.append("chip_topology.json 存在但未改变推导结果")

    return {
        "ok": True,
        "chips": chips,
        "source": "config" if config_applied else "registry",
        "warnings": warnings,
        "reason": None,
    }


def build_chips_from_qubit_names(names: Iterable[Any]) -> List[Dict[str, Any]]:
    """降级路径：把 ``GET /qubits`` 当前 session 的在线比特拼成 chips。

    注意这些比特只包含当前 session，不是四片全量拓扑；调用方要在 warnings 里说明。
    """
    chips = _empty_chips()
    by_family = {chip["family"]: chip for chip in chips}
    for item in names:
        raw = item.get("name") if isinstance(item, dict) else item
        parsed = parse_qubit_name(raw)
        if not parsed:
            continue
        chip = by_family[parsed["family"]]
        chip["qubits"].append(
            {
                "name": parsed["name"],
                "family": parsed["family"],
                "col": parsed["col"],
                "row": parsed["row"],
            }
        )
    for chip in chips:
        unique = {q["name"]: q for q in chip["qubits"]}
        chip["qubits"] = [unique[key] for key in sorted(unique)]
        _refresh_extent(chip)
        chip["edges"] = derive_edges(chip["qubits"])
    return chips


# ─────────────────────────────────────────────────────────────────────────────
# 态区分聚合：run-records + workflow-runs，dryRun / 模拟一律剔除
# ─────────────────────────────────────────────────────────────────────────────


def resolve_window(
    window: Any = "today",
    since: Any = None,
    until: Any = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """解析本轮时间窗；返回 ``{since, until, preset}``（epoch 秒）。

    ``today`` = 本机时区当日 00:00 → now；``24h`` / ``7d`` 从 now 倒推。
    显式 since/until（epoch 或 ISO）覆盖预设值，便于人工核对与复现。
    非法 preset 抛 ValueError，由端点转成结构化失败。
    """
    current = float(now) if now is not None else time.time()
    preset = str(window or "today").strip().lower()
    if preset == "today":
        local = datetime.fromtimestamp(current)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    elif preset == "24h":
        start = current - 24 * 3600
    elif preset == "7d":
        start = current - 7 * 24 * 3600
    elif preset in ("all", "ever"):
        start = 0.0
    else:
        raise ValueError(f"未知 window: {window!r}（可用 today|24h|7d|all）")
    if since not in (None, ""):
        parsed = _as_epoch(since)
        if parsed is None:
            raise ValueError(f"无法解析 since: {since!r}")
        start = parsed
    end = current
    if until not in (None, ""):
        parsed = _as_epoch(until)
        if parsed is None:
            raise ValueError(f"无法解析 until: {until!r}")
        end = parsed
    return {"since": start, "until": end, "preset": preset}


def _extract_properties(metrics: Any) -> Dict[str, float]:
    """只取写明的性质指标，不猜、不补占位值。"""
    out: Dict[str, float] = {}
    if not isinstance(metrics, dict):
        return out
    for key in PROPERTY_KEYS:
        value = metrics.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            out[key] = float(value)
        except (TypeError, ValueError):
            continue
    return out


#: 判据口径字段（阈值类），不算性质指标、也不算「其它数值指标」。
_OTHER_IGNORE_KEYS = {"contrast", "threshold", "passed", "value", "operator", "metric", "duration", "elapsed"}


def _extract_other(metrics: Any) -> Dict[str, float]:
    """取除性质指标与判据字段之外、确实写出的数值指标（如 T1_us / T2_us / xeb_p）。

    只取实测写出的值，不猜、不补占位值；键名保持上游原样，由前端按别名表展示。
    """
    out: Dict[str, float] = {}
    if not isinstance(metrics, dict):
        return out
    for key, value in metrics.items():
        if key in _OTHER_IGNORE_KEYS or key in PROPERTY_KEYS:
            continue
        if value is None or isinstance(value, bool):
            continue
        try:
            out[key] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def _records_samples(
    records_dir: Path,
    scan_since: float,
    scan_until: float,
    warnings: List[str],
    limit: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """从 run-records jsonl 提实测 contrast 样本（已剔除 dryRun/模拟）。

    返回 ``(samples, seen_without_contrast)``：
    * ``samples``：有明确 contrast 值的实测样本（判级原料）；
    * ``seen_without_contrast``：**有运行记录但没有 contrast 值**的比特，
      用来把「无数据」与「从未测过」在界面上分开 —— 两者都不是判级结果，
      但含义完全不同（后者是压根没跑过）。
    """
    writer = RunRecordWriter(directory=str(records_dir))
    try:
        listed = writer.list_records(limit=limit)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"run-records 读取失败: {type(exc).__name__}: {exc}")
        return [], {}
    chronological = list(reversed(listed))
    records = collapse_records(chronological)
    try:
        records = filter_records(records, since=scan_since, until=scan_until)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"run-records 时间过滤失败: {type(exc).__name__}: {exc}")
        return [], {}

    samples: List[Dict[str, Any]] = []
    seen_without_contrast: Dict[str, Dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        # dryRun / 模拟来源的 0.72 / 0.63 占位值绝不能混入
        if record.get("dryRun") is True or _is_simulated_source(record.get("source")):
            continue
        metrics = record.get("metrics") or {}
        contrast = metrics.get("contrast") if isinstance(metrics, dict) else None
        at = _record_time(record)
        names = []
        for name in record.get("qubits") or []:
            parsed = parse_qubit_name(name)
            if parsed:
                names.append(parsed["name"])
        if not names:
            continue
        if contrast is None:
            # 有记录但这条记录里没有 contrast（例如只跑了 T1 / 读谱）→ 记「无数据」
            for name in names:
                entry = seen_without_contrast.setdefault(
                    name,
                    {"name": name, "records": 0, "at": None, "at_iso": None, "source": None},
                )
                entry["records"] += 1
                if at is not None and (entry["at"] is None or at >= entry["at"]):
                    entry["at"] = at
                    entry["at_iso"] = _iso(at)
                    entry["source"] = str(record.get("source") or "execute")
            continue
        try:
            contrast = float(contrast)
        except (TypeError, ValueError):
            continue
        if at is None:
            continue
        for name in names:
            samples.append(
                {
                    "name": name,
                    "contrast": contrast,
                    "at": at,
                    "source": str(record.get("source") or "execute"),
                    "task_id": record.get("task_id"),
                    "trace_id": record.get("trace_id"),
                    "properties": _extract_properties(metrics),
                    # 其它实测数值指标（T1_us / T2_us / xeb_p …），供详情面板展示
                    "other": _extract_other(metrics),
                }
            )
    return samples, seen_without_contrast


def _extract_run_metrics(doc: Dict[str, Any]) -> Tuple[Optional[float], Dict[str, float], Dict[str, float]]:
    """从一条 workflow run 里取 contrast + 性质指标 + 其它数值指标。

    * ``contrast``：节点 / 上下文里明确写出的值，不猜、不补占位值；
    * ``properties``：PROPERTY_KEYS 里写明的性质指标（snr / separation / sigma / p1_i / p1_x / shots）；
    * ``other``：除上述之外其它确实写出的数值指标（供详情面板「其它性质」区块展示）。

    阈值类字段（threshold / passed / value / operator …）是判据口径不是性质指标，
    一律不算进 ``other``，避免把门限误当性质。
    """
    contrast: Optional[float] = None
    properties: Dict[str, float] = {}
    other: Dict[str, float] = {}
    ignore = {"contrast", "threshold", "passed", "value", "operator", "metric", "duration", "elapsed"}

    def absorb(metrics: Any) -> None:
        nonlocal contrast
        if not isinstance(metrics, dict):
            return
        if metrics.get("contrast") is not None and contrast is None:
            try:
                contrast = float(metrics["contrast"])
            except (TypeError, ValueError):
                pass
        for key, value in metrics.items():
            if key in ignore or value is None or isinstance(value, bool):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if key in PROPERTY_KEYS:
                properties.setdefault(key, number)
            else:
                other.setdefault(key, number)

    for node in doc.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        output = node.get("output") or {}
        absorb(output.get("metrics") if isinstance(output, dict) else None)
    context = doc.get("context") or {}
    if isinstance(context, dict):
        for value in context.values():
            if isinstance(value, dict):
                absorb(value.get("metrics"))
    return contrast, properties, other


def _workflow_runs(
    workflow_dir: Path,
    scan_since: float,
    scan_until: float,
    warnings: List[str],
) -> List[Dict[str, Any]]:
    """扫描 workflow-runs，产出批次原料（纯读，不判级、不落盘）。

    每条记录保留批次派生所需的元信息：workflowName / session / startedAt /
    workflowId / runId —— 「本轮」（标定批次 B′）就是从这些字段**实时派生**的，
    不建台账、不写库。
    """
    if not workflow_dir.is_dir():
        return []
    runs: List[Dict[str, Any]] = []
    for path in sorted(workflow_dir.glob("*.json")):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        # ① 顶层 dryRun / 模拟来源
        if doc.get("dryRun") is True or _is_simulated_source(doc.get("source")):
            continue
        statements = doc.get("statements") or []
        # ② 任一语句标 dryRun 就整条丢弃（workflow 的 dryRun 是整体演练）
        if any(isinstance(s, dict) and s.get("dryRun") is True for s in statements):
            continue

        qubit = ""
        session = ""
        ir = doc.get("ir") or {}
        if isinstance(ir, dict):
            env = ir.get("env") or {}
            qubit = str(env.get("qubit") or "")
            session = str(env.get("session") or "")
        if not qubit:
            for node in doc.get("nodes") or []:
                if not isinstance(node, dict):
                    continue
                config = ((node.get("input") or {}).get("config") or {}) if isinstance(node.get("input"), dict) else {}
                candidate = str(config.get("qubit") or "")
                if parse_qubit_name(candidate):
                    qubit = candidate
                    break
        parsed = parse_qubit_name(qubit)
        if not parsed:
            continue

        started_at = _as_epoch(doc.get("startedAt"))
        completed_at = _as_epoch(doc.get("completedAt"))
        at = completed_at if completed_at is not None else started_at
        if at is None or at < scan_since or at > scan_until:
            continue

        contrast, properties, other = _extract_run_metrics(doc)
        runs.append(
            {
                "name": parsed["name"],
                "contrast": contrast,
                "at": at,
                "started_at": started_at if started_at is not None else at,
                "completed_at": completed_at,
                "source": "workflow",
                "task_id": doc.get("taskId"),
                "trace_id": None,
                "workflow_id": str(doc.get("workflowId") or path.stem),
                "run_id": str(doc.get("id") or path.stem),
                "workflow_name": str(doc.get("workflowName") or ""),
                "session": session,
                "properties": properties,
                "other": other,
                "batch_id": None,
            }
        )
    return runs


def _make_batch(
    runs: Sequence[Dict[str, Any]],
    workflow_name: str,
    session: str,
) -> Dict[str, Any]:
    """把一批 run 归成一个标定批次。batch_id = 批次内最早 run 的 workflowId。"""
    ordered = sorted(runs, key=lambda r: (r["started_at"], r["run_id"]))
    started_at = ordered[0]["started_at"]
    ended_at = max((r["completed_at"] or r["at"]) for r in ordered)
    qubits: List[str] = []
    measured: List[str] = []
    for run in ordered:
        if run["name"] not in qubits:
            qubits.append(run["name"])
        if run.get("contrast") is not None and run["name"] not in measured:
            measured.append(run["name"])
    batch = {
        "batch_id": str(ordered[0]["workflow_id"]),
        "workflow_name": workflow_name,
        "session": session,
        "started_at": started_at,
        "started_at_iso": _iso(started_at),
        "ended_at": ended_at,
        "ended_at_iso": _iso(ended_at),
        "run_count": len(ordered),
        "qubits": sorted(qubits),
        "measured_qubits": sorted(measured),
        "runs": list(ordered),
    }
    for run in ordered:
        run["batch_id"] = batch["batch_id"]
    return batch


def derive_batches(runs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """派生标定批次（B′）：分组键 = (workflowName, session, startedAt 邻近 ≤30min)。

    * 同组内按 startedAt 排序，相邻间隔 > ``BATCH_GAP_SECONDS`` 就断成新批次；
    * ``batch_id`` = 批次内最早 run 的 workflowId；
    * 返回按 startedAt 升序排列。
    """
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for run in runs:
        key = (str(run.get("workflow_name") or ""), str(run.get("session") or ""))
        groups.setdefault(key, []).append(run)

    batches: List[Dict[str, Any]] = []
    for (workflow_name, session), items in groups.items():
        ordered = sorted(items, key=lambda r: (r["started_at"], r["run_id"]))
        chunk: List[Dict[str, Any]] = []
        for run in ordered:
            if chunk and (run["started_at"] - chunk[-1]["started_at"]) > BATCH_GAP_SECONDS:
                batches.append(_make_batch(chunk, workflow_name, session))
                chunk = []
            chunk.append(run)
        if chunk:
            batches.append(_make_batch(chunk, workflow_name, session))
    batches.sort(key=lambda b: b["started_at"])
    return batches


def _batch_public_view(batch: Dict[str, Any]) -> Dict[str, Any]:
    """批次对外视图（不含内部 runs 明细）。"""
    return {
        "batch_id": batch["batch_id"],
        "workflow_name": batch["workflow_name"],
        "session": batch["session"],
        "started_at": batch["started_at"],
        "started_at_iso": batch["started_at_iso"],
        "ended_at": batch["ended_at"],
        "ended_at_iso": batch["ended_at_iso"],
        "run_count": batch["run_count"],
        "qubits": batch["qubits"],
        "measured_qubits": batch["measured_qubits"],
        "source": "workflow-runs",
    }


def _workflow_samples(
    workflow_dir: Path,
    scan_since: float,
    scan_until: float,
    warnings: List[str],
) -> List[Dict[str, Any]]:
    """从 workflow-runs 提真实 contrast 样本；dryRun 文件/语句一律跳过。"""
    samples: List[Dict[str, Any]] = []
    for run in _workflow_runs(workflow_dir, scan_since, scan_until, warnings):
        if run.get("contrast") is None:
            continue
        samples.append(run)
    return samples


def _summarize(samples: Sequence[Dict[str, Any]], warnings: List[str]) -> List[Dict[str, Any]]:
    """按比特汇总最新实测值，判级调 evaluate_contrast（唯一真源）。"""
    by_qubit: Dict[str, Dict[str, Any]] = {}
    for sample in samples:
        name = sample["name"]
        entry = by_qubit.get(name)
        if entry is None:
            entry = {
                "name": name,
                "latest_contrast": sample["contrast"],
                "verdict": None,
                "last_at": sample["at"],
                "last_at_iso": _iso(sample["at"]),
                "source": sample.get("source"),
                "samples": 0,
                # 最近一次实测的性质指标 / 其它数值指标（历史比特详情面板要用）
                "properties": dict(sample.get("properties") or {}),
                "other": dict(sample.get("other") or {}),
            }
            by_qubit[name] = entry
        entry["samples"] += 1
        if sample["at"] >= entry["last_at"]:
            entry["latest_contrast"] = sample["contrast"]
            entry["last_at"] = sample["at"]
            entry["last_at_iso"] = _iso(sample["at"])
            entry["source"] = sample.get("source")
            entry["properties"] = dict(sample.get("properties") or {})
            entry["other"] = dict(sample.get("other") or {})

    # 读出 SNR（sep/sigma）单列判级：独立于 contrast，不参与底色判定。
    for entry in by_qubit.values():
        snr_value = (entry.get("properties") or {}).get("snr")
        verdict, value, error = _snr_verdict_of(snr_value)
        if error and error not in warnings:
            warnings.append(error)
        entry["snr"] = value
        entry["snr_verdict"] = verdict

    out: List[Dict[str, Any]] = []
    for name in sorted(by_qubit):
        entry = by_qubit[name]
        verdict, error = _verdict_of(entry["latest_contrast"])
        if error and error not in warnings:
            warnings.append(error)
        entry["verdict"] = verdict
        out.append(entry)
    return out


def aggregate_state(
    window: Any = "today",
    since: Any = None,
    until: Any = None,
    *,
    records_dir: Optional[str] = None,
    workflow_dir: Optional[str] = None,
    scan_limit: int = DEFAULT_SCAN_LIMIT,
    now: Optional[float] = None,
    batch: Optional[str] = None,
) -> Dict[str, Any]:
    """聚合态区分：本轮窗口（current）+ 最近 N 天历史（history）+ 标定批次（B′）。

    返回结构与 ``GET /qubit/chips/state`` 契约一致（只加字段不删旧字段）；
    任何解析失败返回 ``ok=False`` + ``reason``，不抛异常。

    ``batch``（可选）：指定要看的批次 batch_id；不给则取 ``startedAt`` 最大的批次
    作为「本轮」（B′ 口径：批次由 workflow-runs 实时派生，不落盘）。
    """
    warnings: List[str] = []
    try:
        bounds = resolve_window(window, since, until, now=now)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "warnings": warnings}

    current_time = float(now) if now is not None else time.time()
    scan_since = min(bounds["since"], current_time - HISTORY_DAYS * 24 * 3600)
    scan_until = max(bounds["until"], current_time)

    rd = Path(records_dir).expanduser() if records_dir else _server_dir() / "data" / "run-records"
    wd = Path(workflow_dir).expanduser() if workflow_dir else _server_dir() / "data" / "workflow-runs"

    samples, seen_without_contrast = _records_samples(rd, scan_since, scan_until, warnings, scan_limit)
    runs = _workflow_runs(wd, scan_since, scan_until, warnings)
    samples.extend([run for run in runs if run.get("contrast") is not None])
    # 有实测 run 但这条 run 里没有 contrast 的比特 ⇒ 记「无数据」（不是「未测到」）
    for run in runs:
        if run.get("contrast") is not None:
            continue
        entry = seen_without_contrast.setdefault(
            run["name"],
            {"name": run["name"], "records": 0, "at": None, "at_iso": None, "source": None},
        )
        entry["records"] += 1
        if entry["at"] is None or run["at"] >= entry["at"]:
            entry["at"] = run["at"]
            entry["at_iso"] = _iso(run["at"])
            entry["source"] = "workflow"

    history = _summarize(samples, warnings)
    current_summaries = _summarize(
        [s for s in samples if bounds["since"] <= s["at"] <= bounds["until"]], warnings
    )

    current_qubits = [
        {
            "name": item["name"],
            "contrast": item["latest_contrast"],
            "verdict": item["verdict"],
            "at": item["last_at_iso"],
            "source": item["source"],
            "samples": item["samples"],
            # 读出 SNR 单列判级（独立于 contrast）
            "snr": item.get("snr"),
            "snr_verdict": item.get("snr_verdict"),
            # 最近一次实测的性质指标 / 其它数值指标（详情面板只展示，不判级）
            "properties": dict(item.get("properties") or {}),
            "other": dict(item.get("other") or {}),
        }
        for item in current_summaries
    ]
    history_qubits = [
        {
            "name": item["name"],
            "latest_contrast": item["latest_contrast"],
            "verdict": item["verdict"],
            "last_at": item["last_at_iso"],
            "source": item["source"],
            "samples": item["samples"],
            # 读出 SNR 单列判级（独立于 contrast）
            "snr": item.get("snr"),
            "snr_verdict": item.get("snr_verdict"),
            # 历史比特也要能回带最近一次实测的性质指标（否则历史详情恒空）
            "properties": dict(item.get("properties") or {}),
            "other": dict(item.get("other") or {}),
        }
        for item in history
    ]

    tested_families = {
        parsed["family"]
        for item in current_qubits
        for parsed in [parse_qubit_name(item["name"])]
        if parsed
    }
    untested = [family for family in FAMILIES if family not in tested_families]

    # ── 标定批次（B′）：由 workflow-runs 实时派生 ────────────────────────────
    batches = derive_batches(runs)
    selected = _select_batch(batches, batch, warnings)
    batch_qubits = _batch_qubits(selected, warnings) if selected else []
    batch_view = _batch_public_view(selected) if selected else None

    # 批次外的历史样本：本轮批次之外的实测（用于「○历史」分层，不与本轮混为一谈）
    #
    # 注意：不能只按 `sample.batch_id != selected_id` 过滤。run-records 路径产出的
    # 样本根本没有 batch_id（见 _records_samples），workflow-runs 路径的样本则带
    # batch_id。两类样本混在一起时，纯 batch_id 过滤会把「本轮批次内的比特」
    # 的 run-records 样本也算进批次外历史 —— 于是同一个比特同时出现在
    # 「● 本轮」和「○ 历史」两层（F1）。
    #
    # 正确口径：**按比特名**排除本轮批次内的比特。这样两个来源都一致，
    # 且与前端 ChipViewTab 的 `!batchMap.has(q.name)` 过滤口径完全对齐。
    selected_id = selected["batch_id"] if selected else None
    batch_qubit_names = {q["name"] for q in batch_qubits}
    outside_samples = [
        s
        for s in samples
        if s.get("batch_id") != selected_id and s["name"] not in batch_qubit_names
    ]
    history_outside = _summarize(outside_samples, warnings)
    history_outside_qubits = [
        {
            "name": item["name"],
            "latest_contrast": item["latest_contrast"],
            "verdict": item["verdict"],
            "last_at": item["last_at_iso"],
            "source": item["source"],
            "samples": item["samples"],
            # 读出 SNR 单列判级（独立于 contrast）
            "snr": item.get("snr"),
            "snr_verdict": item.get("snr_verdict"),
            # 历史比特同样回带最近一次实测的性质指标 / 其它数值指标
            "properties": dict(item.get("properties") or {}),
            "other": dict(item.get("other") or {}),
        }
        for item in history_outside
    ]

    # 不变式：批次外历史与本轮批次比特必须不相交。F1 的验收断言。
    _outside_overlap = sorted(
        {q["name"] for q in history_outside_qubits} & {q["name"] for q in batch_qubits}
    )
    assert not _outside_overlap, (
        "批次外历史与本轮批次比特重叠（应为 ∅）：" + ", ".join(_outside_overlap)
    )

    # 「无数据」= 有运行记录但**没有任何** contrast 值；与「从未测到」严格分开。
    # 已有 contrast 的比特即便另有无 contrast 的运行记录，也不算「无数据」。
    measured_names = {s["name"] for s in samples if s.get("contrast") is not None}
    no_data = [
        {
            "name": name,
            "records": entry.get("records", 0),
            "at": entry.get("at_iso"),
            "source": entry.get("source"),
        }
        for name, entry in sorted(seen_without_contrast.items())
        if name not in measured_names
    ]

    return {
        "ok": True,
        "window": {
            "preset": bounds["preset"],
            "since": _iso(bounds["since"]),
            "until": _iso(bounds["until"]),
            "since_epoch": bounds["since"],
            "until_epoch": bounds["until"],
        },
        "current": {"qubits": current_qubits},
        "history": {"qubits": history_qubits},
        "total_tested": len(current_qubits),
        "untested_families": untested,
        # ── 新增（B′ 批次口径）─────────────────────────────────────────────
        "batch": batch_view,
        "batch_qubits": batch_qubits,
        "batches": [_batch_public_view(b) for b in batches],
        "batch_measured_count": len(batch_qubits),
        "no_data": no_data,
        # 批次外历史（不含本轮批次样本），供「○历史」分层
        "history_outside": {"qubits": history_outside_qubits},
        "warnings": warnings,
        "reason": None,
    }


def _select_batch(
    batches: Sequence[Dict[str, Any]],
    batch_id: Optional[str],
    warnings: List[str],
) -> Optional[Dict[str, Any]]:
    """挑批次：给了 batch_id 就按 id 取；否则取 startedAt 最大的批次（= 本轮）。"""
    if not batches:
        if batch_id:
            warnings.append(f"未找到批次 {batch_id}（workflow-runs 里派生不出批次）")
        return None
    if batch_id:
        wanted = str(batch_id).strip()
        for candidate in batches:
            if candidate["batch_id"] == wanted:
                return candidate
        warnings.append(f"未找到批次 {batch_id}，回退到最新批次")
    return batches[-1]


def _batch_qubits(batch: Dict[str, Any], warnings: List[str]) -> List[Dict[str, Any]]:
    """批次内每个比特的最新一条实测值 + 判级 + 性质指标。"""
    latest: Dict[str, Dict[str, Any]] = {}
    for run in batch.get("runs") or []:
        if run.get("contrast") is None:
            continue
        name = run["name"]
        entry = latest.get(name)
        if entry is None or run["at"] >= entry["at"]:
            latest[name] = run
    out: List[Dict[str, Any]] = []
    for name in sorted(latest):
        run = latest[name]
        verdict, error = _verdict_of(run["contrast"])
        if error:
            warnings.append(error)
        properties = run.get("properties") or {}
        snr_verdict, snr_value, snr_error = _snr_verdict_of(properties.get("snr"))
        if snr_error:
            warnings.append(snr_error)
        out.append(
            {
                "name": name,
                "contrast": run["contrast"],
                "verdict": verdict,
                "snr": snr_value,
                "snr_verdict": snr_verdict,
                "at": _iso(run["at"]),
                "source": run.get("source"),
                "batch_id": run.get("batch_id"),
                "workflow_id": run.get("workflow_id"),
                "run_id": run.get("run_id"),
                "task_id": run.get("task_id"),
                "properties": dict(properties),
                "other": run.get("other") or {},
            }
        )
    return out
