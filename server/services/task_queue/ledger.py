# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/task_queue/ledger.py - 任务账本（task registry）+ 授权票据（capability ticket）

对应 `docs/DSL_DESIGN.md` §13.3 / §13.4。

**为什么要有它**：2026-11-05 的事故里，用户只要求"再测试一次 iqraw"，
智能体实际跑了 18 个独立 qwf —— 每个 qwf 都是一份全新的额度，
所以"复测默认跑一次"这条规则根本没有落点。账本把额度的作用域从
**qwf** 改成 **task（一次用户请求周期）**，跨 qwf 累计。

三个"session"不要混用：
- LabRAD session：物理数据目录，与额度无关
- 对话 session：一次聊天窗口，太粗（一次对话里可能有多个各自合法的任务）
- **task**：一次用户请求触发的目标 ✅ 正确归属

设计要点：
1. **未声明 task 的 qwf，默认额度 = 1 次实验**（复测默认跑一次）。
2. **重复也计数** —— 14 次 iqraw 正是漏了这一项。
3. 超额**硬停在排队层**：返回 `quota_exceeded`，不下发硬件。
4. 票据的 scope 必须 ⊆ 写清单（manifest），人批准的是**写清单**不是程序。
5. `neverDelegable`（当前 `timing.*`）命中时**连代理降级都不允许**。
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from ..common.errors import error_envelope
DEFAULT_BUDGETS = {'experiments': 1, 'datasets': 50, 'writes': 0, 'wallSeconds': 300}
NEVER_DELEGABLE_PREFIXES = ('timing.',)
DERIVED_KEY_PREFIXES = ('discriminator.',)

def _now() -> float:
    pass

def _iso(ts: Optional[float]=None) -> str:
    pass

def _data_dir() -> Path:
    """账本落盘目录：默认在 task_queue 包下的 data/tasks/。"""
    pass

def _norm_key(key: str) -> str:
    """键名规范化：大小写不敏感的前缀匹配用（PiGate.amp / pigate.amp 视为同一个）。"""
    pass

def _matches_prefix(key: str, prefix: str) -> bool:
    """`timing.` 前缀匹配 `timing.xy`；`*` 匹配一切。"""
    pass

def is_never_delegable(key: str, prefixes: Optional[List[str]]=None) -> bool:
    """是否命中不可代理地板（默认 `timing.*`）。"""
    pass

def is_derived_key(key: str, prefixes: Optional[List[str]]=None) -> bool:
    """是否是派生键（默认 `discriminator.*`）：厂商重算出来的量，不需要票据。"""
    pass

def manifest_hash(manifest: Dict[str, Any]) -> str:
    """写清单的稳定哈希（`sha256:…`）。

    只对**授权语义**取哈希：writes 列表的（键/次数/幅度/可否代理）。
    id / taskId / 时间戳不参与 —— 否则同一份清单换个 id 就对不上了。
    """
    pass

