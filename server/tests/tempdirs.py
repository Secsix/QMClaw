"""测试用临时目录工具。

为什么不用 tempfile.mkdtemp / tempfile.TemporaryDirectory：部分沙箱环境下，
以 0700 模式新建的目录里再创建文件会永久挂起（Windows 上表现为 os.open 阻塞）。
这里统一在仓库内 ``server/data/_test_tmp/`` 下建普通权限的目录 ——
``server/data/`` 已被 .gitignore 忽略，不会污染版本库，也不依赖系统 temp 目录的行为。
"""

from __future__ import annotations

import itertools
import os
import shutil
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parents[1]
TMP_BASE = _SERVER_DIR / "data" / "_test_tmp"
_COUNTER = itertools.count()


def make_temp_dir(prefix: str = "qmclaw-test-") -> str:
    """建一个可写、可删的临时目录，返回其绝对路径。"""
    TMP_BASE.mkdir(parents=True, exist_ok=True)
    path = TMP_BASE / f"{prefix}{os.getpid()}-{next(_COUNTER)}"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


class TemporaryDirectory:
    """``tempfile.TemporaryDirectory`` 的替代品（API 兼容，最小面）。

    与 stdlib 的差别只有一处：目录建在仓库内而不是系统 temp 目录，
    避开「0700 目录里写文件会挂起」的沙箱问题。
    """

    def __init__(self, suffix: str = "", prefix: str = "tmp", dir=None, **kwargs) -> None:
        self.name = make_temp_dir(prefix)

    def cleanup(self) -> None:
        shutil.rmtree(self.name, ignore_errors=True)

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.cleanup()
        return False
