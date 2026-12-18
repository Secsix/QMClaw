# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/quantum_service/server.py - 测控执行服务

提供量子测控实验的执行接口：
- LabRAD 连接管理
- 实验执行
- Qubit 管理
- Session 切换
"""
import io
import json
import time
import threading
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import matplotlib
from ..base import BaseService, ServiceConfig, run_service, _safe_print, log_stats
from ..common import setup_logging, config, FallbackManager, ConnectionState
from ..common.errors import error_envelope, normalize_error
from ..common.availability import build_availability, derive_legacy_status
from ..common.offline_data_provider import OfflineDataProvider
from ..common.plotting import serialized_plot
from ..common.writeback_policy import evaluate_writeback, load_writeback_policy
from ..common.writeback_trust import evaluate_trust
from ..common.writeback_rollback import evaluate_post_write, load_thresholds_config
from .offline_simulator import ExperimentSimulator
from .backend_policy import ALL_BACKENDS, BACKEND_LQCS, BACKEND_OFFLINE, BACKEND_QISKIT, BackendPolicy, BackendState, probe_lqcs as policy_probe_lqcs, probe_offline_sim as policy_probe_offline_sim, probe_qiskit as policy_probe_qiskit

def _log(msg: str):
    """安全日志输出"""
    pass
_POINT_MARKER = 'QMCLAW_POINT'

class _PointTee:
    """Broadcast writes to a StringIO and incrementally capture QMCLAW_POINT lines.

    实验代码里的 ``print()`` 原先会被 ``StringIO`` 全部吞掉，只有整条任务结束后才
    一次性可见；逐点实时出图需要在执行过程中就能拿到点。这里把 stdout 的每次
    ``write`` 同时写到原始 ``StringIO``（保持完整 stdout 契约不变）和一个线程安全的
    点缓冲区，只识别形如 ``QMCLAW_POINT {...json...}`` 的声明行，实验不打点时
    ``points`` 永远为空，绝不用假数据填充。
    """

    def __init__(self, sink: 'io.StringIO'):
        pass

    def write(self, text: str) -> int:
        pass

    def _parse(self, chunk: str) -> None:
        pass

    def _consume_line(self, line: str) -> None:
        pass

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        pass

    def fileno(self) -> int:
        pass

    def __getattr__(self, name: str) -> Any:
        pass

    def snapshot(self) -> List[Dict[str, Any]]:
        """返回已解析完成的点副本；半行（尚无换行）不计入，避免读到半个 JSON。"""
        pass

class QuantumService(BaseService):
    """测控执行服务

    核心功能:
    - LabRAD 连接管理
    - 实验代码执行（带 busy 锁，防止并发）
    - Qubit 参数查询
    - Session 切换
    - 离线模式支持
    """

    class Mode:
        ONLINE = 'online'
        OFFLINE = 'offline'
        AUTO = 'auto'
    QISKIT_EXPERIMENT_ALIASES = {'ramsey_df': 'ramsey', 'spectroscopy_iq': 'pulsed_spec'}

    @staticmethod
    def _point_time_ms(point: Any) -> Optional[float]:
        """把点的 t 归一到毫秒；ISO8601 字符串与秒/毫秒数字都可。"""
        pass

    def __init__(self, port: int=3003):
        pass

    def _start_lane(self) -> None:
        pass

    def _is_busy(self) -> bool:
        """检查是否正在执行任务"""
        pass

    def _try_acquire_busy(self, task_id: str) -> bool:
        """尝试获取执行锁"""
        pass

    def _release_busy(self):
        """释放执行锁"""
        pass

    def before_start(self):
        """启动时初始化 - LabRAD 连接失败时进入降级模式"""
        pass

    def _do_reconnect(self) -> bool:
        """执行重连"""
        pass

    def _load_fallback_data(self):
        """加载降级数据"""
        pass

    def _load_demo_qubits(self):
        """加载 ``config/demo_qubits.json``（演示比特）。

        这不是"造假数据"的隐式行为：只有 ``/qubits`` 既拿不到真机、也拿不到
        离线数据时才会用到，且返回的 ``source`` 是 ``demo``、``note`` 里写明
        是占位值。改这个文件就能换掉演示比特，``enabled=false`` 则彻底关掉。
        """
        pass

    def _init_offline_provider(self):
        """初始化离线数据提供器和实验模拟器"""
        pass

    def _probe_lqcs_backend(self) -> BackendState:
        """真机后端探测。

        已经连上就直接判定可用 —— 不要再做一次 TCP 探测：既浪费，也可能在
        LabRAD 正忙时把一条健康的连接误判成不可用。
        """
        pass

    def _probe_offline_backend(self) -> BackendState:
        """离线回放后端探测：拿到 OfflineDataProvider 才算可用。

        走探测而不是直接读属性，是为了让"为什么不可用"能在 /backends 里
        说清楚（目录为空 / 索引没生成 / 配置里关了离线模式）。
        """
        pass

    @property
    def _is_offline_mode(self) -> bool:
        """是否**不走真机**。

        改造前这里在 AUTO 下直接调 ``_ensure_connected()``——那是一次真实连接
        尝试：没装 lqms 的机器上会连试多次、每次打一大段 traceback，而且是在
        持有 ``_mode_lock`` 时做的，连接期间所有请求排队，服务看起来像卡死。

        现在改成问策略模块："当前生效的后端是不是真机？"。探测是毫秒级快筛
        且带 TTL 缓存，所以这个属性可以放心被大量 handler 调用。
        """
        pass

    def _set_mode(self, mode: str) -> bool:
        """设置运行模式

        Args:
            mode: "online", "offline", 或 "auto"

        Returns:
            是否设置成功
        """
        pass

    def _get_mode(self) -> str:
        """获取当前运行模式"""
        pass

    def _actuation_flags(self) -> Dict[str, bool]:
        """写闸门状态（allow_execute / allow_set_params）"""
        pass

    def _data_source(self) -> str:
        """当前数据来源：labrad / offline / fallback"""
        pass

    def _connection_fields(self) -> Dict[str, Any]:
        """健康/状态接口共用的连接与闸门字段"""
        pass

    @staticmethod
    def _json_safe(obj: Any) -> Any:
        """把结果里的 numpy 类型递归转成可 JSON 序列化的原生类型。

        防御性措施：一旦结果里混进 ndarray/np.float64，base_service 的
        json.dumps 会抛 "Object of type ndarray is not JSON serializable"，
        整个响应退化成 500 —— 而错误信息还带在响应体里，排查起来很绕。
        """
        pass

    def _qiskit_params_from_code(self, name: str, params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """把 ``sq.xxx(...)`` 里的关键字参数过滤成 qiskit 侧认识的参数。

        代码里常见的 ``do_plot`` / ``plot`` 之类对模拟没有意义，直接丢掉；
        只保留该实验 spec 声明过的参数名，免得把未知键塞给运行时。
        """
        pass

    def _execute_with_qiskit(self, code: str, task_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """用 qiskit/Aer 跑 ``sq.xxx(qN)`` 形式的实验代码。

        返回 ``None`` 表示"这次不归 qiskit 管"，调用方继续走原有的离线回放：

        * 代码里解析不出 ``sq.<exp>(<qubit>)``
        * 实验名不在 qiskit 覆盖的 13 个词表里
        * qiskit 不可用 / 执行失败 / 状态不是 ``qiskit_completed``

        **刻意不用异常做控制流**：qiskit 挂了只影响它自己，服务其它部分照常
        （这是"任一后端连不上都不影响其他部分"的具体落地）。
        """
        pass

    def _execute_offline_simulation(self, code: str, task_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        离线模式模拟执行

        策略:
        0. 若策略判定当前生效后端是 qiskit —— 先用 Aer 真跑一遍（见
           ``_execute_with_qiskit``），失败/不适用再往下走历史数据回放
        1. 检查模拟器是否可用
        2. 解析实验类型和 qubit
        3. 查找匹配的离线数据
        4. 生成模拟输出
        """
        pass

    @serialized_plot
    def _generate_simulation_plot(self, result: Dict[str, Any]) -> Optional[str]:
        """生成模拟实验的绘图"""
        pass

    def _ensure_connected(self) -> bool:
        """确保 LabRAD 已连接

        离线模式或永久降级时返回 False；客户端未创建时懒创建后再连。

        **自愈**：``DEGRADED_PERMANENT`` 是"重试次数用尽"的产物。如果策略模块
        重新探测到真机可达（LabRAD 重启、网线插回、设备上电），就清除它再试一次
        —— 否则一次开机时序问题会让整个进程永久停在降级态，只能重启服务。
        """
        pass

    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理测控请求"""
        pass

    def _handle_experiments_catalog(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """/experiments/catalog：实验目录 + 本机后端可用性。"""
        pass

    def _handle_experiments_run(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """/experiments/run：按语义 kind 跑一次实验。

        请求体::

            {"kind": "t1", "qubits": ["q0"], "params": {"zpa": 0.0},
             "backend": "auto",              # auto | lqcs | qiskit | offline_sim
             "shots": 2000, "seed": 42, "doPlot": true, "reportDataset": true,
             "coupler": "c2", "task_id": "task_..."}

        写闸门照旧：真机执行仍受 ``allow_execute`` 约束（由 ``_handle_execute`` 内部判定）。
        """
        pass

    def _backend_policy_summary(self) -> Dict[str, Any]:
        """当前策略视角（谁排第一、谁生效），失败时给空壳。"""
        pass

    def _handle_health(self) -> Dict[str, Any]:
        """健康检查（HTTP 层通常已被 base_service 拦下，这里只做委托）。

        早前这里另写了一份判据，与 ``get_health`` 不一致（不认 offline_provider、
        字段集也不同）。现在只有 ``get_health`` 一份。
        """
        pass

    def _handle_qubit_assess(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态 + 指标判定（纯计算，**不碰硬件**）。

        请求：{"name": "<QUBIT_ID>", "evidence": {"freq_locked": true, "contrast": 0.765,
                                            "t1_us": 72.2, "t2_star_us": 6.58, "xeb_p": 0.9965}}
        返回：{"success": true, "name": ..., "state": {...}, "metrics": {...}}

        阈值全部来自 config/lab_criteria.json（指标唯一真源），本端点不定义新阈值。
        """
        pass

    def _evidence_store(self):
        pass

    def _drill_evidence(self, qubit: str) -> Dict[str, Any]:
        """读某个比特的有效演练证据（过期自动剔；读盘失败不让状态接口挂掉）。"""
        pass

    @staticmethod
    def _drill_summary(values: Dict[str, Any], sources: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def _merge_drill(self, qubit: str, evidence, sources, conflicts):
        """单比特：真实证据 + 演练证据（真实优先），返回 (evidence, sources, conflicts, drill)。"""
        pass

    def _merge_drill_pair(self, qubits: List[str], evidence, sources):
        """pair：先并 pair 命名空间（"q0+q1"）的演练证据，再并两个比特各自名下的。

        pair 级的证据（cphase / cz_leakage / cz_gate_fidelity 等）只有写在 pair
        命名空间下才对得上 pair 口径，所以优先取；单比特命名空间下的同名键只
        在 pair 命名空间没有该键时才补位（同 key 先到先得，标清来自哪个比特）。
        """
        pass
    EVIDENCE_META_KEYS = ('name', 'qubit', 'entries', 'evidence', 'source', 'ttl_s', 'ttl', 'note', 'run_id')

    def _handle_qubit_evidence(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """演练证据（manual evidence）的读/写。

        读（不带 entries）::

            {"name": "q0"}  →  {"success": true, "count": 3, "entries": [...]}

        写::

            {"name": "q0", "entries": {"contrast": 0.85}, "source": "manual",
             "ttl_s": 28800, "note": "演示：iqraw 换算", "run_id": "..."}

        也可以省略 entries，直接把证据键写在顶层（除 EVIDENCE_META_KEYS 外的键）。
        """
        pass

    def _handle_qubit_evidence_reset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """清空演练证据（给 name 只清该比特，否则清全表）。只影响演练通道，不碰台账。"""
        pass

    def _handle_qubit_state(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态自查：从执行台账推导证据 → 状态 → 缺什么证据（**只读，不碰硬件**）。

        请求：{"name": "<QUBIT_ID>", "limit": 200, "evidence": {"freq_locked": true}}
        返回：{"success": true, "name": ..., "state": {...}, "evidence": {...},
               "evidence_sources": {...}, "conflicts": [...], "records": {...},
               "plan": {...}}

        与 `/qubit/assess` 的分工：那个只吃调用方给的证据（纯判定），这个负责
        "证据从哪来"——读 RunRecord 台账，把真跑过的实验翻成证据，并保留每条证据的
        run_id / 数据集号 / 函数名，评审能点回原始数据。显式传入的 `evidence` 覆盖台账值。
        """
        pass

    def _scope_state_payload(self, qubit: str, scope: str, evidence: Dict[str, Any], sources: Dict[str, Any], conflicts: List[Dict[str, Any]], drill: Dict[str, Any], derived: Dict[str, Any], limit: int) -> Optional[Dict[str, Any]]:
        """非 qubit scope（pulse / tunable）的状态自查（**只读**）。

        证据链路与 `/qubit/state` 完全同源（台账 → 证据 → 演练证据合流），
        只是判定改用 scope 自己声明的 `when` 表达式（state_expr），
        返回值形状与单比特一致，前端的状态图组件可以原样复用。
        """
        pass

    def _pair_qubit_states(self, records: List[Dict[str, Any]], qubits: List[str], overrides: Any) -> List[Dict[str, Any]]:
        """逐个比特跑与 `/qubit/state` 完全相同的推导链（只读，不写盘）。

        pair 的前置判定要的是「两个比特各自到哪一态」，所以这里复用同一条链路
        （台账 → 证据 → 状态 → 结论记录），避免 pair 视图与单比特视图对同一比特
        说出两个不同的状态。
        """
        pass

    def _pair_evidence(self, records: List[Dict[str, Any]], qubits: List[str], overrides: Any):
        """pair 证据 = 台账里 CZ 类记录 + 调用方显式覆盖（覆盖优先，来源标 override）。"""
        pass

    def _pair_context(self, data: Dict[str, Any]):
        """公共请求解析：pair 名 / 比特 / 耦合器 / 台账 / 前置 / 状态结论记录。

        返回 ``(error, ctx)``：``error`` 非空时直接把它当响应返回。
        """
        pass

    def _handle_qubit_scopes(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """当前芯片启用了哪些 scope、每个 scope 的态/边与启用依据。只读、不碰硬件。

        回答的是「状态图为什么长这样」：结构表声明了哪些 scope，这台机器的能力标签
        满足哪些，被人工覆盖了哪些。前端据此只画**启用**的 scope，而不是画空图。
        """
        pass

    def _handle_qubit_pair_state_table(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """pair 状态机全表（六态 + 13 条边 + 三个 pair 判据 + 执行能力）。只读。"""
        pass

    def _handle_qubit_pair_state(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """pair 状态自查：两比特前置 + CZ 证据 → pair 状态（**只读，不碰硬件**）。

        请求：{"qubits": ["q0","q1"], "coupler": 2, "limit": 200,
               "evidence": {"pair": {"cphase": 3.14}}}
        返回：{"success": true, "scope": "pair", "pair": "q0+q1", "state": {...},
               "prerequisites": {...}, "evidence": {...}, "records": {...},
               "validity": {...}, "edges": [...], "record": {...}, "execution": {...}}
        """
        pass

    def _handle_qubit_pair_route(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """pair 路由判定：**能识别、能执行（取决于执行层是否解锁）**（设计稿 §8.5 / §13 P4）。

        请求：{"qubits": ["q0","q1"], "coupler": 2, "actions": ["cz.sweep_sq_phase"]}

        Router 仍照常判（G0 非法边 / G1 模板 / G2 参数漂移 / G3 问 LLM / G4 hold），
        之后按执行层能力分流：
          * ``execution.executable = false``（dsl_support=false）：除 reject（G0）外
            一律改判成 hold + G4 + needs_human，原判定保留在
            ``router_decision`` / ``router_branch`` 里；
          * ``execution.executable = true``：保留 Router 原判定，只补齐 execution 说明字段。
        """
        pass

    def _route_history(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """从执行台账汇总 Router 用的历史摘要（纯计算，不写盘）。

        返回：
          * ``attempts`` —— 每个厂商函数的累计尝试次数；
          * ``consecutive_failures`` —— 末尾连续失败次数；
          * ``success_streak`` —— 末尾连续成功次数（判定「近期稳定」用）；
          * ``evidence_ref`` —— 最近若干条 run_id，供评审点回原始数据。
        """
        pass

    def _template_store(self):
        pass

    def _handle_qubit_templates(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """模板库全表（**只读**）：出厂模板 + 运行期实例，带平滑后的成功率。"""
        pass

    def _handle_qubit_template_write(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """跑完一轮把「边 + 动作 + 成败」回写进模板库（**写盘**：只动模板库，不碰硬件/台账）。

        请求::

            {"edge": "unknown->freq_locked", "fn": "sq.spectroscopy",
             "success": true, "params": {"qubit": "$qubit"}, "scope": "qubit",
             "source": "loop", "run_id": "loop_xxx", "note": "..."}

        同一「边 + 动作 + 参数」永远是同一条模板（幂等）；已有模板的观测计数**不清零**，
        只是追加一次结果。连续成功攒够 ``consecutive_success_for_promote`` 次后模板
        升到 ``promoted``，Router 的 G1 才会自动命中（不必再问人挑写法）。
        """
        pass

    def _handle_qubit_template_outcome(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """记一次实测结果（**写盘**：只更新模板库，不碰硬件/台账）。

        请求：{"template_id": "T-...", "success": true, "run_id": "run-...", "limit": null}
        也可用 {"edge": "a->b", "fn": "sq.piamp"} 定位模板。
        """
        pass

    def _handle_qubit_template_refresh(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """按 RunRecord 台账批量更新成功率（§9.2：成功且有数据集才计入）。"""
        pass

    def _handle_qubit_template_retire(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """出库（status → retired，保留历史）。"""
        pass

    def _handle_qubit_template_reset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """清空运行期实例（出厂模板不受影响）。"""
        pass

    def _handle_qubit_templates_catalog(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """统一模板目录（**只读**）：workflow .qwf 序列 + Tier2 单步模板。

        GET ``/qubit/templates/catalog``，支持 ``kind/chip/qubit/scope/keyword/
        limit/offset`` 筛选。序列条目只给摘要+路径，不解析内部步骤、不触发
        lint/执行；step 条目平铺 schema v2 的 14 字段。绝不写盘。
        """
        pass

    def _template_admin(self):
        pass

    def _template_admin_error(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """把 template_admin 的错误码映射成统一错误信封（非法参数 → 400）。"""
        pass

    def _handle_qubit_template_enable(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """重新启用已 retire 的模板（幂等，POST /qubit/templates/enable）。

        请求::

            {"template_id": "T-xxx", "enabled": true}    # 或 fingerprint 代替 template_id
        """
        pass

    def _handle_qubit_template_update_scope(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """有界编辑适用范围 / 参数（POST /qubit/templates/update_scope）。

        请求::

            {"template_id": "T-xxx", "changes": {
                "applicability": {"chip": "qchip", "qubits": ["<QUBIT_ID>"], "scope": "qubit"},
                "param_defaults": {"shots": 1024},
                "param_ranges": {"shots": {"min": 100, "max": 4096}}}}
        """
        pass

    def _handle_qubit_template_delete(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """二次确认硬删除（POST /qubit/templates/delete）。

        请求::

            {"template_id": "T-xxx", "confirm": true, "expect_fingerprint": "abcd..."}
        """
        pass

    def _tier3_evidence_store(self):
        pass

    def _handle_tier3_evidence_query(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Tier3 证据账本**只读查询**：证据明细 + 指纹聚合 + 建议提醒。

        GET ``/qubit/tier3/evidence``（可 ``?fingerprint=...`` 过滤单个模板）。
        """
        pass

    def _handle_tier3_evidence_record(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """记一条「Tier3 生成的模板被使用」证据（**只写证据账本，不碰模板库**）。

        POST ``/qubit/tier3/evidence/record``::

            {"template": {...}, "success": true, "run_id": "run-...",
             "fn": "sq.piamp", "edge": "a->b", "chip": "qchip", "qubit": "<QUBIT_ID>",
             "scope": "qubit", "source": "llm"}
        """
        pass

    def _handle_tier3_suggestion_mark(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """把「建议入库 / 建议淘汰」提醒标记成已处理 / 已忽略（只改账本提醒条目）。"""
        pass

    def _handle_qubit_route(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """路由判定（设计稿 §10.3 / BACKLOG O3 · P2）：候选动作 → 唯一准入判定。

        **纯计算，不执行**：不碰硬件、不写台账、不问 LLM。判到 G3（ask_llm）时，
        由上层去调 LLM，且只能选 ``allowed_edges`` 里的动作（不变式③）。

        请求：{"name": "q0", "actions": [{"fn": "sq.spectroscopy", "intent": "..."}], "limit": 200}
        返回：{"success": true, "decision": ..., "branch": ..., "allowed_edges": [...],
               "chosen_action": {...}, "reason": ..., "gates": [...], "needs_human": ...}
        """
        pass

    def _handle_qubit_state_table(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态机全表（**只读、纯函数、不碰硬件**）。

        返回状态序列、每个状态的说明、下一步动作、每类证据由哪个实验产出，
        以及"每个状态再往前一步缺哪些证据"。前端的状态转移图直接用这份表，
        避免在前端硬编码状态机（状态机口径只在 `services/common/qubit_state.py`）。

        结构部分（合法边 A(s)、三道闸门、结构版本、每态 TTL）来自
        `config/state_machine.json`，由 `services/common/state_machine.py` 读取；
        旧字段一字不改地保留（只增不改）。
        """
        pass

    def _handle_qubit_capabilities(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """能力探测：当前安装里哪些实验函数真正可用。

        背景：本机 lqms 被 .pyd 遮蔽（sq_nodes.pyd 2026-04-21 遮蔽 sq_nodes.py 2026-09-08），
        导致 sq.spectroscopy_iq / time_rabi / iqcenter 等源码里有、运行时没有，
        且**重启服务无效**。本端点用静态 AST 比对给出清单（只读、不碰硬件）。
        """
        pass

    def _handle_qubit_probe_transition(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """探测比特跃迁频率（Qubit Port 语义操作）。

        请求：{"name": "<QUBIT_ID>", "df": 0.3, "method": "pidf", "task_id": "..."}
        默认走 sq.pidf(update=False)：不让厂商函数回写 f10/fread（避免静默副作用）。
        受 allow_execute 写闸门与硬件通道约束。
        """
        pass

    def _handle_qubit_runs(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """最近的执行审计记录（RunRecord 列表，可按条件过滤）。

        用于回答"那次实验对应哪份数据 / 有没有绕过治理"。
        过滤条件（阶段 18）：`qubit`、`status`（规范状态或生命周期值）、`source`、
        `dataset_id`、`trace_id`、`since`/`until`（epoch 秒或 ISO 串）。
        """
        pass

    def _handle_qubit_chips(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /qubit/chips — 四芯片网格拓扑（只读）。

        拓扑从 registry.sqlite 的 dirs 表推导，config/chip_topology.json 可人工
        校正覆盖。registry 不可用时降级用 ``GET /qubits`` 当前在线的那一小片，
        并在 warnings 里明确说明不是全量四片拓扑。全程不连设备、不写库。
        """
        pass

    def _handle_qubit_chips_state(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /qubit/chips/state — 本轮态区分聚合（只读）。

        window 默认 today（本机时区当日 00:00 → now），响应回带实际 since/until
        供核对。dryRun / 模拟来源的 contrast 一律剔除；判级调 evaluate_contrast。
        """
        pass

    def _handle_qubit_chips_batches(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /qubit/chips/batches — 标定批次列表（只读，B′ 口径）。

        批次由 ``server/data/workflow-runs/*.json`` **实时派生**，不落盘、不写库：
        分组键 = (workflowName, session, startedAt 邻近 ≤30min)，batch_id 取批次内
        最早 run 的 workflowId；「本轮」= startedAt 最大的批次。

        可选 ``?batch=<batch_id>``：把指定批次一并回带（``selected``），便于前端
        直接切换历史批次而不必再打一次 state。
        """
        pass

    def _handle_qubit_chips_manual(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /qubit/chips/manual — 读人工标注台账 + 审计尾 + 快照列表（只读）。

        与 ``GET /qubit/chips/state`` 的判据结论**分层**：本端点只回人工写的
        标签（status / note / updated_at / updated_by），不含任何判级字段。
        """
        pass

    def _handle_qubit_chips_manual_write(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /qubit/chips/manual/write — 人工标注增 / 改 / 删（干跑默认开）。

        契约：
        - ``dry_run`` 默认 **True**：只回「将改什么」，不落盘；
        - 真正落盘需要 ``dry_run=false`` **且** ``confirm=true``；
        - 落盘前自动快照（可回滚），每次落盘追加一条审计记录。

        **不碰** run-records / workflow-runs / lab_criteria.json / 真机写闸门。
        """
        pass

    def _handle_qubit_chips_manual_rollback(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /qubit/chips/manual/rollback — 回滚到指定快照（需 confirm=true）。

        回滚本身也会先做一次快照 + 写一条审计，保证「回滚」也可再被回滚。
        """
        pass

    def _handle_qubit_chips_manual_export(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /qubit/chips/manual/export — 导出「程序结论 + 人工标注」对照表。

        列名**分开**：``verdict``（程序判据结论，唯一决定底色）与
        ``manual_status``（人工标签）各占一列，人工标注绝不写进 verdict 列。
        统计也分两行：程序判级分布一行、人工标注分布一行。
        """
        pass

    def _handle_qubit_writer(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """单写者状态（阶段 2 第三批）。

        返回当前模式、队列深度、影子观测统计与最近 RunRecord 的治理覆盖率。
        """
        pass

    def _handle_qubit_profile(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """设备画像（阶段 3 第一批；阶段 3 后续 ② 支持自动刷新）。

        读 `config/device_profile.json`（只读文件，不连设备、不下发实验）：
        - `?name=<qubit>` 返回该比特的画像条目；
        - 不带 name 返回画像摘要（版本、session、比特列表、校验问题）；
        - `?refresh=1` 额外从 `/qubit/registry` 回填画像（只读寄存器，不改硬件），
          结果写到 data 目录快照文件，**不改 config 目录**（配置目录由人维护）。
        """
        pass

    def _refresh_device_profile(self, profile: Dict[str, Any], only: str='') -> Dict[str, Any]:
        """从 /qubit/registry 回填设备画像，写 data 目录快照（不改 config）。

        只读寄存器，不下发实验，不改硬件。
        """
        pass

    def _get_replay_store(self):
        """整个服务共用一个 ReplayStore 实例。

        必须是**同一个实例**：写侧一旦降级（目录不可写 → 临时目录），
        读侧也要跟着读那个目录；每次新建实例会让"刚录的 fixture 读不到"。
        """
        pass

    def _handle_qubit_replay(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """回放层（阶段 3 第二批 ③）：离线仿真厂商语义 + fixture 录制/回放。

        四种动作（body 的 `action` 或 `mode` 字段）：
        - `simulate`（默认）：给一段实验代码 + 可选 registry，**不连设备**推演
          "这段代码会改哪些寄存器 / 会展开成什么扫描 / 会报什么错"。
        - `record`：把一次真实执行录成 fixture（code + registry 前后快照 + 数据集号）。
        - `list`：列出已录制的 fixture。
        - `replay`：回放某个 fixture，比对仿真结果与真机当时的结果，报告厂商语义漂移。

        设计目的（docs/ARCHITECTURE_ROADMAP.md §2.6）：让 CI 也能覆盖真机链路——
        厂商函数会静默改寄存器（spectroscopy→f10/f21、s21→fread、iqraw→discriminator），
        这些语义必须能被离线断言。
        """
        pass

    def _handle_mode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理模式切换请求

        切到 online/auto 时清掉永久降级并实际尝试连接，响应带 connected 与失败原因，
        不再静默假成功。
        """
        pass

    def _get_fallback_message(self) -> str:
        """获取降级模式提示信息"""
        pass

    def _handle_connect(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """手动触发连接或重连"""
        pass

    def _handle_status(self) -> Dict[str, Any]:
        """获取连接状态"""
        pass

    def _demo_backend_active(self) -> bool:
        """当前是否靠 qiskit 模拟撑着。

        演示比特 / 演示实验词表**只在这种情况**下给。真机掉线时（online 模式连不上、
        或 auto 下真机可达但握手失败）必须如实报"没有比特"，不能拿假数据糊弄
        现场人员 —— 那比报错危险得多。
        """
        pass

    def _qubits_fallback_payload(self) -> Dict[str, Any]:
        """拿不到真机时的比特列表：离线数据 → 演示比特 → 空。

        顺序有讲究：真实离线数据永远优先于演示比特，演示比特只是最后的兜底，
        而且只在"这台机器本来就没有真机栈、当前靠 qiskit 模拟"时才用。
        """
        pass

    def _demo_experiments(self) -> List[Dict[str, Any]]:
        """从 ``config/experiment_configs.json`` 派生实验列表（演示用）。

        前端用的是硬编码的 13 个按钮，不依赖这个接口；但返回空列表会让人
        以为"没有实验可跑"，所以模拟后端生效时才用配置里的词表顶上。
        """
        pass

    def _handle_qubits(self) -> Dict[str, Any]:
        """获取量子比特列表"""
        pass

    def _handle_experiments(self) -> Dict[str, Any]:
        """获取可用实验列表"""
        pass

    def _handle_qiskit_run(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /qiskit/run — 用 qiskit/Aer 本地模拟跑一个实验。

        请求：{"experiment": "t1", "qubit": "q0", "params": {...}, "shots": 2000}
              也可传 "circuit": "<QASM2 源码>" 跑自定义线路。
        返回：与离线合成路径同构的信封（data / metrics / plotPath），
              外加 backend="qiskit"、unit_system="qiskit_normalized"、
              approximation="exact"|"model"。

        **写闸门豁免**：qiskit 是纯本地模拟，没有任何物理副作用，
        所以不受真机的 allow_execute 闸门约束 —— 见 docs/qiskit_backend.md。

        **不受 mode 影响**：online/offline/auto 三态管的是 LabRAD 真机，
        qiskit 端点不碰 LabRAD，因此不参与 mode 语义。
        """
        pass

    def _handle_qiskit_experiments(self) -> Dict[str, Any]:
        """GET /qiskit/experiments — qiskit 后端支持的实验目录。

        不需要装 qiskit 也能调（目录是静态声明），所以前端可以据此
        把入口列出来，再用 /qiskit/health 判断能不能真跑。
        """
        pass

    def _handle_qiskit_health(self) -> Dict[str, Any]:
        """GET /qiskit/health — qiskit 后端可用性 / 版本 / 执行方式。

        永远返回 200 + 结构化信息（available 真或假），
        不因为"没装 qiskit"就报错 —— 前端要靠这个字段决定置灰入口。
        """
        pass

    def _handle_demo_scenario(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /demo/scenario — 起一个演示作业（后台线程跑）。

        请求：``{"qubit": "q0", "qubits": ["q0", "q1"], "coupler": "c2",
                 "mode": "run" | "script", "stages": "all" | "single" | "cz"}``
        返回：``{"success": true, "job_id": ..., "stages": 17, ...}``
        """
        pass

    def _handle_demo_scenario_status(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /demo/scenario/status — 取演示作业进度。

        请求：``{"job_id": "demo_..."}``（缺省取最近一个作业）。
        """
        pass

    def _handle_tuneup_start(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /tuneup/start — 起一个真机全流程调控作业（后台线程串行跑）。

        请求：``{"qubit": "<QUBIT_ID>", "stages": "all"|"s21,zpa,...",
                  "dry_run": false}``
        返回：``{"success": true, "job_id": ..., "steps": 10, ...}``
        """
        pass

    def _handle_tuneup_status(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /tuneup/status — 取作业进度（缺省取最近一个）。"""
        pass

    def _handle_backends(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET/POST /backends —— 实验后端状态与运行期偏好。

        唯一配置在 ``fallback_config.json`` → ``quantum_service.backends``；
        ``mode``(online/offline/auto) 只是它的兼容别名，不再有第二套开关。

        用法：

        * 不带参数 —— 返回 report（order / active / 每个后端的可用性与原因）
        * ``prefer=qiskit`` —— 把 qiskit 提到 auto 顺序最前（演示机常用）
        * ``prefer=auto``（或空）—— 清除偏好
        * ``refresh=true`` —— 忽略 TTL 缓存，立即重新探测

        ``prefer`` 只改**进程内**顺序，不写回配置文件，重启即回到 order；
        要永久生效请改配置。``online`` / ``offline`` 是硬指定，不受 prefer 影响。
        """
        pass

    def _handle_datasets(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取数据集列表"""
        pass

    def _submit_job(self, code: str, task_id: str, timeout, wait_event: Optional[threading.Event]=None, run_record: Any=None, record_trace_id: Optional[str]=None) -> str:
        """提交执行任务，立即返回 job_id（进入单消费者通道，不立刻执行）。

        `run_record` / `record_trace_id` 非空时（异步执行）会在 enqueue **之前**
        原子挂到 job 上：worker 的 `_run_job` 靠 job["run_record"] 决定要不要
        取数据集基线并跑 `_finalize_async_job` 回填 dataset_ids。若等提交回包
        之后再补挂，worker 可能抢先读到 None → dataset_ids 永远丢失（见下方
        job 创建处注释）。同步路径不传，保持原有外层 _complete_record 语义。


        为什么是"排队"而不是"起线程 + busy 锁直接拒"：硬件通道只有一条，
        撞车时把调用方打回 `busy` 会逼上层自己重试拼顺序，谁都拼不出全局最优。
        这里统一排成 FIFO，由唯一的 worker 线程逐个执行——并发度恒为 1，
        第二个提交者拿到的是"排队中 + 位置"，而不是失败。

        调用方通过 `GET /jobs/{job_id}` 轮询；超时可
        `POST /jobs/{job_id}/abandon` 放弃（线程无法强杀，但会标记 stuck 并
        拒绝后续下发，避免真机上并发两条指令）。
        """
        pass

    def _enqueue_job(self, job_id: str) -> None:
        pass

    def _job_position(self, job_id: str) -> int:
        pass

    def _lane_worker(self) -> None:
        """唯一的执行线程：一次只跑一条实验，跑完再取下一个。"""
        pass

    def _run_job(self, job: Dict[str, Any]) -> None:
        pass

    def _registry_preflight(self, code: Any) -> str:
        """执行前校验 qobj.regs 键表与当前 session 绑定一致。

        只做**只读校验**：不一致时 reload 当前 session 的 qubit/coupler 绑定，
        把厂商库可能抛出的不透明 ``KeyError: 'f10'`` 提前变成明确日志/结果备注。
        任何探测失败都不阻断实验（返回说明字符串，不抛异常）。
        """
        pass

    def _evict_jobs(self) -> None:
        """内存回收：只保留最近 N 个 job（调用方持有 _jobs_lock）。"""
        pass

    def _handle_jobs(self, path: str, data: Dict[str, Any], method: str='GET') -> Dict[str, Any]:
        """查询 / 停止 / 放弃异步执行任务。

        - GET  /jobs             → 任务列表（不含 result 明细）
        - GET  /jobs/{id}        → 单个任务状态与结果（?since= 走逐点增量契约）
        - POST /jobs/{id}/stop   → 停止任务（经 task_queue 取消，正常停止不标记 stuck）
        - POST /jobs/{id}/abandon → 放弃任务（运行中会标记 stuck）
        """
        pass

    @staticmethod
    def _parse_since(value: Any) -> Optional[float]:
        """解析增量查询游标：ISO8601 字符串或毫秒时间戳；失败返回 None。"""
        pass

    def _job_points_since(self, job: Dict[str, Any], since: Any) -> Dict[str, Any]:
        pass

    def _stop_job(self, job: Dict[str, Any], job_id: str) -> Dict[str, Any]:
        """停止一个排队/运行中的任务：正常停止不标记 stuck（与 /abandon 区分）。"""
        pass

    def _lane_snapshot(self) -> Dict[str, Any]:
        """硬件通道观测：排队长度、当前 job、卡死标记。"""
        pass

    def _handle_execute(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """/execute 入口：包一层 RunRecord 审计（单写者原则的影子期实现）。

        现状问题（docs/ARCHITECTURE_ROADMAP.md §3 问题①/⑧）：
        直发 /execute 绕过 task_queue → 没有 manifest/票据/审计；stdout 也不打印
        数据集编号，事后对不上"那次执行"与"那份数据"。

        本包装（**不改变现有行为**，不拦截任何请求）：
        - 每次执行生成一条 RunRecord（含程序指纹、是否受治理、结果摘要）；
        - 未带 task_id 的请求标记 governed=false 并附 warning（影子审计）；
        - 响应里追加 run_id 与 warnings，供调用方追溯；
        - 审计写盘失败不影响执行结果。

        真正的"硬拦截"由 require_task 闸门控制（默认关，可热切），不在此强制。
        """
        pass

    def _complete_record(self, record: Any, result: Any, datasets_before: Any, pre_snapshot: Optional[Dict[str, Any]], code: str, trace_id: Optional[str], task_id: Optional[str]) -> Any:
        """把一次执行的结果写回 RunRecord 并落盘（同步路径与异步 job 共用）。

        覆盖：状态/错误码、数据集归属（stdout ∪ DataVault 差集）、可判定指标与
        verdict、registry 前后快照与 diff（仅 replay full）、审计落盘、回放 fixture。
        任何异常都不影响执行结果。
        """
        pass

    def _handle_async_submission(self, record: Any, result: Dict[str, Any], code: str, trace_id: Optional[str], trace_is_new: bool, task_id: Optional[str], governed_hint: bool) -> Dict[str, Any]:
        """异步提交（producer 化）：先落一条 queued 记录，跑完由 worker 补完成记录。

        返回给调用方的最小契约：`{status:"queued", job_id, run_id, trace_id, poll}`；
        真正的结果只能通过 `GET /jobs/{job_id}`（或 `GET /qubit/runs/{run_id}`）取。
        """
        pass

    def _finalize_async_job(self, job: Dict[str, Any], result: Any, datasets_before: Any, pre_snapshot: Any) -> None:
        """worker 跑完一条异步 job 后补齐 RunRecord（异常只记日志，不影响 job 结果）。

        除了落审计，还要把**完成态结果回写给 job["result"]**：默认异步之后，
        `GET /jobs/{id}` 就是调用方拿结果的唯一入口，如果它还只是 worker 的原始
        返回值（没有 run_id/dataset_ids/execute_mode），异步契约就等于没 producer 化。
        """
        pass

    def _maybe_record_replay_fixture(self, code: str, record: Any, result: Any, trace_id: Optional[str], task_id: Optional[str], registry_before: Optional[Dict[str, Any]]=None, registry_after: Optional[Dict[str, Any]]=None) -> Optional[str]:
        """按 replay_auto_record 模式自动录 fixture；返回 fixture 路径（未录返回 None）。

        任何异常都吞掉——录制是审计增强，绝不能影响真机实验的结果。
        """
        pass

    def _safe_registry_snapshot(self, qubit: str) -> Optional[Dict[str, Any]]:
        """取一个比特的 registry 快照；失败返回 None（不影响主流程）。

        注意：`_handle_qubit_registry` 返回的是 `{"name", "session_path", "registry", "source"}`
        —— **没有 "success" 键**（成功与否看有没有 "error"）。早前这里按 `payload.get("success")`
        判断，导致快照永远是 None，`full` 模式下 fixture 的 registry_before/after 全是 {}，
        值级漂移检测形同虚设。
        """
        pass

    @staticmethod
    def _extract_qubit_names(code: Any) -> List[str]:
        """从实验代码里粗略提取比特名（sq.xxx(<name>, ...) 形式）。"""
        pass

    def _probe_dataset_numbers(self) -> Optional[List[int]]:
        """列一次当前 session 的 DataVault 目录（只读，失败返回 None）。

        用于"执行前后取差集 → 本次产出了哪些数据集"（roadmap §2.3/§3 #8）。
        约束：

        - 单次 ``data_vault.dir`` 调用，毫秒级，不写设备；
        - 连接不可用 / session 不可用 / 任何异常 → 返回 ``None``（本次不记编号）；
        - 需要临时关闭时设环境变量 ``QMCLAW_DATASET_PROBE=0``。
        """
        pass

    @staticmethod
    def _extract_stdout_metrics(result: Any) -> Dict[str, Any]:
        """从 stdout 的厂商标记里捞真实数值指标，补进 RunRecord.metrics。

        背景：``vendor/OpenQWF/adapters/lqcs.py`` 的 contrast 节点会把
        ``QMCLAW_CONTRAST <ds> <p1_i> <p1_x> <contrast> <sep> <sigma> <snr> <shots>``
        打进 stdout，并在 workflow-run 的 context.r.metrics 里解析出数值；但
        quantum_service 的 RunRecord 走的是另一条路（``extract_metrics`` 只看
        result["metrics"] 与顶层数值键），导致台账里对比度永远为空，状态机证据链断裂。

        这里只解析**真实打印出来的标记数字**，不猜不补；只在调用方确认
        result 没有显式 metrics 时才用（见 ``_complete_record``），避免覆盖真实值。
        正则与 vendor 适配器保持一致（单点定义，避免漂移）。
        """
        pass

    @staticmethod
    def _extract_dataset_ids(result: Any) -> List[int]:
        """从执行结果里尽力提取数据集编号（stdout 里常见 'Dataset: 123'）。"""
        pass

    def _handle_execute_impl(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """执行实验代码

        带 busy 锁，防止并发执行。
        离线模拟不碰硬件、不受写闸门限制；在线执行受 actuation.allow_execute 约束。
        """
        pass

    def _run_exec_task(self, code: str, task_id: str, timeout, job_id: Optional[str]=None) -> Dict[str, Any]:
        """真正执行实验代码：同步路径与异步 job 的 worker 共用这一段。

        调用方必须已经拿到 busy 锁（同步路径在 `_handle_execute` 里拿，
        异步路径在 job worker 里拿）；正常结束时本方法负责释放 busy。
        `job_id` 非空时把 stdout tee 挂到该 job 上，供 `GET /jobs/{id}?since=`
        在执行过程中增量读取点。
        """

        def _execute():

            def _dump_stacks():
                pass

            def _json_safe(value) -> bool:
                pass
            pass
        pass

    def _handle_switch_session(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """切换会话"""
        pass

    def _handle_sessions(self) -> Dict[str, Any]:
        """获取会话列表"""
        pass

    def _handle_session_tree(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取会话目录树"""

        def get_dir_tree(path: List[str], depth: int=0) -> List[Dict[str, Any]]:
            """递归获取目录树"""
            pass
        pass

    def _handle_qubit_params(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取量子比特参数"""
        pass
    PARAM_KEYS: Tuple[str, ...] = ('f10', 'fread', 'fc', 'f21', 'bias_z', 'PiGate.amp', 'PiGate.length', 'PiGate.alpha', 'PiGate.zpa', 'PiHalf.amp', 'PiHalf.length', 'PiHalf.alpha', 'PiHalf.zpa', 'ReadIn.power', 'ReadIn.length', 'ReadIn.ring_power', 'ReadIn.ring_length', 'ReadIn.zpa', 'ReadOut.amp', 'ReadOut.length', 'ReadOut.window_type', 'discriminator.center0', 'discriminator.center1', 'discriminator.measure_f0', 'discriminator.measure_f1', 'discriminator.method', 'discriminator.radius0', 'discriminator.threshold')

    @staticmethod
    def _legacy_param_value(value: Any) -> Optional[float]:
        """registry 值 → `/qubit/params` 的历史形状（数值或 None）。

        老实现用 `float()` 强转：字符串（`window_type`/`method`）与列表
        （`discriminator.center0`）都变成 None。这里保持同样的可见结果，
        免得前端面板把字符串 `parseFloat` 成 NaN 再写回 registry。
        """
        pass

    @staticmethod
    def _params_from_qubit_object(qobj: Any) -> Dict[str, Any]:
        """从厂商 qubit 对象投影老键集（registry 不可用时的退路）。"""

        def get_param(obj: Any, key: str) -> Optional[float]:
            pass

        def get_nested_param(obj: Any, parent: str, child: str) -> Optional[float]:
            pass
        pass

    @staticmethod
    def _unwrap_registry_value(v: Any) -> Any:
        """registry 值 -> JSON 友好类型（numpy 标量 / 容器 / 其它转字符串）。"""
        pass

    def _registry_handle(self, qname: str):
        """拿某个 qubit 的 registry wrapper。

        `cxn.registry_wrapper` 在 labrad.client.Client 上不存在；正确入口是
        `lqms.pyle.registry_wrapper2.RegistryWrapper(cxn, session)[qubit]`
        （registry_wrapper2 是编译好的 .pyd，只能用不能改）。
        """
        pass

    def _read_registry_tree(self, qname: str) -> Any:
        """读某个 qubit 的完整 registry 树，返回 `(tree, error)`。

        **调用方必须已持有 `self._labrad_lock` 且已确认连接**（本函数不加锁，
        避免和 `_handle_qubit_params` 的锁嵌套）。单个键读失败不整体失败，
        该键记为 `<unreadable: ...>`，其余照常返回。
        """
        pass

    def _handle_qubit_registry(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读：摊平某个 qubit 的完整 registry（含 timing.* 等 /qubit/params 拿不到的键）。

        D2：以前 `reg_snapshot.py` 自己连 LabRAD，绕过了本服务的串行锁、忙/卡死判断、
        写闸门与 P3 审计链。现在统一走这个端点。
        """
        pass

    def _handle_qubit_set_params(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """设置量子比特参数"""
        pass

    def _handle_qubit_contrast(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读：计算某个比特的读出对比度（contrast）。

        只读豁免写闸门（口径同 /qubit/registry）：它只从 DataVault 读历史
        数据集 + 查 discriminator 标定值，不向真机下发任何指令。
        但仍走同一条执行通道（busy 串行 + 看门狗），避免与真机实验并发。

        口径代码不在本仓：来自上游 vendor/OpenQWF/adapters/lqcs.py 的
        build_contrast_code / annotate，本仓只做转发与判据。
        """
        pass

    def _write_qubit_params(self, qname: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """把 {key: value} 写进 qubit 寄存器；键形如 'f10' / 'PiGate.amp' / 'timing.xy'。

        先写 qubit 对象（厂商对象的正常路径），拿不到的键（timing.* / channels.* /
        correction.* 只存在于 registry）再退回 registry 写 —— 厂商实验改的就是 registry。
        """
        pass

    @staticmethod
    def _flatten_registry_tree(tree: Dict[str, Any]) -> Dict[str, Any]:
        """registry 树 -> 扁平 {key: value}（'PiGate.amp' 这种两点键）。"""
        pass

    @staticmethod
    def _values_equal(a: Any, b: Any) -> bool:
        """数值按相对误差比，列表逐元素比，其余按字符串比。"""
        pass

    def _read_dataset_parameters(self, dataset_id: int) -> Dict[str, Any]:
        """读数据集 parameters（厂商实验把整份寄存器快照写在这里）。"""
        pass

    def _handle_qubit_apply_dataset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """把数据集里记录的寄存器快照写回量子比特（实验后对齐现场 / 回滚）。

        厂商实验（s21_zpa2d / iqraw / pidf …）会静默改寄存器 —— 例如 s21 的
        auto-update 回写 fread、宽频 pidf 把 f10 写到错误频点，而数据集的
        `parameters` 里留有实验当时的完整 registry 快照（键形如 `<QUBIT_ID>.f10`）。
        本端点取出该比特前缀的键，与当前 registry 比对后**只写回有差异的键**。

        请求体：
          name      必填，比特名（如 <QUBIT_ID>）
          dataset   必填，数据集编号（如 1032）
          skip      可选，跳过的键前缀列表，默认 ["discriminator."]
                    （discriminator 中心是测量拟合产物，会被 iqraw 自动重算，
                      默认不写回；要写回就把它加进 include）
          include   可选，强制写回的键前缀列表（覆盖 skip，并且即使值相同也重写）
          dry_run   可选，true 时只 diff 不写
        """
        pass

    @staticmethod
    def _registry_bounds() -> Dict[str, float]:
        """读白名单表（server/config/registry_bounds.json 的 bounds 块）。

        返回 {寄存器键: 单次允许改动幅度}；读不到 / 解析失败时返回空 dict
        （= 什么都不许写，安全侧倒）。
        """
        pass

    @staticmethod
    def _registry_units() -> Dict[str, str]:
        """白名单键的单位说明（仅用于回显，不参与判定）。"""
        pass

    def _audit_registry_write(self, record: Dict[str, Any]) -> None:
        """写回审计落盘：server/data/registry_writes.jsonl（每行一条 JSON）。

        闸门拦截 / 白名单拒绝也要落一行 —— 记的是「谁在什么时候试了什么」。
        """
        pass
    _WRITEBACK_SEEN: Dict[str, float] = {}

    @staticmethod
    def _writeback_config() -> Dict[str, Any]:
        """读映射配置；同目录 .local.json 深合并覆盖（本机私有，不入库）。"""

        def _load(p: Path) -> Dict[str, Any]:
            pass

        def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
            pass
        pass

    def _writeback_bounds(self, cfg: Dict[str, Any]) -> Tuple[Dict[str, float], Dict[str, str]]:
        """13 键白名单 + timing/discriminator 显式边界（方案 C 新增，默认启用自动写）。"""
        pass

    def _audit_writeback(self, record: Dict[str, Any]) -> None:
        """方案 C 独立审计：server/data/registry_writeback_audit.jsonl。"""
        pass

    def _audit_writeback_candidate(self, c: Dict[str, Any], name: str, gate_via: str, ok: bool, reason: str, dry_run: bool, action: Optional[str]=None, confirm_info: Optional[Dict[str, Any]]=None) -> None:
        """候选审计公共构造：含「为什么写」+ 风险等级 + 高风险人工确认留痕。"""
        pass

    @staticmethod
    def _writeback_high_risk_confirm(data: Dict[str, Any], candidates: List[Dict[str, Any]]) -> Tuple[bool, Dict[str, Any], str]:
        """高风险人工确认解析：返回 (是否全部确认, 按 unique_key 的确认信息, 拒绝原因)。

        确认字段（须由人工显式提供）：
          confirm_high_risk  / high_risk_confirmed : true 或 key/unique_key 列表（也可 dict）
          high_risk_confirmed_by / confirm_by : 确认人（必填，审计留痕）
        """
        pass

    @staticmethod
    def _writeback_lookup(obj: Any, path: str) -> Any:
        """支持点号路径及 '<QUBIT_ID>.f10' 前缀键的取值。"""
        pass

    @staticmethod
    def _writeback_number(value: Any) -> Optional[float]:
        pass

    @classmethod
    def _writeback_quality(cls, rule_quality: Optional[Dict[str, Any]], defaults: Dict[str, Any], metrics: Dict[str, Any]) -> Dict[str, Any]:
        """质量门限：contrast≥0.7、T1≥20us、fit R²≥0.9（配置可调）。"""
        pass

    def _writeback_collect(self, data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[str], Dict[str, float], Dict[str, str], str]:
        """共用候选逻辑：指标/数据集 → 候选 → 白名单/边界/质量门限 → diff。"""

        def add_candidate(key: str, proposed: Any, source: str, run: str, seq: float, rule_quality: Optional[Dict[str, Any]], source_dataset: str) -> None:
            pass
        pass

    def _handle_qubit_registry_writeback_preview(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读扫描候选：不写、不开闸门；候选逐条审计。

        A1 分级判定：候选附加 level/allowed/reason 字段（纯判定，不改变 action/writable
        既有语义）。默认 shadow 模式只判定不写，任何字段都不代表实际写入。
        A2 交叉判断：用调用方给的 run 证据（真机来源 / 近 N 次一致性 / 物理区间 / 前后
        快照）再合成；证据缺失时 trusted=False，绝不伪造占位数据。
        """
        pass

    def _handle_qubit_registry_writeback_apply(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """复用现有白名单写回闸门写 live；独立审计 + 底层审计双留痕。"""

        def effective(c: Dict[str, Any]) -> bool:
            pass
        pass

    def _writeback_post_write_check(self, name: str, write_result: Dict[str, Any], data: Dict[str, Any], writable: List[Dict[str, Any]], trust: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """A3 编排：写后判定 → 审计补强 → 命中变坏时调现有 /qwf/rollback 链路。

        影子模式（registry_rollback_policy.json 的 mode != auto）只报告不回退。
        回退失败显式写入报告的 errors + audit 记录，绝不静默吞掉。
        """
        pass

    def _handle_writeback_records(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读查询写入/回退审计记录（按比特/时间/结果筛选，不改写闸门）。

        请求（GET query 或 POST body 均可）：
          name / qubit        可选，按比特名筛选
          since / until       可选，ISO8601 时间戳前缀比较（含边界）
          result              可选，ok|failed|all（匹配记录 ok / success / degraded 字段）
          limit               可选，默认 100，最大 1000

        返回 {success, records, count, filters}；两个 jsonl 源只读打开，缺文件视为空。
        """
        pass

    def _handle_qubit_registry_write(self, data: Dict[str, Any], _extra_bounds: Optional[Dict[str, float]]=None, _extra_units: Optional[Dict[str, str]]=None) -> Dict[str, Any]:
        """按白名单把寄存器改动**写回真机**（人控台，人兜底）。

        请求体：
          name      必填，比特名（如 <QUBIT_ID>）
          params    必填，{寄存器键: 新值}；键必须在 registry_bounds.json 的 bounds 里
          confirm   必填，必须为 true（前端二次确认后才发）
          dry_run   可选，true 时只算 diff 不写

        返回：
          {success, name, dry_run, applied:[{key,from,to}],
           rejected:[{key,reason,current,target,allowed}], errors}
        """
        pass

    def _qwf_autorevert(self):
        """惰性加载 OpenQWF 的 diff/plan 逻辑（薄壳门面，本仓不复制实现）。"""
        pass

    def _handle_qwf_snap(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """QWF 外快照：摊平某个 qubit 的完整 registry（discriminator.* 等照收，只读）。

        请求 {name[,dataset]}；返回 {success,name,registry,source}。

        - 不传 dataset：读现场 registry（走 `/qubit/registry` 同一条受锁路径，
          不绕过 LabRAD 串行锁），source="labrad"。
        - 传 dataset：从 DataVault 历史数据集的 `dataset.parameters` 反查历史快照
          （厂商实验把整份 registry 快照写在这里，键形如 `<QUBIT_ID>.f10`），去掉
          `{qname}.` 前缀后摊平。source="datavault:dataset.parameters"。
          这条分支**只读**：复用 `_read_dataset_parameters`（唯一读入口），
          前端不碰厂商库、不写 registry；供控制台「恢复运行前参数 / 应用运行后参数」
          按钮把历史快照喂给 `/qwf/rollback`。
        """
        pass

    def _handle_qwf_rollback(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """QWF 外回滚：after 快照 → diff → plan_rollback → 复用六闸端点逐节点写回。

        请求：
          name                 必填，比特名
          before               必填，前快照（flatten 后的 {key: value}；可由 /qwf/snap 获取）
          after                可选，后快照；不传则现场再拍一张
          policy               可选，策略表覆盖（默认读 config/registry_rollback_policy.json）
          metrics_before/after 可选，指标证据（新 rollback 段启用时用于判定回归）
          confirmed_keys       可选，人工已确认的高风险键
          confirm              可选，默认 true（复用六闸二次确认）
          nodes                可选，节点名列表（记录到报告里的 node 标签）

        红线：discriminator.*（派生量）永不回滚、timing.*（不可代理）只报告留现场；
        写回只走 `_handle_qubit_registry_write`（六闸 + 每行审计），不直调厂商函数。
        """

        def _hard_skipped(change: Dict[str, Any]) -> bool:
            pass
        pass

    def _backend_summary(self) -> Dict[str, Any]:
        """``/health`` 用的后端摘要：**只看缓存，不探测**。

        ``/health`` 会被网关和其它服务高频轮询，而 qiskit 探测可能要起子进程、
        lqcs 探测可能吃一次 TCP 超时。完整（含实时探测）的信息走 ``GET /backends``。
        """
        pass

    def get_health(self) -> Dict[str, Any]:
        """获取健康状态

        可用性判据只有一份：``services/common/availability.py``。
        这里只负责把本服务的现场字段喂进去，并把 ``availability`` 连同历史
        ``status`` / ``labrad_connected`` 等字段一起回给调用方（老消费者不受影响）。
        """
        pass

    def shutdown(self):
        """关闭服务"""
        pass

def _optional_int(value: Any) -> Optional[int]:
    """``None`` / 空串 / 非数字 → ``None``（不抛错，语义层参数尽量宽容）。"""
    pass

def _optional_float(value: Any) -> Optional[float]:
    pass

def main():
    """主入口"""
    pass
