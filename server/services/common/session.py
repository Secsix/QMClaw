# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/session.py — 会话路径的唯一实现（roadmap §3 #2/#3 收敛）

现状（收敛前）：

- `quantum_service/server.py` 的 `_handle_connect` / `_handle_switch_session`
  各自 `json.loads(session_path)` —— 传一个坏字符串就抛 `JSONDecodeError`，
  接口回 500 而不是一条可读的校验错误；
- `analysis_service/server.py` 的 `_handle_switch_session` 同样裸 `json.loads`，
  而 `_handle_connect` **完全忽略**请求里的 session_path；
- "读 `config/session.json` → `['', user] + path`，缺文件回
  `['', '<LAB_ID>', 'test', '20260324']`" 这段逻辑在 `labrad_client.py` 与
  `analysis_service/server.py` 里各有一份**逐字重复**，改一处就会漂。

本模块把这三件事收成一个实现：

- `parse_session_path(value)`：接受列表 / 元组 / JSON 字符串 / `a/b/c`，
  统一校验，返回 `(path, error)`，**永不抛异常**；
- `normalize_session_path(path)` / `session_key(path)` / `same_session(a, b)`；
- `load_session_config(config_path=None)`：读 `config/session.json`，缺失或损坏
  时回默认值并说明来源（`config` / `default`）。

约定：纯标准库；不连 LabRAD、不碰设备；坏输入只回错误串。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple
DEFAULT_SESSION: List[str] = ['', '<LAB_ID>', 'test', '20260324']

def _clean_parts(parts: Sequence[Any]) -> Tuple[List[str], str]:
    pass

def parse_session_path(value: Any) -> Tuple[Optional[List[str]], str]:
    """解析请求里的 ``session_path``（列表 / 元组 / JSON 字符串 / ``a/b/c``）。

    返回 ``(path, error)``：

    - ``value`` 为空（``None`` / 空串）：``(None, "")`` —— 调用方按"未指定"处理；
    - 合法：``(list[str], "")``；
    - 非法：``(None, "人读原因")``，调用方应回 ``validation_error`` 而不是抛异常。
    """
    pass

def normalize_session_path(path: Any) -> List[str]:
    """把各种写法折成标准列表；无法解析时返回默认会话（配合 ``parse`` 先校验）。"""
    pass

def session_key(path: Any) -> str:
    """稳定的会话标识（用于比较 / 日志），形如 ``/<LAB_ID>/test/2025``。"""
    pass

def same_session(a: Any, b: Any) -> bool:
    """两个会话写法是否指向同一个会话（坏输入一律判不同，不猜）。"""
    pass

def load_session_config(config_path: Optional[Any]=None) -> Tuple[List[str], str]:
    """读会话配置，返回 ``(session_path, source)``。

    查找顺序：显式 ``config_path`` → ``config/session.local.json``（本机覆盖，
    不入库）→ ``config/session.json``（被跟踪的通用默认值）。

    ``source`` 为 ``"config"``（读到配置）或 ``"default"``（文件缺失/损坏，
    或配置里的 path 不合法）。**从不抛异常**：连不上设备的锅不该由配置解析背。
    """
    pass

def _read_session_file(path: Path) -> Optional[List[str]]:
    """读一个会话配置文件；缺失 / 损坏 / 内容不合法时返回 None。"""
    pass
