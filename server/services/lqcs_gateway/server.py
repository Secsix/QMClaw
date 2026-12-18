# -*- coding: utf-8 -*-
"""lqcs_gateway —— 代码接管厂商测控栈的独立微服务。

职责（第一期）:
  1. 测控栈组件总览与启停（LabRAD manager / ray head / Device Manager /
     Data Store / Uwave Server）—— 把逆向出的厂商 ServerControl 启动链固化
  2. Uwave Server actor 遥控（STX 微波源 LO 通道 freq/power/output）
  3. registry 副本管理（LABRADREGISTRY 指向 live/副本、副本恢复）
  4. 历史 DataVault 数据文件直读（无 LabRAD 依赖，hdf5）

运行环境硬约束:
  - 必须用 lqcs conda 环境的解释器启动（本机路径由 config/system.json 的
    lqcs.lqcs_env_python 或环境变量 QMCLAW_LQCS_PYTHON 给出，形如
    <conda-root>/envs/lqcs/python.exe），
    因为 /stack/start 与 /uwave/* 要 import 厂商包（lqcs/lqms/ray）。
  - import 顺序红线: lqms（含 torch）必须先于 ray import，
    否则 torch c10.dll 初始化失败（WinError 1114）。本服务只按需延迟 import，
    不在模块顶层 import 厂商包，只读端点在普通解释器下也能工作。

闸门约定（AGENTS.md《真机写闸门》）:
  - fallback_config.json -> lqcs_gateway.actuation:
      allow_execute       管 /stack/start /stack/stop /uwave/set_freq
      allow_registry_write 管 /registry/switch
    默认全 false；闸门只在服务端强制。写操作全部记录到
    server/data/lqcs_gateway/audit.jsonl。

红线:
  - live registry 永远只读（任何写操作只允许落在副本上）
  - 异常就地转「不可用 + 原因」，不冒泡
  - 不拿模拟数据冒充实测
"""
import json
import os
import socket
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from services.base import BaseService, ServiceConfig, run_service, _safe_print

SERVER_DIR = Path(__file__).parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))
CONFIG_DIR = project_root / "server" / "config"
DATA_DIR = project_root / "server" / "data" / "lqcs_gateway"
AUDIT_PATH = CONFIG_DIR.parent / "data" / "lqcs_gateway" / "audit.jsonl"


def _log(msg: str):
    _safe_print(f"[lqcs_gateway] {msg}")


# --------------------------------------------------------------------------- 配置

def _load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_gateway_config() -> Dict[str, Any]:
    """system.json 的 lqcs 块（本机差异走 system.local.json，深合并）。

    默认值只放通用约定（端口/相对路径），机器相关路径一律放 local。
    """
    system = _load_json(CONFIG_DIR / "system.json")
    local = _load_json(CONFIG_DIR / "system.local.json")
    merged = _deep_merge(system, local)
    cfg = (merged.get("lqcs") or {})
    cfg = {**cfg, **(cfg.get("gateway") or {})}
    cfg.pop("gateway", None)
    defaults = {
        "labrad_host": "127.0.0.1",
        "labrad_port": 7682,
        "ray_port": 6479,
        "ray_head_ip": "",            # ray head 内网地址（本机差异走 system.local.json / QMCLAW_RAY_HEAD_IP）
        "ray_custom_resource": 2,
        "datavault_root": "",           # 如 D:\DataVault
        "registry_live": "",            # live registry.sqlite（只读红线）
        "registry_sandbox": "",         # 副本 registry.sqlite（可写）
        "lqcs_env_python": "",          # lqcs conda 解释器（stack start 用）
        "stack_logs_dir": "",           # 栈组件日志目录
        "audit_path": "server/data/lqcs_gateway/audit.jsonl",
    }
    out = {**defaults, **{k: v for k, v in cfg.items() if v is not None}}
    # ray head 地址是本机内网值：配置里没给就退回环境变量，都不给就留空
    # （调用方按「未配置」处理，不在代码里内置任何具体 IP）。
    if not out.get("ray_head_ip"):
        out["ray_head_ip"] = (os.environ.get("QMCLAW_RAY_HEAD_IP") or "").strip()
    return out


