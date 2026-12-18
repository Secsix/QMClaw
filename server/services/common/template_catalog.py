# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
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
KIND_SEQUENCE = 'sequence'
KIND_STEP = 'step'
MAX_LIMIT = 200
DEFAULT_LIMIT = 50
_ANY_VALUES = (None, '', '*', 'any')

def _as_dict(value: Any) -> Dict[str, Any]:
    pass

def _text(value: Any, default: str='') -> str:
    pass

def _float(value: Any) -> Optional[float]:
    pass

def _iso_to_epoch(value: Any) -> Optional[float]:
    """``qwf_store`` 的 ``updatedAt``（本地时间 ISO 串）→ epoch 秒；坏值给 None。"""
    pass

def _norm_str_list(value: Any) -> List[str]:
    pass

def normalize_sequence(raw: Any) -> Dict[str, Any]:
    """一条 ``qwf_store.list_workflows()`` 项 → 统一 sequence 条目。

    只给摘要（标题/描述/标签/节点数/ops）+ 路径；**不解析内部步骤**、不碰 IR
    执行链。缺字段一律给默认值，坏数据不会让整个目录挂掉。
    """
    pass

def normalize_step(raw: Any) -> Dict[str, Any]:
    """一条模板 → 统一 step 条目（平铺 schema v2 的 14 字段 + 统一信封）。"""
    pass

def _match_one(entry: Dict[str, Any], *, kind: Optional[str], chip: Optional[str], qubit: Optional[str], scope: Optional[str], keyword: str) -> bool:
    pass

def build_catalog(sequences: Iterable[Any], steps: Iterable[Any], *, kind: Optional[str]=None, chip: Optional[str]=None, qubit: Optional[str]=None, scope: Optional[str]=None, keyword: str='', limit: int=DEFAULT_LIMIT, offset: int=0) -> Dict[str, Any]:
    """纯函数：把两形态条目投影、筛选、排序、分页。零 IO、零写盘。"""
    pass

def default_sequence_reader() -> List[Dict[str, Any]]:
    """只读列 ``.qwf`` 存档/示例（纯文件系统，不解析内部步骤、不触发 lint）。"""
    pass

def default_step_reader() -> List[Dict[str, Any]]:
    """只读合流 Tier2 模板（merged 只 load + 内存归一化，绝不落盘）。"""
    pass

def load_catalog(*, sequence_reader: Optional[Callable[[], List[Dict[str, Any]]]]=None, step_reader: Optional[Callable[[], List[Dict[str, Any]]]]=None, **filters: Any) -> Dict[str, Any]:
    """聚合两形态；读取器可注入，便于单测 mock 并断言零写调用。"""
    pass
__all__ = ['KIND_SEQUENCE', 'KIND_STEP', 'KINDS', 'MAX_LIMIT', 'DEFAULT_LIMIT', 'normalize_sequence', 'normalize_step', 'build_catalog', 'load_catalog', 'default_sequence_reader', 'default_step_reader']
