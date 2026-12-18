# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""把老 ``config/rules.json`` 迁成模板候选（BACKLOG O4 / 设计稿 §9.4）。

rules.json 是「症状 → 推荐函数」的表，**不是状态机**；这里只做兼容读取：

* 某个 ``fn`` 在 ``config/state_machine.json`` 的边表里**恰好属于一条边** → 生成一份
  模板候选（``source=manual``，``prior_success_rate=0.5``，尚无实测样本）；
* 属于多条边（如 ``sq.spectroscopy`` 同时挂在 3 条边上）或压根不在边表里 → 跳过，
  并在报告里说明原因 —— 不猜。

默认 **dry-run**（只打印，不写盘）。加 ``--write`` 才写进
``data/state_ledger/templates.json``（写盘前会与出厂模板合流，不覆盖已晋升的实例）。

用法::

    python tools/migrate_rules_to_templates.py                 # 预览
    python tools/migrate_rules_to_templates.py --write         # 落盘
    python tools/migrate_rules_to_templates.py --write --no-dry-run --prune
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from services.common import templates as tpl
from services.common.state_machine import load_state_machine
from services.common.template_store import TemplateStore

def _read_json(path):
    pass

def main(argv=None):
    pass
