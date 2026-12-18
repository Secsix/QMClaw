# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
from ..common.runrecord import RunRecordWriter, collapse_records, filter_records
FAMILIES: Tuple[str, ...] = ('ld', 'lu', 'rd', 'ru')
FAMILY_LABELS: Dict[str, str] = {'ld': 'LD', 'lu': 'LU', 'rd': 'RD', 'ru': 'RU'}
_SIM_SOURCE_MARKERS = ('sim', 'mock', 'fake', 'dry', 'qiskit', 'offline', 'demo', 'placeholder')
HISTORY_DAYS = 30
DEFAULT_SCAN_LIMIT = 5000
PROPERTY_KEYS: Tuple[str, ...] = ('separation', 'snr', 'sigma', 'p1_i', 'p1_x', 'shots')

def parse_qubit_name(name: Any) -> Optional[Dict[str, Any]]:
    """解析 ``q<列><族><行>``；不合规则返回 None（不抛异常）。

    >>> parse_qubit_name("<QUBIT_ID>") == {"name": "<QUBIT_ID>", "family": "ld", "col": 2, "row": 3}
    True
    >>> parse_qubit_name("<QUBIT_ID>") is None
    True
    """
    pass

def _server_dir() -> Path:
    pass

def _config_path() -> Path:
    pass

def _as_epoch(value: Any) -> Optional[float]:
    """epoch 秒 / ISO 时间串 → float；认不出返回 None。"""
    pass

def _iso(value: float) -> str:
    """epoch 秒 → 本机时区 ISO 秒串（便于人核对 window）。"""
    pass

def _is_simulated_source(value: Any) -> bool:
    pass

def _record_time(record: Dict[str, Any]) -> Optional[float]:
    pass

def _verdict_of(contrast: float) -> Tuple[Optional[str], Optional[str]]:
    """调 metrics.evaluate_contrast 拿 verdict；失败返回 (None, 原因)。"""
    pass

def _snr_verdict_of(snr: Any) -> Tuple[Optional[str], Optional[float], Optional[str]]:
    """读出 SNR 单列判级（唯一真源 metrics.evaluate_snr_readout）。

    返回 (verdict, snr 值, 错误原因)。SNR 判级**独立于** contrast 判级，
    不参与底色判定，只作为一列展示。
    """
    pass

