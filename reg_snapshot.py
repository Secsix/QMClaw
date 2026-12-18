# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""寄存器快照 / 对比 / 回滚工具（防止厂商实验静默改写标定值）。

背景：2026-11-04 的 DSL「真机 D1」流程在 q1 上跑了一串厂商实验
（TimingXYZ / SpectroscopyAuto / PiAmpFine / AlphaFine），它们会直接改写
registry 里的 f10 / timing.xy / PiGate.amp / ReadIn.power 等标定量，
把一个本来 contrast=0.82 的比特静默毁成 0.036。

D2 改造（2026-11-06）：**不再自己连 LabRAD**，改走 quantum_service 的只读
端点 `POST /qubit/registry`（含 timing.* 等 /qubit/params 拿不到的键）和写端点
`POST /qubit/set_params`。原因：直连会绕开服务的 LabRAD 串行锁、忙/卡死判断、
写闸门与 P3 审计链 —— 实验正在跑时可能读到半途值，restore 还能绕过写闸门直接
推垃圾值。

用法：
  python reg_snapshot.py snap  q1 [q2 ...]      # 存快照
  python reg_snapshot.py show  q1                   # 看当前值
  python reg_snapshot.py diff  q1 snap_before.json  # 对比
  python reg_snapshot.py restore q1 snap_before.json --keys f10,timing.xy,PiGate.amp
                                                        # 回滚（默认全部非 discriminator 键）
  python reg_snapshot.py set   q1 f10=0.0 PiGate.amp=0.0

快照文件写到 <仓库根>/reg_snapshots/<qubit>_<时间戳>.json
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
VOLATILE_PREFIX = ('discriminator',)

def _post(path, payload, base=None, timeout=30):
    pass

def _get(path, base=None, timeout=30):
    pass

def dump(qubit, base=None):
    """通过 :3003 读取某个 qubit 的 registry（摊平成 {key: value}，嵌套保留子字典）。"""
    pass

def flat(d):
    """{'PiGate': {'amp':..}} -> {'PiGate.amp': ..}"""
    pass

def is_volatile(key):
    pass

def set_keys(qubit, kv, base=None):
    """写寄存器（走 /qubit/set_params，受服务端写闸门保护）。"""
    pass

def main():
    pass
