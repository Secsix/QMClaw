# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""模型配置中的环境变量展开。

`config/model_configs.json` 里不要写实验室内网地址，改写成占位符：

    "baseUrl": "${QMCLAW_DEEPSEEK_BASE_URL}"

启动时由环境变量注入真实地址。变量未设置时：
- 若原值是占位符，按 provider 回落到官方地址（deepseek/openai）；
- 若原值是普通字面量，原样保留。

这样版本库里的配置可以公开，真实地址只存在于本机 `.env` 或系统环境变量。
"""
from __future__ import annotations
import os
import re
from typing import Any, Dict
DEFAULT_BASE_URLS = {'deepseek': 'https://api.deepseek.com/v1', 'openai': 'https://api.openai.com/v1'}

def expand_env(value: str) -> str:
    """把字符串里的 ``${VAR}`` 替换为环境变量值；未设置的变量展开为空串。"""
    pass

def resolve_model_base_url(model: Dict[str, Any]) -> str:
    """解析单个模型配置的 baseUrl（含未设置环境变量时的 provider 回落）。"""
    pass

def expand_model_configs(data: Any) -> Any:
    """就地展开 ``{"models": [...]}`` 或模型列表里的 baseUrl，返回原对象。"""
    pass