def derive_edges(qubits: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同族 + 网格相邻（曼哈顿距离 1）推导边，每条边标 ``derived: true``。

    只对传入集合里真实存在的比特连边，不造占位节点；跨族 / 对角 / 重复边都不出。
    """
    pass

def _empty_chips() -> List[Dict[str, Any]]:
    pass

def _refresh_extent(chip: Dict[str, Any]) -> None:
    """按实际比特更新 cols/rows；显式人工覆盖的值由调用方在之后写回。"""
    pass

def _safe_int(value: Any) -> Optional[int]:
    pass

def registry_path_from_config() -> Optional[str]:
    """从 system.json + system.local.json 深合并结果取 registry_live 路径。"""
    pass

def read_registry_qubit_names(registry_path: Optional[str]=None) -> List[str]:
    """只读扫 registry 的 dirs 表，返回匹配比特正则的名字。

    以 ``mode=ro`` URI 打开：锁库 / 文件不存在 / 表缺失都原样抛给
    :func:`load_topology` 统一转成结构化失败。本函数绝不写库。
    """
    pass

def _apply_topology_config(chips: List[Dict[str, Any]], config_path: Path, warnings: List[str]) -> bool:
    """把 chip_topology.json 叠加到 chips 上（原地修改）。返回是否真的改动了。

    支持两种写法：
    * ``{"chips": [{"family": "ld", "label": ..., "cols": ..., "rows": ...,
                    "qubits": [...], "remove_qubits": [...], "edges": [...]}]}``
    * ``{"ld": {"label": ..., "qubits": [...]}, ...}``（按族名直接索引）
    """
    pass

def load_topology(registry_path: Optional[str]=None, config_path: Optional[str]=None) -> Dict[str, Any]:
    """只读推导四片网格拓扑。

    返回 ``{ok, chips, source, warnings, reason}``：
    * 正常：``ok=True, source='registry'``（存在人工校正时 ``source='config'``）；
    * registry 打不开 / 锁库 / 文件不存在：``ok=False`` + ``reason``，
      ``chips=[]``，绝不抛异常。调用方应降级到 ``GET /qubits``。
    """
    pass

def build_chips_from_qubit_names(names: Iterable[Any]) -> List[Dict[str, Any]]:
    """降级路径：把 ``GET /qubits`` 当前 session 的在线比特拼成 chips。

    注意这些比特只包含当前 session，不是四片全量拓扑；调用方要在 warnings 里说明。
    """
    pass

def resolve_window(window: Any='today', since: Any=None, until: Any=None, now: Optional[float]=None) -> Dict[str, Any]:
    """解析本轮时间窗；返回 ``{since, until, preset}``（epoch 秒）。

    ``today`` = 本机时区当日 00:00 → now；``24h`` / ``7d`` 从 now 倒推。
    显式 since/until（epoch 或 ISO）覆盖预设值，便于人工核对与复现。
    非法 preset 抛 ValueError，由端点转成结构化失败。
    """
    pass

def _extract_properties(metrics: Any) -> Dict[str, float]:
    """只取写明的性质指标，不猜、不补占位值。"""
    pass
_OTHER_IGNORE_KEYS = {'contrast', 'threshold', 'passed', 'value', 'operator', 'metric', 'duration', 'elapsed'}

def _extract_other(metrics: Any) -> Dict[str, float]:
    """取除性质指标与判据字段之外、确实写出的数值指标（如 T1_us / T2_us / xeb_p）。

    只取实测写出的值，不猜、不补占位值；键名保持上游原样，由前端按别名表展示。
    """
    pass

def _records_samples(records_dir: Path, scan_since: float, scan_until: float, warnings: List[str], limit: int) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """从 run-records jsonl 提实测 contrast 样本（已剔除 dryRun/模拟）。

    返回 ``(samples, seen_without_contrast)``：
    * ``samples``：有明确 contrast 值的实测样本（判级原料）；
    * ``seen_without_contrast``：**有运行记录但没有 contrast 值**的比特，
      用来把「无数据」与「从未测过」在界面上分开 —— 两者都不是判级结果，
      但含义完全不同（后者是压根没跑过）。
    """
    pass

def _extract_run_metrics(doc: Dict[str, Any]) -> Tuple[Optional[float], Dict[str, float], Dict[str, float]]:
    """从一条 workflow run 里取 contrast + 性质指标 + 其它数值指标。

    * ``contrast``：节点 / 上下文里明确写出的值，不猜、不补占位值；
    * ``properties``：PROPERTY_KEYS 里写明的性质指标（snr / separation / sigma / p1_i / p1_x / shots）；
    * ``other``：除上述之外其它确实写出的数值指标（供详情面板「其它性质」区块展示）。

    阈值类字段（threshold / passed / value / operator …）是判据口径不是性质指标，
    一律不算进 ``other``，避免把门限误当性质。
    """

    def absorb(metrics: Any) -> None:
        pass
    pass

def _workflow_runs(workflow_dir: Path, scan_since: float, scan_until: float, warnings: List[str]) -> List[Dict[str, Any]]:
    """扫描 workflow-runs，产出批次原料（纯读，不判级、不落盘）。

    每条记录保留批次派生所需的元信息：workflowName / session / startedAt /
    workflowId / runId —— 「本轮」（标定批次 B′）就是从这些字段**实时派生**的，
    不建台账、不写库。
    """
    pass

def _make_batch(runs: Sequence[Dict[str, Any]], workflow_name: str, session: str) -> Dict[str, Any]:
    """把一批 run 归成一个标定批次。batch_id = 批次内最早 run 的 workflowId。"""
    pass

def derive_batches(runs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """派生标定批次（B′）：分组键 = (workflowName, session, startedAt 邻近 ≤30min)。

    * 同组内按 startedAt 排序，相邻间隔 > ``BATCH_GAP_SECONDS`` 就断成新批次；
    * ``batch_id`` = 批次内最早 run 的 workflowId；
    * 返回按 startedAt 升序排列。
    """
    pass

def _batch_public_view(batch: Dict[str, Any]) -> Dict[str, Any]:
    """批次对外视图（不含内部 runs 明细）。"""
    pass

def _workflow_samples(workflow_dir: Path, scan_since: float, scan_until: float, warnings: List[str]) -> List[Dict[str, Any]]:
    """从 workflow-runs 提真实 contrast 样本；dryRun 文件/语句一律跳过。"""
    pass

def _summarize(samples: Sequence[Dict[str, Any]], warnings: List[str]) -> List[Dict[str, Any]]:
    """按比特汇总最新实测值，判级调 evaluate_contrast（唯一真源）。"""
    pass

def aggregate_state(window: Any='today', since: Any=None, until: Any=None, *, records_dir: Optional[str]=None, workflow_dir: Optional[str]=None, scan_limit: int=DEFAULT_SCAN_LIMIT, now: Optional[float]=None, batch: Optional[str]=None) -> Dict[str, Any]:
    """聚合态区分：本轮窗口（current）+ 最近 N 天历史（history）+ 标定批次（B′）。

    返回结构与 ``GET /qubit/chips/state`` 契约一致（只加字段不删旧字段）；
    任何解析失败返回 ``ok=False`` + ``reason``，不抛异常。

    ``batch``（可选）：指定要看的批次 batch_id；不给则取 ``startedAt`` 最大的批次
    作为「本轮」（B′ 口径：批次由 workflow-runs 实时派生，不落盘）。
    """
    pass

def _select_batch(batches: Sequence[Dict[str, Any]], batch_id: Optional[str], warnings: List[str]) -> Optional[Dict[str, Any]]:
    """挑批次：给了 batch_id 就按 id 取；否则取 startedAt 最大的批次（= 本轮）。"""
    pass

def _batch_qubits(batch: Dict[str, Any], warnings: List[str]) -> List[Dict[str, Any]]:
    """批次内每个比特的最新一条实测值 + 判级 + 性质指标。"""
    pass
