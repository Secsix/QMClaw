# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/writeback_policy.py — A1 参数回写分级判定（纯函数，可离线单测）

把「参数回写」从"一律手动 + 双闸门"升级为可分级治理，但**默认最保守**：
``server/config/writeback_policy.json`` 的 mode 默认 ``shadow`` —— 只判定、不写。

三级语义（见 writeback_policy.json）：
- ``low``      可自动写：需 mode=auto 且 allow_set_params 闸门开且证据通过判据。
- ``critical`` 必须人工确认：即使 mode=auto + 闸门开，allowed 仍为 False，
               只把 requires_confirm=True 交给上层去收集人工确认。
- ``forbidden`` 永不允许：显式系统/安全键，以及任何未列入 low/critical 的键（fail-closed）。

设计约束（红线）：
- 纯函数：核心 ``evaluate_writeback`` 的所有外部状态（policy / actuation / evidence）
  都由调用方传入；不 import 任何厂商库、不连 LabRAD、不碰写闸门实现，只读传入的闸门状态。
- 不绕过闸门：闸门状态 allow_set_params=False 时任何级别都不放行。
- 不越界比特：policy.allowed_qubits 只列约定测试比特（<QUBIT_ID>），其余一律 forbidden。
- 失败关闭（fail-closed）：未知键、缺失判据、异常配置一律归 forbidden / allowed=False。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple
VALID_LEVELS = ('low', 'critical', 'forbidden')
DEFAULT_MODE = 'shadow'
WRITE_MODES = ('auto',)
_EVIDENCE_ALIASES = {'r2_min': ('r2', 'r2_min'), 'contrast_min': ('contrast', 'contrast_min'), 't1_min_us': ('t1_us', 't1', 't1_min_us'), 'r2': ('r2',), 'contrast': ('contrast',)}

def _server_dir() -> Path:
    pass

def _load_json_dict(path: Path) -> Dict[str, Any]:
    pass

def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    pass

def load_writeback_policy() -> Dict[str, Any]:
    """读 writeback_policy.json，叠加同目录 .local.json（本机私有，不入库）。

    与 registry_writeback_map.json 的加载约定一致。文件缺失/损坏返回空 dict，
    由 evaluate_writeback 的 fail-closed 分支兜底（mode 非 auto → 一律不写）。
    """
    pass

def _extract_number(value: Any) -> Optional[float]:
    """从数值 / 数值字符串 / {'value': 数值} 里取 float，取不到返回 None。"""
    pass

def classify_key(key: str, policy: Optional[Mapping[str, Any]]=None) -> str:
    """判键级别：low / critical / forbidden（未知键一律 forbidden，fail-closed）。

    forbidden 显式键与前缀优先于 low/critical —— 万一配置把同一个键同时列入两处，
    以"永不放行"为准，避免误配扩大写权限。
    """
    pass

def _evidence_check(level: str, policy: Mapping[str, Any], evidence: Optional[Mapping[str, Any]]) -> Tuple[bool, str]:
    """用该级别的 criteria（占位判据）校验证据摘要。无判据时直接通过。

    判据键如 r2_min / contrast_min，取其阈值；证据里找不到对应指标视为未通过
    （fail-closed），避免"证据缺失却被当成通过"。
    """
    pass

def _evaluate_writeback_base(key: str, candidate_value: Any=None, evidence: Optional[Mapping[str, Any]]=None, policy: Optional[Mapping[str, Any]]=None, actuation: Optional[Mapping[str, bool]]=None, qubit: Optional[str]=None) -> Dict[str, Any]:
    """基础判定（不含 A2 交叉信任合成）：判定一次参数回写候选能否放行。

    Args:
        key: 候选寄存器参数键。
        candidate_value: 候选值（None 视为无候选，不放行）。
        evidence: 当前证据摘要（如 {"r2": 0.95, "contrast": 0.8}）。
        policy: 治理策略 dict；None 时读配置文件。
        actuation: 写闸门状态 dict（只读取 allow_set_params，不改闸门）；None 时视为关。
        qubit: 可选比特名；给出时不在 policy.allowed_qubits 一律 forbidden。

    Returns:
        {"level", "allowed", "reason", "requires_confirm"} —— 向后兼容地新增字段，
        调用方可直接并入现有候选结构，不改变既有字段语义。
    """
    pass

def evaluate_writeback(key: str, candidate_value: Any=None, evidence: Optional[Mapping[str, Any]]=None, policy: Optional[Mapping[str, Any]]=None, actuation: Optional[Mapping[str, bool]]=None, qubit: Optional[str]=None, trust: Optional[Mapping[str, Any]]=None) -> Dict[str, Any]:
    """A1 + A2 合成判定（只判定，不执行任何写操作）。

    ``trust`` 为 A2 ``evaluate_trust`` 的输出；传入时做最终合成：
    ``trusted=False`` 一律 ``allowed=False`` 且 ``requires_confirm=True``（即使本级别
    为 low，即使闸门已开）—— 证据不可信时绝不写参数，必须交人工确认。
    ``trusted`` 缺失/非 dict 时按 ``False`` 处理（fail-closed）；不传 ``trust`` 时
    保持 t10 原始 A1 行为不变（向后兼容）。
    """
    pass
