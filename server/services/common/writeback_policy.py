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
- 不越界比特：policy.allowed_qubits 只列约定测试比特（q2ld3），其余一律 forbidden。
- 失败关闭（fail-closed）：未知键、缺失判据、异常配置一律归 forbidden / allowed=False。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

VALID_LEVELS = ("low", "critical", "forbidden")
DEFAULT_MODE = "shadow"
# 只有 auto 模式才可能放行；shadow / off / 未知值一律只判定不写。
WRITE_MODES = ("auto",)

# 判据键 → 证据摘要里的候选键名（按优先级）。证据值也可来自 quality.checks：
# {"r2": {"value": 0.95, "status": "pass"}} —— _extract_number 会取其中的 value。
_EVIDENCE_ALIASES = {
    "r2_min": ("r2", "r2_min"),
    "contrast_min": ("contrast", "contrast_min"),
    "t1_min_us": ("t1_us", "t1", "t1_min_us"),
    "r2": ("r2",),
    "contrast": ("contrast",),
}


def _server_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _load_json_dict(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001 - 配置损坏按空处理（fail-closed）
        return {}
    return data if isinstance(data, dict) else {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        current = out.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            out[key] = _deep_merge(current, value)
        else:
            out[key] = value
    return out


def load_writeback_policy() -> Dict[str, Any]:
    """读 writeback_policy.json，叠加同目录 .local.json（本机私有，不入库）。

    与 registry_writeback_map.json 的加载约定一致。文件缺失/损坏返回空 dict，
    由 evaluate_writeback 的 fail-closed 分支兜底（mode 非 auto → 一律不写）。
    """
    config_dir = _server_dir() / "config"
    base = _load_json_dict(config_dir / "writeback_policy.json")
    local = _load_json_dict(config_dir / "writeback_policy.local.json")
    return _deep_merge(base, local) if local else base


def _extract_number(value: Any) -> Optional[float]:
    """从数值 / 数值字符串 / {'value': 数值} 里取 float，取不到返回 None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except (TypeError, ValueError):
            return None
    return None


def classify_key(key: str, policy: Optional[Mapping[str, Any]] = None) -> str:
    """判键级别：low / critical / forbidden（未知键一律 forbidden，fail-closed）。

    forbidden 显式键与前缀优先于 low/critical —— 万一配置把同一个键同时列入两处，
    以"永不放行"为准，避免误配扩大写权限。
    """
    policy = policy if policy is not None else load_writeback_policy()
    key = str(key or "").strip()
    if not key:
        return "forbidden"

    levels = policy.get("levels") if isinstance(policy.get("levels"), Mapping) else {}
    forbidden = levels.get("forbidden") if isinstance(levels.get("forbidden"), Mapping) else {}
    f_keys = {str(k) for k in (forbidden.get("keys") or [])}
    f_prefixes = tuple(str(p) for p in (forbidden.get("key_prefixes") or []) if str(p))
    if key in f_keys or any(key.startswith(prefix) for prefix in f_prefixes):
        return "forbidden"

    for level in ("low", "critical"):
        block = levels.get(level) if isinstance(levels.get(level), Mapping) else {}
        if key in {str(k) for k in (block.get("keys") or [])}:
            return level
    return "forbidden"


def _evidence_check(
    level: str,
    policy: Mapping[str, Any],
    evidence: Optional[Mapping[str, Any]],
) -> Tuple[bool, str]:
    """用该级别的 criteria（占位判据）校验证据摘要。无判据时直接通过。

    判据键如 r2_min / contrast_min，取其阈值；证据里找不到对应指标视为未通过
    （fail-closed），避免"证据缺失却被当成通过"。
    """
    levels = policy.get("levels") if isinstance(policy.get("levels"), Mapping) else {}
    block = levels.get(level) if isinstance(levels.get(level), Mapping) else {}
    criteria = block.get("criteria") if isinstance(block.get("criteria"), Mapping) else {}
    if not criteria:
        return True, "evidence_ok(no_criteria)"

    evidence = evidence if isinstance(evidence, Mapping) else {}
    missing, failed = [], []
    for crit_key, threshold in criteria.items():
        need = _extract_number(threshold)
        if need is None:
            continue  # 非数值判据是占位说明，不参与门限判定
        names = _EVIDENCE_ALIASES.get(str(crit_key), (str(crit_key),))
        found = None
        for name in names:
            if name in evidence:
                found = _extract_number(evidence[name])
                break
        if found is None:
            missing.append(str(crit_key))
        elif found < need:
            failed.append(f"{crit_key}={found:g}<{need:g}")
    if failed:
        return False, "evidence_below_threshold: " + ",".join(failed)
    if missing:
        return False, "evidence_missing: " + ",".join(missing)
    return True, "evidence_ok"


def _evaluate_writeback_base(
    key: str,
    candidate_value: Any = None,
    evidence: Optional[Mapping[str, Any]] = None,
    policy: Optional[Mapping[str, Any]] = None,
    actuation: Optional[Mapping[str, bool]] = None,
    qubit: Optional[str] = None,
) -> Dict[str, Any]:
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
    policy = policy if policy is not None else load_writeback_policy()
    actuation = actuation if isinstance(actuation, Mapping) else {}

    # 比特边界：不扩大到 allowed_qubits 以外（默认仅 q2ld3）。
    if qubit is not None:
        allowed_qubits = [str(q) for q in (policy.get("allowed_qubits") or [])]
        if str(qubit) not in allowed_qubits:
            return {
                "level": "forbidden", "allowed": False,
                "reason": f"qubit_not_allowed: {qubit!r}",
                "requires_confirm": False,
            }

    level = classify_key(key, policy)
    requires_confirm = level == "critical"

    # forbidden：永不放行（优先级最高，不受 mode / 闸门 / 确认影响）。
    if level == "forbidden":
        return {
            "level": "forbidden", "allowed": False,
            "reason": "forbidden_key_never_allowed", "requires_confirm": False,
        }

    mode = str(policy.get("mode") or DEFAULT_MODE).strip().lower()
    if mode not in WRITE_MODES:
        return {
            "level": level, "allowed": False,
            "reason": f"mode_{mode}_judge_only", "requires_confirm": requires_confirm,
        }

    # 闸门关：任何级别都不放行（不绕过写闸门）。
    if not bool(actuation.get("allow_set_params", False)):
        return {
            "level": level, "allowed": False,
            "reason": "gate_allow_set_params_closed", "requires_confirm": requires_confirm,
        }

    # critical：即便 mode=auto + 闸门开，也只标记需人工确认，allowed 仍 False。
    if level == "critical":
        return {
            "level": "critical", "allowed": False,
            "reason": "critical_requires_manual_confirm", "requires_confirm": True,
        }

    # low：还要过候选值与证据判据。
    if candidate_value is None:
        return {
            "level": "low", "allowed": False,
            "reason": "candidate_value_missing", "requires_confirm": False,
        }
    ok, reason = _evidence_check("low", policy, evidence)
    return {
        "level": "low", "allowed": bool(ok),
        "reason": reason, "requires_confirm": False,
    }


def evaluate_writeback(
    key: str,
    candidate_value: Any = None,
    evidence: Optional[Mapping[str, Any]] = None,
    policy: Optional[Mapping[str, Any]] = None,
    actuation: Optional[Mapping[str, bool]] = None,
    qubit: Optional[str] = None,
    trust: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """A1 + A2 合成判定（只判定，不执行任何写操作）。

    ``trust`` 为 A2 ``evaluate_trust`` 的输出；传入时做最终合成：
    ``trusted=False`` 一律 ``allowed=False`` 且 ``requires_confirm=True``（即使本级别
    为 low，即使闸门已开）—— 证据不可信时绝不写参数，必须交人工确认。
    ``trusted`` 缺失/非 dict 时按 ``False`` 处理（fail-closed）；不传 ``trust`` 时
    保持 t10 原始 A1 行为不变（向后兼容）。
    """
    decision = _evaluate_writeback_base(
        key, candidate_value, evidence, policy, actuation, qubit,
    )
    if trust is None:
        return decision

    trusted = bool(trust.get("trusted")) if isinstance(trust, Mapping) else False
    if trusted:
        return decision

    reason = trust.get("reason") if isinstance(trust, Mapping) else None
    return {
        "level": decision["level"],
        "allowed": False,
        "requires_confirm": True,
        "reason": f"cross_check_untrusted: {reason or 'trust_evidence_missing'}",
        "trust": trust,
    }
