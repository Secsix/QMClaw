# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/replay.py — 回放层（Replay，纯标准库，可离线单测）

对应 docs/ARCHITECTURE_ROADMAP.md §2.6：

    录制 LabRAD 调用序列做 fixture + 设备仿真（auto-update、默认扫描展开、错误注入），
    让 CI 能覆盖真机链路。

现状痛点（本次升级的动机）：
- 现有 18 套自检全部离线，**一个都不碰设备**；
- 厂商函数会在你没要求的时候静默改寄存器（`spectroscopy` 回写 f10/f21、
  `s21` 回写 fread、`iqraw` 回写 discriminator 中心），这正是"比特假死"的根因之一；
- 厂商函数的**默认扫描展开**也会咬人：`sq.t1` 不传 zpa → zpa×时间二维扫描（极慢）；
  `sq.spectroscopy` 不传 freq → 退化成标量 → `IndexError: list index out of range`。

本模块提供三件事：
1. `VENDOR_SEMANTICS`：厂商语义表（每个 sq 函数的自动回写目标、必填参数、默认展开、
   典型错误）。这是"把厂商语义写进代码"的落点。
2. `simulate(code, registry)`：对一段实验代码做**离线仿真**——不连设备，按语义表
   推出"这段代码会把哪些寄存器改掉、会展开成什么扫描、会报什么错"。
3. `ReplayStore` / `record_fixture` / `replay_fixture`：录制 fixture、离线回放，
   并把"仿真结果"与"真机当时的结果"做对比，**厂商语义漂移**在 CI 里就能被发现。

设计约束（与 runrecord.py 一致）：
- 纯标准库，不 import 任何服务模块、不碰 LabRAD；
- 写盘失败不抛异常（回放不能打断真机执行）。
"""
from __future__ import annotations
import json
import os
import re
import tempfile
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple
VENDOR_SEMANTICS: Dict[str, Dict[str, Any]] = {'spectroscopy': {'summary': '扫频找共振，auto-update 回写 f10/f21', 'auto_writes': ['f10', 'f21'], 'requires': ['freq'], 'defaults': {'freq': '缺省 → 退化为标量 → IndexError: list index out of range'}, 'note': '平坦数据上会回写一个错误的 f10（实测上午错 +35.7 MHz，pidf 后纠正 −35.55 MHz）'}, 'spectroscopy_auto': {'summary': 'z 脉冲 AC-Stark 自动谱学', 'auto_writes': ['f10', 'f21'], 'requires': [], 'defaults': {'zpa_scan': '默认 -3..3 step 0.4', 'freq_scan': '默认跟随 f10'}, 'note': "唯一可能看到'腔频随 zpa 弯曲'的实验"}, 'spectroscopy_iq': {'summary': 'IQ 域谱学（源码有、运行时被 .pyd 遮蔽 → 不可用）', 'auto_writes': ['f10', 'f21', 'fc'], 'requires': [], 'defaults': {}, 'note': '当前环境不可用：.pyd 遮蔽 .py，需实验室重新编译 lqms 扩展'}, 's21': {'summary': '腔反射谱，auto-update 回写 fread', 'auto_writes': ['fread'], 'requires': [], 'defaults': {'freq': '缺省 → fread 邻域自动扫描'}, 'note': '会把该比特自己的 fread 改成扫到的凹陷频率（曾把 q1/q3 的 fread 写成 6.7255 → 假死）'}, 'iqraw': {'summary': '裸 IQ 采集，auto-update 回写 discriminator 中心（有时连带 fread）', 'auto_writes': ['discriminator.center0', 'discriminator.center1', 'fread'], 'requires': [], 'defaults': {'states': '默认四个分支 (Is|Qs|Is|Qs)'}, 'note': "弱对比度数据上会写出'看起来分得很开'的假中心 → 判读要看 contrast 而非中心间距"}, 'pidf': {'summary': '扫 df 找比特跃迁，auto-update 回写 f10', 'auto_writes': ['f10'], 'requires': [], 'defaults': {'df': '默认 0.03（±30 MHz）'}, 'note': 'df 太小会扫空（实测偏差 35.7 MHz 时 0.03 覆盖不到，需 ≥0.05）'}, 'piamp': {'summary': '标定 π 脉冲幅度，回写 PiGate.amp（不动 alpha）', 'auto_writes': ['pigate.amp'], 'requires': [], 'defaults': {}, 'note': '只改幅度；若频率不对，幅度扫描不会改善对比度'}, 'set_pi': {'summary': '细调 π 脉冲，回写 PiGate.amp/alpha', 'auto_writes': ['pigate.amp', 'pigate.alpha'], 'requires': [], 'defaults': {'gate': "默认 'X'"}, 'note': 'tbuffer=0 时不可用于标定'}, 'ramsey_df': {'summary': 'Ramsey 测频偏，auto-update 回写 f10/f21', 'auto_writes': ['f10', 'f21'], 'requires': [], 'defaults': {'delay': '默认 Ramsey 延迟序列'}, 'note': '实测一次修正 +0.672 MHz'}, 'ramsey_t2': {'summary': 'Ramsey 测 T2*（不写寄存器）', 'auto_writes': [], 'requires': [], 'defaults': {}, 'note': ''}, 'spinecho_t2': {'summary': 'CPMG 测 T2（不写寄存器）', 'auto_writes': [], 'requires': [], 'defaults': {}, 'note': ''}, 't1': {'summary': '测 T1（不写寄存器）', 'auto_writes': [], 'requires': ['zpa'], 'defaults': {'zpa': '缺省 → zpa×时间二维扫描（极慢）；只测单个 zpa 必须显式传 zpa=<固定值>'}, 'note': "T1 拟合需要 zpa 维度，1D 数据 qter.fitData 会报 KeyError 'z pulse amplitude'"}, 'xeb': {'summary': 'XEB 随机基准保真度（不写寄存器）', 'auto_writes': [], 'requires': [], 'defaults': {'k': '默认 30', 'stats': '默认 300'}, 'note': '单次约 110 s'}}

def parse_calls(code: str) -> List[Dict[str, Any]]:
    """从实验代码里解析出 sq.<fn>(<qubit>, kwargs...) 调用序列（保持出现顺序）。"""
    pass

def _flatten(registry: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把嵌套 registry 摊平成小写点号键（与 :3003/qubit/registry 的摊平口径一致）。"""

    def walk(prefix: str, node: Any) -> None:
        pass
    pass

