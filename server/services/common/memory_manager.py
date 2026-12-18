# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Memory Manager - 分级记忆召回门面（P3-T6 召回升级）

把长期记忆的召回从"关键词包含 + 裸取最近 N 条"升级为**分层 + 打分 + 预算**：

    L3 技能（skills）   ← memory_store.match_skills（已按命中数/成功率排序）
    L2 情景（episodes） ← 命中 qubit / 实验类型的历史任务
    L1 会话（sessions） ← 命中 qubit / 实验类型的会话摘要行

打分（纯函数、可复现，不依赖随机、不依赖调用顺序）：

    score = qubit 命中(+2)
          + 实验类型命中(+2，词表见 EXPERIMENT_TYPES)
          + 状态加权（status == "failed" 时 +1.5，教训比成功经验更值得看）
          + 时间衰减 exp(-Δ天 / 30)

    无 timestamp 的条目不计衰减分（也没有时间原因），
    同分排序按 timestamp 新 → 旧；仍并列时维持候选收集顺序（索引顺序 = 新在前）。

预算：context 文本总长不超过 budget_chars。所有候选按分数从高到低装填，
      装不下的条目 id 记录在 recall_meta["truncated"]，**不静默丢弃**。
      recall_meta["scores"] 则列出**全部被打分的候选**（含被截断的），便于解释。

返回形状兼容 reflection_engine.recall_for_task 的旧字段
（hasMemory / relevantSkills / recentEpisodes / qubitHistory / context），
另加 sessionSummaries（L1 召回结果）与 recall_meta（可解释元数据）。

用法：
    from services.common.memory_manager import recall
    r = recall("对 <QUBIT_ID> 运行 t1", "<QUBIT_ID>", budget_chars=2000)
"""
import math
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from . import memory_store
import memory_store
QUBIT_BONUS = 2.0
TYPE_BONUS = 2.0
FAILED_BONUS = 1.5
DEFAULT_BUDGET_CHARS = 2000
DECAY_HALF_LIFE_DAYS = 30.0
EXPERIMENT_TYPES: Tuple[str, ...] = ('s21', 'spectroscopy', 'ramsey', 't1', 'rabi', 'iqraw', 'piamp', 'single_shot', 'xeb', 'allxy', 'swap', 'drag', 'powershift', 'delta')
MAX_EPISODE_CANDIDATES = 100
FALLBACK_RECENT = 3
_HEADERS = {'skills': '📚 相关已学技能:', 'sessions': '🗂 相关会话摘要:'}
_TS_FORMATS = ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d')

def _parse_ts(value) -> Optional[datetime]:
    """解析 ISO / 常见格式时间戳，失败返回 None（老数据可能缺 timestamp）。"""
    pass

def _days_between(now: datetime, ts: datetime) -> float:
    """now 与 ts 相差的天数（负数按 0 处理；时区信息统一丢弃，避免 naive/aware 混算）。"""
    pass

def _types_in(text: str) -> List[str]:
    """文本里出现的实验类型（按 EXPERIMENT_TYPES 顺序，保持 reason 稳定）。"""
    pass

def _recency_bucket(days: float) -> str:
    """把天数转成人类可读的档位（reason 用）。"""
    pass

def score_item(*, item_qubit: Optional[str], item_status: Optional[str], item_timestamp: Optional[str], item_text: str, query_types: List[str], qubit: Optional[str], now: datetime, keyword_hit: bool=False) -> Tuple[float, str]:
    """给单条候选打分。**纯函数**：同输入必得同输出。

    Returns:
        (score, reason) —— reason 形如 "qubit命中+实验类型(t1)+失败教训+3天内"
    """
    pass

def _live_episodes() -> List[Dict]:
    """索引条目 ∧ 实体文件存在 ∧ 未归档的完整 episode（索引顺序 = 新在前）。"""
    pass

def _skill_candidates(task: str) -> List[Dict]:
    """L3：memory_store.match_skills 的结果（已按命中数、成功率排序）。"""
    pass

def _episode_candidates(qubit: Optional[str], query_types: List[str]) -> List[Dict]:
    """L2：qubit 或实验类型命中的 episode；全无命中时退化为最近 FALLBACK_RECENT 条。"""
    pass

def _session_candidates(qubit: Optional[str], query_types: List[str]) -> List[Dict]:
    """L1：qubit 或实验类型命中的会话摘要；全无命中时退化为最近 FALLBACK_RECENT 个。"""
    pass

def _render_line(entry: Dict) -> str:
    """一条候选在 context 里占一行（带 reason，人可读、可解释）。"""
    pass

def _skill_success_rate(skill: Dict) -> float:
    pass

def recall(task: str, qubit: str=None, budget_chars: int=DEFAULT_BUDGET_CHARS, now: Optional[datetime]=None) -> Dict:
    """分层召回与当前任务相关的记忆。

    Args:
        task: 当前任务描述。
        qubit: 当前比特（可选）。
        budget_chars: context 文本的字符预算上限（<=0 时 context 为空，全部记入 truncated）。
        now: 打分基准时间，**仅为测试/复现提供**；默认 datetime.now()。

    Returns:
        {
          "hasMemory": bool,               # context 非空即为 True
          "relevantSkills": [...],         # 旧字段：已装进 context 的 L3 技能
          "recentEpisodes": [...],         # 旧字段：已装进 context 的 L2 episode（完整实体）
          "qubitHistory": [...],           # 旧字段：该 qubit 最近的 episode 索引条目（最近 5 条）
          "context": str,                  # 供 prompt 使用的分级上下文（<= budget_chars）
          "sessionSummaries": [...],       # 新增：已装进 context 的 L1 会话摘要
          "recall_meta": {
              "scores": [{"id","score","reason","tier"}...],  # 全部被打分的候选（含被截断）
              "budget_chars": int,
              "used_chars": int,           # == len(context)
              "truncated": [id...],        # 预算装不下的候选（按分数降序）
              "tiers": {"skills": N, "episodes": N, "sessions": N}  # 各层**装进 context**的条数
          }
        }
    """
    pass
