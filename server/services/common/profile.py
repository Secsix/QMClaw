# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""services/common/profile.py — 设备画像 Capability Profile（阶段 3 第一批）

问题（docs/ARCHITECTURE_ROADMAP.md §2.7）：session path、比特名、`xy` DAC 通道、读出频率
现在全硬编码在各个 qwf / 脚本里，换一片芯片就得重写一遍。

画像文件：`server/config/device_profile.json`（**本机文件，不入库**；仓里只有
`server/config/device_profile.example.json` 模板，由 `checks/_gen_device_profile.py` 生成）
```json
{
  "version": "1.0.0",
  "updated_at": "2026-11-09T00:00:00Z",
  "session": ["", "<LAB_ID>", "test", "<SESSION_ID>"],
  "qubits": {
    "<QUBIT_ID>": {
      "xy_dac": "DAC_LQ 761", "z_dac": "DAC_LQ 762", "readout_adc": "ADC_LQ 760",
      "f10": 3.6219, "f21": 3.4219, "fread": 6.725531, "fc_read": 6.843,
      "bias_z": -1.0, "pi_gate_amp": 1.229, "pi_gate_alpha": -0.7878
    }
  }
}
```

本模块只做**加载 / 校验 / 合并 / 查询**，不碰设备：
- `load_profile(path=None)`：读画像（默认 `<server>/config/device_profile.json`）；
- `validate_profile(profile)`：返回问题清单（缺字段、类型不对、f10/f21 不一致等）；
- `merge_registry(profile, name, registry)`：把一次 `/qubit/registry` 的返回并进画像；
- `qubit_entry(profile, name)`、`profile_report(profile=None)`：给端口层与端点用。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
EXPECTED_FIELDS = ('xy_dac', 'z_dac', 'readout_adc', 'f10', 'f21', 'fread', 'fc_read', 'bias_z', 'pi_gate_amp', 'pi_gate_alpha')
_NUMERIC_FIELDS = ('f10', 'f21', 'fread', 'fc_read', 'bias_z', 'pi_gate_amp', 'pi_gate_alpha')
PROFILE_ENV_FIELDS = ('f10', 'f21', 'fread', 'fc', 'fc_read', 'bias_z', 'pi_gate_amp', 'pi_gate_alpha', 'read_out_amp', 'read_in_power', 'timing_xy', 'xy_dac', 'z_dac', 'readout_adc', 'readin_dac')
PROFILE_ENV_META = ('qubit', 'version', 'updated_at', 'source')
PROFILE_ENV_SOURCE = 'device_profile'

def _server_dir() -> Path:
    pass

def default_profile_path() -> Path:
    pass

def load_profile(path: Optional[str]=None) -> Dict[str, Any]:
    """读取设备画像；文件缺失或损坏时返回空画像（不抛异常）。"""
    pass

def save_profile(profile: Dict[str, Any], path: Optional[str]=None) -> str:
    """写回画像文件，返回实际写入路径。"""
    pass

def validate_profile(profile: Optional[Dict[str, Any]]=None) -> List[str]:
    """校验画像，返回问题清单（空列表 = 无问题）。"""
    pass

def merge_registry(profile: Dict[str, Any], name: str, registry: Dict[str, Any], *, overwrite: bool=False) -> Dict[str, Any]:
    """把一次 `/qubit/registry` 的返回并进画像。

    默认 `overwrite=False`：只补缺失的键，不覆盖已有值（不臆造字段）。
    `overwrite=True`：用设备当前值覆盖画像里的旧值——用于"画像自动刷新"，
    否则历史画像里的旧 f10/fread 会一直盖住设备当前状态。
    """

    def _put(field: str, value: Any) -> None:
        pass

    def _get(*keys):
        pass
    pass

def qubit_entry(profile: Optional[Dict[str, Any]], name: str) -> Dict[str, Any]:
    """取某个比特的画像条目（不存在返回空 dict）。"""
    pass

def profile_env_fields() -> List[str]:
    """`$profile.<key>` 允许出现的全部键（元信息在前，画像字段在后）。"""
    pass

def profile_env(qubit: Optional[str], profile: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """把某个比特的画像条目折成可在 DSL 里引用的扁平字典。

    返回值直接喂给执行器的 env（`$profile.f10`）；**只放真有的字段**，
    不补默认值 —— 画像缺 f10 时宁可让 `$profile.f10` 报"不在画像里"，
    也不要拿 0.0 去扫一段无意义的频率。

    画像缺失、比特不在画像里、字段不是基础类型 → 返回空 dict（绝不抛异常）。
    调用方（执行器）据此给一条 warning，流程本身仍可运行。
    """
    pass

def profile_report(profile: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """给端点用的画像摘要（含校验问题清单）。"""
    pass
