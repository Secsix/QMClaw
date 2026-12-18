#!/usr/bin/env python
# -*- coding: utf-8 -*-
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

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)  # noqa: E402

from services.common import templates as tpl  # noqa: E402
from services.common.state_machine import load_state_machine  # noqa: E402

DEFAULT_STORE = os.path.join(SERVER_DIR, "data", "state_ledger", "templates.json")
DEFAULT_CONFIG = os.path.join(SERVER_DIR, "config", "state_machine.json")


def _read_doc(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def _write_doc(path: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    # 原子写：先写临时文件再替换，避免中途失败留下半截 JSON
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def _backup(path: str, backup: str | None) -> str:
    target = backup or ("%s.bak.%d" % (path, int(time.time())))
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    shutil.copy2(path, target)
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="存量模板补齐 schema v2（默认 dry-run）")
    parser.add_argument("--file", default=None, help="待迁移 JSON（含 templates 键）；默认运行期模板库")
    parser.add_argument("--config", action="store_true", help="迁移 state_machine.json 的出厂 templates")
    parser.add_argument("--write", action="store_true", help="真正写盘（默认只预览）")
    parser.add_argument("--backup", default=None, help="备份路径（默认 <file>.bak.<时间戳>，在 --write 前生成）")
    args = parser.parse_args(argv)

    if args.config:
        machine = load_state_machine()
        path = args.file or DEFAULT_CONFIG
        doc = machine if machine else _read_doc(path)
        templates = doc.get("templates") or []
    else:
        path = args.file or DEFAULT_STORE
        doc = _read_doc(path)
        templates = doc.get("templates") or []

    report = tpl.backfill_templates(templates)

    print("源文件：%s" % path)
    print("模板条数：%d" % report["count"])
    print("schema_version：%d" % tpl.SCHEMA_VERSION)
    print("字段完整度（迁移前，含该字段的条数）：")
    for field in tpl.SCHEMA_FIELDS:
        print("  %-28s %d/%d" % (field, report["field_presence"].get(field, 0), report["count"]))
    if report["changed_fields"]:
        print("将补齐的字段（条数）：")
        for field in sorted(report["changed_fields"]):
            print("  %-28s %d" % (field, report["changed_fields"][field]))
    print("需变更模板：%d / %d" % (report["changed_count"], report["count"]))

    if not args.write:
        print("\n（dry-run：未写盘。加 --write 备份后落盘）")
        return 0

    if not os.path.exists(path):
        print("\n源文件不存在，无可写内容：%s" % path)
        return 2

    backup_path = _backup(path, args.backup)
    print("\n已备份：%s" % backup_path)

    doc["templates"] = report["templates"]
    doc["schema_version"] = tpl.SCHEMA_VERSION
    _write_doc(path, doc)
    print("已写回：%s" % path)

    # 幂等自检：再跑一次纯函数内核，确认无残留变更
    verify = tpl.backfill_templates(_read_doc(path).get("templates") or [])
    print("幂等校验：二次变更 %d 条（应为 0）" % verify["changed_count"])
    return 0 if verify["changed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
