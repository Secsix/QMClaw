# -*- coding: utf-8 -*-
"""厂商测控栈按序启停 —— 把 lqcs_stack_up.py 的实测启动序列固化为服务端代码。

启动序列（等价厂商 ServerControl Start All，2026-12-06 实测通过）:
  1. LabRAD manager (bin\labrad.bat, LABRADREGISTRY=副本(file URI), --tls-required False)
  2. Ray head（必须带 --resources {"<head_ip>": N} custom resource，缺则 actor 卡 PENDING_CREATION）
  3. Device Manager actor (lqcs.servers_control.start_server.start_managers)
  4. Data Store actor (start_data_store)
  5. Uwave Server actor (start_uwave_server)

已踩坑（勿重复）:
  - ray 必须 detached 起，不能挂在服务进程树下（父进程退出 → gcs_server 被清掉）
  - 厂商代码用节点 IP 做 custom resource 标签
  - import 顺序红线: lqms(含 torch) 必须先于 ray —— 本模块只起子进程，不 import 厂商包
"""
import json
import subprocess
import time
from pathlib import Path
from typing import Any, Dict

# Windows 短命子进程不弹控制台黑框；CREATE_NO_WINDOW 与 DETACHED_PROCESS 互斥，
# 只用于 stop_ray_head / _stop_actor / stop_stack_all 里的 subprocess.run。
# 长驻 _spawn（Popen）仍走 DETACHED_PROCESS，保持不变。
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ray named actor：组件名 -> (actor 名, 启动模块)。单组件 start/stop 与状态探测共用。
ACTOR_MODULES = {
    "device_manager": ("Device Manager", "start_managers"),
    "data_store": ("Data Store", "start_data_store"),
    "uwave_server": ("Uwave Server", "start_uwave_server"),
}