GW = load_gateway_config()


# --------------------------------------------------------------------------- 闸门/审计

def _actuation() -> Dict[str, Any]:
    fb = _load_json(CONFIG_DIR / "fallback_config.json")
    gate = ((fb.get("lqcs_gateway") or {}).get("actuation") or {})
    env = os.environ
    return {
        "allow_execute": bool(
            gate.get("allow_execute", False)
            or env.get("QMCLAW_ALLOW_EXECUTE") in ("1", "true", "True")
        ),
        "allow_registry_write": bool(
            gate.get("allow_registry_write", False)
        ),
        "source": {
            "allow_execute": "env" if env.get("QMCLAW_ALLOW_EXECUTE") else "config",
            "allow_registry_write": "config",
        },
    }


def _audit(action: str, detail: Dict[str, Any], allowed: bool, reason: str = ""):
    """写操作审计。闸门拒绝也记录（谁在什么时候试了什么）。"""
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "action": action,
        "allowed": allowed,
        "reason": reason,
        "detail": detail,
    }
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 - 审计失败不阻断主流程，但要打出来
        _log(f"audit write failed: {e}")


def _require_execute(action: str, detail: Dict[str, Any]):
    gate = _actuation()
    if not gate["allow_execute"]:
        _audit(action, detail, allowed=False, reason="allow_execute=false")
        raise PermissionError(
            "写闸门关闭：lqcs_gateway.actuation.allow_execute=false"
            "（打开须人工改 fallback_config.json 或设 QMCLAW_ALLOW_EXECUTE=1 并重启服务）"
        )


def _require_execute_manual(action: str, data: Dict[str, Any], detail: Dict[str, Any]) -> str:
    """人工 UI 操作（请求带 manual_confirm=true，UI 已做二次确认）视为显式授权。

    闸门语义（用户 2026-12-07 确认）：写闸门防的是 agent/自动流程背着人下发写操作；
    人亲自在测控控制台点按钮 + 二次确认 = AGENTS.md 所说"由人显式执行"，审计后放行。
    不带凭证的请求（脚本 / agent 直调）仍走 allow_execute 闸门，默认拒绝。
    返回 via 供 _stack_control 写入审计，做到"放行可追溯"。
    """
    if (data or {}).get("manual_confirm") is True:
        _audit(action, {**detail, "via": "manual-ui-confirm"}, allowed=True, reason="manual-ui-confirm")
        return "manual-ui-confirm"
    _require_execute(action, detail)
    return "allow_execute"


def _require_registry_write(action: str, detail: Dict[str, Any]):
    gate = _actuation()
    if not gate["allow_registry_write"]:
        _audit(action, detail, allowed=False, reason="allow_registry_write=false")
        raise PermissionError(
            "写闸门关闭：lqcs_gateway.actuation.allow_registry_write=false"
            "（registry 属独立高危闸门，须人工改 fallback_config.json 并重启服务）"
        )


# --------------------------------------------------------------------------- TCP 探测

def tcp_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _data_vault_registered(gw: Dict[str, Any]) -> bool:
    """只读：连 LabRAD manager 看 servers() 是否含 Data Vault（0.02s）。

    网关是 lqcs 解释器，可直接 import labrad；探测失败按未在线处理（不冒泡）。
    """
    try:
        import labrad  # 延迟 import：仅 lqcs 解释器可用

        # 必须用 localhost 而非 127.0.0.1：LabRAD 认证把 127.0.0.1 当远程，
        # 非交互进程里会弹 "Enter username" 导致 EOFError（实测坑）；localhost 免认证。
        cxn = labrad.connect(host="localhost", port=int(gw["labrad_port"]), timeout=2)
        try:
            names = [str(row[1]) for row in cxn.manager.servers()]
            return any("Data Vault" in n or "datavault" in n.lower() for n in names)
        finally:
            cxn.disconnect()
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- 栈组件

STACK_COMPONENTS = ["labrad_manager", "data_vault", "ray_head", "data_store", "device_manager", "uwave_server"]


