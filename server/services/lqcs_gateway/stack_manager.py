# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""厂商测控栈按序启停 —— 把 lqcs_stack_up.py 的实测启动序列固化为服务端代码。

启动序列（等价厂商 ServerControl Start All，2026-12-06 实测通过）:
  1. LabRAD manager (bin\\labrad.bat, LABRADREGISTRY=副本(file URI), --tls-required False)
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
ACTOR_MODULES = {'device_manager': ('Device Manager', 'start_managers'), 'data_store': ('Data Store', 'start_data_store'), 'uwave_server': ('Uwave Server', 'start_uwave_server')}

class StackManager:

    def __init__(self, gw: Dict[str, Any]):
        pass

    def _spawn(self, cmd, name, env=None):
        pass

    def _wait_tcp(self, host, port, timeout_s):
        pass

    def _runner_script(self, module: str) -> Path:
        """生成 actor 启动脚本（等价 _run_dm/_ds/_uw.py）。"""
        pass

    def _dv_runner_script(self) -> Path:
        """生成 DataVault LabRAD server 启动脚本。

        qter.fitData / labrad.data_vault 需要一个在 manager 注册为
        "Data Vault" 的 LabRAD server；它与 ray 的 Data Store actor 是不同的
        东西（后者只服务在线采集的临时数据）。本脚本等价于之前手工起的
        _local/artifacts/_run_datavault.py，固化到服务端。
        """
        pass

    def start_data_vault(self) -> Dict[str, Any]:
        """启动 LabRAD Data Vault server（labrad manager 必须在线）。"""
        pass

    def _dv_registered(self) -> bool:
        """只读：连 LabRAD manager 看 servers() 是否含 Data Vault（0.02s）。"""
        pass

    def _wait_dv_registered(self, timeout_s: int) -> bool:
        pass

    def stop_data_vault(self) -> Dict[str, Any]:
        """停 Data Vault server：按 cmdline 精确匹配 _run_datavault.py，幂等。"""
        pass

    def start_labrad_manager(self) -> Dict[str, Any]:
        pass

    def start_ray_head(self) -> Dict[str, Any]:
        pass

    def _start_actor(self, component: str) -> Dict[str, Any]:
        """派发单个 ray actor（内部方法；公开入口见 start_<component>）。"""
        pass

    def _actor_ready(self, component: str) -> bool:
        """ray head 在线才可能起 actor；否则给出明确原因而不是盲派发。"""
        pass

    def start_device_manager(self) -> Dict[str, Any]:
        pass

    def start_data_store(self) -> Dict[str, Any]:
        pass

    def start_uwave_server(self) -> Dict[str, Any]:
        pass

    def _start_actor_guarded(self, component: str) -> Dict[str, Any]:
        pass

    def _actor_alive(self, actor_name: str) -> bool:
        """是否已在网关进程内连着 ray 且 actor 存在。

        网关进程刻意不连 ray（连接/探活都放子进程），所以这里只能知道
        "本进程已连接时" 的状态；未连接返回 False = 当作需（重新）派发。
        真正的在线判断请用 GET /stack（那里同样避免进程内 ray.init）。
        """
        pass

    def stop_ray_head(self) -> Dict[str, Any]:
        """停 ray head 会连带所有 actor；执行 ray stop --force（幂等）。"""
        pass

    def stop_labrad_manager(self) -> Dict[str, Any]:
        """仅停 java manager 进程（按 cmdline 精确匹配，防误杀其它 java）。"""
        pass

    def stop_device_manager(self) -> Dict[str, Any]:
        pass

    def stop_data_store(self) -> Dict[str, Any]:
        pass

    def stop_uwave_server(self) -> Dict[str, Any]:
        pass

    def _stop_actor(self, component: str) -> Dict[str, Any]:
        """停单个 ray actor。

        必须在子进程里 ray.init —— 网关进程单线程 HTTP，进程内 ray.init 会挂死
        整个服务（实测坑）。子进程里做 get_actor + kill，stdout 里带幂等标记。
        """
        pass

    def stop_stack_all(self) -> Dict[str, Any]:
        """整体停止：ray stop --force（actors 随之消失）→ 杀 java manager。"""
        pass

    def start_all(self) -> Dict[str, Any]:
        pass

    def stop_all(self):
        pass
