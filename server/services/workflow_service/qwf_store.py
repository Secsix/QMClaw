# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""qwf_store - 服务端工作流存档（统一存 `.qwf` 文本）。

背景：画布此前把工作流存成"画布 JSON 快照"（节点 + 边 + 布局），
那种存档丢掉了 `.qwf` 里的语义信息（别名、note、timeout、budget、policy…），
而且没法直接拿去跑。现在统一改成 `.qwf`：

- 存档文件 = **语义**（IR 的文本形式），不是布局；
  布局由前端自动布局重算（`useAutoLayout`），同一张图每次算出来一样。
- 版本号与时间戳写在 `meta` 块里（`version` / `updatedAt`）。
  这两个字段是**易变字段**，不参与语义等价判定
  （见 `dsl/canvas_ir.py` 的 `_VOLATILE_META`）——否则每次保存都会被
  "改过了"的差异清单挡住。
- `examples/` 下的示例是**只读**的参考工作流，不进存档列表的 `saved` 分组。

本模块只碰文件系统，不依赖服务实例，方便单测。
"""
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from .dsl import parse_qwf
from .dsl.textdsl.printer import ir_to_qwf

def safe_id(raw: str) -> str:
    """把名字收拾成能当文件名的 id。"""
    pass

def _meta_of(ir: Dict[str, Any]) -> Dict[str, Any]:
    pass

def example_dirs() -> List[Path]:
    """示例 `.qwf` 所在目录（运行期目录优先，回落到仓库根 `qwf_scripts/examples/`）。

    上游把示例只认 `data/workflows/examples/`，但那个目录被 `.gitignore`
    整条排除，示例永远进不了版本库——真正入库的产品示例在仓库根
    `qwf_scripts/examples/`（上游 CI lint 的就是它）。这里把两处都收进来，
    运行时目录优先（部署可覆盖），同名文件以先到的为准。
    """
    pass

def example_files() -> List[Path]:
    """所有可用的示例 `.qwf` 文件（同名去重，按目录优先级）。"""
    pass

def find_example(name: str) -> Optional[Path]:
    """按文件名（可带或不带 `.qwf`）找示例文件；找不到返回 None。"""
    pass

def _file_info(path: Path, source: str) -> Dict[str, Any]:
    """一个 `.qwf` 文件 → 列表项。"""
    pass

def list_workflows(include_examples: bool=True) -> List[Dict[str, Any]]:
    """列出存档（`data/workflows/*.qwf`）与示例（`examples/*.qwf`）。"""
    pass

def path_for(wf_id: str) -> Path:
    """存档文件路径（只允许落在 `data/workflows` 下）。"""
    pass

def read_workflow(wf_id: str) -> Optional[Dict[str, Any]]:
    """读一个存档/示例：返回 {id,name,text,ir,canvas?}。找不到返回 None。"""
    pass

def write_workflow(wf_id: str, ir: Dict[str, Any]) -> Dict[str, Any]:
    """把 IR 写成 `.qwf` 存档（自动递增 `meta.version`、刷新 `meta.updatedAt`）。"""
    pass

def delete_workflow(wf_id: str) -> Dict[str, Any]:
    """删存档（示例是只读的，不给删）。"""
    pass

def migrate_json_archives() -> List[Dict[str, Any]]:
    """迁移老存档：把 `data/workflows/*.json`（画布快照）转成 `.qwf`。

    老 JSON 里只有节点与边，没有 `.qwf` 语义（别名/note/timeout…），
    所以这里走"画布 → IR → `.qwf`"的官方通道，转换失败就如实报告，
    不做静默丢弃。迁移完把老 JSON 改名成 `.migrated.json`（留档不删）。
    """
    pass
__all__ = ['WORKFLOWS_DIR', 'EXAMPLES_DIR', 'REPO_EXAMPLES_DIR', 'safe_id', 'example_dirs', 'example_files', 'find_example', 'list_workflows', 'read_workflow', 'write_workflow', 'delete_workflow', 'migrate_json_archives']
