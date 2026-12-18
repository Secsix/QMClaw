# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""从执行台账推导比特状态证据（roadmap §2.4 的第二半）。

`services/common/qubit_state.py` 回答"给定证据，这个比特在哪一态"；
本模块回答"证据从哪儿来"——把 :3003 的 RunRecord 台账（真实跑过的实验）
翻译成 `derive_state()` 认的那几个键，并保留**每条证据的出处**（run_id / 数据集号 /
函数名 / 时间），因为标定评审时要能点回去看原始数据。

设计取舍：

* **只认成功的、有数据集的记录。** 失败记录（`status != success`）不产生证据，
  但会以 `ignored` 计数暴露出来，避免"跑了很多次却什么都没证明"。
* **新证据覆盖旧证据，但冲突要报。** 同一指标出现两次数值差超过 20% 时记
  `conflicts`——这正是读出链慢漂、频率被静默回写时该被看到的东西。
* **纯函数、无 IO。** 记录列表由调用方读进来（便于离线单测）。
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List, Optional, Tuple
FREQ_FUNCTIONS = ('spectroscopy', 'spectroscopy_iq', 'pidf', 'ramsey_df')
AMP_FUNCTIONS = ('piamp', 'pidf', 'time_rabi', 'rabi', 'set_pi')
GLOBAL_FUNCTIONS = ('s21', 's21_zpa2d', 's21_dis', 's21_power2d')
METRIC_KEYS = {'contrast': 'contrast', 'T1_us': 't1_us', 'T2_us': 't2_star_us', 'xeb_p': 'xeb_p', 'gate_fidelity': 'xeb_gate_fidelity'}
CONFLICT_RELATIVE_TOLERANCE = 0.2
SUCCESS_STATUSES = ('success', 'completed', 'ok')

def functions_of(record: Dict[str, Any]) -> List[str]:
    """取出这条记录调过的厂商函数名（优先 manifest，退回 program 里的 ``sq.<fn>(``）。"""
    pass

def _record_time(record: Dict[str, Any]) -> float:
    pass

def _is_success(record: Dict[str, Any]) -> bool:
    pass

def _prefer_record(prev: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """同一个 run_id 的两条记录，挑更"完整"的那条。

    异步执行会先落 status=queued（无数据集、无 finished_at），跑完再落完成记录。
    判据：有数据集 > 有完成时间 > 时间更晚。
    """

    def _score(rec: Dict[str, Any]) -> Tuple[int, int, float]:
        pass
    pass

def _matches_qubit(record: Dict[str, Any], qubit: Optional[str], fns: List[str]) -> bool:
    pass

def _number(value: Any) -> Optional[float]:
    pass

def evidence_from_records(records: Iterable[Dict[str, Any]], qubit: Optional[str]=None) -> Dict[str, Any]:
    """把执行台账翻成证据。

    返回::

        {
          "evidence": {"freq_locked": True, "contrast": 0.74, ...},
          "sources":  {"contrast": {"run_id": ..., "dataset_ids": [..],
                                     "functions": ["iqraw"], "finished_at": ...}},
          "conflicts": [{"key": "contrast", "kept": 0.74, "dropped": 0.21,
                         "kept_run": ..., "dropped_run": ...}],
          "considered": 12,           # 与本比特相关且成功的记录数
          "ignored": 3,               # 与本比特相关但失败/无数据集的记录数
          "ignored_runs": ["run-...", ...],
        }
    """

    def _source(record: Dict[str, Any], fns: List[str]) -> Dict[str, Any]:
        pass
    pass

def merge_evidence(derived: Dict[str, Any], overrides: Optional[Dict[str, Any]]=None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """把调用方显式给的值叠在台账推导值上（显式的赢），返回 (evidence, sources)。

    显式值的 source 统一标成 ``{"source": "request"}``，评审时一眼能看出
    "这个数是人填的，不是某次实验测出来的"。
    """
    pass

def merge_drill_evidence(evidence: Optional[Dict[str, Any]], sources: Optional[Dict[str, Any]]=None, drill_evidence: Optional[Dict[str, Any]]=None, drill_sources: Optional[Dict[str, Any]]=None) -> Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """把「演练证据」并入真实证据，返回 (evidence, sources, conflicts)。

    与 :func:`merge_evidence` 的区别（很关键，别混用）：

    * **真实证据优先** —— 台账里已经有的 key，演练值一律不覆盖；
    * **保留演练来源** —— ``source`` 原样是 ``manual`` / 脚本给的值，不会被改写成
      ``request``，评审时能一眼看出「这个数是演练写进来的」；
    * 被演练值顶掉的真实值若与演练值不同，记进 ``conflicts``（不静默）。

    ``source="request"`` 那种「单次请求的显式覆盖」仍走 :func:`merge_evidence`，
    两者可以叠加：先 request 覆盖，再并演练证据。
    """
    pass
