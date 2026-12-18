"""template_catalog - workflow 序列模板与 Tier2 单步模板的**只读**统一目录。

背景（见 ``_local/artifacts/workflow-templates-unification.md``）：

* workflow 页那十几个模板是 ``.qwf`` 文本——**整条实验序列**，给人看、手动跑；
* Tier2 模板库（``templates.json`` + ``TemplateStore``）是**单步动作写法**，
  给 router 决策 G1/G2/G3 自动匹配；
* 两者粒度差一层（序列 vs 原子动作，父子关系），是统一抓手而不是重复实现。

本模块只做**投影**：把两种形态归一化成同一个目录条目结构，做筛选与分页。
它**不写** ``templates.json``、不改 ``.qwf``、不触发 lint/执行：读取函数只调用
``qwf_store.list_workflows()``（纯文件系统只读）与 ``TemplateStore.merged()``
（读文件 + 内存归一化，不调用任何 save/upsert/record_outcome）。

统一条目结构::

    {
      "kind": "sequence" | "step",
      "id": str, "name": str, "source": str,
      "applicability": {"chip": ..., "qubits": [...], "scope": ...},
      "params": dict, "stats": dict,
      "updated_at": float | None,   # epoch 秒；两种形态统一成同一类型
      "path": str | None,           # 仅 sequence 有（.qwf 文件名）
      ...
    }

``step`` 条目另外平铺 schema v2 的 14 个字段（``SCHEMA_FIELDS``），供前端表单直接复用。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional

from services.common.templates import SCHEMA_FIELDS, normalize_template
from services.common.tier3_evidence import template_fingerprint

KIND_SEQUENCE = "sequence"
KIND_STEP = "step"
KINDS = (KIND_SEQUENCE, KIND_STEP)

MAX_LIMIT = 200
DEFAULT_LIMIT = 50

_ANY_VALUES = (None, "", "*", "any")


def _as_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _iso_to_epoch(value: Any) -> Optional[float]:
    """``qwf_store`` 的 ``updatedAt``（本地时间 ISO 串）→ epoch 秒；坏值给 None。"""
    text = _text(value)
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


def _norm_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    out: List[str] = []
    for item in value if isinstance(value, (list, tuple)) else []:
        text = _text(item)
        if text and text.lower() not in ("any", "*") and text not in out:
            out.append(text)
    return out


# ── 单条投影 ────────────────────────────────────────────────────────────────

def normalize_sequence(raw: Any) -> Dict[str, Any]:
    """一条 ``qwf_store.list_workflows()`` 项 → 统一 sequence 条目。

    只给摘要（标题/描述/标签/节点数/ops）+ 路径；**不解析内部步骤**、不碰 IR
    执行链。缺字段一律给默认值，坏数据不会让整个目录挂掉。
    """
    item = _as_dict(raw)
    name = _text(item.get("title") or item.get("name") or item.get("id"), "workflow")
    return {
        "kind": KIND_SEQUENCE,
        "id": _text(item.get("id") or item.get("workflowId") or name, "workflow"),
        "name": name,
        "source": _text(item.get("source"), "saved"),
        "applicability": {"chip": None, "qubits": [], "scope": None},
        "params": {},
        "stats": {
            "node_count": max(0, int(_float(item.get("nodeCount")) or 0)),
            "size": max(0, int(_float(item.get("size")) or 0)),
            "version": int(_float(item.get("version")) or 1),
        },
        "updated_at": _iso_to_epoch(item.get("updatedAt") or item.get("updated_at")),
        "path": _text(item.get("path")) or None,
        "description": _text(item.get("description")),
        "tags": _norm_str_list(item.get("tags")),
        "error": _text(item.get("error")) or None,
    }


def normalize_step(raw: Any) -> Dict[str, Any]:
    """一条模板 → 统一 step 条目（平铺 schema v2 的 14 字段 + 统一信封）。"""
    template = normalize_template(raw)  # 老模板补齐 v2 默认值，纯内存
    applicability = _as_dict(template.get("applicability"))
    effect = _as_dict(template.get("effect_stats"))
    observed = _as_dict(template.get("observed"))
    params = _as_dict(template.get("param_defaults"))
    entry: Dict[str, Any] = {
        # 统一信封
        "kind": KIND_STEP,
        "name": _text(_as_dict(template.get("action")).get("fn")) or _text(template.get("id"), "step"),
        # 内容指纹（与 TemplateStore.instances() 同口径）：供管理端「二次确认硬删除」
        # 的 expect_fingerprint 使用；纯只读投影，不写盘。
        "fingerprint": template_fingerprint(template),
        "params": params,
        "stats": {
            "success_count": int(_float(effect.get("success_count")) or 0),
            "failure_count": int(_float(effect.get("failure_count")) or 0),
            "success_rate": _float(template.get("success_rate")),
            "last_success_at": _float(effect.get("last_success_at")),
            "last_failure_at": _float(effect.get("last_failure_at")),
            "observed_success": int(_float(observed.get("success")) or 0),
            "observed_failure": int(_float(observed.get("failure")) or 0),
        },
        "updated_at": _float(effect.get("last_success_at")),
        "path": None,
        # 复用 schema v2 的 14 字段，前端表单可直接照 SCHEMA_FIELDS 渲染
        **{key: template.get(key) for key in SCHEMA_FIELDS},
    }
    # applicability 已在 SCHEMA_FIELDS 里，这里只做缺字段兜底
    entry["applicability"] = {
        "chip": applicability.get("chip"),
        "qubits": _norm_str_list(applicability.get("qubits")),
        "scope": applicability.get("scope"),
    }
    return entry


# ── 筛选 / 聚合 ─────────────────────────────────────────────────────────────

def _match_one(entry: Dict[str, Any], *, kind: Optional[str], chip: Optional[str],
               qubit: Optional[str], scope: Optional[str], keyword: str) -> bool:
    if kind and entry.get("kind") != kind:
        return False
    applicability = _as_dict(entry.get("applicability"))
    # sequence 没有适用范围声明 → 视作「不限」（与 templates.ANY_VALUES 同义），
    # 不因为 chip/qubit/scope 筛选而丢掉整类序列。
    if chip and applicability.get("chip") not in _ANY_VALUES + (chip,):
        return False
    if qubit:
        qubits = _norm_str_list(applicability.get("qubits"))
        if qubits and qubit not in qubits:
            return False
    if scope and applicability.get("scope") not in _ANY_VALUES + (scope,):
        return False
    if keyword:
        haystack = " ".join(str(entry.get(key) or "") for key in
                            ("id", "name", "path", "source", "description"))
        haystack += " " + " ".join(_norm_str_list(entry.get("tags")))
        if entry.get("kind") == KIND_STEP:
            action = _as_dict(entry.get("action"))
            haystack += " " + str(action.get("fn") or "") + " " + str(entry.get("edge") or "")
        if keyword.lower() not in haystack.lower():
            return False
    return True


def build_catalog(sequences: Iterable[Any], steps: Iterable[Any], *,
                  kind: Optional[str] = None,
                  chip: Optional[str] = None,
                  qubit: Optional[str] = None,
                  scope: Optional[str] = None,
                  keyword: str = "",
                  limit: int = DEFAULT_LIMIT,
                  offset: int = 0) -> Dict[str, Any]:
    """纯函数：把两形态条目投影、筛选、排序、分页。零 IO、零写盘。"""
    kind = _text(kind) or None
    if kind and kind not in KINDS:
        kind = None  # 未知 kind 当没筛，避免误清空
    try:
        limit = max(1, min(int(limit), MAX_LIMIT))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT
    try:
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        offset = 0

    entries: List[Dict[str, Any]] = [normalize_sequence(s) for s in (sequences or [])]
    entries += [normalize_step(s) for s in (steps or [])]
    matched = [e for e in entries if _match_one(
        e, kind=kind, chip=chip, qubit=qubit, scope=scope, keyword=_text(keyword))]

    # 序列在前、单步在后；同类按 updated_at 降序（None 视为 0），同时间按 id 稳定。
    order = {KIND_SEQUENCE: 0, KIND_STEP: 1}
    matched.sort(key=lambda e: (order.get(e.get("kind"), 9),
                                -(e.get("updated_at") or 0.0),
                                str(e.get("id") or "")))
    total = len(matched)
    page = matched[offset:offset + limit]
    return {
        "ok": True,
        "total": total,
        "count": len(page),
        "limit": limit,
        "offset": offset,
        "items": page,
        "filters": {"kind": kind, "chip": chip, "qubit": qubit, "scope": scope,
                    "keyword": _text(keyword)},
    }


# ── 默认只读读取器（惰性 import，不改服务端启动行为）─────────────────────────

def default_sequence_reader() -> List[Dict[str, Any]]:
    """只读列 ``.qwf`` 存档/示例（纯文件系统，不解析内部步骤、不触发 lint）。"""
    from services.workflow_service import qwf_store

    return list(qwf_store.list_workflows())


def default_step_reader() -> List[Dict[str, Any]]:
    """只读合流 Tier2 模板（merged 只 load + 内存归一化，绝不落盘）。"""
    from services.common.template_store import TemplateStore

    return list(TemplateStore().merged())


def load_catalog(*, sequence_reader: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 step_reader: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 **filters: Any) -> Dict[str, Any]:
    """聚合两形态；读取器可注入，便于单测 mock 并断言零写调用。"""
    sequences = (sequence_reader or default_sequence_reader)()
    steps = (step_reader or default_step_reader)()
    return build_catalog(sequences, steps, **filters)


__all__ = [
    "KIND_SEQUENCE", "KIND_STEP", "KINDS", "MAX_LIMIT", "DEFAULT_LIMIT",
    "normalize_sequence", "normalize_step", "build_catalog", "load_catalog",
    "default_sequence_reader", "default_step_reader",
]
