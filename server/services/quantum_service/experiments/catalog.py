# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""实验目录：kind 的唯一真源。

来源（按优先级合并）：

1. ``server/config/experiment_configs.json`` —— 实验室登记过的 14 个实验，
   带 ``function`` / ``qubits`` / ``metricsToExtract`` / ``defaultCommand``（后者是
   vendor 代码样例，**只在本服务内部使用，不外发给技能**）；
2. 上游真机词表 ``SQ_NODES``（`vendor/OpenQWF/adapters/lqcs.py`）—— 补齐没登记的
   ``pidf`` / ``spectroscopy_auto`` / ``ramsey_t2`` 等；
3. qiskit 词表（`services/quantum_service/qiskit_experiments.supported_experiments()`）
   —— 决定 ``backends.qiskit`` 真假。

每个 kind 的元数据：

* ``fn``：vendor 函数名（``sq.t1`` / ``cz.dcz``），只在本服务内部流转；
* ``params``：参数 schema（name → {type, default, required, unit, note}）；
* ``backends``：``{lqcs, qiskit, offline_sim}`` 支持矩阵；
* ``produces``：这次实验能产出哪些原始指标（``metricsToExtract``）；
* ``dataset``：是否会产生 DataVault 数据集。
"""
from __future__ import annotations
import json
import pathlib
from typing import Any, Dict, List, Optional
BACKENDS = ('lqcs', 'qiskit', 'offline_sim')
LQCS_NODES = ('iqraw', 'piamp', 'pidf', 'pulse_shape', 'pulse_shape_ramsey', 'ramsey_df', 'ramsey_t2', 's21', 's21_dis', 's21_power2d', 's21_zpa2d', 'set_pi', 'spectroscopy', 'spectroscopy_auto', 'spinecho_t2', 't1', 'test_timing_xyz', 'xeb')
QISKIT_ALIASES = {'ramsey_df': 'ramsey', 'ramsey_t2': 'ramsey', 'spectroscopy_iq': 'pulsed_spec'}
_COMMON_PARAMS: Dict[str, Dict[str, Any]] = {'do_plot': {'type': 'bool', 'default': True, 'note': '是否出图（服务内部默认不出图，避免拉 GUI）'}, 'shots': {'type': 'int', 'default': None, 'note': '采样次数，模拟后端默认 2000'}, 'seed': {'type': 'int', 'default': None, 'note': '随机种子，复现用'}}
_KIND_PARAMS: Dict[str, Dict[str, Dict[str, Any]]] = {'spectroscopy': {'freq_range': {'type': 'range', 'default': None, 'note': '[start, stop, step]，相对 f10 的偏移量（GHz）'}}, 'pulsed_spec': {'freq_range': {'type': 'range', 'default': None, 'note': '同上'}}, 't1': {'zpa': {'type': 'float', 'default': None, 'note': '零偏置点；不给会跑 zpa×时间二维慢扫描'}}, 'ramsey': {'detuning_range': {'type': 'range', 'default': None, 'note': '失谐扫描范围'}}, 'ramsey_df': {'detuning_range': {'type': 'range', 'default': None, 'note': '失谐扫描范围'}}, 'piamp': {'amp_range': {'type': 'range', 'default': None, 'note': '脉幅扫描范围'}}, 'time_rabi': {'amp_range': {'type': 'range', 'default': None, 'note': '脉幅扫描范围'}}, 'rabi': {'amp_range': {'type': 'range', 'default': None, 'note': '脉幅扫描范围'}}, 'pidf': {'df': {'type': 'float', 'default': 0.05, 'note': '失谐扫描半宽（GHz），太小会扫空'}}, 'xeb': {'depth': {'type': 'int', 'default': None, 'note': '随机化深度（层数）'}}, 'drag_calibrate': {'drag_range': {'type': 'range', 'default': None, 'note': 'DRAG 系数扫描范围'}}, 'cz.dcz': {'coupler': {'type': 'str', 'default': None, 'required': True, 'note': '耦合器名（CZ 要 2 比特 + 1 耦合器）'}}}
_DESCRIPTIONS = {'s21': '腔频扫描，读 fread（读出腔共振）', 's21_dis': '色散频移，判断比特-腔耦合', 'spectroscopy': '粗扫频，找比特共振 f10', 'pulsed_spec': '脉冲谱（spectroscopy_iq），更准的比特频率', 'iqraw': 'IQ 采集，给区分度 contrast / SNR（态区分的第一步）', 'single_shot': '单发读出，给读出保真度', 'piamp': 'π 脉冲幅度扫描（time_rabi 的 goto 版）', 'time_rabi': '时间域 Rabi，找 π 脉冲时长', 'rabi': 'Rabi 振荡', 'pidf': '功率依赖频移，contrast 卡住时先查它（改 f10 而不是硬调 piamp）', 'ramsey': 'Ramsey 干涉，给 T2* 与失谐', 'ramsey_df': 'Ramsey（detuning fit），给 T2* 与失谐', 'ramsey_t2': 'Ramsey T2', 't1': '弛豫时间 T1（不给 zpa 会跑二维慢扫描）', 'xeb': '交叉熵基准，给单比特门保真度', 'allxy': 'AllXY，快速看脉冲质量', 'drag_calibrate': 'DRAG 系数标定，给 drag_delta', 'pulse_shape': '脉冲形状诊断', 'pulse_shape_ramsey': '脉冲形状 + Ramsey', 'swap': 'iSWAP 振荡（双比特）', 'cz.dcz': 'CZ 门调谐（双比特 + 耦合器，需要上游 DSL 支持）', 'spectroscopy_auto': '自动扫频，给 zpa ↔ 比特频率曲线（变频比特）', 's21_zpa2d': 'zpa × 频率二维腔谱', 's21_power2d': '功率 × 频率二维腔谱', 'spinecho_t2': '自旋回波 T2', 'set_pi': '直接写 π 脉幅参数（写操作）', 'test_timing_xyz': '时序自检'}
_CACHE: Optional[Dict[str, Dict[str, Any]]] = None

def _load_config() -> Dict[str, Any]:
    pass

def _qiskit_kinds() -> set:
    """qiskit 后端当前支持的 experiment 名（探测失败就当空集）。"""
    pass

def _fn_kind(fn: str) -> str:
    """``sq.ramsey_df`` → ``ramsey_df``；``cz.dcz`` → ``cz.dcz``。"""
    pass

def _build() -> Dict[str, Dict[str, Any]]:
    pass

def _backends_for(fn: str, tail: str, qiskit: set) -> Dict[str, bool]:
    pass

def _catalog() -> Dict[str, Dict[str, Any]]:
    pass

def reload() -> Dict[str, Dict[str, Any]]:
    """清缓存（测试与热改配置用）。"""
    pass

def __getattr__(name: str):
    pass

def get_spec(kind: str) -> Optional[Dict[str, Any]]:
    pass

def supported_kinds(backend: Optional[str]=None) -> List[str]:
    pass

def supports(kind: str, backend: str) -> bool:
    pass

def catalog_json(backend: Optional[str]=None) -> Dict[str, Any]:
    """``GET /experiments/catalog`` 的响应体。"""
    pass
