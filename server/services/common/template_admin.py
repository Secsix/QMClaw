# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
AUDIT_FILENAME = 'template_admin_audit.json'
AUDIT_VERSION = 1
OP_ENABLE = 'enable'
OP_UPDATE_SCOPE = 'update_scope'
OP_DELETE = 'delete'
MAX_ENTRIES = 100
MAX_TEXT = 128
ERROR_CODES = {'invalid_selector': 'validation_error', 'invalid_enabled': 'validation_error', 'invalid_changes': 'validation_error', 'unsupported_fields': 'validation_error', 'invalid_applicability': 'validation_error', 'invalid_param_defaults': 'validation_error', 'invalid_param_ranges': 'validation_error', 'confirm_required': 'validation_error', 'fingerprint_required': 'validation_error', 'fingerprint_mismatch': 'validation_error', 'template_not_found': 'not_found'}

def error_code(code: str) -> str:
    """把本模块错误码映射到 ``errors.ERROR_CODES`` 里的规范码。"""
    pass

def _as_dict(value: Any) -> Dict[str, Any]:
    pass

def _now(now: Optional[float]=None) -> float:
    pass

def _to_float(value: Any) -> Optional[float]:
    pass

def _text(value: Any, field: str) -> str:
    pass

def default_audit_path() -> str:
    """审计账本默认落在模板库同目录 ``<server>/data/state_ledger``。"""
    pass

class TemplateAdminAudit:
    """模板管理审计账本：只追加、原子写、线程锁；全程不碰模板库实例文件。"""

    def __init__(self, path: Optional[str]=None):
        pass

    @property
    def path(self) -> str:
        pass

    def _load(self) -> Dict[str, Any]:
        pass

    def _save(self, data: Dict[str, Any]) -> bool:
        pass

    def append(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        """追加一条审计记录；返回带 id / created_at 的落盘条目。"""
        pass

    def list(self, limit: int=50) -> Dict[str, Any]:
        """只读查询审计记录（最新在前）。"""
        pass

class TemplateAdmin:
    """三个管理写操作；只通过 ``TemplateStore`` 的公开 API 读写实例文件。"""

    def __init__(self, store: Optional[ts.TemplateStore]=None, audit: Optional[TemplateAdminAudit]=None):
        pass

    def _find(self, template_id: Any, fingerprint: Any) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
        """在**全部实例（含 retired）**里按 id 或内容指纹定位一份模板。"""
        pass

    def _write_instance(self, index: int, updated: Dict[str, Any]) -> bool:
        pass

    @staticmethod
    def _snapshot(template: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def _audit(self, operation: str, before: Dict[str, Any], result: Dict[str, Any], at: Optional[float]=None) -> None:
        """写一条审计（含操作前快照）；审计不可用不能把管理操作带崩。"""
        pass

    def enable(self, *, template_id: Any=None, fingerprint: Any=None, enabled: Any=True, now: Optional[float]=None) -> Dict[str, Any]:
        """重新启用已 retire 的模板（``enabled=False`` 则反向 retire）；幂等。"""
        pass

    def update_scope(self, *, template_id: Any=None, fingerprint: Any=None, changes: Any=None, now: Optional[float]=None) -> Dict[str, Any]:
        """白名单内编辑 ``applicability`` / ``param_defaults`` / ``param_ranges``。

        非法字段或取值直接返回 ``ok=False, error=validation_error``（HTTP 400），
        不落盘、不写审计（审计只记实际发生的操作）。
        """
        pass

    def delete(self, *, template_id: Any=None, expect_fingerprint: Any=None, confirm: Any=False, now: Optional[float]=None) -> Dict[str, Any]:
        """硬删除单条运行期实例；必须 ``confirm=True`` 且指纹匹配，删前写审计。"""
        pass
