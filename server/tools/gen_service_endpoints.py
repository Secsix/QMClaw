# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""生成「服务端点」技能（``skills/qmclaw-service-endpoints/SKILL.md``）。

为什么自动生成
--------------
这个技能以前是手写的 430 行清单，于是它必然会过期：新增的 ``/qubit/scopes``、
``/qubit/route``、``/experiments/run``、``/fit`` 全部不在里面，读到旧清单的人会以为
「QMClaw 没有这些能力」。现在唯一真源是各微服务 ``handle_request`` 里的路由分发，
本脚本扫出来直接写进技能。

用法::

    py -3.12 server/tools/gen_service_endpoints.py            # 写文件
    py -3.12 server/tools/gen_service_endpoints.py --check     # 只比对，过期返回 1（CI 用）

扫描规则
--------
- ``services/<name>/server.py`` 里 ``handle_request`` 方法体内 ``path == "/xxx"`` /
  ``path in ("/a", "/b")`` 的字面量路径；
- 端口取 ``services/common/service_groups.py`` 的 ``SERVICE_PORTS``（唯一真源）；
- 网关前缀取 ``server/src/services/serviceProxy.ts`` 里出现的 ``/api/<section>``；
- **网关原生端点**取 ``server/src/index.ts`` 里 ``app.get("/api/...")`` 这类注册行，
  并扣掉 ``serviceProxy.ts`` 已经转发的同名路径（被代理接走的算微服务端点，
  不重复列在网关原生小节里）。
"""
from __future__ import annotations
import argparse
import ast
import pathlib
import re
import sys
from typing import Dict, List, Sequence, Tuple
GATEWAY_SECTIONS: Dict[str, str] = {'quantum': 'quantum', 'analysis': 'analysis', 'agent': 'agent', 'workflow': 'workflow', 'hermes': 'hermes', 'qca': 'qca', 'image': 'image', 'llm': 'llm', 'tasks': 'task_queue'}
SECTION_TITLES: Dict[str, str] = {'quantum': '测控（量子实验执行、比特状态机、路由、证据）', 'analysis': '分析（语义拟合、指标换算、离线复现）', 'agent': '智能体会话', 'workflow': 'QWF 工作流', 'hermes': 'Hermes 技能与记忆', 'qca': 'QCA 变体生成', 'image': '图像分类与分析', 'llm': '模型调用', 'tasks': '任务队列'}
GATEWAY_NATIVE_NOTES: Dict[str, str] = {'GET /api/quantum/criteria': '判据阈值只读透传（lab_criteria.json 原始结构，写方法 405）'}
SEMANTIC_HIGHLIGHTS: Sequence[Tuple[str, str, str]] = (('GET', '/api/quantum/experiments/catalog', '有哪些实验 kind、哪些后端支持、参数 schema'), ('POST', '/api/quantum/experiments/run', '按 kind 跑实验（lqcs / qiskit / offline_sim 三后端统一）'), ('GET', '/api/quantum/qubit/scopes', '当前芯片启用了哪几张状态转移图'), ('POST', '/api/quantum/qubit/state', '某比特/某个 scope 的当前状态、缺什么证据'), ('POST', '/api/quantum/qubit/route', '状态机路由判定（G0–G4，纯计算不执行）'), ('GET', '/api/quantum/qubit/templates', '模板库（G1/G2 的唯一开关）'), ('POST', '/api/quantum/qubit/templates/write', '把一轮的「边 + 动作 + 成败」回写模板库（连续成功攒够 → promoted → G1 自动命中）'), ('POST', '/api/analysis/fit', '按 kind 拟合数据集，产出物理量与证据'), ('GET', '/api/analysis/fit/kinds', '能拟合哪些 kind'), ('POST', '/api/analysis/metrics/convert', '运行指标 → 状态机证据键的唯一换算'), ('POST', '/api/analysis/replay/plot', '离线复现：按 dataset_id 重新拟合并出图'), ('GET', '/api/quantum/criteria', '判据阈值只读透传（原始结构，写方法一律 405）'))

def service_ports() -> Dict[str, int]:
    """读端口表（``services/common/service_groups.py`` 是唯一真源）。"""
    pass

def _handler_body(tree: ast.AST) -> ast.AST | None:
    pass

def scan_service(path: pathlib.Path) -> List[str]:
    """从一个服务的 server.py 里扫出所有字面量路径（按出现顺序去重）。"""
    pass

def gateway_prefix(section: str) -> str:
    pass

def scan_gateway_native() -> List[Tuple[str, str]]:
    """扫 ``server/src/index.ts`` 里网关自己注册的 ``/api/*`` 端点（方法, 路径）。

    注释掉的注册行（``// app.get(...)``）跳过；路径必须是字面量，避免扫出变量拼接。
    """
    pass

def scan_proxied() -> List[Tuple[str, str]]:
    """扫 ``serviceProxy.ts`` 里被转发到微服务的端点（方法, 完整网关路径）。

    代理挂在 ``app.use("/api", ...)`` 之下，所以 ``/quantum/x`` 补成 ``/api/quantum/x``。
    """
    pass

def collect_gateway_native() -> List[Tuple[str, str]]:
    """网关原生端点 = index.ts 原生注册 − serviceProxy 已经转发的同名端点。

    被代理接走的算微服务端点（代理注册在前，优先命中），不重复列在原生小节里。
    """
    pass

def collect() -> Dict[str, List[str]]:
    pass

def render(services: Dict[str, List[str]]) -> str:
    pass

def main(argv: Sequence[str] | None=None) -> int:
    pass
