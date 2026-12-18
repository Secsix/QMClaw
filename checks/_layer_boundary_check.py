#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""层边界自检：守住驾驭层/机制层/证据层/执行层的分层不变量。

背景（2026-12-02，闭环收尾）：四层架构靠约定维持，没有强制手段。本轮打通
「自然语言 -> 驾驭 -> 机制 -> 执行 -> 证据落盘 -> 状态转移」闭环时，用户拍板：

  **G3 白名单自动选的判定权唯一在驾驭层**（``server/tools/measurement_loop.py``）。
  机制层（``router.route``）只产 ``allowed_actions``，不替驾驭层挑动作。

这是本项目最关键的一条分层不变量：一旦「G3 选谁」出现第二份实现（机制层自己
也来一份白名单判定），分层就糊掉、真源分叉，和 G3 判定历史上被实现两遍的老问题
一样。本自检把这条不变量用静态规则钉死。

断言清单（纯静态，读磁盘上的 .py 文本）：

A. 全仓（``server/`` + ``tools/`` + ``checks/`` + ``skills/``）：
   1. ``allowlist_pick`` / ``normalize_allowlist`` / ``load_allowlist`` 的**定义**
      只允许出现在 ``server/tools/measurement_loop.py``。
   2. ``auto_allowlist`` 这个自动选参数只允许出现在驾驭层实现及其单测里
      （别处出现 = 有人把白名单判定扩散到机制层/执行层）。

B. 机制层纯函数模块（``server/services/common/`` 下五个文件）：
   3. 不得出现 HTTP 调用（``requests.`` / ``urllib`` / ``httpx`` / ``urlopen`` /
      ``socket.``）—— 机制层只做纯推断，不直接联网。
   4. 不得出现状态写盘（``.write_text(`` / ``open(..., 'w')``）—— 写台账是证据层的事。

豁免：
- 自检文件自身（规则写在它里面必然命中）。
- 驾驭层单测 ``server/tests/test_measurement_loop.py``（测白名单判定必然引用这些符号）。
- 文档字符串与注释里的样例片段（不算可执行做法）。
- 规则 B 若被现有代码触发：加入 ``EXEMPT_FILES`` 并在旁边写明理由，**不放宽规则本身**。

用法：
    python checks/_layer_boundary_check.py
退出码：0 全过；1 有违例。
"""
from __future__ import annotations

import io
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

try:  # 控制台 GBK 时不要让自检打崩
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent

# 扫描范围：源码 + 工具 + 自检 + 技能脚本（都可能被 Agent / CI 读到）
SCAN_DIRS = ("server", "tools", "checks", "skills")

# 扫文本文件，只看 .py
SUFFIXES = {".py"}

SKIP_DIR_PARTS = {
    "__pycache__",
    "node_modules",
    ".git",
    "vendor",
    "_local",
    ".pytest_cache",
    "site-packages",
}

# 白名单判定的唯一所有者（驾驭层实现）+ 它的单测
WHITELIST_OWNER = "server/tools/measurement_loop.py"
WHITELIST_TEST = "server/tests/test_measurement_loop.py"

# 规则 B：机制层纯函数模块（相对仓库根）
MECHANISM_MODULES = {
    "server/services/common/router.py",
    "server/services/common/state_machine.py",
    "server/services/common/state_expr.py",
    "server/services/common/templates.py",
    "server/services/common/machine_profile.py",
}

# 豁免文件（相对仓库根）
EXEMPT_FILES = {
    "checks/_layer_boundary_check.py",  # 自检自身，规则写在里面
}

PASS = 0
FAIL = 0

# A 组规则（全仓）
RULES_ALL = (
    (
        "白名单判定函数定义外泄",
        re.compile(
            r"(?m)^\s*def\s+(?:allowlist_pick|normalize_allowlist|load_allowlist)\s*\("
        ),
    ),
    (
        "auto_allowlist 参数外泄",
        re.compile(r"\bauto_allowlist\b"),
    ),
)

# B 组规则（只查机制层纯函数模块）
RULES_MECHANISM = (
    (
        "机制层直连 HTTP",
        re.compile(r"\b(?:requests|httpx|urllib)\s*\.|\burlopen\s*\(|\bsocket\s*\."),
    ),
    (
        "机制层写盘",
        re.compile(r"\.write_text\s*\(|\bopen\s*\([^)]*['\"][wa]['\"]"),
    ),
)

# 政策/注释句：允许在这些句子里出现规则词（写清楚红线本身是好事）
POLICY_HINTS = (
    "红线",
    "边界",
    "不许",
    "禁止",
    "只允许",
    "唯一",
    "豁免",
    "自检",
    "下沉",
)


def _is_policy_line(line: str) -> bool:
    return any(hint in line for hint in POLICY_HINTS)


def _iter_files():
    for name in SCAN_DIRS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in SUFFIXES:
                continue
            rel_parts = set(path.relative_to(ROOT).parts)
            if rel_parts & SKIP_DIR_PARTS:
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel in EXEMPT_FILES:
                continue
            yield path, rel


def check_text(path: Path, rel: str) -> int:
    """返回该文件的违例条数。"""
    global PASS, FAIL
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] {rel}: 读不出来（{exc}）")
        FAIL += 1
        return 1

    rules = list(RULES_ALL)
    if rel in MECHANISM_MODULES:
        rules += list(RULES_MECHANISM)

    problems = 0
    in_docstring = False
    lines = text.splitlines()
    for lineno, line in enumerate(lines, 1):
        quotes = line.count('"""') + line.count("'''")
        if in_docstring:
            if quotes % 2 == 1:
                in_docstring = False
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or _is_policy_line(line):
            if quotes % 2 == 1:
                in_docstring = True
            continue

        for label, pattern in rules:
            # 规则 A：从「所有者 + 单测」豁免；定义与参数只许在那里出现
            if label in ("白名单判定函数定义外泄", "auto_allowlist 参数外泄"):
                if rel in (WHITELIST_OWNER, WHITELIST_TEST):
                    continue
            match = pattern.search(line)
            if not match:
                continue
            problems += 1
            snippet = line.strip()
            if len(snippet) > 120:
                snippet = snippet[:117] + "..."
            print(f"[FAIL] {rel}:{lineno} [{label}] {match.group(0)!r} <- {snippet}")
        if quotes % 2 == 1:
            in_docstring = True

    if problems == 0:
        PASS += 1
    else:
        FAIL += 1
    return problems


def main() -> int:
    files = list(_iter_files())
    if not files:
        print("[FAIL] 没扫到任何 .py 文件")
        return 1

    total = 0
    for path, rel in files:
        total += check_text(path, rel)

    print(f"文件 {len(files)} 个 · PASS={PASS} FAIL={FAIL} · 违例 {total} 条")
    if total:
        print(
            "修法：白名单判定只留在 server/tools/measurement_loop.py；"
            "机制层只产 allowed_actions，不挑动作、不直连 HTTP、不写盘；"
            "确有必要的例外加进 EXEMPT_FILES 并写明理由，不放宽规则。"
        )
        return 1
    return 0


if __name__ == "__main__":
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main()
    sys.stdout.write(buf.getvalue())
    sys.exit(code)
