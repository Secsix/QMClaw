# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""qwf 离线体检 CLI —— 不起服务、不碰硬件，纯静态检查。

> 实现住在上游 OpenQWF（`vendor/OpenQWF/tools/qwf_lint.py`），本文件是**薄壳**：
> 委派上游 linter（`qwf.lint.lint_text`），并把配置目录指向本仓 `server/config`。
> 改实现请改上游仓（`Secsix/OpenQWF`）并同步 submodule 指针，见 `docs/OPENQWF_SYNC.md`。

用法：
    python qwf_lint.py a.qwf b.qwf            # 在仓库根执行
    python qwf_lint.py a.qwf --json
    python qwf_lint.py a.qwf --strict      # 有 warning 也返回非 0

退出码：0 = 没有 error；1 = 有 error（--strict 时 warning 也算）。
"""
from __future__ import annotations
import sys
from pathlib import Path
import qwf_bridge
_MOD = None

def _load():
    """加载上游 linter 模块（缓存）。"""
    pass

def lint_text(text: str):
    """对一段 .qwf 文本做静态体检（上游 `qwf.lint.lint_text`）。"""
    pass

def main() -> int:
    pass