def _unflatten(flat: Dict[str, Any]) -> Dict[str, Any]:
    """把摊平的键还原成嵌套结构（回放 fixture 用）。"""
    pass

def _lookup(flat: Dict[str, Any], key: str) -> Any:
    """按大小写不敏感的方式取寄存器值，支持 'pigate.amp' / 'PiGate.amp' 两种写法。

    registry 可能是**按比特嵌套**的（{"<QUBIT_ID>": {"f10": ...}}）也可能是**单比特摊平**的
    （{"f10": ...}）；后者优先，找不到再按 ".<key>" 后缀匹配。
    """
    pass

def _lookup_key(flat: Dict[str, Any], key: str) -> Optional[str]:
    """找到寄存器在摊平字典里的真实键名（写回时要用）。"""
    pass

def _resolve_key(flat: Dict[str, Any], key: str, qubit: Optional[str]=None) -> Optional[str]:
    """定位寄存器在摊平字典里的真实键名。

    优先 "<qubit>.<key>"（registry 按比特嵌套时的形态），其次裸 "<key>"，
    最后按 ".<key>" 后缀兜底。
    """
    pass

def _diff_flat(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """两个摊平字典的差异（{key: {from, to}}）。"""
    pass

def _numeric(value: Any) -> Optional[float]:
    pass

def simulate(code: str, registry: Optional[Dict[str, Any]]=None, *, session: Optional[str]=None) -> Dict[str, Any]:
    """离线仿真一段实验代码的厂商语义。

    返回：
        {ok, calls[], registry_before, registry_after, diff, warnings[], error}
    """
    pass

class ReplayStore:
    """fixture 的落盘器（每个 fixture 一个 JSON 文件）。

    - 目录不可写时自动降级到系统临时目录（回放不打断真机执行）。
    - 线程安全。
    """

    def __init__(self, directory: Optional[str]=None):
        pass

    @property
    def directory(self) -> str:
        pass

    @property
    def degraded(self) -> bool:
        """True 表示目标目录不可写，已降级到临时目录（读写的可能不是同一批 fixture）。"""
        pass

    @property
    def read_directory(self) -> str:
        """读侧实际使用的目录。

        读和写分开判定：目标目录**可读**就直接读它（写探针失败只影响写），
        否则退回 `_ensure_dir()`（不可读时才降级到临时目录）。
        以前读侧也走写探针，于是沙箱里"目录不可写"就把读取也带到了临时目录 ——
        报告里显示的还是请求目录，结论指向另一批 fixture。

        注意：如果本实例**已经写过**（写侧已降级到临时目录），读侧必须跟着读那个目录，
        否则会出现"存进去读不到"（save 走临时目录、load 走请求目录）。
        """
        pass

    def _ensure_dir(self) -> str:
        pass

    def save(self, fixture: Dict[str, Any]) -> Optional[str]:
        """写入一个 fixture；返回路径，失败返回 None。"""
        pass

    def load(self, fixture_id: str) -> Optional[Dict[str, Any]]:
        pass

    def list_fixtures(self, limit: int=50) -> List[Dict[str, Any]]:
        """列出最近的 fixture（倒序）。"""
        pass

def record_fixture(*, code: str, registry_before: Optional[Dict[str, Any]]=None, registry_after: Optional[Dict[str, Any]]=None, qubits: Optional[List[str]]=None, dataset_ids: Optional[List[int]]=None, run_id: Optional[str]=None, trace_id: Optional[str]=None, task_id: Optional[str]=None, source: str='execute', status: str='unknown', stdout: str='') -> Dict[str, Any]:
    """从一次执行构造 fixture（尚未落盘）。"""
    pass

def replay_fixture(fixture: Dict[str, Any]) -> Dict[str, Any]:
    """回放一个 fixture：拿仿真结果与真机当时的结果对比，找出厂商语义漂移。

    返回 {ok, drift[], simulated_diff, recorded_diff, notes[]}
    """
    pass
