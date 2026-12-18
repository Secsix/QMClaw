# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
STORE_FILENAME = 'tier3_evidence.json'
LLM_SOURCE = 'llm'
REMINDER_PENDING = 'pending'
REMINDER_ACKNOWLEDGED = 'acknowledged'
REMINDER_IGNORED = 'ignored'
REMINDER_PROMOTE = 'promote'
REMINDER_DEMOTE = 'demote'
SUCCESS_STATUSES = ('success', 'completed', 'qiskit_completed', 'ok', 'passed', 'done')
FAILURE_STATUSES = ('failed', 'failure', 'error', 'timeout', 'aborted', 'cancelled', 'stuck')
DEFAULT_THRESHOLDS: Dict[str, Any] = {'promote_consecutive_success': 3, 'promote_min_samples': 5, 'promote_min_success_rate': 0.6, 'demote_consecutive_failure': 3, 'history_limit': 200}

def _as_dict(value: Any) -> Dict[str, Any]:
    pass

def _to_int(value: Any, default: int=0) -> int:
    pass

def _now(now: Optional[float]=None) -> float:
    pass

def canonical_template(template: Any) -> Dict[str, Any]:
    """只保留模板的语义内容（递归排序键、丢运行期元数据），用于稳定指纹。"""

    def _clean(value: Any) -> Any:
        pass
    pass

def template_fingerprint(template: Any) -> str:
    """稳定内容指纹：同一份模板，不同键序 / 空格 / 运行期元数据 → 同一个 16 位 hex。

    显式给 ``template["fingerprint"]`` 时沿用（人/上游已算好的不算内容）。
    """
    pass

def normalize_entry(template: Any, *, success: Any=None, run_id: Optional[str]=None, fn: Optional[str]=None, edge: Optional[str]=None, chip: Optional[str]=None, qubit: Optional[str]=None, scope: Optional[str]=None, source: Optional[str]=None, status: Optional[str]=None, now: Optional[float]=None, note: str='') -> Dict[str, Any]:
    """归一化一条使用证据（成功/失败口径与 ``templates.py`` 一致，不猜）。"""
    pass

def _norm_thresholds(thresholds: Any) -> Dict[str, Any]:
    pass

def _recompute_stats(agg: Dict[str, Any]) -> None:
    """按当前 entries 重算一个指纹聚合（成功率 / 连续成功失败 / 最近使用）。"""
    pass

def aggregate(entries: Iterable[Dict[str, Any]], *, thresholds: Any=None, prior_templates: Any=None) -> Dict[str, Any]:
    """按指纹聚合证据，产出统计 + 建议提醒（**纯函数，绝不写模板库**）。

    建议入库 / 建议淘汰只是一条 ``kind=promote|demote`` 的提醒记录，带齐证据指纹与
    当前统计；同一指纹 + kind 不会重复提醒（已存在的 pending/acknowledged/ignored
    提醒都算处理过；状态回落后再次达阈值才重新出一条新的 pending）。

    ``prior_templates`` 只用于给提醒附上示例场景（fn/edge/chip/qubit/scope），
    只读不写。
    """
    pass

def default_store_dir() -> str:
    """``<server>/data/state_ledger``（与 ``templates.json`` 同目录）。"""
    pass

class Tier3EvidenceStore:
    """证据账本的落盘器（线程安全；目录不可写时降级临时目录，不抛异常）。

    **只写自己的账本文件**，从不 import / 调用 ``TemplateStore`` 的写方法。
    """

    def __init__(self, path: Optional[str]=None, thresholds: Any=None):
        pass

    @property
    def path(self) -> str:
        pass

    def _load(self) -> Dict[str, Any]:
        pass

    def _save(self, data: Dict[str, Any]) -> bool:
        pass

    def record(self, template: Any, *, success: Any=None, run_id: Optional[str]=None, fn: Optional[str]=None, edge: Optional[str]=None, chip: Optional[str]=None, qubit: Optional[str]=None, scope: Optional[str]=None, source: Optional[str]=None, status: Optional[str]=None, now: Optional[float]=None, note: str='') -> Dict[str, Any]:
        """记一条「Tier3 生成的模板被使用」证据；只写账本，不碰模板库。"""
        pass

    def _merge_suggestions(self, existing: Iterable[Dict[str, Any]], fresh: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """新建议入账；已处理过的同指纹建议不重复提醒。"""
        pass

    def query(self, fingerprint: Optional[str]=None) -> Dict[str, Any]:
        """**只读查询**：证据明细 + 聚合统计 + 建议提醒列表。"""
        pass

    def mark(self, suggestion_id: str, status: str) -> Dict[str, Any]:
        """把提醒标记成已处理/已忽略（只动账本里的提醒条目，不碰模板库）。"""
        pass

    def summary(self) -> Dict[str, Any]:
        pass
