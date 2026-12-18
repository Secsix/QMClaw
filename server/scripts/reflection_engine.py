# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Self-Reflection Engine - 自我反思引擎

在任务完成后分析执行过程，生成反思报告。
提供：
1. 任务质量评估
2. 成功/失败因素提取
3. 教训生成
4. 技能获取建议
"""
import json
import os
import re
from typing import Dict, List, Optional, Any
from datetime import datetime
from memory_store import create_episode, get_episode, update_episode_reflection, create_skill, match_skills, get_recent_episodes_for_qubit, get_failed_episodes

def _get_api_key_for_provider(provider: str) -> str:
    """获取 API key"""
    pass

def _call_llm_for_reflection(system_prompt: str, user_message: str, model: str='gpt-4o-mini', provider: str='openai') -> str:
    """调用 LLM 生成反思内容"""
    pass

def _call_openai_reflection(system_prompt: str, user_message: str, api_key: str, model: str) -> str:
    """使用 OpenAI API"""
    pass

def _call_minimax_reflection(system_prompt: str, user_message: str, api_key: str) -> str:
    """使用 MiniMax API"""
    pass

def analyze_task(task: str, status: str, steps: List[Dict], metrics: Dict[str, float], qubit: str=None, mode: str='react') -> Dict:
    """
    分析任务执行，生成反思报告。

    Returns:
        反思报告 dict，包含：
        - summary: 执行摘要
        - quality: 质量评分 (0-100)
        - successFactors: 成功因素
        - failureFactors: 失败因素
        - lessons: 教训
        - suggestions: 改进建议
        - skillSuggestion: 技能获取建议
    """
    pass

def _fallback_reflection(task: str, status: str, steps: List, metrics: Dict) -> Dict:
    """当 LLM 调用失败时的默认反思"""
    pass

def _validate_report(report: Dict) -> Dict:
    """验证和补全反思报告"""
    pass

def reflect_after_task(task: str, status: str, steps: List[Dict], metrics: Dict[str, float], qubit: str=None, mode: str='react') -> Dict:
    """
    完整的反思流程：
    1. 创建 Episode
    2. 生成反思报告
    3. 更新 Episode

    Returns:
        包含 episode 和 reflection 的完整报告
    """
    pass

def format_reflection_report(reflection_result: Dict) -> str:
    """
    将反思结果格式化为用户友好的文本报告
    """
    pass

def recall_for_task(task: str, qubit: str=None) -> Dict:
    """
    召回与当前任务相关的记忆

    Returns:
        包含相关记忆的上下文，用于增强 Agent prompt
    """
    pass

def init_reflection_engine():
    """初始化反思引擎"""
    pass