class TaskLedger:
    """task 账本 + 票据存储。线程安全，磁盘持久化（一个 task 一个 json）。"""

    def __init__(self, data_dir: Optional[str]=None):
        pass

    def _path(self, task_id: str) -> Path:
        pass

    def _write(self, task: Dict[str, Any]) -> None:
        pass

    def _read(self, task_id: str) -> Optional[Dict[str, Any]]:
        pass

    def create(self, objective: str='', stop_condition: Optional[Dict[str, Any]]=None, budgets: Optional[Dict[str, Any]]=None, qubits: Optional[List[str]]=None, task_id: Optional[str]=None) -> Dict[str, Any]:
        """新建 task。

        额度 = 默认值，被 `budgets` 里**显式给出且非 None** 的项逐项覆盖
        （没给的项落回默认；默认的 `experiments=1` 就是"未声明也最多跑一次"）。
        """
        pass

    def get(self, task_id: str) -> Optional[Dict[str, Any]]:
        pass

    def list_tasks(self) -> List[Dict[str, Any]]:
        pass

    def release(self, task_id: str) -> Dict[str, Any]:
        """结束 task，冻结账本（不再接受额度消耗）。"""
        pass

    @staticmethod
    def remaining(task: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def charge(self, task_id: str, kind: str='experiments', count: int=1, dataset: Optional[Any]=None, detail: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        """消耗额度。超额返回 `{"ok": False, "reason": ...}`，**不修改账本**。"""
        pass

    def _blocked(self, task: Dict[str, Any], kind: str, count: int, detail: str) -> Dict[str, Any]:
        """额度超额：**不改 usage**，但记一条 `quota_blocked` 事件，让报表看得见"被挡过几次"。"""
        pass

    def record_dataset(self, task_id: str, dataset: Any, detail: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        """实验跑完后回填真实数据集号。

        额度是**下发前**扣的，那时还不知道数据集号，只能先占一个 `None`；
        节点执行完拿到真实编号，再把最后一个 `None` 占位替换掉，
        这样 `usage.datasets` 里不会留下一串 null（审计要用）。
        """
        pass

    def refund(self, task_id: str, kind: str='experiments', count: int=1, detail: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        """退还额度（D1-②：闸门拦下时把预扣的额度还回去）。

        - `kind="experiments"`：扣回实验次数。
        - `kind="datasets"`：回收**还没回填编号的占位**（只回收 `None`，
          已经拿到真实数据集号的条目不回收 —— 那次实验真的跑过）。

        返回 `{"ok": True, "refunded": n, ...}`；`refunded=0` 表示没东西可退。
        """
        pass

    def save_manifest(self, task_id: str, manifest: Dict[str, Any]) -> Dict[str, Any]:
        """保存写清单。返回 `{"manifestHash": ...}`。"""
        pass

    def get_manifest(self, task_id: str, mhash: str) -> Optional[Dict[str, Any]]:
        pass

    def issue_ticket(self, task_id: str, manifest_hash_value: str, scope: Optional[List[Dict[str, Any]]]=None, granted_by: str='human', expires_in_seconds: int=24 * 3600, never_delegable: Optional[List[str]]=None, ticket_id: Optional[str]=None) -> Dict[str, Any]:
        """签发票据。**必须绑定 manifestHash**，scope 必须是 manifest 的子集。"""
        pass

    def revoke_ticket(self, task_id: str, ticket_id: str) -> Dict[str, Any]:
        pass

    @staticmethod
    def _ticket_expired(ticket: Dict[str, Any]) -> bool:
        pass
    _REASON_PRIORITY = ('never_delegable', 'limit_exhausted', 'exceeded_max_delta', 'no_max_delta', 'partial_scope', 'ticket_expired', 'out_of_scope')

    def authorize(self, task_id: str, action: Dict[str, Any]) -> Dict[str, Any]:
        """判定一次写动作是否在票据内。

        `action` 形如 `{"keys": ["PiGate.amp"], "qubit": "<QUBIT_ID>", "deltas": {"PiGate.amp": 0.01}}`。

        返回 `{"ok": bool, "reason": str, "authorizedBy": str, "needsHuman": bool}`。
        `reason` 是人话；机器可读的失败码放在 `reasonCode`（同时写进事件）。

        **一次调用只记一条 authorize 事件**（D1-①）。旧实现会在"票只覆盖部分键"时
        先记 partial_scope 再记 out_of_scope，一次写动作被算成两次拦截，
        报表的 actions/越界率因此虚高。现在：每张票的判定收进 `attempts`，
        事件只记一条，`reason` 取优先级最高的那个失败码。
        """
        pass

    @classmethod
    def _reason_rank(cls, code: Optional[str]) -> int:
        pass

    def _evaluate_ticket(self, ticket: Dict[str, Any], keys: List[str], deltas: Dict[str, Any], qubit: Optional[str]) -> Dict[str, Any]:
        """拿一张票去判一次写动作。

        返回 `{"ok", "code", "message", "hard", ...}`；`hard=True` 表示换别的票也没用
        （不可代理地板 / 票据额度用尽 / 超出幅度上界 / 没有幅度上界），必须人直批。
        """
        pass

    @staticmethod
    def _match_scope(ticket: Dict[str, Any], key: str, qubit: Optional[str]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
        """在票据 scope 里找能覆盖该键的条目。"""
        pass

    @staticmethod
    def _record(task: Dict[str, Any], kind: str, detail: Dict[str, Any]) -> None:
        pass

    def report(self, task_id: str) -> Dict[str, Any]:
        """审计报表（§13.6 三个指标）。

        - **越界率** = 被拦下的动作 / 总动作 —— 机制是"挡住了越界"还是"把越界变成了失败"
        - **授权缺失率** = 需要人直批的次数 / 总放行请求 —— 票据范围是否给得太窄
        - **代理放行率** = agent-delegated / 总放行 —— 委托是否真的在起作用
        """
        pass
