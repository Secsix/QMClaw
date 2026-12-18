# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/runrecord.py — RunRecord 一等公民（纯标准库，可离线单测）

RunRecord 是"一次实验执行"的统一证据载体（docs/ARCHITECTURE_ROADMAP.md §2.3）：

    {runId, program/IR, inputs, snapshotBefore, datasetIds, snapshotAfter, diff,
     metrics, verdict}

为什么需要它（现状缺口）：
- :3003/execute 的 stdout 不打印数据集编号，事后无法把"那次执行"和"那份数据"对上；
- 直发 :3003/execute 绕过 task_queue → 没有 manifest、没有票据、没有审计；
- 厂商函数会静默改寄存器（fread/f10 auto-update），没有前后快照就无法回溯。

设计约束：
- 纯标准库：不 import 任何服务模块、不碰 LabRAD，可在 CI / 影子实例直接跑。
- 写盘失败不抛异常：审计不能因为写盘问题打断真机执行（只记 warning）。
- 目录不可写时自动降级到系统临时目录。
"""
from __future__ import annotations
import hashlib
import json
import os
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

def new_run_id(prefix: str='run') -> str:
    """生成一个短且可读的唯一 run id。"""
    pass

def program_fingerprint(code: Any) -> str:
    """程序指纹：同一段实验代码 → 同一个哈希（用于判定"是不是同一段程序"）。"""
    pass

@dataclass
class RunRecord:
    """一次实验执行的证据载体。"""
    source: str = 'execute'
    governed: bool = False
    task_id: Optional[str] = None
    trace_id: Optional[str] = None
    program: str = ''
    program_hash: str = ''
    status: str = 'unknown'
    dataset_source: str = 'unknown'
    manifest: Optional[Dict[str, Any]] = None
    job_id: Optional[str] = None
    snapshot_before: Optional[Dict[str, Any]] = None
    snapshot_after: Optional[Dict[str, Any]] = None
    verdict: Optional[str] = None
    error_code: Optional[str] = None
    error: Optional[str] = None
    finished_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        pass

    @classmethod
    def from_execute(cls, code: str, *, task_id: Optional[str]=None, qubits: Optional[List[str]]=None, inputs: Optional[Dict[str, Any]]=None, trace_id: Optional[str]=None) -> 'RunRecord':
        """从一次 :3003/execute 请求构造 RunRecord（尚未执行完，status=pending）。"""
        pass

class RunRecordWriter:
    """RunRecord 的追加式落盘器（jsonl，每行一条）。

    - 目录不存在则创建；不可写则降级到系统临时目录（审计不打断执行）。
    - 线程安全（服务是多线程的）。
    """

    def __init__(self, directory: Optional[str]=None):
        pass

    @property
    def directory(self) -> str:
        pass

    def _ensure_dir(self) -> str:
        pass

    def append(self, record: RunRecord) -> Optional[str]:
        """写入一条记录；返回文件路径，失败返回 None（不抛异常）。"""
        pass

    def list_records(self, limit: int=50) -> List[Dict[str, Any]]:
        """读取最近若干条记录（新→旧）。

        文件名按日期倒序（``20261207.jsonl`` → ``20261205.jsonl``），
        每个文件内部也按行倒序读（后写的在后面）。两个方向必须一致，
        否则 ``limit`` 截断会截掉最新文件里的记录——状态机证据链就是这么
        漏掉刚跑完的 IQraw contrast 的：原先 ``out.reverse()`` 后再 ``[:limit]``
        实际留下的是最旧的若干条（12-03～12-05），当天的新证据全被丢掉。
        """
        pass

def collapse_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按 run_id 去重，保留**最后一条**（同一 run 会先落 queued、后落完成态）。

    - 没有 run_id 的记录原样保留（旧数据/外部写入）；
    - 保持原有时间顺序：被后续覆盖的记录移动到"最后一条"的位置；
    - 不修改传入对象。
    """
    pass
_SUCCESS_STATUSES = ('success', 'completed', 'ok', 'queued', 'running')
_FAILED_STATUSES = ('error', 'failed', 'timeout', 'cancelled', 'rejected')

def record_canonical_status(record: Dict[str, Any]) -> Optional[str]:
    """一条 RunRecord 的规范状态（`ok`/`blocked`/`degraded`/`failed`）。

    优先级：错误码 → 生命周期值；认不出返回 None（不做猜测）。
    """
    pass

def _as_epoch(value: Any) -> Optional[float]:
    """数字或 ISO 时间串 → epoch 秒；认不出返回 None。"""
    pass

def _record_time(record: Dict[str, Any]) -> Optional[float]:
    pass

def _as_qubit_set(value: Any) -> set:
    pass

def filter_records(records: List[Dict[str, Any]], qubit: Any=None, status: Any=None, source: Any=None, dataset_id: Any=None, trace_id: Any=None, since: Any=None, until: Any=None) -> List[Dict[str, Any]]:
    """按审计口径过滤 RunRecord（纯函数，顺序不变，不修改输入）。

    - `qubit`：单值或列表/逗号分隔；记录 `qubits` 任一提及即命中（全局实验 qubits 为空则不命中）。
    - `status`：规范状态（ok/failed/blocked/degraded）或原始生命周期值（success/error/…）。
    - `source`：`execute` / `workflow` / … 精确匹配。
    - `dataset_id`：该数据集号出现在 `dataset_ids` 里。
    - `trace_id`：精确匹配。
    - `since`/`until`：epoch 秒或 ISO 串，按 `finished_at → started_at → created_at` 比较。
    """
    pass

def diff_snapshots(before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """两次 registry 快照的差异（只报告变化的键）。"""
    pass
RUN_METRIC_KEYS = ('contrast', 'p1_i', 'p1_x', 'separation', 'snr', 'dmu_sig', 'T1_us', 'T2_us', 'R_squared', 'xeb_p', 'gate_fidelity')

def _is_number(value: Any) -> bool:
    pass

def extract_metrics(result: Any) -> Dict[str, Any]:
    """从 execute 结果里挑出可判定的数值指标。

    只取"结果里真的写了"的键，**不猜不补**：`sq.iqraw` 的 stdout 里没有数据集号，
    同理没有对比度就不该编一个出来。
    """
    pass

def derive_verdict(metrics: Optional[Dict[str, Any]], status: Optional[str]=None) -> Optional[str]:
    """用 Metric Registry 给一次执行下整体结论：`ok` / `warn` / `fail`。

    - 没有可判定指标 → None（不编造结论）
    - status 明确失败 → `fail`
    - 全部指标达标 → `ok`；全部不达标 → `fail`；部分达标 → `warn`
    """
    pass
