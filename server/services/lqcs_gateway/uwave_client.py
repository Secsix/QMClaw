# -*- coding: utf-8 -*-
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
import os
from typing import Any

import ray


class UwaveClient:
    def __init__(self, gw):
        if not ray.is_initialized():
            # ray head 是本机内网地址：优先 config/system.json（system.local.json）里的
            # lqcs.ray_head_ip，其次环境变量 QMCLAW_RAY_HEAD_IP；都没有就报「未配置」，
            # 不在代码里内置任何具体 IP。
            head = (gw.get("ray_head_ip") or os.environ.get("QMCLAW_RAY_HEAD_IP") or "").strip()
            port = gw.get("ray_port", 6479)
            if not head:
                raise RuntimeError(
                    "ray_head_ip 未配置：设置 config/system.local.json 的 lqcs.ray_head_ip "
                    "或环境变量 QMCLAW_RAY_HEAD_IP"
                )
            ray.init(address=f"{head}:{port}", namespace="main",
                     _node_ip_address=head, log_to_driver=False)
        self.actor = ray.get_actor("Uwave Server", namespace="main")

    def _dev(self, device: str) -> str:
        if not device:
            raise ValueError("device 必填（如 .201_D / .114_A / .115_A）")
        return device

    def channels(self) -> dict:
        devices = ray.get(self.actor.list_devices.remote())
        details, states = _read_all_states()
        return {"ok": True, "devices": list(devices), "states": states,
                "devices_detail": details}

    def set_freq(self, device: str, ch: int, freq_hz: float) -> dict:
        ray.get(self.actor.setFreq.remote(self._dev(device), {"ch": int(ch), "Hz": float(freq_hz)}))
        _, states = _read_all_states()
        return {"ok": True, "set": {"device": device, "ch": ch, "freq_hz": freq_hz},
                "states": states}

    def set_power(self, device: str, ch: int, power_dbm: float) -> dict:
        ray.get(self.actor.setPower.remote(self._dev(device), {"ch": int(ch), "dBm": float(power_dbm)}))
        _, states = _read_all_states()
        return {"ok": True, "set": {"device": device, "ch": ch, "power_dbm": power_dbm},
                "states": states}

    def set_output(self, device: str, ch: int, on: bool) -> dict:
        ray.get(self.actor.setOutput.remote(self._dev(device), {"ch": int(ch), "on": bool(on)}))
        _, states = _read_all_states()
        return {"ok": True, "set": {"device": device, "ch": ch, "on": bool(on)},
                "states": states}


def _device_detail(name: str, brand: str, dev_ip: str, state: Any) -> dict:
    """从厂商配置里整理单台设备明细；拿不到的字段留空字符串，绝不猜测。"""
    return {"name": str(name), "ip": str(dev_ip), "model": str(brand),
            "status": "unknown"}


def _read_all_states() -> tuple:
    """只读汇总全部 STX 设备/通道状态与逐设备明细。

    返回 ``(devices_detail, states)``：
    - devices_detail: [{name, ip, model, status}, ...]，字段值来自
      readBoardConfigFromRegister() 已解析的 brand/id，缺值留空；
    - states: {device: {ch: {freq_hz, power_dbm, output}}}，单台设备/单个通道
      查询失败不会拖垮其余设备：失败通道记为 None，供前端显示「—」。
    """
    if _STX5 is None or _STX1 is None:
        return [], {}
    try:
        import lqcs.servers.uwave_server as uwave_server
        board = uwave_server.readBoardConfigFromRegister()
    except Exception:  # noqa: BLE001 - 只读探测，失败降级为空
        return [], {}

    states: dict = {}
    details: list = []
    for name, state in board.items():
        try:
            # 厂商 State 对象把配置放在 _values 字典里，直接 getattr 只会拿到 object id。
            values = getattr(state, "_values", None)
            if not isinstance(values, dict):
                continue
            brand = str(values.get("brand", ""))
            dev_ip = str(values.get("id", ""))
            details.append(_device_detail(name, brand, dev_ip, state))
            if "synctech_five_channels" in brand:
                stx_cls, channels = _STX5, range(1, 6)
            elif "synctech_single_channel" in brand:
                stx_cls, channels = _STX1, (1,)
            else:
                continue
            stx = stx_cls(dev_ip)
            chans = {}
            for ch in channels:
                try:
                    freq, power, output = stx.status(ch) if stx_cls is _STX5 else stx.status()
                    chans[str(ch)] = {"freq_hz": float(freq), "power_dbm": float(power),
                                      "output": bool(output)}
                except Exception:  # noqa: BLE001
                    chans[str(ch)] = None
            states[str(name)] = chans
            try:
                stx.close()
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            continue
    return details, states


# 厂商驱动延迟加载：仅 lqcs 解释器下有这些模块，且只用 status()（Query-only）。
try:
    from lqcs.drivers.MF_uwave.synctech_five_channels.stx import STX as _STX5
    from lqcs.drivers.MF_uwave.synctech_single_channel.stx import STX as _STX1
except Exception:  # noqa: BLE001
    _STX5 = _STX1 = None
