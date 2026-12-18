# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Uwave Server actor 遥控 —— STX 微波源 LO 通道 freq/power/output（只读查询）。

实测通道（2026-12-06，ray namespace 'main'，actor 'Uwave Server'）:
  - 设备 3 台: .201_D / .114_A / .115_A（list_devices）
  - setFreq.remote(device_name, {'ch': ch, 'Hz': freq})，ch 1-based
  - setPower / setOutput 同型

只读状态说明（2026-12-08）：
  - 厂商 actor 的 get_states 签名是 get_states(self, cls_name, ...)，必须传 cls_name；
    实测 lqcs.servers.state 里没有任何可通过 issubclass 校验的合法 cls_name
    （类名 AttributeError / 模块名 issubclass TypeError），且零参会直接报
    "missing a required argument: 'cls_name'"。
  - actor 的 state store 为空（get/items/find_values 全部返回 {}），拿不到通道状态。
  - 因此只读路径改为：list_devices() 取设备名 + readBoardConfigFromRegister() 取 brand/id
    + 厂商驱动 status()（只发 Query 帧，绝不下发写命令）直接读 freq/power/output。
"""
from typing import Any
import ray

class UwaveClient:

    def __init__(self, gw):
        pass

    def _dev(self, device: str) -> str:
        pass

    def channels(self) -> dict:
        pass

    def set_freq(self, device: str, ch: int, freq_hz: float) -> dict:
        pass

    def set_power(self, device: str, ch: int, power_dbm: float) -> dict:
        pass

    def set_output(self, device: str, ch: int, on: bool) -> dict:
        pass

def _device_detail(name: str, brand: str, dev_ip: str, state: Any) -> dict:
    """从厂商配置里整理单台设备明细；拿不到的字段留空字符串，绝不猜测。"""
    pass

def _read_all_states() -> tuple:
    """只读汇总全部 STX 设备/通道状态与逐设备明细。

    返回 ``(devices_detail, states)``：
    - devices_detail: [{name, ip, model, status}, ...]，字段值来自
      readBoardConfigFromRegister() 已解析的 brand/id，缺值留空；
    - states: {device: {ch: {freq_hz, power_dbm, output}}}，单台设备/单个通道
      查询失败不会拖垮其余设备：失败通道记为 None，供前端显示「—」。
    """
    pass
from lqcs.drivers.MF_uwave.synctech_five_channels.stx import STX as _STX5
from lqcs.drivers.MF_uwave.synctech_single_channel.stx import STX as _STX1
_STX5 = _STX1 = None
