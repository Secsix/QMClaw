"""services/common/tier3_evidence.py — Tier3（大模型生成）→ Tier2（模板库）证据账本。

用户确认（2026-12-09）：**本轮只记录不自动入库**。每当 Tier 3 生成的模板被实际
使用，记一条证据（内容指纹 / 使用场景 / 成败 / run_id / 时间）；按指纹聚合出
使用次数、成功率、连续成功/失败；达到阈值只生成「建议入库 / 建议淘汰」提醒，
由人或下一轮决定要不要动模板库 —— 本模块**绝不写模板库**。

职责边界：

* 本模块只做**判定与聚合（纯函数）+ 持久化（``Tier3EvidenceStore``）**，且写盘目标
  只有 ``data/state_ledger/tier3_evidence.json`` 一个文件；
* 模板库的读写全在 ``services/common/template_store.py``，本模块对它**零写调用**
  （单测用 mock 断言）；阈值达成不会触发 ``TemplateStore.upsert`` / ``apply_outcome``
  / ``retire`` 等任何写入；
* 写盘失败不抛（证据账本坏了不能打断测控链路），与 ``evidence_store`` 同口径。

指纹稳定性：只取模板**语义内容**（忽略键顺序、缩进、空格），用 ``sort_keys`` +
``separators`` 的 canonical JSON 做 sha256，再截 16 位（对齐 ``program_fingerprint``）。
``source`` / ``status`` / ``schema_version`` / ``observed`` 这类运行期元数据不参与
指纹 —— 同一份生成内容无论谁记、记几次，指纹都一样。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

SCHEMA_VERSION = 1
STORE_VERSION = 1
STORE_FILENAME = "tier3_evidence.json"

# 「这条模板来自大模型生成」的 source 值（LLM 兜底路径 G3 走的就是这个来源）
LLM_SOURCE = "llm"
# 提醒状态：pending（待处理）/ acknowledged（已处理）/ ignored（已忽略）
REMINDER_PENDING = "pending"
REMINDER_ACKNOWLEDGED = "acknowledged"
REMINDER_IGNORED = "ignored"
REMINDER_STATUSES = (REMINDER_PENDING, REMINDER_ACKNOWLEDGED, REMINDER_IGNORED)
REMINDER_PROMOTE = "promote"       # 建议入库
REMINDER_DEMOTE = "demote"         # 建议淘汰

SUCCESS_STATUSES = ("success", "completed", "qiskit_completed", "ok", "passed", "done")
FAILURE_STATUSES = ("failed", "failure", "error", "timeout", "aborted", "cancelled", "stuck")

# 默认阈值：建议入库 = 连续成功 ≥ 3 且样本 ≥ 5；建议淘汰 = 连续失败 ≥ 3
DEFAULT_THRESHOLDS: Dict[str, Any] = {
    "promote_consecutive_success": 3,
    "promote_min_samples": 5,
    "promote_min_success_rate": 0.6,
    "demote_consecutive_failure": 3,
    "history_limit": 200,
}

# 计算指纹时排除的运行期元数据（内容相同 = 指纹相同）
_FINGERPRINT_EXCLUDE = frozenset(
    ("source", "status", "schema_version", "observed", "success_rate", "effect_stats",
     "consecutive_success", "consecutive_failure", "history", "last_used_at", "last_success_at",
     "last_failure_at", "id")
)


def _as_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _now(now: Optional[float] = None) -> float:
    return float(time.time() if now is None else now)


def canonical_template(template: Any) -> Dict[str, Any]:
    """只保留模板的语义内容（递归排序键、丢运行期元数据），用于稳定指纹。"""
    raw = _as_dict(template)

    def _clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: _clean(v) for k, v in sorted(value.items()) if k not in _FINGERPRINT_EXCLUDE}
        if isinstance(value, (list, tuple)):
            return [_clean(v) for v in value]
        return value

    return _clean(raw)


def template_fingerprint(template: Any) -> str:
    """稳定内容指纹：同一份模板，不同键序 / 空格 / 运行期元数据 → 同一个 16 位 hex。

    显式给 ``template["fingerprint"]`` 时沿用（人/上游已算好的不算内容）。
    """
    raw = _as_dict(template)
    explicit = str(raw.get("fingerprint") or "").strip()
    if explicit:
        return explicit
    canonical = canonical_template(raw)
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8", "replace")).hexdigest()[:16]


def normalize_entry(
    template: Any,
    *,
    success: Any = None,
    run_id: Optional[str] = None,
    fn: Optional[str] = None,
    edge: Optional[str] = None,
    chip: Optional[str] = None,
    qubit: Optional[str] = None,
    scope: Optional[str] = None,
    source: Optional[str] = None,
    status: Optional[str] = None,
    now: Optional[float] = None,
    note: str = "",
) -> Dict[str, Any]:
    """归一化一条使用证据（成功/失败口径与 ``templates.py`` 一致，不猜）。"""
    raw = _as_dict(template)
    stamp = _now(now)

    result = success
    if result is None:
        result = status
    if isinstance(result, bool):
        succeeded: Optional[bool] = result
    elif isinstance(result, str):
        text = result.strip().lower()
        if text in SUCCESS_STATUSES:
            succeeded = True
        elif text in FAILURE_STATUSES:
            succeeded = False
        else:
            succeeded = None
    else:
        succeeded = None

    # 使用场景：显式参数优先，其次从模板自身推导（scope 默认 qubit）
    action = _as_dict(raw.get("action"))
    tpl_scope = str(raw.get("scope") or "qubit")
    app = _as_dict(raw.get("applicability"))
    return {
        "id": "EV-" + hashlib.sha256(
            ("%s|%s|%s" % (template_fingerprint(raw), run_id or "", stamp)).encode("utf-8", "replace")
        ).hexdigest()[:12],
        "fingerprint": template_fingerprint(raw),
        "fn": str(fn or action.get("fn") or "").strip(),
        "edge": str(edge or raw.get("edge") or "").strip(),
        "chip": str(chip or "").strip(),
        "qubit": str(qubit or "").strip(),
        "scope": str(scope or app.get("scope") or tpl_scope).strip(),
        "source": str(source or raw.get("source") or LLM_SOURCE).strip(),
        "run_id": str(run_id or "").strip(),
        "success": succeeded,
        "status": str(status or "").strip(),
        "created_at": stamp,
        "note": str(note or ""),
    }


def _norm_thresholds(thresholds: Any) -> Dict[str, Any]:
    merged = dict(DEFAULT_THRESHOLDS)
    for key in DEFAULT_THRESHOLDS:
        if key in _as_dict(thresholds):
            merged[key] = thresholds[key]
    for key in ("promote_consecutive_success", "promote_min_samples", "demote_consecutive_failure", "history_limit"):
        merged[key] = max(1, _to_int(merged.get(key), DEFAULT_THRESHOLDS[key]))
    merged["promote_min_success_rate"] = float(merged.get("promote_min_success_rate") or 0.0)
    return merged


def _recompute_stats(agg: Dict[str, Any]) -> None:
    """按当前 entries 重算一个指纹聚合（成功率 / 连续成功失败 / 最近使用）。"""
    history = agg.get("history") or []
    agg["uses"] = len(history)
    agg["successes"] = sum(1 for e in history if e.get("success") is True)
    agg["failures"] = sum(1 for e in history if e.get("success") is False)
    n = agg["uses"]
    agg["success_rate"] = round(agg["successes"] / n, 4) if n else 0.0
    streak = 0
    last_value: Optional[bool] = None
    for entry in history:  # history 按时间从旧到新保存
        value = entry.get("success")
        if value is None:
            continue
        if value is last_value:
            streak += 1
        else:
            streak = 1
            last_value = value
    agg["consecutive_success"] = streak if last_value is True else 0
    agg["consecutive_failure"] = streak if last_value is False else 0
    agg["last_used_at"] = max(
        (float(e.get("created_at") or 0.0) for e in history), default=0.0
    )
    agg["last_success_at"] = max(
        (float(e.get("created_at") or 0.0) for e in history if e.get("success") is True), default=0.0
    )


def aggregate(
    entries: Iterable[Dict[str, Any]],
    *,
    thresholds: Any = None,
    prior_templates: Any = None,
) -> Dict[str, Any]:
    """按指纹聚合证据，产出统计 + 建议提醒（**纯函数，绝不写模板库**）。

    建议入库 / 建议淘汰只是一条 ``kind=promote|demote`` 的提醒记录，带齐证据指纹与
    当前统计；同一指纹 + kind 不会重复提醒（已存在的 pending/acknowledged/ignored
    提醒都算处理过；状态回落后再次达阈值才重新出一条新的 pending）。

    ``prior_templates`` 只用于给提醒附上示例场景（fn/edge/chip/qubit/scope），
    只读不写。
    """
    cfg = _norm_thresholds(thresholds)
    by_fp: Dict[str, Dict[str, Any]] = {}
    for raw in (entries or []):
        if not isinstance(raw, dict):
            continue
        entry = dict(raw)
        fp = str(entry.get("fingerprint") or template_fingerprint(entry))
        agg = by_fp.setdefault(
            fp,
            {
                "fingerprint": fp,
                "history": [],
                "fn": str(entry.get("fn") or ""),
                "edge": str(entry.get("edge") or ""),
                "chip": str(entry.get("chip") or ""),
                "qubit": str(entry.get("qubit") or ""),
                "scope": str(entry.get("scope") or ""),
                "source": str(entry.get("source") or LLM_SOURCE),
            },
        )
        agg["history"].append(entry)

    for agg in by_fp.values():
        agg["history"].sort(key=lambda e: (float(e.get("created_at") or 0.0), str(e.get("id") or "")))
        agg["history"] = agg["history"][-cfg["history_limit"]:]
        _recompute_stats(agg)

    examples: Dict[str, Dict[str, Any]] = {}
    for raw in (prior_templates or []):
        if not isinstance(raw, dict):
            continue
        fp = template_fingerprint(raw)
        examples.setdefault(
            fp,
            {
                "fn": str(_as_dict(raw.get("action")).get("fn") or ""),
                "edge": str(raw.get("edge") or ""),
                "chip": str(_as_dict(raw.get("applicability")).get("chip") or ""),
                "qubit": str(_as_dict(raw.get("applicability")).get("qubits") or ""),
                "scope": str(_as_dict(raw.get("applicability")).get("scope") or raw.get("scope") or ""),
            },
        )

    suggestions: List[Dict[str, Any]] = []
    for fp, agg in by_fp.items():
        reason = ""
        kind = ""
        if (
            agg["consecutive_success"] >= cfg["promote_consecutive_success"]
            and agg["uses"] >= cfg["promote_min_samples"]
            and agg["success_rate"] >= cfg["promote_min_success_rate"]
        ):
            kind, reason = REMINDER_PROMOTE, "连续成功 %d 次且样本 %d 条，成功率 %.2f，达建议入库阈值" % (
                agg["consecutive_success"], agg["uses"], agg["success_rate"]
            )
        elif agg["consecutive_failure"] >= cfg["demote_consecutive_failure"]:
            kind, reason = REMINDER_DEMOTE, "连续失败 %d 次，达建议淘汰阈值" % agg["consecutive_failure"]
        if not kind:
            continue
        suggestions.append(
            {
                "id": "SG-" + hashlib.sha256((fp + "|" + kind).encode("utf-8")).hexdigest()[:12],
                "kind": kind,
                "fingerprint": fp,
                "status": REMINDER_PENDING,
                "reason": reason,
                "evidence": {
                    "uses": agg["uses"],
                    "successes": agg["successes"],
                    "failures": agg["failures"],
                    "success_rate": agg["success_rate"],
                    "consecutive_success": agg["consecutive_success"],
                    "consecutive_failure": agg["consecutive_failure"],
                    "last_used_at": agg["last_used_at"],
                    "last_success_at": agg["last_success_at"],
                },
                "scene": {
                    "fn": agg["fn"] or examples.get(fp, {}).get("fn", ""),
                    "edge": agg["edge"] or examples.get(fp, {}).get("edge", ""),
                    "chip": agg["chip"] or examples.get(fp, {}).get("chip", ""),
                    "qubit": agg["qubit"] or examples.get(fp, {}).get("qubit", ""),
                    "scope": agg["scope"] or examples.get(fp, {}).get("scope", ""),
                },
                "action_required": "人工确认后再入库/淘汰；本模块不自动改模板库",
                "created_at": _now(),
            }
        )

    return {
        "count": len(by_fp),
        "aggregates": by_fp,
        "suggestions": suggestions,
        "thresholds": cfg,
        "schema_version": SCHEMA_VERSION,
    }


def default_store_dir() -> str:
    """``<server>/data/state_ledger``（与 ``templates.json`` 同目录）。"""
    server_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(server_dir, "data", "state_ledger")


class Tier3EvidenceStore:
    """证据账本的落盘器（线程安全；目录不可写时降级临时目录，不抛异常）。

    **只写自己的账本文件**，从不 import / 调用 ``TemplateStore`` 的写方法。
    """

    def __init__(self, path: Optional[str] = None, thresholds: Any = None):
        self._lock = threading.Lock()
        self._path = path or os.path.join(default_store_dir(), STORE_FILENAME)
        self._thresholds = thresholds
        self._fallback_dir: Optional[str] = None

    @property
    def path(self) -> str:
        return self._path

    def _load(self) -> Dict[str, Any]:
        path = self._path
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {"version": STORE_VERSION, "entries": [], "suggestions": [], "thresholds": dict(DEFAULT_THRESHOLDS)}

    def _save(self, data: Dict[str, Any]) -> bool:
        data = dict(data)
        data["version"] = STORE_VERSION
        data["updated_at"] = _now()
        path = self._path
        try:
            directory = os.path.dirname(path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".tier3-evidence-", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
            except Exception:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            return True
        except Exception:
            # 目录不可写 → 降级到系统临时目录（与 evidence_store 同口径）
            try:
                alt_dir = tempfile.mkdtemp(prefix="qmclaw-tier3-evidence-")
                alt = os.path.join(alt_dir, STORE_FILENAME)
                with open(alt, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                self._fallback_dir = alt_dir
            except Exception:
                pass
            return False

    def record(
        self,
        template: Any,
        *,
        success: Any = None,
        run_id: Optional[str] = None,
        fn: Optional[str] = None,
        edge: Optional[str] = None,
        chip: Optional[str] = None,
        qubit: Optional[str] = None,
        scope: Optional[str] = None,
        source: Optional[str] = None,
        status: Optional[str] = None,
        now: Optional[float] = None,
        note: str = "",
    ) -> Dict[str, Any]:
        """记一条「Tier3 生成的模板被使用」证据；只写账本，不碰模板库。"""
        entry = normalize_entry(
            template, success=success, run_id=run_id, fn=fn, edge=edge, chip=chip,
            qubit=qubit, scope=scope, source=source, status=status, now=now, note=note,
        )
        if entry["success"] is None:
            return {"ok": False, "error": "unknown_outcome", "entry": entry}
        with self._lock:
            data = self._load()
            entries = list(data.get("entries") or [])
            entries.append(entry)
            data["entries"] = entries
            result = aggregate(entries, thresholds=self._thresholds or data.get("thresholds"))
            data["suggestions"] = self._merge_suggestions(data.get("suggestions") or [], result["suggestions"])
            written = self._save(data)
        return {
            "ok": True,
            "written": written,
            "entry": entry,
            "aggregate": result["aggregates"].get(entry["fingerprint"]),
            "suggestions": result["suggestions"],
            "path": self._path,
        }

    def _merge_suggestions(self, existing: Iterable[Dict[str, Any]], fresh: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """新建议入账；已处理过的同指纹建议不重复提醒。"""
        out = [dict(item) for item in (existing or []) if isinstance(item, dict)]
        seen = {(item.get("fingerprint"), item.get("kind")) for item in out}
        for item in fresh or []:
            key = (item.get("fingerprint"), item.get("kind"))
            if key in seen:
                continue
            out.append(dict(item))
            seen.add(key)
        return out

    def query(self, fingerprint: Optional[str] = None) -> Dict[str, Any]:
        """**只读查询**：证据明细 + 聚合统计 + 建议提醒列表。"""
        data = self._load()
        entries = list(data.get("entries") or [])
        if fingerprint:
            entries = [e for e in entries if e.get("fingerprint") == fingerprint]
        result = aggregate(entries, thresholds=self._thresholds or data.get("thresholds"))
        suggestions = list(data.get("suggestions") or [])
        if fingerprint:
            suggestions = [s for s in suggestions if s.get("fingerprint") == fingerprint]
        return {
            "ok": True,
            "entries": entries,
            "count": len(entries),
            "aggregates": result["aggregates"],
            "suggestions": suggestions,
            "thresholds": result["thresholds"],
            "path": self._path,
        }

    def mark(self, suggestion_id: str, status: str) -> Dict[str, Any]:
        """把提醒标记成已处理/已忽略（只动账本里的提醒条目，不碰模板库）。"""
        if status not in REMINDER_STATUSES:
            return {"ok": False, "error": "invalid_status", "allowed": list(REMINDER_STATUSES)}
        with self._lock:
            data = self._load()
            suggestions = list(data.get("suggestions") or [])
            found = None
            for item in suggestions:
                if str(item.get("id")) == str(suggestion_id):
                    item["status"] = status
                    item["handled_at"] = _now()
                    found = item
                    break
            if found is None:
                return {"ok": False, "error": "suggestion_not_found", "suggestion_id": suggestion_id}
            data["suggestions"] = suggestions
            written = self._save(data)
        return {"ok": True, "written": written, "suggestion": found}

    def summary(self) -> Dict[str, Any]:
        data = self._load()
        suggestions = list(data.get("suggestions") or [])
        return {
            "entries": len(data.get("entries") or []),
            "suggestions": len(suggestions),
            "pending": sum(1 for s in suggestions if s.get("status") == REMINDER_PENDING),
            "path": self._path,
        }
