# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""校验 examples 下所有 `.qwf` 都能在画布上显示，并且画布往返语义等价。

对每个示例：
  1) parse_qwf → ir_to_canvas（画布图）
  2) canvas_to_qwf（画布 → IR → `.qwf` 文本），带 base_ir 做等价判定
  3) 打印节点数 / 灰节点（画布不支持的 op）/ 等价结果 / 差异

在 server 目录下运行：
  python tools/check_examples_canvas.py
"""
import json
import sys
from pathlib import Path
from services.workflow_service.dsl import parse_qwf
from services.workflow_service.dsl.canvas_ir import canvas_to_qwf, ir_to_canvas
from services.workflow_service.qwf_store import example_files

def main() -> int:
    pass
