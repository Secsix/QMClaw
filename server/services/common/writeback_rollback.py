# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/writeback_rollback.py — A3 写后变坏判定（纯函数，可离线单测）

只做判定：给定写前/写后指标与 A2 交叉信任结果，判断「指标是否变坏」。
不写 registry、不调厂商库、不发网络、不启停服务；回退动作由调用方复用现有
``/qwf/rollback`` 链路执行（本模块只给结论和证据摘要）。

变坏（degraded=True）的任一条件：
1. A2 交叉判断 ``trust.trusted=False``（证据不足/模拟来源 → 不许在真机留未知状态）；
2. 写后读数缺失或非数值（fail-closed：读不到就不能说「没变坏」）；
3. 关键指标低于策略最小值（r2/contrast/t1_us，来自 writeback_policy.json 的 criteria）；
4. 关键指标相对写前恶化超过 ``max_degradation_rel``（默认 20%）；
5. 显式传入的写入参数（param_before/param_after）按参数类型命中分档阈值
   （见 server/config/writeback_thresholds.json；timing.*/discriminator.* 永不回滚）。

「三种条件同时满足才回滚」（真写成功 + 判定 degraded + policy.mode=auto）的编排在
server.py 的 ``_writeback_post_write_check`` 里，本模块不碰它。

阈值表配置化：``load_thresholds_config()`` 读 server/config/writeback_thresholds.json
并叠加同目录 .local.json（本机私有，不入库）；文件缺失/损坏时回落到本文件内置的同款
默认值（不放宽阈值 = fail-closed），并在结果里标 ``threshold_source=default``。
无法归类到任何档位的参数按默认相对 20% 处理，同样标 ``threshold_source=default``。

指标名兼容 A2 的别名表（T1/readout_fidelity/fit_r2 等）。任一条件命中即返回
``degraded=True`` 并给出人可读的 reason（列全部命中项），不做「自动放行」。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from .writeback_trust import METRIC_ALIASES, _metric as _trust_metric, _number as _trust_number
DEFAULT_MAX_DEGRADATION_REL = 0.2
TRACKED_METRICS = ('r2', 'contrast', 't1_us')
DEFAULT_THRESHOLDS_CONFIG: Dict[str, Any] = {'default': {'relative': 0.2}, 'tiers': [{'name': 'frequency_flux', 'prefixes': ['fread', 'f10', 'f21', 'freq', 'flux'], 'mode': 'abs_then_rel', 'absolute': 0.5, 'relative': 0.01, 'unit': 'MHz'}, {'name': 'amplitude_pipulse', 'prefixes': ['amp', 'PiGate.amp', 'PiHalf.amp', 'ReadIn.power'], 'mode': 'relative', 'relative': 0.1}, {'name': 't1_t2', 'prefixes': ['t1', 'T1', 't2', 'T2'], 'mode': 'relative', 'relative': 0.2}, {'name': 'readout_alpha', 'prefixes': ['alpha', 'PiGate.alpha', 'PiHalf.alpha', 'readout'], 'mode': 'relative', 'relative': 0.1}], 'never_rollback': ['discriminator.'], 'report_only': ['timing.']}

def _server_dir() -> Path:
    pass

def _load_json_dict(path: Path) -> Dict[str, Any]:
    pass

def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    pass

def load_thresholds_config() -> Dict[str, Any]:
    """读 writeback_thresholds.json，叠加同目录 .local.json（本机私有，不入库）。

    文件缺失/损坏/结构异常时回落到 ``DEFAULT_THRESHOLDS_CONFIG``（与用户拍板档位表
    完全一致的同款严格值），并标 ``_config_source='default'``；有文件时填齐全缺键，
    标 ``_config_source='file'|'local'``。绝不因读不到配置就放宽阈值。
    """
    pass

def _prefixes(value: Any) -> Tuple[str, ...]:
    pass

def _match_prefix(key: str, prefixes: Iterable[str]) -> Optional[str]:
    """最长前缀优先匹配；返回命中的前缀，未命中返回 None。"""
    pass

def _classify_param(key: str, config: Mapping[str, Any]) -> Tuple[str, Optional[Mapping[str, Any]], str, bool]:
    """按 key 前缀分档 → (档位名, 档位配置, threshold_source, 是否禁止回滚)。

    never_rollback / report_only 前缀优先于所有数值档位：先挡住再谈阈值。
    """
    pass

def evaluate_parameter_thresholds(before: Optional[Mapping[str, Any]]=None, after: Optional[Mapping[str, Any]]=None, config: Optional[Mapping[str, Any]]=None) -> Dict[str, Any]:
    """按参数键前缀/类型分档判断写后参数是否变坏（纯判定，不碰硬件）。

    Args:
        before/after: 调用方在同请求里带的写前/写后参数读数（字典）。只在两边都存在
                      且为数值时比较；读不到按 fail-closed 判「缺读数」。
        config: ``load_thresholds_config()`` 的结果；None 时用内置默认表。

    Returns:
        {"degraded", "reason", "config_source", "results":[{key,tier,
         threshold_source,mode,before,after,abs_delta,rel_delta,absolute_limit,
         relative_limit,triggered_by,triggered_first,passed,report_only,
         never_rollback,detail}]}。passed=True 表示「该项不构成回滚理由」。
    """

    def _limit(name: str) -> Optional[float]:
        pass
    pass

def evaluate_post_write(metrics_before: Optional[Mapping[str, Any]]=None, metrics_after: Optional[Mapping[str, Any]]=None, thresholds: Optional[Mapping[str, Any]]=None, trust: Optional[Mapping[str, Any]]=None, max_degradation_rel: float=DEFAULT_MAX_DEGRADATION_REL, tracked_metrics: Iterable[str]=TRACKED_METRICS, param_before: Optional[Mapping[str, Any]]=None, param_after: Optional[Mapping[str, Any]]=None, thresholds_config: Optional[Mapping[str, Any]]=None) -> Dict[str, Any]:
    """写后指标是否变坏（纯判定）。

    Args:
        metrics_before: 写前指标（只读摘要，允许缺字段）。
        metrics_after: 写后轻量核验读数；None/空/非数值一律视为「读数缺失」→ 变坏。
        thresholds: 策略下限，如 {"r2_min":0.9,"contrast_min":0.7,"t1_min_us":50}；
                    键名与 writeback_policy.json 的 criteria 一致。
        trust: A2 ``evaluate_trust`` 的输出；trusted=False 或缺失 → 变坏。
        max_degradation_rel: 相对写前允许的最大恶化比例（0.20 = 最多恶化 20%）。
        tracked_metrics: 参与判定的指标名（默认 r2/contrast/t1_us）。
        param_before/param_after: 可选，写入参数的写前/写后读数（调用方同请求带入）。
                                  仅当两者均为 dict 时才启用分档阈值判定。
        thresholds_config: 可选，``load_thresholds_config()`` 的结果；None 用内置默认表。

    Returns:
        {"degraded", "reason", "checks":[{name,passed,detail}], "readings": {...},
         "thresholds": {...}, "max_degradation_rel": float, "parameter_thresholds": {...},
         "threshold_source": str, "threshold_sources": {key: source}}
         其中 checks.passed=True 表示「该项没变坏」。
    """

    def _add(name: str, ok: bool, detail: str) -> None:
        pass
    pass