class StackManager:
    def __init__(self, gw: Dict[str, Any]):
        self.gw = gw
        self.env_python = gw.get("lqcs_env_python") or ""
        self.logs_dir = Path(gw.get("stack_logs_dir") or "")
        self.scripts_dir = Path(__file__).parent / "_vendor_stack"
        if not self.env_python:
            raise RuntimeError(
                "system.json lqcs.lqcs_env_python 未配置"
                "（lqcs 环境的 python 解释器路径，形如 <conda-root>\\envs\\lqcs\\python.exe；"
                "也可由环境变量 QMCLAW_LQCS_PYTHON 给出）"
            )

    # ---------- 工具 ----------
    def _spawn(self, cmd, name, env=None):
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        out = open(self.logs_dir / f"{name}.log", "ab", buffering=0)
        err = open(self.logs_dir / f"{name}.err.log", "ab", buffering=0)
        # DETACHED: 脱离服务进程树，服务重启不影响栈（坑：job/父进程回收会清 ray gcs）
        flags = 0
        if hasattr(subprocess, "DETACHED_PROCESS"):
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        # env 必须显式传入：live registry 只读红线要求 manager 用沙箱副本，
        # 之前漏传导致 manager 悄悄用了默认 registry（能起但不是受控副本）。
        subprocess.Popen(cmd, stdout=out, stderr=err, env=env,
                         creationflags=flags, close_fds=True)

    def _wait_tcp(self, host, port, timeout_s):
        from server import tcp_open

        # timeout_s=0 用于"已在线"瞬时探测：必须先探一次再看 deadline，
        # 否则 deadline=now 时 while 体一次都不执行 → 永远误判为不在线（幂等失效）。
        deadline = time.time() + timeout_s
        while True:
            if tcp_open(host, port, timeout=1.0):
                return True
            if time.time() >= deadline:
                return False
            time.sleep(1.0)

    def _runner_script(self, module: str) -> Path:
        """生成 actor 启动脚本（等价 _run_dm/_ds/_uw.py）。"""
        self.scripts_dir.mkdir(parents=True, exist_ok=True)
        p = self.scripts_dir / f"_run_{module}.py"
        p.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(Path(self.env_python).parent)!r})\n"
            f"from lqcs.servers_control.start_server import {module} as m\n"
            "m.main()\n",
            encoding="utf-8",
        )
        return p

    # ---------- DataVault LabRAD server ----------
    def _dv_runner_script(self) -> Path:
        """生成 DataVault LabRAD server 启动脚本。

        qter.fitData / labrad.data_vault 需要一个在 manager 注册为
        "Data Vault" 的 LabRAD server；它与 ray 的 Data Store actor 是不同的
        东西（后者只服务在线采集的临时数据）。本脚本等价于之前手工起的
        _local/artifacts/_run_datavault.py，固化到服务端。
        """
        self.scripts_dir.mkdir(parents=True, exist_ok=True)
        p = self.scripts_dir / "_run_datavault.py"
        p.write_text(
            "import os\n"
            "os.environ.setdefault('MPLBACKEND', 'Agg')\n"
            "from lqcs.servers.DataVault import data_vault\n"
            "if __name__ == '__main__':\n"
            "    data_vault.main()\n",
            encoding="utf-8",
        )
        return p

    def start_data_vault(self) -> Dict[str, Any]:
        """启动 LabRAD Data Vault server（labrad manager 必须在线）。"""
        # 依赖：LabRAD manager 在线（Data Vault 要向 manager 注册）
        if not self._wait_tcp(self.gw["labrad_host"], self.gw["labrad_port"], 0):
            return {"ok": False, "msg": "LabRAD manager 未在线，请先启动 labrad_manager"}
        if self._dv_registered():
            return {"ok": True, "msg": "Data Vault 已在 manager 注册（幂等）"}
        self._spawn([self.env_python, "-u", str(self._dv_runner_script())], "data_vault")
        ok = self._wait_dv_registered(30)
        if ok:
            return {"ok": True, "msg": "Data Vault 已注册（manager.servers 含 Data Vault）"}
        tail = ""
        try:
            err = self.logs_dir / "data_vault.err.log"
            if err.exists():
                tail = " | ".join(err.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:])
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "msg": f"Data Vault 30s 内未注册（看 data_vault.err.log）{(': ' + tail) if tail else ''}"}

    def _dv_registered(self) -> bool:
        """只读：连 LabRAD manager 看 servers() 是否含 Data Vault（0.02s）。"""
        try:
            import labrad  # 延迟 import：lqcs 解释器

            # 必须用 localhost（127.0.0.1 在非交互进程里触发用户名输入 EOFError）
            cxn = labrad.connect(host="localhost", port=int(self.gw["labrad_port"]), timeout=2)
            try:
                names = [str(row[1]) for row in cxn.manager.servers()]
                return any("Data Vault" in n or "datavault" in n.lower() for n in names)
            finally:
                cxn.disconnect()
        except Exception:  # noqa: BLE001 - 探测失败按未在线处理
            return False

    def _wait_dv_registered(self, timeout_s: int) -> bool:
        deadline = time.time() + timeout_s
        while True:
            if self._dv_registered():
                return True
            if time.time() >= deadline:
                return False
            time.sleep(1.0)

    def stop_data_vault(self) -> Dict[str, Any]:
        """停 Data Vault server：按 cmdline 精确匹配 _run_datavault.py，幂等。"""
        killed = []
        try:
            import psutil  # 延迟 import：lqcs 解释器

            for p in psutil.process_iter(["pid", "cmdline"]):
                words = " ".join(p.info.get("cmdline") or [])
                if "_run_datavault.py" in words and "lqcs" in words:
                    p.kill()
                    killed.append(p.pid)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "msg": f"停止 Data Vault 失败: {e}"}
        return {"ok": True, "msg": f"Data Vault 已停止 (pid={killed})" if killed else "Data Vault 未运行"}

    # ---------- 单组件 ----------
    def start_labrad_manager(self) -> Dict[str, Any]:
        if self._wait_tcp(self.gw["labrad_host"], self.gw["labrad_port"], 0):
            return {"ok": True, "msg": "LabRAD manager 已在线"}
        import os

        # 厂商真实启动方式是 bin\labrad.bat（内部 -cp lib\* + org.labrad.manager.Manager），
        # 不能用 -jar scalabrad-0.8.4.jar（不存在，只有 core/manager 两个分体 jar）。
        pkg = Path(self.env_python).parent / "Lib" / "site-packages" / "lqcs"
        bat = pkg / "servers" / "LabRADmanager" / "bin" / "labrad.bat"
        if not bat.exists():
            return {"ok": False, "msg": f"labrad.bat 不存在: {bat}"}
        env = os.environ.copy()
        reg = self.gw.get("registry_sandbox") or ""
        if reg:
            # Java 把 LABRADREGISTRY 当 URI 解析：必须是 file:///D:/...，
            # 传 Windows 反斜杠会 URISyntaxException，传 D:/ 会 unknown scheme。
            p = str(Path(reg).resolve()).replace("\\", "/")
            if not p.startswith("file:"):
                p = "file:///" + p.lstrip("/")
            env["LABRADREGISTRY"] = p
        # 用 cmd /c 启动 bat（不能把 .bat 直接给 Popen，Windows 需要壳）。
        self._spawn(
            ["cmd", "/c", str(bat), "--port", str(self.gw["labrad_port"]),
             "--tls-required", "False"],
            "manager", env=env,
        )
        ok = self._wait_tcp(self.gw["labrad_host"], self.gw["labrad_port"], 45)
        if ok:
            return {"ok": True, "msg": "manager up"}
        # 失败时把 stderr 末尾带回来，避免只报"未起来"让人盲猜（本次根因就是
        # manager.err.log 里的 Unable to access jarfile / URISyntaxException）。
        tail = ""
        try:
            err = self.logs_dir / "manager.err.log"
            if err.exists():
                tail = " | ".join(err.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:])
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "msg": f"manager 45s 内未监听（看 manager.err.log）{(': ' + tail) if tail else ''}"}

    def start_ray_head(self) -> Dict[str, Any]:
        ip = (self.gw.get("ray_head_ip") or "").strip()
        if not ip:
            # 不内置默认内网 IP：没配置就明确报「未配置」，不带着空 IP 去起栈。
            return {"ok": False, "msg": "ray_head_ip 未配置"
                    "（设置 config/system.local.json 的 lqcs.ray_head_ip "
                    "或环境变量 QMCLAW_RAY_HEAD_IP）"}
        if self._wait_tcp(ip, self.gw["ray_port"], 0):
            return {"ok": True, "msg": "ray head 已在线"}
        res = json.dumps({ip: int(self.gw.get("ray_custom_resource", 2))})
        # python -c 包 sys.argv：避开 PowerShell 引号地狱（实测坑）
        code = (
            "import sys; from ray.scripts.scripts import main; "
            f"sys.argv = ['ray', 'start', '--head', '--port', '{self.gw['ray_port']}', "
            f"'--node-ip-address', '{ip}', '--include-dashboard', 'false', "
            f"'--disable-usage-stats', '--resources', '{res}']; main()"
        )
        self._spawn([self.env_python, "-c", code], "ray_head")
        ok = self._wait_tcp("127.0.0.1", self.gw["ray_port"], 90)
        return {"ok": ok, "msg": "ray head up" if ok else "ray head 90s 未监听"}

    def _start_actor(self, component: str) -> Dict[str, Any]:
        """派发单个 ray actor（内部方法；公开入口见 start_<component>）。"""
        _, module = ACTOR_MODULES[component]
        script = self._runner_script(module)
        self._spawn([self.env_python, "-u", str(script)], component)
        return {"ok": True, "msg": f"{component} actor 已派发（用 GET /stack 复核）"}

    # -- 单组件 start/stop：_stack_control 用 getattr(sm, f"{action}_{component}") 反射调用，
    #    因此必须提供公开方法。start_all 仍直接调 _start_actor，顺序不变。 --
    def _actor_ready(self, component: str) -> bool:
        """ray head 在线才可能起 actor；否则给出明确原因而不是盲派发。"""
        return self._wait_tcp(self.gw["ray_head_ip"], self.gw["ray_port"], 0)

    def start_device_manager(self) -> Dict[str, Any]:
        return self._start_actor_guarded("device_manager")

    def start_data_store(self) -> Dict[str, Any]:
        return self._start_actor_guarded("data_store")

    def start_uwave_server(self) -> Dict[str, Any]:
        return self._start_actor_guarded("uwave_server")

    def _start_actor_guarded(self, component: str) -> Dict[str, Any]:
        # 只用 TCP 探 ray head（廉价、不阻塞）；绝不在网关进程里 ray.init —— 
        # 网关 HTTP 是单线程，ray.init(address=auto) 会挂住整个服务（实测坑）。
        if not self._actor_ready(component):
            return {"ok": False, "msg": f"ray head 未在线（:{self.gw['ray_port']}），请先启动 ray_head"}
        return self._start_actor(component)

    def _actor_alive(self, actor_name: str) -> bool:
        """是否已在网关进程内连着 ray 且 actor 存在。

        网关进程刻意不连 ray（连接/探活都放子进程），所以这里只能知道
        "本进程已连接时" 的状态；未连接返回 False = 当作需（重新）派发。
        真正的在线判断请用 GET /stack（那里同样避免进程内 ray.init）。
        """
        try:
            import ray  # 延迟 import：仅 lqcs 解释器下有 ray

            if not ray.is_initialized():
                return False
            ray.get_actor(actor_name, namespace="main")
            return True
        except Exception:  # noqa: BLE001 - 探测失败按未在线处理（不冒泡）
            return False

    def stop_ray_head(self) -> Dict[str, Any]:
        """停 ray head 会连带所有 actor；执行 ray stop --force（幂等）。"""
        r = subprocess.run(
            [self.env_python, "-c",
             "import sys; from ray.scripts.scripts import main; "
             "sys.argv=['ray','stop','--force']; main()"],
            capture_output=True, text=True, timeout=120, creationflags=_NO_WINDOW,
        )
        return {"ok": r.returncode == 0 or "ray stop" in (r.stdout + r.stderr),
                "msg": f"ray stop rc={r.returncode}", "stdout": r.stdout[-500:], "stderr": r.stderr[-500:]}

    def stop_labrad_manager(self) -> Dict[str, Any]:
        """仅停 java manager 进程（按 cmdline 精确匹配，防误杀其它 java）。"""
        killed = []
        try:
            import psutil  # 延迟 import：lqcs 解释器

            for p in psutil.process_iter(["pid", "cmdline"]):
                words = " ".join(p.info.get("cmdline") or [])
                if "org.labrad.manager.Manager" in words:
                    p.kill()
                    killed.append(p.pid)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "msg": f"停止 manager 失败: {e}"}
        return {"ok": True, "msg": f"manager 已停止 (pid={killed})" if killed else "manager 未运行"}

    def stop_device_manager(self) -> Dict[str, Any]:
        return self._stop_actor("device_manager")

    def stop_data_store(self) -> Dict[str, Any]:
        return self._stop_actor("data_store")

    def stop_uwave_server(self) -> Dict[str, Any]:
        return self._stop_actor("uwave_server")

    def _stop_actor(self, component: str) -> Dict[str, Any]:
        """停单个 ray actor。

        必须在子进程里 ray.init —— 网关进程单线程 HTTP，进程内 ray.init 会挂死
        整个服务（实测坑）。子进程里做 get_actor + kill，stdout 里带幂等标记。
        """
        actor_name, _ = ACTOR_MODULES[component]
        code = (
            "import ray; ray.init(address='auto', namespace='main'); "
            f"a=ray.get_actor('{actor_name}', namespace='main'); ray.kill(a); "
            "print('KILLED')"
        )
        try:
            r = subprocess.run(
                [self.env_python, "-c", code],
                capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW,
            )
            out = r.stdout + r.stderr
            if "KILLED" in r.stdout:
                return {"ok": True, "msg": f"{component} actor 已停止"}
            if "ValueError" in out or "not found" in out:
                return {"ok": True, "msg": f"{component} actor 本就不在线（幂等）"}
            return {"ok": False, "msg": f"停止 {component} 失败 rc={r.returncode}: {out[-300:]}"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "msg": f"停止 {component} 超时（子进程 ray.init 挂住）"}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "msg": f"停止 {component} 失败: {type(e).__name__}: {e}"}

    def stop_stack_all(self) -> Dict[str, Any]:
        """整体停止：ray stop --force（actors 随之消失）→ 杀 java manager。"""
        msgs = []
        r = subprocess.run(
            [self.env_python, "-c",
             "import sys; from ray.scripts.scripts import main; "
             "sys.argv=['ray','stop','--force']; main()"],
            capture_output=True, text=True, timeout=120, creationflags=_NO_WINDOW,
        )
        msgs.append(f"ray stop rc={r.returncode}")
        try:
            subprocess.run(
                ["taskkill", "/F", "/FI", "WINDOWTITLE eq scalabrad*"],
                capture_output=True, timeout=30, creationflags=_NO_WINDOW,
            )
            subprocess.run(
                ["taskkill", "/F", "/IM", "java.exe"],
                capture_output=True, timeout=30, creationflags=_NO_WINDOW,
            )
            msgs.append("java manager killed")
        except Exception as e:  # noqa: BLE001
            msgs.append(f"kill java: {e}")
        return {"ok": True, "msg": "; ".join(msgs)}

    # ---------- 编排 ----------
    def start_all(self) -> Dict[str, Any]:
        steps = []
        for comp in ("labrad_manager", "data_vault", "ray_head"):
            r = getattr(self, f"start_{comp}")()
            steps.append({comp: r})
            if not r.get("ok"):
                return {"ok": False, "steps": steps,
                        "error": f"{comp} 未起来，停止后续步骤"}
        for comp in ("device_manager", "data_store", "uwave_server"):
            steps.append({comp: self._start_actor_guarded(comp)})
            time.sleep(5)
        return {"ok": True, "steps": steps}

    def stop_all(self):
        msgs = []
        # 先停 LabRAD 侧 server（Data Vault 依赖 manager），再停 ray/actors
        r = self.stop_data_vault()
        msgs.append(f"data_vault: {r.get('msg')}")
        r = self.stop_stack_all()
        msgs.append(r.get("msg", ""))
        return {"ok": True, "msg": "; ".join(msgs)}
