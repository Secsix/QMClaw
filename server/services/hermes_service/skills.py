# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/hermes_service/skills.py - QMClaw Skills 动态管理模块

支持 Skills 的列表、启用/禁用、查看内容。
Skills 存储在 data/skills/ 目录下。
"""
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

@dataclass
class SkillInfo:
    """技能信息"""
    name: str
    category: str
    description: str
    content: str
    path: str
    enabled: bool = True
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None
    is_custom: bool = False

@dataclass
class SkillsState:
    """技能状态"""

    @property
    def total(self) -> int:
        pass

    @property
    def enabled_count(self) -> int:
        pass

    @property
    def custom_count(self) -> int:
        pass

    def by_category(self) -> dict[str, list[SkillInfo]]:
        pass

    def category_counts(self) -> dict[str, int]:
        pass

def _get_data_dir() -> Path:
    """获取 QMClaw Skills 数据目录"""
    pass

def _get_config_path() -> Path:
    """获取 Skills 配置路径"""
    pass

def _parse_frontmatter(fm: str) -> dict:
    """解析 SKILL.md 的 YAML frontmatter 子集（够用即可，不引入 PyYAML）。

    关键点：**必须支持块标量**。本仓库 11 个 skill 的 `description` 全部写成
    `description: >` 或 `description: >-` 的多行折叠形式；只按 `key: value`
    逐行取值会得到字面量 `">"` / `">-"` —— 于是 agent 拿到的技能描述是 `>-`，
    技能路由（"什么时候该加载这个 skill"）直接失效。上游 skill
    `qmclaw-service-endpoints` 的 description 里有 40 多个触发词，全被吞掉。

    支持：`>` `>-` `>+`（折叠，行间以空格连接）、`|` `|-` `|+`（保留换行）、
    以及普通的单行 `key: value`；引号包裹的单行值会去掉引号。
    """
    pass

def _parse_skill_md(path: Path) -> dict:
    """从 SKILL.md 文件提取内容"""
    pass

def _detect_custom(skill_mtime: datetime, bulk_timestamps: set[int]) -> bool:
    """检测是否为用户自定义技能"""
    pass

def collect_skills() -> SkillsState:
    """收集所有 Skills"""
    pass

def get_skill_content(name: str) -> dict:
    """获取单个 Skill 的内容"""
    pass

def toggle_skill(name: str, enabled: bool) -> dict:
    """启用/禁用 Skill"""
    pass

def get_skills_state() -> dict:
    """获取完整 Skills 状态"""
    pass
