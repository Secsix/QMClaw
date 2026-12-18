# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""把存量模板补齐到 schema v2（适用范围 / 前置条件 / 参数默认值 / 参数区间 / 效果统计）。

设计约束（B2）：

* **只读语义、不改内容** —— 只补缺失字段并给默认值，``edge`` / ``fn`` / ``params``
  / ``observed`` / ``status`` 等既有语义字段一律原样保留；``success_rate`` 按
  既有 observed/prior 重算（与 normalize_template 同口径）。
* **幂等** —— 补过的模板再跑一次 ``changed_count == 0``。
* **默认 dry-run** —— 只打印字段完整度与将补齐的字段，不写盘；加 ``--write`` 才落盘。
* **先备份** —— ``--write`` 时在写盘前把原文件复制成 ``<name>.bak.<时间戳>``
  （可用 ``--backup`` 指定路径）；备份失败即中止，绝不无备份改写。

用法::

    python tools/migrate_templates_schema.py                       # 预览（默认 dry-run）
    python tools/migrate_templates_schema.py --write               # 备份 + 落盘
    python tools/migrate_templates_schema.py --file path/to/templates.json --write
    python tools/migrate_templates_schema.py --config              # 迁移 state_machine.json 的出厂 templates

脚本是纯 IO 包装，纯函数内核在 ``services.common.templates.backfill_templates``。
"""
from __future__ import annotations
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from services.common import templates as tpl
from services.common.state_machine import load_state_machine

def _read_doc(path: str) -> dict:
    pass

def _write_doc(path: str, doc: dict) -> None:
    pass

def _backup(path: str, backup: str | None) -> str:
    pass

def main(argv=None) -> int:
    pass
