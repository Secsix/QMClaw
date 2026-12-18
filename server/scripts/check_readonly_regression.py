# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
只读联调回归脚本 — 对运行中的 quantum_service / analysis_service 做只读验收

前提：服务已由人工启动（quantum:3003, analysis:3004）。
本脚本只发只读请求 + 会被闸门拒绝的写请求，不真正下发实验。

Usage:
    python scripts/check_readonly_regression.py
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
QUANTUM = 'http://localhost:3003'
ANALYSIS = 'http://localhost:3004'

def _call(url: str, data: dict=None, method: str='GET') -> dict:
    pass

def main() -> int:

    def check(name: str, ok: bool, detail: str=''):
        pass
    pass
