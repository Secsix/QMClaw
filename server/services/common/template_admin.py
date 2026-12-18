"""services/common/template_admin.py — Tier2 模板库管理写操作（带审计，不碰写闸门）。

用户 2026-12-09 拍板补齐模板库管理界面缺的三个写操作：

* ``enable``        —— 重新启用已 retire 的模板（幂等）；
* ``update_scope``  —— 有界编辑适用范围与参数（字段白名单 + 取值校验）；
* ``delete``        —— 二次确认后硬删除单条模板（confirm + expect_fingerprint）。

边界（红线）：

* 只动 ``data/state_ledger/templates.json`` 的运行期实例，**不碰**
  ``config/state_machine.json``（出厂模板由人维护）；
* 与真机写闸门（allow_execute / allow_set_params）无关 —— 模板库不是写路径，
  本模块不读、不改任何闸门配置；
* 三步全部写审计账本 ``data/state_ledger/template_admin_audit.json``（原子写 +
  线程锁），记录时间 / 操作 / 模板指纹 / 操作前快照 / 结果；
* 审计账本写失败不抛（和其它账本同口径），但操作本身照常完成。

老模板（缺 schema v2 字段）在定位与回写时统一走 ``templates.normalize_template``
补齐默认值，语义不变。
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from services.common import template_store as ts
from services.common import templates as tpl
from services.common.tier3_evidence import template_fingerprint

AUDIT_FILENAME = "template_admin_audit.json"
AUDIT_VERSION = 1

OP_ENABLE = "enable"
OP_UPDATE_SCOPE = "update_scope"
OP_DELETE = "delete"
OPS = (OP_ENABLE, OP_UPDATE_SCOPE, OP_DELETE)

# 有界修改的字段白名单（不允许整条覆盖模板）
UPDATE_KEYS = frozenset(("applicability", "param_defaults", "param_ranges"))
APPLICABILITY_KEYS = frozenset(("chip", "qubits", "scope"))
RANGE_KEYS = frozenset(("min", "max"))
MAX_ENTRIES = 100
MAX_TEXT = 128

# 错误码 → 统一错误信封里的 code
ERROR_CODES = {
    "invalid_selector": "validation_error",
    "invalid_enabled": "validation_error",
    "invalid_changes": "validation_error",
    "unsupported_fields": "validation_error",
    "invalid_applicability": "validation_error",
    "invalid_param_defaults": "validation_error",
    "invalid_param_ranges": "validation_error",
    "confirm_required": "validation_error",
    "fingerprint_required": "validation_error",
    "fingerprint_mismatch": "validation_error",
    "template_not_found": "not_found",
}


def error_code(code: str) -> str:
    """把本模块错误码映射到 ``errors.ERROR_CODES`` 里的规范码。"""
    return ERROR_CODES.get(code, "internal_error")


def _as_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _now(now: Optional[float] = None) -> float:
    return float(time.time() if now is None else now)


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s 必须是非空字符串" % field)
    return value.strip()


def default_audit_path() -> str:
    """审计账本默认落在模板库同目录 ``<server>/data/state_ledger``。"""
    return os.path.join(ts.default_store_dir(), AUDIT_FILENAME)


class TemplateAdminAudit:
    """模板管理审计账本：只追加、原子写、线程锁；全程不碰模板库实例文件。"""

    def __init__(self, path: Optional[str] = None):
        self._lock = threading.Lock()
        self._path = path or default_audit_path()
        self._fallback_dir: Optional[str] = None

    @property
    def path(self) -> str:
        return self._path

    def _load(self) -> Dict[str, Any]:
        target = self._path
        if not os.path.exists(target) and self._fallback_dir:
            target = os.path.join(self._fallback_dir, AUDIT_FILENAME)
        try:
            with open(target, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                return data
        except Exception:
            pass
        return {"version": AUDIT_VERSION, "entries": []}

    def _save(self, data: Dict[str, Any]) -> bool:
        payload = dict(data)
        payload["version"] = AUDIT_VERSION
        payload["updated_at"] = _now()
        path = self._path
        try:
            directory = os.path.dirname(path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".template-admin-audit-", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
            except Exception:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            return True
        except Exception:
            # 目录不可写 → 降级到系统临时目录，不抛
            try:
                alt_dir = tempfile.mkdtemp(prefix="qmclaw-template-admin-audit-")
                alt = os.path.join(alt_dir, AUDIT_FILENAME)
                with open(alt, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, ensure_ascii=False, indent=2)
                self._fallback_dir = alt_dir
            except Exception:
                pass
            return False

    def append(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        """追加一条审计记录；返回带 id / created_at 的落盘条目。"""
        record = dict(entry)
        with self._lock:
            data = self._load()
            entries = list(data.get("entries") or [])
            record.setdefault("id", "AUD-%06d" % (len(entries) + 1))
            record.setdefault("created_at", _now())
            entries.append(record)
            data["entries"] = entries
            self._save(data)
        return record

    def list(self, limit: int = 50) -> Dict[str, Any]:
        """只读查询审计记录（最新在前）。"""
        entries = list(self._load().get("entries") or [])
        entries.reverse()
        limit = max(1, min(int(limit or 50), 500))
        return {"ok": True, "entries": entries[:limit], "count": len(entries), "path": self.path}


class TemplateAdmin:
    """三个管理写操作；只通过 ``TemplateStore`` 的公开 API 读写实例文件。"""

    def __init__(
        self,
        store: Optional[ts.TemplateStore] = None,
        audit: Optional[TemplateAdminAudit] = None,
    ):
        self.store = store or ts.TemplateStore()
        self.audit = audit or TemplateAdminAudit()

    # ── 定位 ──────────────────────────────────────────────────────────────

    def _find(self, template_id: Any, fingerprint: Any) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
        """在**全部实例（含 retired）**里按 id 或内容指纹定位一份模板。"""
        tid = str(template_id).strip() if template_id is not None else ""
        fp = str(fingerprint).strip() if fingerprint is not None else ""
        if not tid and not fp:
            return None, None
        items = self.store.instances()
        for index, item in enumerate(items):
            if tid and str(item.get("id")) == tid:
                return index, item
        for index, item in enumerate(items):
            if fp and template_fingerprint(item) == fp:
                return index, item
        return None, None

    def _write_instance(self, index: int, updated: Dict[str, Any]) -> bool:
        items = self.store.instances()
        if 0 <= index < len(items):
            items[index] = tpl.normalize_template(updated)
        else:
            items.append(tpl.normalize_template(updated))
        return self.store.save({"templates": items})

    @staticmethod
    def _snapshot(template: Dict[str, Any]) -> Dict[str, Any]:
        return copy.deepcopy(tpl.normalize_template(template))

    def _audit(
        self,
        operation: str,
        before: Dict[str, Any],
        result: Dict[str, Any],
        at: Optional[float] = None,
    ) -> None:
        """写一条审计（含操作前快照）；审计不可用不能把管理操作带崩。"""
        try:
            self.audit.append({
                "operation": operation,
                "template_id": str(before.get("id") or ""),
                "fingerprint": template_fingerprint(before),
                "before": self._snapshot(before),
                "created_at": _now(at),
                "result": {
                    "ok": bool(result.get("ok")),
                    "changed": bool(result.get("changed", True)),
                    "status": result.get("status"),
                    "deleted": bool(result.get("deleted", False)),
                    "written": bool(result.get("written", False)),
                    "after": result.get("after"),
                    "error": result.get("error"),
                },
            })
        except Exception:
            pass

    # ── 1. 重新启用 ──────────────────────────────────────────────────────

    def enable(
        self,
        *,
        template_id: Any = None,
        fingerprint: Any = None,
        enabled: Any = True,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """重新启用已 retire 的模板（``enabled=False`` 则反向 retire）；幂等。"""
        if not isinstance(enabled, bool):
            return {"ok": False, "error": "invalid_enabled", "message": "enabled 必须是 bool"}
        index, item = self._find(template_id, fingerprint)
        if item is None:
            return {
                "ok": False, "error": "template_not_found",
                "message": "找不到模板（template_id=%s / fingerprint=%s）" % (template_id, fingerprint),
            }
        stamp = _now(now)
        before = dict(item)
        target = dict(item)
        changed = False
        if enabled:
            if target.get("status") == "retired":
                old = target.get("status")
                target["status"] = "normal"
                target["last_transition"] = "%s->normal" % old
                target["re_enabled_at"] = stamp
                target.pop("retired_reason", None)
                target.pop("retired_at", None)
                changed = True
        else:
            if target.get("status") != "retired":
                target = tpl.retire(target, reason="admin disable", now=stamp)
                changed = True

        updated = tpl.normalize_template(target)
        written = True
        if changed:
            written = self._write_instance(index, updated)
        result = {
            "ok": True,
            "changed": changed,
            "written": written,
            "status": updated["status"],
            "fingerprint": template_fingerprint(updated),
            "template": updated,
            "after": self._snapshot(updated),
        }
        self._audit(OP_ENABLE, before, result)
        return result

    # ── 2. 有界编辑适用范围 / 参数 ────────────────────────────────────────

    def update_scope(
        self,
        *,
        template_id: Any = None,
        fingerprint: Any = None,
        changes: Any = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """白名单内编辑 ``applicability`` / ``param_defaults`` / ``param_ranges``。

        非法字段或取值直接返回 ``ok=False, error=validation_error``（HTTP 400），
        不落盘、不写审计（审计只记实际发生的操作）。
        """
        if not isinstance(changes, dict):
            return {"ok": False, "error": "invalid_changes", "message": "changes 必须是 dict"}
        unknown = set(changes) - UPDATE_KEYS
        if unknown:
            return {
                "ok": False, "error": "unsupported_fields",
                "message": "不允许修改字段: %s" % ", ".join(sorted(str(k) for k in unknown)),
                "allowed": sorted(UPDATE_KEYS),
            }
        index, item = self._find(template_id, fingerprint)
        if item is None:
            return {
                "ok": False, "error": "template_not_found",
                "message": "找不到模板（template_id=%s / fingerprint=%s）" % (template_id, fingerprint),
            }
        before = dict(item)
        target = dict(item)

        try:
            # applicability —— chip / qubits / scope，逐键有界合并
            if "applicability" in changes:
                raw = changes["applicability"]
                if not isinstance(raw, dict):
                    raise ValueError("applicability 必须是 dict")
                bad = set(raw) - APPLICABILITY_KEYS
                if bad:
                    raise ValueError("applicability 不支持字段: %s" % ", ".join(sorted(str(k) for k in bad)))
                merged = dict(_as_dict(item.get("applicability")))
                for key, value in raw.items():
                    if key == "chip":
                        if value is not None and (not isinstance(value, str) or len(value) > MAX_TEXT):
                            raise ValueError("applicability.chip 非法")
                        merged["chip"] = value.strip() if isinstance(value, str) else None
                    elif key == "scope":
                        if value is not None and (not isinstance(value, str) or len(value) > MAX_TEXT):
                            raise ValueError("applicability.scope 非法")
                        merged["scope"] = value.strip() if isinstance(value, str) else None
                    else:  # qubits
                        if isinstance(value, str):
                            value = [value]
                        if not isinstance(value, (list, tuple)) or len(value) > MAX_ENTRIES:
                            raise ValueError("applicability.qubits 非法")
                        cleaned = []
                        for entry in value:
                            if not isinstance(entry, str) or not entry.strip() or len(entry) > MAX_TEXT:
                                raise ValueError("applicability.qubits 含非法元素")
                            if entry.strip() not in cleaned:
                                cleaned.append(entry.strip())
                        merged["qubits"] = cleaned
                # 剥掉老字段，避免「显式置空被老 chip/qubit 复活」
                normalized_app = tpl.normalize_applicability({
                    "applicability": merged,
                    "scope": merged.get("scope") or item.get("scope") or tpl.DEFAULT_SCOPE_TYPE,
                })
                target["applicability"] = normalized_app
                target["scope"] = normalized_app.get("scope") or item.get("scope") or tpl.DEFAULT_SCOPE_TYPE

            # param_defaults —— 标量白名单，逐键合并
            if "param_defaults" in changes:
                raw = changes["param_defaults"]
                if not isinstance(raw, dict) or len(raw) > MAX_ENTRIES:
                    raise ValueError("param_defaults 必须是 <=%d 项的 dict" % MAX_ENTRIES)
                for key, value in raw.items():
                    if not isinstance(key, str) or not key.strip() or len(key) > MAX_TEXT:
                        raise ValueError("param_defaults 含非法字段名")
                    if not isinstance(value, (int, float, str, bool, type(None))):
                        raise ValueError("param_defaults.%s 必须是标量" % key)
                    if isinstance(value, str) and len(value) > MAX_TEXT:
                        raise ValueError("param_defaults.%s 过长" % key)
                merged_defaults = dict(_as_dict(item.get("param_defaults")))
                merged_defaults.update(raw)
                target["param_defaults"] = merged_defaults

            # param_ranges —— {min,max} | [min,max]，数值型且有界
            if "param_ranges" in changes:
                raw = changes["param_ranges"]
                if not isinstance(raw, dict) or len(raw) > MAX_ENTRIES:
                    raise ValueError("param_ranges 必须是 <=%d 项的 dict" % MAX_ENTRIES)
                parsed: Dict[str, Dict[str, Optional[float]]] = {}
                for key, spec in raw.items():
                    if not isinstance(key, str) or not key.strip() or len(key) > MAX_TEXT:
                        raise ValueError("param_ranges 含非法字段名")
                    if isinstance(spec, (list, tuple)) and len(spec) == 2:
                        low, high = spec[0], spec[1]
                    elif isinstance(spec, dict):
                        bad = set(spec) - RANGE_KEYS
                        if bad:
                            raise ValueError("param_ranges.%s 不支持字段: %s" % (key, ", ".join(sorted(str(b) for b in bad))))
                        low, high = spec.get("min"), spec.get("max")
                    else:
                        raise ValueError("param_ranges.%s 格式非法" % key)
                    low_f, high_f = _to_float(low), _to_float(high)
                    if low_f is None and high_f is None:
                        raise ValueError("param_ranges.%s 至少要给一个边界" % key)
                    if low_f is not None and high_f is not None and low_f > high_f:
                        raise ValueError("param_ranges.%s min 不能大于 max" % key)
                    parsed[key] = {"min": low_f, "max": high_f}
                merged_ranges = dict(_as_dict(item.get("param_ranges")))
                merged_ranges.update(parsed)
                target["param_ranges"] = merged_ranges
        except ValueError as exc:
            code = "unsupported_fields" if "不支持字段" in str(exc) else "invalid_%s" % (
                "applicability" if "applicability" in str(exc)
                else "param_defaults" if "param_defaults" in str(exc)
                else "param_ranges"
            )
            return {"ok": False, "error": code, "message": str(exc)}

        # 不往模板里塞 last_scope_edit_at：那会让内容指纹无故变化，
        # 前端拿旧指纹做删除二次确认就会误报不匹配；编辑时间只记在审计账本里。
        updated = tpl.normalize_template(target)
        written = self._write_instance(index, updated)
        result = {
            "ok": True,
            "changed": True,
            "written": written,
            "fingerprint": template_fingerprint(updated),
            "template": updated,
            "after": self._snapshot(updated),
        }
        self._audit(OP_UPDATE_SCOPE, before, result, at=now)
        return result

    # ── 3. 二次确认硬删除 ────────────────────────────────────────────────

    def delete(
        self,
        *,
        template_id: Any = None,
        expect_fingerprint: Any = None,
        confirm: Any = False,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """硬删除单条运行期实例；必须 ``confirm=True`` 且指纹匹配，删前写审计。"""
        if confirm is not True:
            return {"ok": False, "error": "confirm_required", "message": "硬删除必须带 confirm=true"}
        tid = str(template_id).strip() if template_id is not None else ""
        if not tid:
            return {"ok": False, "error": "invalid_selector", "message": "template_id 必填"}
        expected = str(expect_fingerprint or "").strip()
        if not expected:
            return {"ok": False, "error": "fingerprint_required", "message": "expect_fingerprint 必填"}
        index, item = self._find(template_id=tid, fingerprint=None)
        if item is None:
            return {
                "ok": False, "error": "template_not_found",
                "message": "找不到模板（template_id=%s）" % tid,
            }
        actual = template_fingerprint(item)
        if actual != expected:
            return {
                "ok": False, "error": "fingerprint_mismatch",
                "message": "指纹不匹配（期望 %s，实际 %s）" % (expected, actual),
                "expected": expected, "actual": actual,
            }
        before = dict(item)
        # 先审计后删除：即使写盘失败，账本里也留得到「谁要删哪一条」
        result: Dict[str, Any] = {
            "ok": True,
            "changed": True,
            "deleted": False,
            "written": False,
            "status": None,
            "after": None,
        }
        self._audit(OP_DELETE, before, result)
        items = self.store.instances()
        kept = [row for row in items if str(row.get("id")) != tid]
        written = self.store.save({"templates": kept})
        result.update({
            "deleted": len(kept) != len(items),
            "written": written,
            "fingerprint": actual,
            "template": self._snapshot(before),
        })
        return result