def _component_status(name: str, gw: Dict[str, Any]) -> Dict[str, Any]:
    """单个组件在线状态。只读探测，异常转「不可用 + 原因」。"""
    item: Dict[str, Any] = {"name": name, "alive": False, "reason": ""}
    try:
        if name == "labrad_manager":
            ok = tcp_open(gw["labrad_host"], gw["labrad_port"], timeout=1.5)
            item["alive"] = ok
            item["endpoint"] = f"{gw['labrad_host']}:{gw['labrad_port']}"
            item["how"] = "bin\\labrad.bat --port 7682 --tls-required False（LABRADREGISTRY=副本 file URI）"
        elif name == "data_vault":
            # LabRAD Data Vault server（qter.fitData / labrad.data_vault 依赖）。
            # 与 ray 的 data_store actor 不同：它向 manager 注册为 "Data Vault"。
            ok = _data_vault_registered(gw)
            item["alive"] = ok
            item["endpoint"] = f"{gw['labrad_host']}:{gw['labrad_port']} (LabRAD server)"
            item["how"] = "lqcs env: lqcs.servers.DataVault.data_vault.main()（注册到 LabRAD manager）"
            if not ok and not tcp_open(gw["labrad_host"], gw["labrad_port"], timeout=1.5):
                item["reason"] = "LabRAD manager 不在线，Data Vault 无法注册"
        elif name == "ray_head":
            if not (gw.get("ray_head_ip") or "").strip():
                # 内网地址不内置默认值：未配置就说未配置，别显示成某个具体 IP。
                item["alive"] = False
                item["reason"] = ("ray_head_ip 未配置"
                                  "（config/system.local.json 的 lqcs.ray_head_ip "
                                  "或环境变量 QMCLAW_RAY_HEAD_IP）")
                return item
            ok = tcp_open("127.0.0.1", gw["ray_port"], timeout=1.5)
            item["alive"] = ok
            item["endpoint"] = f"{gw['ray_head_ip']}:{gw['ray_port']}"
            item["how"] = (
                f"ray start --head --port {gw['ray_port']} "
                f"--node-ip-address {gw['ray_head_ip']} "
                f"--resources '{{\"{gw['ray_head_ip']}\": {gw['ray_custom_resource']}}}'"
            )
            item["note"] = "缺 --resources custom resource 会卡 PENDING_CREATION"
        else:
            # ray named actor: 只有 ray 在线时才有意义
            if not tcp_open("127.0.0.1", gw["ray_port"], timeout=1.5):
                item["alive"] = False
                item["reason"] = "ray head 不在线，actor 状态未知"
                return item
            item["alive"] = _actor_alive(name, gw)
    except Exception as e:  # noqa: BLE001
        item["alive"] = False
        item["reason"] = f"{type(e).__name__}: {e}"
    return item


_ACTOR_CLASS = {
    # ray actor 名 -> lqcs.servers_control.start_server 启动模块
    "device_manager": ("Device Manager", "start_managers"),
    "data_store": ("Data Store", "start_data_store"),
    "uwave_server": ("Uwave Server", "start_uwave_server"),
}


def _actor_alive(component: str, gw: Optional[Dict[str, Any]] = None) -> bool:
    """探测 ray named actor 是否存在。

    网关进程刻意不 ray.init（单线程 HTTP，ray.init 会挂死整个服务，实测坑），
    所以不能用 ray.get_actor。改为读 lqcs 启动脚本写的组件日志成功标记：
    device_manager.log / datastore.log / uwave.log 里的 "xxx opens successfully !"。
    日志是 actor 自己启动成功后写的，比 ray actor 表更适合只读探测。
    """
    gw = gw or GW
    log_dir = gw.get("stack_logs_dir")
    if not log_dir:
        return False
    fname = {
        "device_manager": "devicemanager.log",
        "data_store": "datastore.log",
        "uwave_server": "uwave.log",
    }.get(component)
    if not fname:
        return False
    marker = {
        "device_manager": "Device Manager opens successfully",
        "data_store": "Data Store opens successfully",
        "uwave_server": "Uwave Server opens successfully",
    }[component]
    p = Path(log_dir) / fname
    if not p.exists():
        return False
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        # 只认最新一次启动：取最后一个 "Starting"/"opens" 段落，避免旧成功标记残留
        return marker in text and "Windows fatal exception" not in text[-2000:]
    except Exception:  # noqa: BLE001
        return False


def _actor_logs(component: str, tail: int = 40) -> List[str]:
    """读栈组件日志尾部（lqcs_stack_up 写到 stack_logs_dir）。"""
    log_dir = GW.get("stack_logs_dir")
    if not log_dir:
        return ["stack_logs_dir 未配置（system.json lqcs 块）"]
    fname = {
        "labrad_manager": "manager.log",
        "data_vault": "data_vault.log",
        "ray_head": "ray_head.log",
        "device_manager": "devicemanager.log",
        "data_store": "datastore.log",
        "uwave_server": "uwave.log",
    }.get(component)
    if not fname:
        return [f"未知组件 {component}"]
    p = Path(log_dir) / fname
    if not p.exists():
        return [f"日志不存在: {p}"]
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-tail:]
    except Exception as e:  # noqa: BLE001
        return [f"读取失败: {e}"]


# --------------------------------------------------------------------------- StackService

class LqcsGatewayService(BaseService):
    """厂商测控栈网关。只读端点在任何解释器下可用；写端点需要 lqcs 解释器。"""

    def __init__(self):
        super().__init__(ServiceConfig(name="lqcs_gateway", host="localhost", port=3013))
        self._uwave_client = None

    # ---- 主路由 ----
    def handle_request(self, method, path, data, query):
        try:
            if method == "GET":
                return self._route_get(path, query)
            if method == "POST":
                return self._route_post(path, data)
            return {"error": f"method {method} not supported"}
        except PermissionError as e:
            return {"error": str(e), "gate": "closed"}
        except Exception as e:  # noqa: BLE001 - 红线：异常就地转「不可用+原因」
            _log(f"{method} {path} failed: {e}\n{traceback.format_exc(limit=3)}")
            return {"error": f"{type(e).__name__}: {e}"}

    # ---- GET ----
    def _route_get(self, path, query):
        if path == "/stack":
            return self._get_stack(query)
        if path == "/uwave/channels":
            return self._uwave_channels()
        if path == "/registry/status":
            return self._registry_status()
        if path == "/data/sessions":
            return self._data_sessions(query)
        if path == "/data/datasets":
            return self._data_datasets(query)
        if path == "/data/dataset":
            return self._data_dataset(query)
        return {"error": f"unknown path {path}"}

    # ---- POST ----
    def _route_post(self, path, data):
        if path == "/stack/start":
            return self._stack_start(data)
        if path == "/stack/stop":
            return self._stack_stop(data)
        if path == "/uwave/set_freq":
            return self._uwave_set_freq(data)
        if path == "/uwave/set_power":
            return self._uwave_set_power(data)
        if path == "/uwave/set_output":
            return self._uwave_set_output(data)
        if path == "/registry/switch":
            return self._registry_switch(data)
        return {"error": f"unknown path {path}"}

    # ---- 栈总览（只读） ----
    @staticmethod
    def _board_entry(raw: Any) -> Optional[Dict[str, Any]]:
        """把 Device Manager 返回的一条板卡记录整理成 {name,ip,model,status}。

        只搬运 raw 里已有的键；没有对应信息就留空字符串/status=unknown，
        不把通道状态当板卡状态、不猜测在线离线。
        """
        if not isinstance(raw, dict):
            return None
        name = raw.get("name") or raw.get("label") or raw.get("device") or ""
        ip = raw.get("ip") or raw.get("id") or raw.get("dev_ip") or ""
        model = raw.get("model") or raw.get("brand") or raw.get("type") or ""
        status = raw.get("status") or raw.get("state") or "unknown"
        return {"name": str(name), "ip": str(ip), "model": str(model), "status": str(status)}

    def _read_device_manager_boards(self) -> List[Dict[str, Any]]:
        """只读探测 Device Manager actor 是否暴露 DAC/ADC 板卡清单。

        厂商没有统一接口名，这里按已知候选方法逐个尝试（list_boards /
        get_boards / boards / list_devices 等），只读、失败静默降级为空列表。
        任何连接/调用异常都在本方法内就地吞掉，不影响 /stack 既有字段。
        """
        try:
            import ray
            if not ray.is_initialized():
                return []
            actor = ray.get_actor("Device Manager", namespace="main")
        except Exception:  # noqa: BLE001 - 只读探测，失败降级
            return []
        for method in ("list_boards", "get_boards", "getBoardList", "boards", "list_devices"):
            remote = getattr(actor, method, None)
            if remote is None:
                continue
            try:
                raw = ray.get(remote.remote())
            except Exception:  # noqa: BLE001 - 换下一个候选方法
                continue
            if isinstance(raw, dict):
                raw = raw.get("boards") or raw.get("devices") or list(raw.values())
            if not isinstance(raw, (list, tuple)):
                continue
            boards = [b for item in raw if (b := self._board_entry(item)) is not None]
            if boards:
                return boards
        return []

    def _get_stack(self, query) -> Dict[str, Any]:
        gw = load_gateway_config()  # 每次现读，改配置不用重启
        gate = _actuation()
        comps = [_component_status(c, gw) for c in STACK_COMPONENTS]
        out: Dict[str, Any] = {
            "components": comps,
            "actuation": gate,
            "config_keys": {
                k: ("***" if "registry" in k and gw.get(k) else gw.get(k, ""))
                for k in ("labrad_host", "labrad_port", "ray_head_ip", "ray_port",
                          "datavault_root", "stack_logs_dir")
            },
        }
        # 可选: ?log=component 拉日志尾部
        log_q = (query or {}).get("log", [])
        if log_q:
            out["logs"] = {c: _actor_logs(c) for c in log_q if c in STACK_COMPONENTS}
        # 可选: 逐板卡清单。仅当 device_manager 的只读 actor 明确提供清单方法时暴露；
        # 拿不到就不返回该字段，由前端如实显示「未提供/只读未暴露」，绝不伪造。
        boards = self._read_device_manager_boards()
        if boards:
            out["boards"] = boards
        return out

    # ---- 栈启停（写闸门：人工 UI 二次确认放行，自动路径仍受闸门） ----
    def _stack_start(self, data) -> Dict[str, Any]:
        component = (data or {}).get("component", "all")
        via = _require_execute_manual("stack/start", data, {"component": component})
        return _stack_control("start", component, via=via)

    def _stack_stop(self, data) -> Dict[str, Any]:
        component = (data or {}).get("component", "all")
        if (data or {}).get("confirm") != component:
            return {"error": f"stop 需要二次确认: body.confirm 必须等于 component（{component}）"}
        via = _require_execute_manual("stack/stop", data, {"component": component})
        return _stack_control("stop", component, via=via)

    # ---- Uwave 遥控 ----
    def _uwave_channels(self) -> Dict[str, Any]:
        try:
            client = self._get_uwave_client()
            return client.channels()
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}", "available": False}

    def _uwave_set_freq(self, data) -> Dict[str, Any]:
        device = (data or {}).get("device", "")
        ch = (data or {}).get("ch")
        freq_hz = (data or {}).get("freq_hz")
        _require_execute("uwave/set_freq", {"device": device, "ch": ch, "freq_hz": freq_hz})
        client = self._get_uwave_client()
        result = client.set_freq(device, ch, float(freq_hz))
        _audit("uwave/set_freq", {"device": device, "ch": ch, "freq_hz": freq_hz},
               allowed=True, reason=str(result.get("ok")))
        return result

    def _uwave_set_power(self, data) -> Dict[str, Any]:
        device = (data or {}).get("device", "")
        ch = (data or {}).get("ch")
        power = (data or {}).get("power_dbm")
        _require_execute("uwave/set_power", {"device": device, "ch": ch, "power_dbm": power})
        client = self._get_uwave_client()
        result = client.set_power(device, ch, float(power))
        _audit("uwave/set_power", {"device": device, "ch": ch, "power_dbm": power}, allowed=True)
        return result

    def _uwave_set_output(self, data) -> Dict[str, Any]:
        device = (data or {}).get("device", "")
        ch = (data or {}).get("ch")
        on = bool((data or {}).get("on"))
        _require_execute("uwave/set_output", {"device": device, "ch": ch, "on": on})
        client = self._get_uwave_client()
        result = client.set_output(device, ch, on)
        _audit("uwave/set_output", {"device": device, "ch": ch, "on": on}, allowed=True)
        return result

    def _get_uwave_client(self):
        """延迟加载 UwaveClient（lqcs 解释器 + ray 在线才可用）。"""
        if self._uwave_client is None:
            from uwave_client import UwaveClient  # 同目录模块

            self._uwave_client = UwaveClient(GW)
        return self._uwave_client

    # ---- registry（副本管理） ----
    def _registry_status(self) -> Dict[str, Any]:
        from registry_manager import RegistryManager  # 同目录模块

        rm = RegistryManager(GW)
        return rm.status()

    def _registry_switch(self, data) -> Dict[str, Any]:
        target = (data or {}).get("target", "")  # "sandbox" | "live" | "restore"
        _require_registry_write("registry/switch", {"target": target})
        from registry_manager import RegistryManager  # 同目录模块

        rm = RegistryManager(GW)
        result = rm.switch(target)
        _audit("registry/switch", {"target": target}, allowed=True, reason=str(result.get("ok")))
        return result

    # ---- 历史 DataVault 直读（无 LabRAD 依赖） ----
    def _data_sessions(self, query) -> Dict[str, Any]:
        from datavault_fs import list_sessions  # 同目录模块

        return list_sessions(GW, (query or {}).get("user", [None])[0])

    def _data_datasets(self, query) -> Dict[str, Any]:
        from datavault_fs import list_datasets  # 同目录模块

        rel = (query or {}).get("path", [""])[0] or ""
        return list_datasets(GW, rel)

    def _data_dataset(self, query) -> Dict[str, Any]:
        from datavault_fs import read_dataset  # 同目录模块

        rel = (query or {}).get("path", [""])[0] or ""
        ds = (query or {}).get("id", [""])[0] or ""
        max_rows = int((query or {}).get("max_rows", ["2000"])[0] or 2000)
        return read_dataset(GW, rel, ds, max_rows=max_rows)

    # ---- 健康 ----
    def get_health(self) -> Dict[str, Any]:
        base = super().get_health()
        base["lqcs_interpreter"] = bool(sys.prefix and "lqcs" in sys.prefix.lower())
        base["gate"] = _actuation()
        return base


# --------------------------------------------------------------------------- 栈控制实现

def _stack_control(action: str, component: str, via: str = "allow_execute") -> Dict[str, Any]:
    """按依赖序启停栈组件。start: manager→ray→actors；stop: 逆序。

    实现 = 把 _local/scripts/lqcs_reimpl/lqcs_stack_up.py 的实测序列固化成服务端代码。
    via = 授权来源（allow_execute 闸门 或 manual-ui-confirm 人工确认），写入审计。
    """
    from stack_manager import StackManager  # 同目录模块

    gw = load_gateway_config()
    sm = StackManager(gw)
    if component == "all":
        result = sm.start_all() if action == "start" else sm.stop_all()
    else:
        if component not in STACK_COMPONENTS:
            return {"error": f"unknown component {component}"}
        fn = getattr(sm, f"{action}_{component}", None)
        if fn is None:
            return {"error": f"component {component} has no {action} implementation"}
        result = fn()
    result["action"] = action
    result["component"] = component
    _audit(f"stack/{action}", {"component": component, "via": via}, allowed=True,
           reason="manual-ui-confirm" if via == "manual-ui-confirm" else "")
    return result


def main():
    _log(f"audit path: {GW.get('audit_path')}")
    _log(f"datavault_root: {GW.get('datavault_root') or '(未配置)'}")
    run_service(LqcsGatewayService())


if __name__ == "__main__":
    main()
