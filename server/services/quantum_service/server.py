"""
services/quantum_service/server.py - 测控执行服务

提供量子测控实验的执行接口：
- LabRAD 连接管理
- 实验执行
- Qubit 管理
- Session 切换
"""

import json
import time
import threading
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 必须在任何 pyplot / lqms 导入之前固定非交互后端。
# 本机 matplotlib 默认后端是 qtagg；在线执行路径里实验函数带 do_plot=True 时，
# 会在工作线程里拉起 Qt GUI，把整个服务卡死（进程仍 LISTENING，但 accept 不再响应）。
# 2026-11-03 q2ld3 iqraw 实测：do_plot=False 只要 3.2 s，do_plot=True 请求 400 s 未返回。
import matplotlib

matplotlib.use("Agg", force=True)

from ..base import BaseService, ServiceConfig, run_service, _safe_print, log_stats
from ..common import setup_logging, config, FallbackManager, ConnectionState
from ..common.errors import error_envelope, normalize_error
from ..common.availability import build_availability, derive_legacy_status
from ..common.offline_data_provider import OfflineDataProvider
from ..common.plotting import serialized_plot
from .offline_simulator import ExperimentSimulator
from .backend_policy import (
    ALL_BACKENDS,
    BACKEND_LQCS,
    BACKEND_OFFLINE,
    BACKEND_QISKIT,
    BackendPolicy,
    BackendState,
    probe_lqcs as policy_probe_lqcs,
    probe_offline_sim as policy_probe_offline_sim,
    probe_qiskit as policy_probe_qiskit,
)


def _log(msg: str):
    """安全日志输出"""
    _safe_print(f"[quantum_service] {msg}")


class QuantumService(BaseService):
    """测控执行服务

    核心功能:
    - LabRAD 连接管理
    - 实验代码执行（带 busy 锁，防止并发）
    - Qubit 参数查询
    - Session 切换
    - 离线模式支持
    """

    # 运行模式枚举
    class Mode:
        ONLINE = "online"      # 强制使用 LabRAD
        OFFLINE = "offline"    # 强制使用离线数据
        AUTO = "auto"          # 自动切换（LabRAD断开时自动离线）

    #: ``sq.xxx()`` 解析出的实验名 → qiskit 实验目录里的名字。
    #: 多数同名；少数是历史命名差异（离线侧把 ramsey 归一成 ramsey_df）。
    QISKIT_EXPERIMENT_ALIASES = {
        "ramsey_df": "ramsey",
        "spectroscopy_iq": "pulsed_spec",
    }

    def __init__(self, port: int = 3003):
        cfg = ServiceConfig(
            name="quantum_service",
            host="localhost",
            port=port,
        )
        super().__init__(cfg)

        # LabRAD 客户端
        self._labrad: Optional[Any] = None
        self._labrad_lock = threading.Lock()

        # 执行锁（防止并发执行实验）
        self._busy = threading.Event()
        self._busy_lock = threading.Lock()
        self._current_task_id: Optional[str] = None

        # 执行超时后标记卡死：守护线程可能仍在真机上跑，必须拒绝后续写操作
        self._exec_stuck: Optional[str] = None

        # 单写者内核（阶段 2 第三批）：唯一 worker 线程消费所有硬件操作。
        # 默认 shadow 模式——只观测，不改变现有执行路径（不打断用户正在跑的真机实验）。
        from services.quantum_service.writer import SingleWriter

        self._writer = SingleWriter()
        self._writer.start()

        # 执行中的任务
        self._running_tasks: Dict[str, Dict[str, Any]] = {}

        # 初始化状态
        self._init_started = False

        # 降级模式管理
        config_path = Path(__file__).parent.parent.parent / "config" / "fallback_config.json"
        fb_config = FallbackManager.load_fallback_config(config_path).get("quantum_service", {})
        self._fallback = FallbackManager(
            service_name="quantum_service",
            config_path=config_path,
            fallback_data_path=fb_config.get("fallback_data_path", "data/fallback/quantum"),
            max_retry_attempts=fb_config.get("retry", {}).get("max_attempts", 5),
            base_retry_delay=fb_config.get("retry", {}).get("base_delay", 2),
            max_retry_delay=fb_config.get("retry", {}).get("max_delay", 30),
        )

        # 降级模式下的缓存数据
        self._fallback_qubits: List[Dict[str, Any]] = []
        self._fallback_experiments: List[Dict[str, Any]] = []

        # 演示比特（config/demo_qubits.json）：既没有真机也没有离线数据时兜底，
        # 否则 /qubits 返回空列表会让前端的比特下拉框空掉、所有实验按钮置灰。
        self._demo_qubits: List[Dict[str, Any]] = []
        self._demo_qubits_note: str = ""
        self._load_demo_qubits()

        # 离线模式管理
        offline_config = fb_config.get("offline_mode", {})
        self._offline_mode_enabled = offline_config.get("enabled", True)
        self._offline_data_path = offline_config.get("data_path", "data/offline_data")
        self._offline_auto_switch = offline_config.get("auto_switch_on_disconnect", True)

        # 运行模式：online/offline/auto，从配置读取默认值
        default_mode = offline_config.get("default_mode", "auto")
        self._mode = default_mode if default_mode in (self.Mode.ONLINE, self.Mode.OFFLINE, self.Mode.AUTO) else self.Mode.AUTO
        self._mode_lock = threading.Lock()

        # 离线数据提供器
        self._offline_provider: Optional[OfflineDataProvider] = None

        # 实验模拟器（离线模式使用）
        self._simulator: Optional[ExperimentSimulator] = None

        # 实验后端选择策略：lqcs 真机 → qiskit 模拟 → 离线回放，按 order 依次尝试。
        # 配置只有一份（fallback_config.json → quantum_service.backends），
        # mode(online/offline/auto) 是它的兼容别名。见 backend_policy.py。
        # 探测带 TTL 缓存且是毫秒级快筛，绝不会每次请求都去连 LabRAD。
        self._backend_config: Dict[str, Any] = fb_config.get("backends", {}) or {}
        self._policy = BackendPolicy.from_config(
            self._backend_config,
            probes={
                BACKEND_LQCS: self._probe_lqcs_backend,
                BACKEND_QISKIT: policy_probe_qiskit,
                BACKEND_OFFLINE: self._probe_offline_backend,
            },
            logger=_log,
        )

        # 异步执行任务（job）：/execute 带 async=true 时立即返回 job_id
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._jobs_lock = threading.Lock()
        self._max_jobs = int(__import__("os").environ.get("QMCLAW_MAX_JOBS", "100"))

        # 单消费者通道：硬件通道并发度恒为 1，撞车时排队而不是报 busy
        self._job_queue = __import__("collections").deque()
        self._job_cond = threading.Condition()
        self._lane_stop = threading.Event()
        self._lane_thread: Optional[threading.Thread] = None
        self._job_events: Dict[str, threading.Event] = {}

    def _start_lane(self) -> None:
        if self._lane_thread and self._lane_thread.is_alive():
            return
        self._lane_stop.clear()
        self._lane_thread = threading.Thread(
            target=self._lane_worker, name="qm-hw-lane", daemon=True
        )
        self._lane_thread.start()

    def _is_busy(self) -> bool:
        """检查是否正在执行任务"""
        return self._busy.is_set()

    def _try_acquire_busy(self, task_id: str) -> bool:
        """尝试获取执行锁"""
        with self._busy_lock:
            if self._busy.is_set():
                return False
            self._busy.set()
            self._current_task_id = task_id
            return True

    def _release_busy(self):
        """释放执行锁"""
        with self._busy_lock:
            self._busy.clear()
            self._current_task_id = None

    def before_start(self):
        """启动时初始化 - LabRAD 连接失败时进入降级模式"""
        _log("Initializing Quantum service...")

        # 加载降级数据
        self._load_fallback_data()

        # 硬件通道 worker：所有 job（含同步 /execute）都由它逐条执行
        self._start_lane()

        # 初始化离线数据提供器
        self._init_offline_provider()

        # 打印当前模式
        _log(f"Mode: {self._get_mode()}")

        # 不走真机（显式 offline，或 AUTO 下探测不到真机 / 已落到 qiskit）时跳过连接
        if self._is_offline_mode:
            if self._get_mode() == self.Mode.OFFLINE:
                # 用户显式要求离线：不碰硬件，也不重连
                _log("Offline mode (explicit): skipping LabRAD connection")
                self._fallback.set_state(ConnectionState.DEGRADED_PERMANENT)
            else:
                # AUTO 但真机探测不可用：**不能**设 DEGRADED_PERMANENT —— 那会让
                # _ensure_connected 永久返回 False，真机恢复后（LabRAD 重启/网线插回）
                # 就再也连不上了。留 DEGRADED，由策略 TTL 重新探测 + 懒连接自愈。
                active = self._policy.active(self._get_mode())
                _log(
                    "Hardware backend unavailable, skipping LabRAD connection "
                    f"(active backend: {active}); will retry when policy re-probes"
                )
                self._fallback.set_state(ConnectionState.DEGRADED)
            return

        # 延迟导入避免启动时卡住
        try:
            from .labrad_client import LabRADClient
            self._labrad = LabRADClient()
            _log("LabRADClient created")

            # 启动时同步连接 LabRAD
            _log("Connecting to LabRAD...")
            self._fallback.set_state(ConnectionState.CONNECTING)
            success = self._labrad.initialize()
            if success:
                _log("LabRAD connected successfully")
                self._init_started = True
                self._fallback.on_connection_success()
            else:
                _log(f"LabRAD connection failed: {self._labrad._init_error}")
                self._init_started = False
                self._fallback.on_connection_failed(self._labrad._init_error)
                # 不抛出异常，而是进入降级模式并启动重连
                self._fallback.start_reconnect_timer(self._do_reconnect)

        except Exception as e:
            _log(f"Failed to initialize Quantum service: {e}")
            self._init_started = False
            self._fallback.on_connection_failed(str(e))
            self._fallback.start_reconnect_timer(self._do_reconnect)

    def _do_reconnect(self) -> bool:
        """执行重连"""
        # 离线模式或自动模式下 LabRAD 不可用时，跳过重连
        # 只有在强制在线模式(ONLINE)时才继续重连
        with self._mode_lock:
            if self._mode == self.Mode.OFFLINE:
                _log("Skipping reconnect: offline mode enabled")
                self._fallback._cancel_retry_timer()
                return False
            if self._mode == self.Mode.AUTO and not self._labrad:
                # AUTO 模式下且从未成功连接过，跳过重连
                _log("Skipping reconnect: auto mode, no previous successful connection")
                self._fallback._cancel_retry_timer()
                return False

        if self._labrad is None:
            try:
                from .labrad_client import LabRADClient
                self._labrad = LabRADClient()
            except Exception as e:
                self._fallback._last_error = str(e)
                return False

        try:
            success = self._labrad.initialize()
            if success:
                self._init_started = True
                self._load_fallback_data()  # 刷新缓存
                return True
            else:
                self._fallback._last_error = self._labrad._init_error
                return False
        except Exception as e:
            self._fallback._last_error = str(e)
            return False

    def _load_fallback_data(self):
        """加载降级数据"""
        try:
            qubits_data = self._fallback.get_fallback_data("qubits.json")
            if qubits_data:
                self._fallback_qubits = qubits_data if isinstance(qubits_data, list) else []
                _log(f"Loaded {len(self._fallback_qubits)} fallback qubits")

            experiments_data = self._fallback.get_fallback_data("experiments.json")
            if experiments_data:
                self._fallback_experiments = experiments_data if isinstance(experiments_data, list) else []
                _log(f"Loaded {len(self._fallback_experiments)} fallback experiments")
        except Exception as e:
            _log(f"Failed to load fallback data: {e}")

    def _load_demo_qubits(self):
        """加载 ``config/demo_qubits.json``（演示比特）。

        这不是"造假数据"的隐式行为：只有 ``/qubits`` 既拿不到真机、也拿不到
        离线数据时才会用到，且返回的 ``source`` 是 ``demo``、``note`` 里写明
        是占位值。改这个文件就能换掉演示比特，``enabled=false`` 则彻底关掉。
        """
        path = Path(__file__).parent.parent.parent / "config" / "demo_qubits.json"
        try:
            if not path.exists():
                return
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not raw.get("enabled", True):
                return
            qubits = raw.get("qubits") or []
            self._demo_qubits = [q for q in qubits if isinstance(q, dict) and q.get("name")]
            self._demo_qubits_note = str(raw.get("note") or "")
            if self._demo_qubits:
                _log(f"Loaded {len(self._demo_qubits)} demo qubits (config/demo_qubits.json)")
        except Exception as exc:  # 演示数据坏了不该影响服务启动
            _log(f"Failed to load demo qubits: {exc}")

    def _init_offline_provider(self):
        """初始化离线数据提供器和实验模拟器"""
        if not self._offline_mode_enabled:
            _log("Offline mode is disabled")
            return

        try:
            # 解析离线数据路径
            offline_path = Path(__file__).parent.parent.parent / self._offline_data_path
            self._offline_provider = OfflineDataProvider(str(offline_path))

            if self._offline_provider.load():
                summary = self._offline_provider.get_summary()
                _log(f"Offline data loaded: {summary['total_datasets']} datasets, {summary['total_qubits']} qubits")

                # 初始化实验模拟器
                self._simulator = ExperimentSimulator(self._offline_provider)
                _log("Experiment simulator initialized")
            else:
                _log(f"Failed to load offline data from {offline_path}")
                self._offline_provider = None
        except Exception as e:
            _log(f"Failed to initialize offline provider: {e}")
            self._offline_provider = None

    def _probe_lqcs_backend(self) -> BackendState:
        """真机后端探测。

        已经连上就直接判定可用 —— 不要再做一次 TCP 探测：既浪费，也可能在
        LabRAD 正忙时把一条健康的连接误判成不可用。
        """
        client = getattr(self, "_labrad", None)
        if client is not None and getattr(client, "connected", False):
            return BackendState(
                name=BACKEND_LQCS,
                kind="hardware",
                available=True,
                detail={
                    "labrad_connected": True,
                    "session_path": getattr(client, "session_path", None),
                },
            )
        return policy_probe_lqcs()

    def _probe_offline_backend(self) -> BackendState:
        """离线回放后端探测：拿到 OfflineDataProvider 才算可用。

        走探测而不是直接读属性，是为了让"为什么不可用"能在 /backends 里
        说清楚（目录为空 / 索引没生成 / 配置里关了离线模式）。
        """
        ready = self._offline_provider is not None
        reason = None
        if not ready:
            if not self._offline_mode_enabled:
                reason = "离线模式已在 fallback_config.json 中关闭"
            else:
                reason = (
                    f"离线数据未就绪（{self._offline_data_path} 为空或未生成索引，"
                    "可运行 python -m services.common.offline_data_provider --generate-index）"
                )
        return policy_probe_offline_sim(
            ready, data_path=self._offline_data_path, reason=reason
        )

    @property
    def _is_offline_mode(self) -> bool:
        """是否**不走真机**。

        改造前这里在 AUTO 下直接调 ``_ensure_connected()``——那是一次真实连接
        尝试：没装 lqms 的机器上会连试多次、每次打一大段 traceback，而且是在
        持有 ``_mode_lock`` 时做的，连接期间所有请求排队，服务看起来像卡死。

        现在改成问策略模块："当前生效的后端是不是真机？"。探测是毫秒级快筛
        且带 TTL 缓存，所以这个属性可以放心被大量 handler 调用。
        """
        mode = self._get_mode()
        if mode == self.Mode.OFFLINE:
            return True
        if mode == self.Mode.ONLINE:
            return False
        # AUTO：按 order 找到的第一个可用后端如果不是真机，就走非真机分支
        return self._policy.active(mode) != BACKEND_LQCS

    def _set_mode(self, mode: str) -> bool:
        """设置运行模式

        Args:
            mode: "online", "offline", 或 "auto"

        Returns:
            是否设置成功
        """
        if mode not in (self.Mode.ONLINE, self.Mode.OFFLINE, self.Mode.AUTO):
            return False

        with self._mode_lock:
            old_mode = self._mode
            self._mode = mode
            _log(f"Mode changed: {old_mode} -> {mode}")
        return True

    def _get_mode(self) -> str:
        """获取当前运行模式"""
        with self._mode_lock:
            return self._mode

    def _actuation_flags(self) -> Dict[str, bool]:
        """写闸门状态（allow_execute / allow_set_params）"""
        from services.common.config import get_actuation_flags

        return get_actuation_flags("quantum_service")

    def _data_source(self) -> str:
        """当前数据来源：labrad / offline / fallback"""
        if self._labrad is not None and self._labrad.connected:
            return "labrad"
        if self._is_offline_mode:
            return "offline"
        return "fallback"

    def _connection_fields(self) -> Dict[str, Any]:
        """健康/状态接口共用的连接与闸门字段"""
        from services.common.config import get_labrad_params

        params = get_labrad_params()
        flags = self._actuation_flags()
        return {
            "data_source": self._data_source(),
            "actuation_allowed": flags["allow_execute"] or flags["allow_set_params"],
            "allow_execute": flags["allow_execute"],
            "allow_set_params": flags["allow_set_params"],
            "require_task": flags.get("require_task", False),
            "labrad_host": params["host"],
            "labrad_port": params["port"],
        }

    @staticmethod
    def _json_safe(obj: Any) -> Any:
        """把结果里的 numpy 类型递归转成可 JSON 序列化的原生类型。

        防御性措施：一旦结果里混进 ndarray/np.float64，base_service 的
        json.dumps 会抛 "Object of type ndarray is not JSON serializable"，
        整个响应退化成 500 —— 而错误信息还带在响应体里，排查起来很绕。
        """
        try:
            import numpy as _np
        except ImportError:
            return obj
        if isinstance(obj, dict):
            return {k: QuantumService._json_safe(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [QuantumService._json_safe(v) for v in obj]
        if isinstance(obj, _np.ndarray):
            return obj.ravel().tolist()
        if isinstance(obj, _np.generic):
            return obj.item()
        return obj

    def _qiskit_params_from_code(self, name: str, params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """把 ``sq.xxx(...)`` 里的关键字参数过滤成 qiskit 侧认识的参数。

        代码里常见的 ``do_plot`` / ``plot`` 之类对模拟没有意义，直接丢掉；
        只保留该实验 spec 声明过的参数名，免得把未知键塞给运行时。
        """
        if not params:
            return {}
        try:
            from services.quantum_service.qiskit_experiments import get_spec

            spec = get_spec(name)
            allowed = set((spec.params or {}).keys()) if spec else set()
        except Exception:
            allowed = set()
        if not allowed:
            return {}
        return {k: v for k, v in params.items() if k in allowed}

    def _execute_with_qiskit(
        self, code: str, task_id: str, data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """用 qiskit/Aer 跑 ``sq.xxx(qN)`` 形式的实验代码。

        返回 ``None`` 表示"这次不归 qiskit 管"，调用方继续走原有的离线回放：

        * 代码里解析不出 ``sq.<exp>(<qubit>)``
        * 实验名不在 qiskit 覆盖的 13 个词表里
        * qiskit 不可用 / 执行失败 / 状态不是 ``qiskit_completed``

        **刻意不用异常做控制流**：qiskit 挂了只影响它自己，服务其它部分照常
        （这是"任一后端连不上都不影响其他部分"的具体落地）。
        """
        from services.quantum_service import qiskit_backend
        from services.quantum_service.qiskit_experiments import supported_experiments

        if not code:
            return None
        exp_type, qubits, code_params = ExperimentSimulator.parse_experiment_code_multi(code)
        if not exp_type:
            return None

        name = self.QISKIT_EXPERIMENT_ALIASES.get(exp_type, exp_type)
        if name not in supported_experiments():
            _log(f"[QISKIT] 实验 {exp_type!r} 不在 qiskit 词表里，回落到离线回放")
            return None

        # 比特列表（2026-11-19 多比特）：代码里的位置参数优先，其次用请求里的 qubit
        names = [q for q in (qubits or []) if q]
        if not names:
            fallback = data.get("qubit") or data.get("qubits") or ""
            names = [fallback] if isinstance(fallback, str) and fallback else []
            if isinstance(data.get("qubits"), list):
                names = [q for q in data["qubits"] if q] or names
        payload: Dict[str, Any] = {
            "experiment": name,
            "qubit": (names[0] if names else ""),
            "qubits": names,
            "params": self._qiskit_params_from_code(name, code_params),
            "shots": data.get("shots"),
            "seed": data.get("seed"),
        }
        try:
            result = qiskit_backend.run(payload)
        except Exception as exc:  # noqa: BLE001 —— 任何 qiskit 异常都不该冒泡
            _log(f"[QISKIT] 执行异常，回落到离线回放：{type(exc).__name__}: {exc}")
            return None

        if result.get("status") != "qiskit_completed":
            _log(
                f"[QISKIT] 状态 {result.get('status')}，回落到离线回放："
                f"{result.get('error')}"
            )
            return None

        result["task_id"] = task_id
        result["exp_type"] = name
        result["simulated"] = True
        result["qubit"] = (names[0] if names else "") or result.get("qubit")
        if names:
            result["qubits"] = names
        if not result.get("stdout"):
            result["stdout"] = f"[QISKIT] {name} on {result.get('qubit') or 'unknown'}"

        if result.get("data"):
            plot_path = self._generate_simulation_plot(result)
            if plot_path:
                result["plotPath"] = plot_path

        _log(
            f"[QISKIT] /execute 命中 qiskit：{name} on {result.get('qubit')} "
            f"({result.get('elapsed_ms')}ms)"
        )
        return self._json_safe(result)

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
        # 0. qiskit 优先：这是"没有 lqcs 的机器也能演示测控实验"的主路径。
        #    但 `/experiments/run` 显式指定 offline_sim 时用 `_skip_qiskit` 跳过这一步，
        #    否则"我要回放"会被 qiskit 悄悄接走。
        if not data.get("_skip_qiskit") and self._policy.active(self._get_mode()) == BACKEND_QISKIT:
            qiskit_result = self._execute_with_qiskit(code, task_id, data)
            if qiskit_result is not None:
                return qiskit_result

        # 1. 检查模拟器是否可用
        if self._simulator is None:
            return {
                "task_id": task_id,
                "status": "offline_no_simulator",
                "stdout": "[OFFLINE] Simulator not available",
                "stderr": "",
                "error": "实验模拟器未初始化，且当前没有可用的模拟后端"
                         "（qiskit 未安装 / 离线数据未就绪）",
            }

        _log(f"[OFFLINE SIM] Task: {task_id}")
        _log(f"[OFFLINE SIM] Code: {code[:100]}...")

        try:
            # 执行模拟
            result = self._simulator.simulate(code)

            # 添加任务 ID
            result["task_id"] = task_id

            # 添加绘图路径（如果有数据）
            if result.get("data"):
                plot_path = self._generate_simulation_plot(result)
                if plot_path:
                    result["plotPath"] = plot_path

            _log(f"[OFFLINE SIM] Result: status={result.get('status')}, "
                 f"exp_type={result.get('exp_type')}, "
                 f"qubit={result.get('qubit')}")

            return self._json_safe(result)

        except Exception as e:
            _log(f"[OFFLINE SIM] Error: {e}\n{traceback.format_exc()}")
            return {
                "task_id": task_id,
                "status": "offline_simulated",
                "stdout": f"[OFFLINE SIMULATION] Error: {str(e)}",
                "stderr": traceback.format_exc(),
                "error": str(e),
                "simulated": True,
            }

    @serialized_plot
    def _generate_simulation_plot(self, result: Dict[str, Any]) -> Optional[str]:
        """生成模拟实验的绘图"""
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            from io import BytesIO
            import base64

            # 标题里带中文（"(合成数据)"），必须先配 CJK 字体，
            # 否则 matplotlib 渲染成方框。与实验室自己的脚本
            # measure_scripts/.../sq_workflow/backend.py 用的是同一组字体。
            plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
            plt.rcParams['axes.unicode_minus'] = False

            plot_data = result.get("data")
            if not plot_data:
                return None

            # 确定保存路径
            _qmclaw_server_dir = Path(__file__).parent.parent.parent
            plots_dir = _qmclaw_server_dir.parent / "web" / "public" / "plots"
            plots_dir.mkdir(parents=True, exist_ok=True)

            # 创建图表
            plt.close('all')
            fig, ax = plt.subplots(1, 1, figsize=(10, 6))

            data_type = plot_data.get("type", "line")
            labels = plot_data.get("labels") or []
            series = plot_data.get("series") or []
            groups = plot_data.get("groups") or []

            if data_type == "line":
                x = plot_data.get("x", [])
                y = plot_data.get("y", [])
                if series:
                    # 多曲线（如 s21_dis 的 |0⟩ / |1⟩ 两条腔曲线）
                    for item in series:
                        sx = item.get("x") or []
                        sy = item.get("y") or []
                        if not sx or not sy:
                            continue
                        ax.plot(sx, sy, '.-', markersize=3, label=str(item.get("label") or ""))
                    ax.legend(loc="best", fontsize=9)
                elif x and y:
                    ax.plot(x, y, 'b.-', markersize=3)

                # 类别 x 轴（如 AllXY 的序列名）：x 仍是序号，用刻度标签显示名字
                if labels and len(labels) == len(x):
                    ax.set_xticks(list(range(len(labels))))
                    ax.set_xticklabels([str(v) for v in labels], rotation=45, ha='right')

            elif data_type == "scatter":
                x = plot_data.get("x", [])
                y = plot_data.get("y", [])
                if x and y:
                    if groups and len(groups) == len(x):
                        # 分组散点（如 IQ 的 |0⟩ / |1⟩ 两簇）：按组分色 + 图例
                        seen: list[str] = []
                        for g in groups:
                            g = str(g)
                            if g not in seen:
                                seen.append(g)
                        palette = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2"]
                        for idx, g in enumerate(seen):
                            gx = [xi for xi, gi in zip(x, groups) if str(gi) == g]
                            gy = [yi for yi, gi in zip(y, groups) if str(gi) == g]
                            ax.scatter(gx, gy, alpha=0.6, s=14,
                                       color=palette[idx % len(palette)], label=g)
                        ax.legend(loc="best", fontsize=9)
                    else:
                        ax.scatter(x, y, alpha=0.5, s=10)

            elif data_type == "bar":
                # 读出类实验（单发读出 / SWAP / 自定义线路）的结果分布
                x = plot_data.get("x", [])
                y = plot_data.get("y", [])
                labels = plot_data.get("labels")
                if x and y:
                    if labels and len(labels) == len(x):
                        ax.bar([str(v) for v in labels], y, color="#4C78A8")
                    else:
                        ax.bar(list(range(len(y))), y, color="#4C78A8")

            # 设置标签
            ax.set_xlabel(plot_data.get("xlabel", "X"))
            ax.set_ylabel(plot_data.get("ylabel", "Y"))
            ax.set_title(plot_data.get("title", f"{result.get('qubit') or 'unknown'}: {result.get('exp_type', 'Unknown')} (合成数据)"))
            ax.grid(True, alpha=0.3)
            plt.tight_layout()

            # 保存。不同后端用不同前缀，免得 qiskit 的图和离线合成的图混在一起。
            _prefix = "qiskit_sim" if result.get("backend") == "qiskit" else "offline_sim"
            filename = f"{_prefix}_{result.get('exp_type', 'unknown')}_{int(time.time() * 1000)}.png"
            plot_path = plots_dir / filename
            fig.savefig(str(plot_path), dpi=150, bbox_inches='tight')
            plt.close(fig)

            # 返回相对 URL 路径，而不是绝对文件路径
            # 前端通过 Express 服务器访问 /plots/ 路径
            return f"/plots/{filename}"

        except Exception as e:
            _log(f"[OFFLINE SIM] Plot error: {e}")
            return None

    def _ensure_connected(self) -> bool:
        """确保 LabRAD 已连接

        离线模式或永久降级时返回 False；客户端未创建时懒创建后再连。

        **自愈**：``DEGRADED_PERMANENT`` 是"重试次数用尽"的产物。如果策略模块
        重新探测到真机可达（LabRAD 重启、网线插回、设备上电），就清除它再试一次
        —— 否则一次开机时序问题会让整个进程永久停在降级态，只能重启服务。
        """
        if self._get_mode() == self.Mode.OFFLINE:
            return False

        if self._fallback.is_permanently_degraded:
            if self._policy.state(BACKEND_LQCS).available:
                _log("[backend] 策略探测到真机已恢复，清除永久降级状态并重试连接")
                self._fallback.reset()
            else:
                return False

        if self._labrad is None:
            try:
                from .labrad_client import LabRADClient
                self._labrad = LabRADClient()
            except Exception as e:
                _log(f"Failed to create LabRAD client: {e}")
                self._fallback.on_connection_failed(str(e))
                return False

        if self._labrad.connected:
            return True

        # 尝试连接
        _log("Connecting to LabRAD...")
        success = self._labrad.initialize()
        if success:
            _log("LabRAD connected successfully")
            self._init_started = True
            self._fallback.on_connection_success()
        else:
            _log(f"LabRAD connection failed: {self._labrad._init_error}")
            self._fallback.on_connection_failed(self._labrad._init_error)

        return success

    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理测控请求"""
        start_time = time.time()

        # GET 查询参数并入 data（body 优先）。
        # 之前 query 被整个丢掉，导致文档里写的 `GET /qubit/profile?refresh=1`、
        # `GET /qubit/profile?name=q7ld3` 之类的用法其实不生效（refresh 恒为 False）。
        if query:
            merged = dict(data or {})
            for key, values in query.items():
                if key in merged:
                    continue
                if isinstance(values, list):
                    if not values:
                        continue
                    merged[key] = values[0]
                else:
                    merged[key] = values
            data = merged

        # 路由
        if path == "/health":
            return self._handle_health()
        elif path == "/connect":
            return self._handle_connect(data)
        elif path == "/status":
            return self._handle_status()
        elif path == "/qubits":
            return self._handle_qubits()
        elif path == "/experiments":
            return self._handle_experiments()
        elif path == "/execute":
            return self._handle_execute(data)
        elif path == "/jobs" or path.startswith("/jobs/"):
            return self._handle_jobs(path, data)
        elif path == "/switch_session":
            return self._handle_switch_session(data)
        elif path == "/sessions":
            return self._handle_sessions()
        elif path == "/session_tree":
            return self._handle_session_tree(data)
        elif path == "/qubit/params":
            return self._handle_qubit_params(data)
        elif path == "/qubit/registry":
            return self._handle_qubit_registry(data)
        elif path == "/qubit/set_params":
            return self._handle_qubit_set_params(data)
        elif path == "/qubit/apply_dataset":
            return self._handle_qubit_apply_dataset(data)
        elif path == "/qubit/contrast":
            return self._handle_qubit_contrast(data)
        elif path == "/qubit/capabilities":
            return self._handle_qubit_capabilities(data)
        elif path == "/qubit/probe_transition":
            return self._handle_qubit_probe_transition(data)
        elif path == "/qubit/runs":
            return self._handle_qubit_runs(data)
        elif path == "/qubit/assess":
            return self._handle_qubit_assess(data)
        elif path == "/qubit/state":
            return self._handle_qubit_state(data)
        elif path == "/qubit/state_table":
            return self._handle_qubit_state_table(data)
        elif path == "/experiments/catalog":
            return self._handle_experiments_catalog(data)
        elif path == "/experiments/run":
            return self._handle_experiments_run(data)
        elif path == "/qubit/scopes":
            return self._handle_qubit_scopes(data)
        elif path == "/qubit/evidence":
            return self._handle_qubit_evidence(data)
        elif path == "/qubit/evidence/reset":
            return self._handle_qubit_evidence_reset(data)
        elif path == "/qubit/pair/state_table":
            return self._handle_qubit_pair_state_table(data)
        elif path == "/qubit/pair/state":
            return self._handle_qubit_pair_state(data)
        elif path == "/qubit/pair/route":
            return self._handle_qubit_pair_route(data)
        elif path == "/qubit/route":
            return self._handle_qubit_route(data)
        elif path == "/qubit/templates":
            return self._handle_qubit_templates(data)
        elif path == "/qubit/templates/write":
            return self._handle_qubit_template_write(data)
        elif path == "/qubit/templates/outcome":
            return self._handle_qubit_template_outcome(data)
        elif path == "/qubit/templates/refresh":
            return self._handle_qubit_template_refresh(data)
        elif path == "/qubit/templates/retire":
            return self._handle_qubit_template_retire(data)
        elif path == "/qubit/templates/reset":
            return self._handle_qubit_template_reset(data)
        elif path == "/qubit/writer":
            return self._handle_qubit_writer(data)
        elif path == "/qubit/profile":
            return self._handle_qubit_profile(data)
        elif path == "/qubit/replay":
            return self._handle_qubit_replay(data)
        elif path == "/mode":
            return self._handle_mode(data)
        elif path == "/backends":
            return self._handle_backends(data)
        elif path == "/datasets":
            return self._handle_datasets(data)
        elif path == "/qiskit/run":
            return self._handle_qiskit_run(data)
        elif path == "/qiskit/experiments":
            return self._handle_qiskit_experiments()
        elif path == "/qiskit/health":
            return self._handle_qiskit_health()
        elif path == "/demo/scenario":
            return self._handle_demo_scenario(data)
        elif path == "/demo/scenario/status":
            return self._handle_demo_scenario_status(data)
        else:
            raise ValueError(f"Unknown path: {path}")

    # ── 实验语义层（2026-11-26 收口）────────────────────────────────────
    #
    # 背景：以前"跑一个实验"意味着调用方自己拼 `sq.t1('q0', zpa=...)` 这种 vendor
    # 代码再 POST /execute，于是技能、智能体、workflow 节点各有一份"参数怎么拼"
    # 的知识，换后端（lqcs → qiskit）就全线崩。现在收敛成两个语义端点：
    #
    #   GET  /experiments/catalog   有哪些实验、各自要什么参数、哪些后端支持
    #   POST /experiments/run       按 kind 跑一次，后端由策略选（可显式指定）
    #
    # 技能只需要知道 kind 与参数含义，永远看不到 vendor 函数名之外的实现细节。

    def _handle_experiments_catalog(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """/experiments/catalog：实验目录 + 本机后端可用性。"""
        from services.quantum_service.experiments import backend_status, catalog_json

        backend = str(data.get("backend") or "").strip() or None
        payload = catalog_json(backend)
        try:
            payload["runtime_backends"] = backend_status(self)
        except Exception as exc:  # noqa: BLE001 —— 探测失败不影响目录本身
            payload["runtime_backends_error"] = f"{type(exc).__name__}: {exc}"
        payload["policy"] = self._backend_policy_summary()
        return payload

    def _handle_experiments_run(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """/experiments/run：按语义 kind 跑一次实验。

        请求体::

            {"kind": "t1", "qubits": ["q0"], "params": {"zpa": 0.0},
             "backend": "auto",              # auto | lqcs | qiskit | offline_sim
             "shots": 2000, "seed": 42, "doPlot": true, "reportDataset": true,
             "coupler": "c2", "task_id": "task_..."}

        写闸门照旧：真机执行仍受 ``allow_execute`` 约束（由 ``_handle_execute`` 内部判定）。
        """
        from services.common.errors import error_envelope
        from services.quantum_service.experiments import ExperimentRequest, run_experiment
        from services.quantum_service.experiments.base import BackendError

        kind = str(data.get("kind") or data.get("experiment") or "").strip()
        if not kind:
            return {"success": False, **error_envelope("validation_error", "kind is required（看 GET /experiments/catalog）")}

        raw_qubits = data.get("qubits")
        qubits: List[str] = []
        if isinstance(raw_qubits, list):
            qubits = [str(q).strip() for q in raw_qubits if str(q).strip()]
        if not qubits:
            single = str(data.get("qubit") or "").strip()
            qubits = [single] if single else []
        if not qubits:
            return {"success": False, **error_envelope("validation_error", "qubit (or qubits) is required")}

        params = data.get("params")
        if params is not None and not isinstance(params, dict):
            return {"success": False, **error_envelope("validation_error", "params must be an object")}

        backend = str(data.get("backend") or data.get("prefer") or "").strip().lower() or None
        if backend in ("auto", ""):
            backend = None

        request = ExperimentRequest(
            kind=kind,
            qubits=tuple(qubits),
            params=dict(params or {}),
            shots=_optional_int(data.get("shots")),
            seed=_optional_int(data.get("seed")),
            timeout=_optional_float(data.get("timeout")),
            do_plot=bool(data.get("doPlot", data.get("do_plot", True))),
            coupler=str(data.get("coupler") or "").strip() or None,
            report_dataset=bool(data.get("reportDataset", data.get("report_dataset", True))),
            task_id=str(data.get("task_id") or "").strip() or None,
        )

        try:
            outcome = run_experiment(self, request, backend)
        except BackendError as exc:
            return {
                "success": False,
                **error_envelope("backend_unavailable", f"没有后端跑得了 {kind!r}：{exc.reason}"),
                "kind": kind,
                "backend": exc.backend,
                "attempts": [],
            }
        except Exception as exc:  # noqa: BLE001 —— 语义层异常不外冒成 500
            return {
                "success": False,
                **error_envelope("internal_error", f"{type(exc).__name__}: {exc}"),
                "kind": kind,
            }

        result = outcome["result"]
        payload = {"success": result.ok, **result.to_dict(), "attempts": outcome["attempts"]}
        if data.get("debug"):
            payload["raw"] = result.raw
        if not result.ok:
            payload["error_code"] = "experiment_failed"
        return payload

    def _backend_policy_summary(self) -> Dict[str, Any]:
        """当前策略视角（谁排第一、谁生效），失败时给空壳。"""
        try:
            mode = self._get_mode()
            return {
                "mode": getattr(mode, "value", str(mode)),
                "order": list(self._policy.resolve(mode) or []),
                "active": self._policy.active(mode),
            }
        except Exception as exc:  # noqa: BLE001
            return {"error": f"{type(exc).__name__}: {exc}"}

    def _handle_health(self) -> Dict[str, Any]:
        """健康检查（HTTP 层通常已被 base_service 拦下，这里只做委托）。

        早前这里另写了一份判据，与 ``get_health`` 不一致（不认 offline_provider、
        字段集也不同）。现在只有 ``get_health`` 一份。
        """
        return self.get_health()

    def _handle_qubit_assess(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态 + 指标判定（纯计算，**不碰硬件**）。

        请求：{"name": "q2ld3", "evidence": {"freq_locked": true, "contrast": 0.765,
                                            "t1_us": 72.2, "t2_star_us": 6.58, "xeb_p": 0.9965}}
        返回：{"success": true, "name": ..., "state": {...}, "metrics": {...}}

        阈值全部来自 config/lab_criteria.json（指标唯一真源），本端点不定义新阈值。
        """
        from services.common.metrics import evaluate_all
        from services.common.qubit_state import derive_state

        name = data.get("name") or data.get("qubit")
        evidence = data.get("evidence")
        if evidence is None:
            # 允许平铺传参：{"name":..., "contrast":0.7, "t1_us":...}
            evidence = {
                k: v
                for k, v in (data or {}).items()
                if k not in ("name", "qubit", "evidence")
            }
        if not isinstance(evidence, dict):
            from services.common.errors import error_envelope

            return {
                "success": False,
                **error_envelope("validation_error", "evidence must be an object"),
            }
        try:
            state = derive_state(evidence)
            metrics = evaluate_all(evidence)
        except Exception as exc:  # noqa: BLE001 - 统一错误语义
            from services.common.errors import error_envelope

            return {"success": False, **error_envelope("validation_error", str(exc))}
        return {
            "success": True,
            "name": name,
            "state": state,
            "metrics": metrics,
            "criteria_version": state.get("criteria_version"),
        }

    # --- 演练证据（manual evidence）：控制台演示通道（BACKLOG O8） ---
    #
    # 放这里而不是状态推导里，是因为「证据从哪来」与「证据怎么用」要分开：
    # 探针内部只负责把演练证据并进 evidence/sources，推导仍旧走 qubit_state.derive_state。
    # 合流规矩见 services.common.state_evidence.merge_drill_evidence：真实证据优先。

    def _evidence_store(self):
        from services.common.evidence_store import EvidenceStore

        return EvidenceStore()

    def _drill_evidence(self, qubit: str) -> Dict[str, Any]:
        """读某个比特的有效演练证据（过期自动剔；读盘失败不让状态接口挂掉）。"""
        try:
            store = self._evidence_store()
        except Exception as exc:  # noqa: BLE001 - 演练通道坏了不能把状态查询带崩
            _log(f"[evidence] 演练证据库不可用：{exc}")
            return {"values": {}, "sources": {}, "entries": [], "available": False, "error": str(exc)}
        try:
            entries = store.entries(str(qubit))
            return {
                "values": {str(e.get("key")): e.get("value") for e in entries},
                "sources": store.sources(str(qubit)),
                "entries": entries,
                "available": True,
                "path": store.path,
            }
        except Exception as exc:  # noqa: BLE001
            _log(f"[evidence] 读取演练证据失败：{exc}")
            return {"values": {}, "sources": {}, "entries": [], "available": False, "error": str(exc)}

    @staticmethod
    def _drill_summary(values: Dict[str, Any], sources: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "count": len(values or {}),
            "keys": sorted((values or {}).keys()),
            "entries": sources or {},
        }

    def _merge_drill(self, qubit: str, evidence, sources, conflicts):
        """单比特：真实证据 + 演练证据（真实优先），返回 (evidence, sources, conflicts, drill)。"""
        from services.common.state_evidence import merge_drill_evidence

        drill = self._drill_evidence(qubit)
        values = drill.get("values") or {}
        if not values:
            return evidence, sources, list(conflicts or []), self._drill_summary({}, {})
        merged, out_sources, drill_conflicts = merge_drill_evidence(
            evidence, sources, values, drill.get("sources") or {}
        )
        return (
            merged,
            out_sources,
            list(conflicts or []) + drill_conflicts,
            self._drill_summary(values, drill.get("sources") or {}),
        )

    def _merge_drill_pair(self, qubits: List[str], evidence, sources):
        """pair：先并 pair 命名空间（"q0+q1"）的演练证据，再并两个比特各自名下的。

        pair 级的证据（cphase / cz_leakage / cz_gate_fidelity 等）只有写在 pair
        命名空间下才对得上 pair 口径，所以优先取；单比特命名空间下的同名键只
        在 pair 命名空间没有该键时才补位（同 key 先到先得，标清来自哪个比特）。
        """
        from services.common.state_evidence import merge_drill_evidence
        from services.common.pair_state import pair_name

        values: Dict[str, Any] = {}
        drill_sources: Dict[str, Any] = {}

        pair_scope = pair_name(qubits) if qubits else ""
        if pair_scope:
            drill = self._drill_evidence(pair_scope)
            for key, value in (drill.get("values") or {}).items():
                if key in values:
                    continue
                values[key] = value
                meta = dict((drill.get("sources") or {}).get(key) or {})
                meta.setdefault("source", "manual")
                meta["scope"] = "pair"
                meta["pair"] = pair_scope
                drill_sources[key] = meta

        for qubit in qubits:
            drill = self._drill_evidence(qubit)
            for key, value in (drill.get("values") or {}).items():
                if key in values:
                    continue
                values[key] = value
                meta = dict((drill.get("sources") or {}).get(key) or {})
                meta.setdefault("source", "manual")
                meta["scope"] = "qubit"
                meta["qubit"] = str(qubit)
                drill_sources[key] = meta
        if not values:
            return evidence, sources, [], self._drill_summary({}, {})
        merged, out_sources, drill_conflicts = merge_drill_evidence(evidence, sources, values, drill_sources)
        return merged, out_sources, drill_conflicts, self._drill_summary(values, drill_sources)

    #: `/qubit/evidence` 请求里除证据值以外的元字段（其余数值键都可直接当证据写）。
    EVIDENCE_META_KEYS = ("name", "qubit", "entries", "evidence", "source", "ttl_s", "ttl", "note", "run_id")

    def _handle_qubit_evidence(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """演练证据（manual evidence）的读/写。

        读（不带 entries）::

            {"name": "q0"}  →  {"success": true, "count": 3, "entries": [...]}

        写::

            {"name": "q0", "entries": {"contrast": 0.85}, "source": "manual",
             "ttl_s": 28800, "note": "演示：iqraw 换算", "run_id": "..."}

        也可以省略 entries，直接把证据键写在顶层（除 EVIDENCE_META_KEYS 外的键）。
        """
        from services.common.evidence_store import DEFAULT_SOURCE, DEFAULT_TTL_S

        name = data.get("name") or data.get("qubit") or (data.get("pair") or "")
        if isinstance(name, list):
            name = "+".join(str(x) for x in name)
        name = str(name or "").strip()
        if not name:
            return {"success": False, **error_envelope("validation_error", "name (qubit) is required")}

        entries = data.get("entries")
        if not isinstance(entries, dict) or not entries:
            entries = data.get("evidence")
        if not isinstance(entries, dict) or not entries:
            entries = {
                key: value
                for key, value in data.items()
                if key not in self.EVIDENCE_META_KEYS and not isinstance(value, (dict, list))
            }

        try:
            store = self._evidence_store()
        except Exception as exc:  # noqa: BLE001
            return {"success": False, **error_envelope("internal_error", f"演练证据库不可用：{exc}")}

        if not entries:
            items = store.entries(name)
            return {
                "success": True,
                "name": name,
                "count": len(items),
                "entries": items,
                "summary": store.summary(name),
                "path": store.path,
            }

        try:
            ttl_raw = data.get("ttl_s", data.get("ttl", DEFAULT_TTL_S))
            ttl = float(ttl_raw) if ttl_raw not in (None, "") else DEFAULT_TTL_S
        except (TypeError, ValueError):
            return {"success": False, **error_envelope("validation_error", "ttl_s must be a number")}
        result = store.merge(
            name,
            entries,
            source=str(data.get("source") or DEFAULT_SOURCE),
            run_id=data.get("run_id"),
            note=str(data.get("note") or ""),
            ttl_s=ttl,
        )
        if not result.get("ok"):
            return {
                "success": False,
                **error_envelope("internal_error", "演练证据写盘失败（已降级到临时目录）"),
                "name": name,
                "written": result.get("entries") or [],
            }
        return {
            "success": True,
            "name": name,
            "written": result.get("entries") or [],
            "count": len(store.entries(name)),
            "entries": store.entries(name),
            "summary": store.summary(name),
            "path": store.path,
        }

    def _handle_qubit_evidence_reset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """清空演练证据（给 name 只清该比特，否则清全表）。只影响演练通道，不碰台账。"""
        name = data.get("name") or data.get("qubit")
        try:
            store = self._evidence_store()
            result = store.reset(str(name) if name else None)
        except Exception as exc:  # noqa: BLE001
            return {"success": False, **error_envelope("internal_error", str(exc))}
        return {
            "success": bool(result.get("ok")),
            "cleared": result.get("cleared") or [],
            "removed": result.get("removed") or [],
            "summary": store.summary(str(name) if name else None),
        }

    def _handle_qubit_state(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态自查：从执行台账推导证据 → 状态 → 缺什么证据（**只读，不碰硬件**）。

        请求：{"name": "q4ld3", "limit": 200, "evidence": {"freq_locked": true}}
        返回：{"success": true, "name": ..., "state": {...}, "evidence": {...},
               "evidence_sources": {...}, "conflicts": [...], "records": {...},
               "plan": {...}}

        与 `/qubit/assess` 的分工：那个只吃调用方给的证据（纯判定），这个负责
        "证据从哪来"——读 RunRecord 台账，把真跑过的实验翻成证据，并保留每条证据的
        run_id / 数据集号 / 函数名，评审能点回原始数据。显式传入的 `evidence` 覆盖台账值。
        """
        from services.common.qubit_state import derive_state, evidence_plan
        from services.common.runrecord import RunRecordWriter
        from services.common.state_evidence import evidence_from_records, merge_evidence
        from services.common.state_machine import (
            build_state_record,
            edges_for,
            record_validity,
            state_version,
        )

        name = data.get("name") or data.get("qubit")
        if not name:
            return {
                "success": False,
                **error_envelope("validation_error", "name (qubit) is required"),
            }
        try:
            limit = int(data.get("limit", 200))
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 2000))

        records = RunRecordWriter().list_records(limit=limit)
        derived = evidence_from_records(records, qubit=str(name))
        overrides = data.get("evidence")
        if not isinstance(overrides, dict):
            overrides = None
        evidence, sources = merge_evidence(derived, overrides)
        # 演练证据（manual）：真实证据优先，只补缺（BACKLOG O8）。
        evidence, sources, conflicts, drill = self._merge_drill(
            str(name), evidence, sources, derived.get("conflicts", [])
        )
        # 别的 scope（pulse / tunable）在这里分叉：证据同源，判定走声明式 when。
        scope = str(data.get("scope") or "").strip().lower() or "qubit"
        if scope != "qubit":
            scoped = self._scope_state_payload(
                qubit=str(name),
                scope=scope,
                evidence=evidence,
                sources=sources,
                conflicts=conflicts,
                drill=drill,
                derived=derived,
                limit=limit,
            )
            if scoped is not None:
                return scoped
        state = derive_state(evidence)

        # 状态结论记录（设计稿 §5.2）：结论 = 状态 + 凭据 + 判据版本 + 时效。
        # 只增不改：既有键的语义完全不变，下面新增的键只供闸门 / Router / 前端用。
        record = build_state_record(
            qubit=str(name),
            state_result=state,
            evidence=evidence,
            sources=sources,
            conflicts=conflicts,
            criteria_version=state.get("criteria_version"),
        )
        validity = record_validity(record)

        return {
            "success": True,
            "name": str(name),
            "state": state,
            "evidence": evidence,
            "evidence_sources": sources,
            "conflicts": conflicts,
            "drill_evidence": drill,
            "records": {
                "considered": derived.get("considered", 0),
                "ignored": derived.get("ignored", 0),
                "ignored_runs": derived.get("ignored_runs", []),
                "limit": limit,
            },
            "plan": evidence_plan(state["state"]),
            # --- 新增（设计稿 §10.2）：结构版本 / 时效 / 合法边 A(s) / 结论记录 ---
            "state_version": state_version(),
            "expires_at": record.get("expires_at"),
            "valid": validity.get("valid"),
            "validity": validity,
            "edges": edges_for(state["state"]),
            "record": record,
        }

    def _scope_state_payload(
        self,
        qubit: str,
        scope: str,
        evidence: Dict[str, Any],
        sources: Dict[str, Any],
        conflicts: List[Dict[str, Any]],
        drill: Dict[str, Any],
        derived: Dict[str, Any],
        limit: int,
    ) -> Optional[Dict[str, Any]]:
        """非 qubit scope（pulse / tunable）的状态自查（**只读**）。

        证据链路与 `/qubit/state` 完全同源（台账 → 证据 → 演练证据合流），
        只是判定改用 scope 自己声明的 `when` 表达式（state_expr），
        返回值形状与单比特一致，前端的状态图组件可以原样复用。
        """
        from services.common import machine_profile, state_expr
        from services.common.metrics import load_criteria
        from services.common.qubit_state import derive_state
        from services.common.state_machine import (
            build_state_record,
            edges_for,
            record_validity,
            scope_specs,
            state_version,
            ttl_for,
        )

        try:
            view = machine_profile.resolve_machine(scope)
        except ValueError as exc:
            return {
                "success": False,
                **error_envelope("scope_disabled", str(exc)),
            }

        criteria = load_criteria()
        spec = (scope_specs(view).get(scope) or {})
        # 前置：scope 声明里说"必须先到 qubit 的哪一态"，这里用同一份证据求一次。
        prerequisites: Optional[Dict[str, Any]] = None
        pre = spec.get("prerequisite")
        if isinstance(pre, dict) and pre.get("scope") == "qubit" and pre.get("state"):
            qubit_state = derive_state(evidence, criteria)["state"]
            prerequisites = {"qubit": qubit_state}

        result = state_expr.derive_state_declarative(
            view["states"],
            evidence,
            criteria,
            prerequisites=prerequisites,
            scope=scope,
            require_when=True,
        )
        name = str(result.get("state") or "")
        definition = (view["states"].get(name) or {})
        # 缺什么：优先用 scope 声明的 missing_by_state（"到下一态还缺哪些证据"），
        # 没声明才退回该态自己的 requires。
        missing_map = view.get("missing_by_state") or {}
        missing = list(missing_map[name]) if name in missing_map else list(definition.get("requires") or [])
        state = {
            "state": name,
            "state_index": result.get("state_index"),
            "description": definition.get("description", ""),
            "reasons": list(result.get("reasons") or []),
            "missing": missing,
            "missing_detail": [
                {
                    "key": key,
                    "produced_by": ((view.get("evidence_sources") or {}).get(key) or {}).get("produced_by") or [],
                    "note": ((view.get("evidence_sources") or {}).get(key) or {}).get("note") or "",
                }
                for key in missing
            ],
            "next_action": definition.get("next_action", ""),
            "metrics": {key: evidence.get(key) for key in (view.get("evidence_sources") or {}) if key in evidence},
            "criteria_version": criteria.get("version"),
            "scope": scope,
            "matched": result.get("matched"),
            "trace": result.get("trace"),
        }

        record = build_state_record(
            qubit=qubit,
            state_result=state,
            evidence=evidence,
            sources=sources,
            conflicts=conflicts,
            criteria_version=criteria.get("version"),
            machine=view,
        )
        record["scope"] = {"type": scope, "qubits": [qubit], "coupler": None}
        validity = record_validity(record)
        ttl = ttl_for(name, view)

        return {
            "success": True,
            "name": qubit,
            "scope": scope,
            "state": state,
            "evidence": evidence,
            "evidence_sources": sources,
            "conflicts": conflicts,
            "drill_evidence": drill,
            "records": {
                "considered": derived.get("considered", 0),
                "ignored": derived.get("ignored", 0),
                "ignored_runs": derived.get("ignored_runs", []),
                "limit": limit,
            },
            "plan": {
                "state": name,
                # 与单比特一致：missing 是 [{key, produced_by}] 而不是裸字符串，
                # 前端直接拼「还缺证据：drag_delta（sq.drag_calibrate）」。
                "missing": state["missing_detail"],
                "next_action": definition.get("next_action", ""),
                "evidence_sources": view.get("evidence_sources") or {},
            },
            "state_version": state_version(view),
            "ttl_s": ttl,
            "expires_at": record.get("expires_at"),
            "valid": validity.get("valid"),
            "validity": validity,
            "edges": edges_for(name, view),
            "record": record,
            "prerequisite": spec.get("prerequisite"),
        }

    # --- pair（双比特 CZ）scope：结构 + 判据可跑，执行层留 HOLD（设计稿 §8 / BACKLOG O5） ---

    def _pair_qubit_states(
        self,
        records: List[Dict[str, Any]],
        qubits: List[str],
        overrides: Any,
    ) -> List[Dict[str, Any]]:
        """逐个比特跑与 `/qubit/state` 完全相同的推导链（只读，不写盘）。

        pair 的前置判定要的是「两个比特各自到哪一态」，所以这里复用同一条链路
        （台账 → 证据 → 状态 → 结论记录），避免 pair 视图与单比特视图对同一比特
        说出两个不同的状态。
        """
        from services.common.qubit_state import derive_state
        from services.common.state_evidence import evidence_from_records, merge_evidence
        from services.common.state_machine import build_state_record, record_validity

        rows: List[Dict[str, Any]] = []
        for qubit in qubits:
            name = str(qubit)
            derived = evidence_from_records(records, qubit=name)
            scoped = overrides.get(name) if isinstance(overrides, dict) else None
            evidence, sources = merge_evidence(derived, scoped if isinstance(scoped, dict) else None)
            # 演练证据也要并进来：否则 pair 视图看到的前置态会和 `/qubit/state` 说的不一致
            evidence, sources, conflicts, _drill = self._merge_drill(
                name, evidence, sources, derived.get("conflicts", [])
            )
            state = derive_state(evidence)
            record = build_state_record(
                qubit=name,
                state_result=state,
                evidence=evidence,
                sources=sources,
                conflicts=conflicts,
                criteria_version=state.get("criteria_version"),
            )
            rows.append(
                {
                    "qubit": name,
                    "state": state.get("state"),
                    "state_index": state.get("state_index"),
                    "description": state.get("description"),
                    "validity": record_validity(record),
                    "conflicts": conflicts,
                    "record": record,
                }
            )
        return rows

    def _pair_evidence(self, records: List[Dict[str, Any]], qubits: List[str], overrides: Any):
        """pair 证据 = 台账里 CZ 类记录 + 调用方显式覆盖（覆盖优先，来源标 override）。"""
        from services.common.pair_state import evidence_from_pair_records

        derived = evidence_from_pair_records(records, qubits)
        evidence = dict(derived.get("evidence") or {})
        sources = {k: dict(v) for k, v in (derived.get("sources") or {}).items()}
        if isinstance(overrides, dict):
            flat = overrides.get("pair")
            merged = flat if isinstance(flat, dict) else overrides
            for key, value in merged.items():
                if key in ("pair",):
                    continue
                if isinstance(value, dict) and "value" in value:
                    evidence[str(key)] = value.get("value")
                    sources[str(key)] = {
                        "source": "override",
                        "measured_at": value.get("measured_at"),
                        "note": value.get("note"),
                    }
                else:
                    evidence[str(key)] = value
                    sources[str(key)] = {"source": "override"}
        return derived, evidence, sources

    def _pair_context(self, data: Dict[str, Any]):
        """公共请求解析：pair 名 / 比特 / 耦合器 / 台账 / 前置 / 状态结论记录。

        返回 ``(error, ctx)``：``error`` 非空时直接把它当响应返回。
        """
        from services.common.pair_state import (
            build_pair_record,
            derive_pair_state,
            derive_pair_state_declarative,
            pair_prerequisites,
            normalize_pair,
        )
        from services.common.runrecord import RunRecordWriter
        from services.common.state_machine import SCOPE_PAIR, load_state_machine, scope_specs

        try:
            pair = normalize_pair(data)
        except ValueError as exc:
            return {"success": False, **error_envelope("validation_error", str(exc))}, None
        try:
            limit = int(data.get("limit", 200))
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 2000))

        records = RunRecordWriter().list_records(limit=limit)
        rows = self._pair_qubit_states(records, pair["qubits"], data.get("evidence"))
        prerequisites = pair_prerequisites(
            [{"qubit": row["qubit"], "state": row["state"]} for row in rows]
        )
        derived, evidence, sources = self._pair_evidence(records, pair["qubits"], data.get("evidence"))
        evidence, sources, conflicts, drill = self._merge_drill_pair(pair["qubits"], evidence, sources)
        # 判定引擎按 scope 声明走：config = 声明式（state_machine.json 的 when），
        # legacy = pair_state.py 里手写的链式递进（回退用）。
        engine = str((scope_specs(load_state_machine()).get(SCOPE_PAIR) or {}).get("engine") or "legacy")
        if engine == "config":
            state = derive_pair_state_declarative(evidence, prerequisites=prerequisites)
        else:
            state = derive_pair_state(evidence, prerequisites=prerequisites)
        record = build_pair_record(
            qubits=pair["qubits"],
            state_result=state,
            evidence=evidence,
            sources=sources,
            conflicts=conflicts,
            criteria_version=state.get("criteria_version"),
            coupler=pair["coupler"],
        )
        return None, {
            "pair": pair,
            "limit": limit,
            "records": records,
            "rows": rows,
            "prerequisites": prerequisites,
            "derived": derived,
            "evidence": evidence,
            "sources": sources,
            "conflicts": conflicts,
            "drill": drill,
            "state": state,
            "record": record,
        }

    def _handle_qubit_scopes(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """当前芯片启用了哪些 scope、每个 scope 的态/边与启用依据。只读、不碰硬件。

        回答的是「状态图为什么长这样」：结构表声明了哪些 scope，这台机器的能力标签
        满足哪些，被人工覆盖了哪些。前端据此只画**启用**的 scope，而不是画空图。
        """
        from services.common.machine_profile import summarize

        try:
            return summarize()
        except Exception as exc:  # noqa: BLE001 - 统一错误语义
            return {"success": False, **error_envelope("internal_error", str(exc))}

    def _handle_qubit_pair_state_table(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """pair 状态机全表（六态 + 13 条边 + 三个 pair 判据 + 执行能力）。只读。"""
        from services.common.state_machine import state_table_extended

        try:
            table = state_table_extended(scope="pair")
        except Exception as exc:  # noqa: BLE001 - 统一错误语义
            return {"success": False, **error_envelope("internal_error", str(exc))}
        return {"success": True, "scope": "pair", **table}

    def _handle_qubit_pair_state(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """pair 状态自查：两比特前置 + CZ 证据 → pair 状态（**只读，不碰硬件**）。

        请求：{"qubits": ["q0","q1"], "coupler": 2, "limit": 200,
               "evidence": {"pair": {"cphase": 3.14}}}
        返回：{"success": true, "scope": "pair", "pair": "q0+q1", "state": {...},
               "prerequisites": {...}, "evidence": {...}, "records": {...},
               "validity": {...}, "edges": [...], "record": {...}, "execution": {...}}
        """
        from services.common.pair_state import execution_capability
        from services.common.state_machine import (
            SCOPE_PAIR,
            edges_for,
            machine_for_scope,
            record_validity,
            state_version,
        )

        error, ctx = self._pair_context(data)
        if error:
            return error
        assert ctx is not None
        record = ctx["record"]
        view = machine_for_scope(SCOPE_PAIR)
        validity = record_validity(record)
        state = ctx["state"]
        return {
            "success": True,
            "scope": SCOPE_PAIR,
            "name": ctx["pair"]["pair"],
            "pair": ctx["pair"]["pair"],
            "qubits": ctx["pair"]["qubits"],
            "coupler": ctx["pair"]["coupler"],
            "state": state,
            "prerequisites": ctx["prerequisites"],
            "qubit_states": [
                {
                    "qubit": row["qubit"],
                    "state": row["state"],
                    "state_index": row["state_index"],
                    "validity": row["validity"],
                }
                for row in ctx["rows"]
            ],
            "evidence": ctx["evidence"],
            "evidence_sources": ctx["sources"],
            "conflicts": ctx.get("conflicts") or [],
            "drill_evidence": ctx.get("drill") or {},
            "records": {
                "considered": ctx["derived"].get("considered", 0),
                "ignored": ctx["derived"].get("ignored", 0),
                "ignored_runs": ctx["derived"].get("ignored_runs", []),
                "limit": ctx["limit"],
            },
            "state_version": state_version(view),
            "expires_at": record.get("expires_at"),
            "valid": validity.get("valid"),
            "validity": validity,
            "edges": edges_for(state["state"], view),
            "record": record,
            "execution": execution_capability(),
        }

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
        from services.common.pair_state import execution_capability, pair_name
        from services.common.router import route
        from services.common.state_machine import (
            SCOPE_PAIR,
            edges_for,
            machine_for_scope,
        )
        from services.common.template_store import TemplateStore

        from services.common.metrics import load_criteria

        error, ctx = self._pair_context(data)
        if error:
            return error
        assert ctx is not None
        record = ctx["record"]
        qubits = ctx["pair"]["qubits"]
        coupler = ctx["pair"]["coupler"]

        machine = machine_for_scope(SCOPE_PAIR)
        # 出厂模板在 config 的 pair 段里（目前为空），实测成功率/晋退状态在
        # data/state_ledger；合进来 G1/G2 才有可能命中（读盘失败不影响判定）。
        try:
            effective = TemplateStore().merged(machine)
            if effective:
                machine = dict(machine)
                machine["templates"] = effective
        except Exception:  # noqa: BLE001 - 模板库不可用不阻断判定（退化成 G3）
            pass

        try:
            criteria_version = load_criteria().get("version")
        except Exception:  # noqa: BLE001
            criteria_version = record.get("criteria_version")

        actions = data.get("actions") or data.get("choices")
        if not actions:
            actions = [
                {"fn": edge["action"]["fn"], "edge_id": edge["id"]}
                for edge in edges_for(record["state"], machine)
                if edge.get("action", {}).get("fn")
            ]

        environment = {"actuation": self._actuation_flags(), "machine": machine}
        decision = route(
            state=record,
            actions=actions,
            criteria=criteria_version,
            history=self._route_history(ctx["records"]),
            environment=environment,
            machine=machine,
        )

        execution = execution_capability()
        original = decision.get("decision")
        original_branch = decision.get("branch")
        chosen = decision.get("chosen_action")
        if isinstance(chosen, dict) and isinstance(chosen.get("params"), dict):
            params = dict(chosen["params"])
            for key, value in list(params.items()):
                if value == "$qubits":
                    params[key] = list(qubits)
                elif value == "$coupler":
                    params[key] = coupler
                elif value == "$qubit":
                    params[key] = pair_name(qubits)
            chosen = dict(chosen)
            chosen["params"] = params
            decision["chosen_action"] = chosen

        # 执行层是否解锁由 `execution["executable"]`（唯一真源：
        # config/lab_criteria.json → capabilities.two_qubit_vendor.dsl_support）决定。
        #   - 未解锁（executable=false）：除 reject（G0）外一律改判 hold + G4 + needs_human；
        #   - 已解锁（executable=true）：保留 Router 原判定，只补齐 execution 说明字段。
        executable = bool(execution.get("executable"))
        if original != "reject":
            reason = decision.get("reason") or ""
            decision["router_decision"] = original
            decision["router_branch"] = original_branch
            decision["requires_dsl_extension"] = bool(execution.get("requires_dsl_extension"))
            decision["executable"] = executable
            decision["dsl_gap"] = execution.get("dsl_gap")
            decision["blocked_by"] = execution.get("blocked_by")
            if not executable:
                decision["decision"] = "hold"
                decision["branch"] = "G4"
                decision["needs_human"] = True
                decision["reason"] = (
                    "pair scope 的执行层留 HOLD：CZ 动作落在厂商 DCZTuner 的类方法上，"
                    "DSL 还表达不了「2 比特 + 1 耦合器」（dsl_support=false）。"
                    + ("原判定：" + str(original) + "/" + str(original_branch) + "。" if original else "")
                    + (reason if reason else "")
                )
            else:
                decision["needs_human"] = bool(decision.get("needs_human"))
                decision["execution_note"] = (
                    "CZ 执行层已解锁（dsl_support=true）：执行入口是词表项 cz.dcz，"
                    "按边的 probe 参数分阶段取证据；原判定保留在 router_decision/router_branch。"
                )
                decision["reason"] = (
                    ("原判定：" + str(original) + "/" + str(original_branch) + "。" if original else "")
                    + (reason if reason else "")
                )

        return {
            "success": True,
            "scope": SCOPE_PAIR,
            "name": ctx["pair"]["pair"],
            "pair": ctx["pair"]["pair"],
            "qubits": qubits,
            "coupler": coupler,
            "state": ctx["state"],
            "prerequisites": ctx["prerequisites"],
            "criteria_version": criteria_version,
            "execution": execution,
            "evidence": ctx["evidence"],
            "evidence_sources": ctx["sources"],
            "conflicts": ctx.get("conflicts") or [],
            "drill_evidence": ctx.get("drill") or {},
            **decision,
        }

    def _route_history(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """从执行台账汇总 Router 用的历史摘要（纯计算，不写盘）。

        返回：
          * ``attempts`` —— 每个厂商函数的累计尝试次数；
          * ``consecutive_failures`` —— 末尾连续失败次数；
          * ``success_streak`` —— 末尾连续成功次数（判定「近期稳定」用）；
          * ``evidence_ref`` —— 最近若干条 run_id，供评审点回原始数据。
        """
        from services.common.state_evidence import functions_of

        ordered = sorted(
            records or [],
            key=lambda rec: str(rec.get("started_at") or rec.get("finished_at") or ""),
        )
        attempts: Dict[str, int] = {}
        failures: Dict[str, int] = {}
        streaks: Dict[str, int] = {}
        refs: List[str] = []
        for rec in ordered:
            ok = str(rec.get("status") or "").lower() in ("success", "completed", "ok")
            run_id = rec.get("run_id")
            if run_id and str(run_id) not in refs:
                refs.append(str(run_id))
            for fn in functions_of(rec):
                attempts[fn] = attempts.get(fn, 0) + 1
                if ok:
                    streaks[fn] = streaks.get(fn, 0) + 1
                    failures[fn] = 0
                else:
                    streaks[fn] = 0
                    failures[fn] = failures.get(fn, 0) + 1
        return {
            "attempts": attempts,
            "consecutive_failures": failures,
            "success_streak": streaks,
            "evidence_ref": refs[-20:],
        }

    # ── 模板库（P3 / BACKLOG O4） ──────────────────────────────────────────
    def _template_store(self):
        from services.common.template_store import TemplateStore

        return TemplateStore()

    def _handle_qubit_templates(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """模板库全表（**只读**）：出厂模板 + 运行期实例，带平滑后的成功率。"""
        try:
            store = self._template_store()
            machine = store._structure()
            items = store.merged(machine)
            return {
                "success": True,
                "count": len(items),
                "templates": items,
                "stats": __import__("services.common.templates", fromlist=["stats"]).stats(items),
                "store": {"path": store.path, "instances": len(store.instances())},
            }
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}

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
        edge = str(data.get("edge") or data.get("edge_id") or "").strip()
        fn = data.get("fn") or data.get("function")
        success = data.get("success")
        if not edge or not fn:
            return {
                "success": False,
                **error_envelope("validation_error", "edge 与 fn 都要给"),
            }
        if not isinstance(success, bool):
            return {
                "success": False,
                **error_envelope("validation_error", "success (bool) is required"),
            }
        try:
            store = self._template_store()
            result = store.record_run(
                edge=edge,
                fn=str(fn),
                success=success,
                params=data.get("params") if isinstance(data.get("params"), dict) else None,
                scope=str(data.get("scope") or "qubit"),
                source=str(data.get("source") or "loop"),
                run_id=data.get("run_id"),
                note=str(data.get("note") or ""),
            )
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}
        if not result.get("ok"):
            return {
                "success": False,
                **error_envelope("validation_error", str(result.get("detail") or result.get("error"))),
            }
        template = result["template"]
        return {
            "success": True,
            "template": template,
            "transition": result.get("transition") or "",
            "promoted": bool(result.get("promoted")),
            "degraded": bool(result.get("degraded")),
        }

    def _handle_qubit_template_outcome(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """记一次实测结果（**写盘**：只更新模板库，不碰硬件/台账）。

        请求：{"template_id": "T-...", "success": true, "run_id": "run-...", "limit": null}
        也可用 {"edge": "a->b", "fn": "sq.piamp"} 定位模板。
        """
        success = data.get("success")
        if not isinstance(success, bool):
            return {
                "success": False,
                **error_envelope("validation_error", "success (bool) is required"),
            }
        try:
            store = self._template_store()
            result = store.record_outcome(
                success,
                template_id=data.get("template_id") or data.get("id"),
                edge=data.get("edge"),
                fn=data.get("fn") or data.get("function"),
                run_id=data.get("run_id"),
            )
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}
        if not result.get("ok"):
            return {
                "success": False,
                **error_envelope("not_found", str(result.get("detail") or result.get("error"))),
                "candidates": result.get("templates") or [],
            }
        template = result["template"]
        return {
            "success": True,
            "template": template,
            "transition": result.get("transition") or "",
            "promoted": bool(result.get("promoted")),
            "degraded": bool(result.get("degraded")),
        }

    def _handle_qubit_template_refresh(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """按 RunRecord 台账批量更新成功率（§9.2：成功且有数据集才计入）。"""
        try:
            limit = int(data.get("limit", 500))
        except (TypeError, ValueError):
            limit = 500
        limit = max(1, min(limit, 5000))
        try:
            store = self._template_store()
            result = store.refresh_from_records(limit=limit)
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}
        if not result.get("ok"):
            return {
                "success": False,
                **error_envelope("internal_error", str(result.get("detail") or result.get("error"))),
            }
        return {
            "success": True,
            "applied": result.get("applied", 0),
            "skipped": result.get("skipped", 0),
            "transitions": result.get("transitions", []),
            "skipped_detail": result.get("skipped_detail", []),
            "store": store.summary(),
        }

    def _handle_qubit_template_retire(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """出库（status → retired，保留历史）。"""
        template_id = data.get("template_id") or data.get("id")
        if not template_id:
            return {
                "success": False,
                **error_envelope("validation_error", "template_id is required"),
            }
        try:
            result = self._template_store().retire(str(template_id), reason=str(data.get("reason") or ""))
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}
        if not result.get("ok"):
            return {"success": False, **error_envelope("not_found", str(template_id))}
        return {"success": True, "template": result["template"]}

    def _handle_qubit_template_reset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """清空运行期实例（出厂模板不受影响）。"""
        try:
            result = self._template_store().reset()
        except Exception as exc:
            return {"success": False, **error_envelope("internal_error", str(exc))}
        return {"success": bool(result.get("ok"))}

    def _handle_qubit_route(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """路由判定（设计稿 §10.3 / BACKLOG O3 · P2）：候选动作 → 唯一准入判定。

        **纯计算，不执行**：不碰硬件、不写台账、不问 LLM。判到 G3（ask_llm）时，
        由上层去调 LLM，且只能选 ``allowed_edges`` 里的动作（不变式③）。

        请求：{"name": "q0", "actions": [{"fn": "sq.spectroscopy", "intent": "..."}], "limit": 200}
        返回：{"success": true, "decision": ..., "branch": ..., "allowed_edges": [...],
               "chosen_action": {...}, "reason": ..., "gates": [...], "needs_human": ...}
        """
        from services.common.metrics import load_criteria
        from services.common.qubit_state import derive_state
        from services.common.runrecord import RunRecordWriter
        from services.common.state_evidence import evidence_from_records, merge_evidence
        from services.common.machine_profile import profile_machine
        from services.common.state_machine import (
            build_state_record,
            edges_for,
        )
        from services.common.router import route

        name = data.get("name") or data.get("qubit")
        if not name:
            return {
                "success": False,
                **error_envelope("validation_error", "name (qubit) is required"),
            }
        try:
            limit = int(data.get("limit", 200))
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 2000))

        records = RunRecordWriter().list_records(limit=limit)
        derived = evidence_from_records(records, qubit=str(name))
        overrides = data.get("evidence")
        if not isinstance(overrides, dict):
            overrides = None
        evidence, sources = merge_evidence(derived, overrides)
        evidence, sources, conflicts, drill = self._merge_drill(
            str(name), evidence, sources, derived.get("conflicts", [])
        )
        state = derive_state(evidence)

        # 状态结论记录：和 /qubit/state 同一条链路，保证两边看到的态一致
        record = build_state_record(
            qubit=str(name),
            state_result=state,
            evidence=evidence,
            sources=sources,
            conflicts=conflicts,
            criteria_version=state.get("criteria_version"),
        )
        # 按芯片能力裁过的结构表：被 edge_overrides 禁用的边在这里就消失，
        # 于是 Router 的 G0 会天然拒绝（不需要在路由里再写一遍禁用逻辑）。
        machine = profile_machine()
        # 出厂模板在 config 里，实测成功率/晋退状态在 data/state_ledger；
        # 这里把运行期实例合进来，G1/G2 才有可能命中（读盘失败不影响判定）。
        try:
            from services.common.template_store import TemplateStore

            effective = TemplateStore().merged(machine)
            if effective:
                machine = dict(machine)
                machine["templates"] = effective
        except Exception:
            pass
        current_state = str(record.get("state") or "unknown")

        actions = data.get("actions")
        if not isinstance(actions, list) or not actions:
            # 没给候选动作 → 按当前态的合法边 A(s) 生成候选
            actions = []
            for edge in edges_for(current_state, machine):
                edge_action = edge.get("action") or {}
                actions.append({
                    "fn": edge_action.get("fn"),
                    "edge_id": edge.get("id"),
                    "intent": edge.get("note") or edge.get("semantic"),
                })

        try:
            criteria_version = load_criteria().get("version")
        except Exception:
            criteria_version = state.get("criteria_version")

        decision = route(
            record,
            actions,
            criteria={"version": criteria_version},
            history=self._route_history(records),
            environment={
                "actuation": self._actuation_flags(),
                "machine": machine,
            },
            machine=machine,
        )
        return {
            "success": True,
            "name": str(name),
            "state": current_state,
            "criteria_version": criteria_version,
            "evidence": evidence,
            "evidence_sources": sources,
            "conflicts": conflicts,
            "drill_evidence": drill,
            **decision,
        }

    def _handle_qubit_state_table(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """比特状态机全表（**只读、纯函数、不碰硬件**）。

        返回状态序列、每个状态的说明、下一步动作、每类证据由哪个实验产出，
        以及"每个状态再往前一步缺哪些证据"。前端的状态转移图直接用这份表，
        避免在前端硬编码状态机（状态机口径只在 `services/common/qubit_state.py`）。

        结构部分（合法边 A(s)、三道闸门、结构版本、每态 TTL）来自
        `config/state_machine.json`，由 `services/common/state_machine.py` 读取；
        旧字段一字不改地保留（只增不改）。
        """
        from services.common.machine_profile import profile_machine
        from services.common.state_machine import state_table_extended

        # 按芯片能力裁过的结构表（没有 device_capabilities.json 时与裸结构表一致）
        machine = profile_machine()
        scope = str(data.get("scope") or "").strip().lower() or "qubit"
        if scope != "qubit":
            from services.common.machine_profile import resolve_machine

            try:
                machine = resolve_machine(scope)
            except ValueError as exc:
                return {"success": False, **error_envelope("scope_disabled", str(exc))}
        table = state_table_extended(machine=machine, scope=scope)
        return {
            "success": True,
            **table,
        }

    def _handle_qubit_capabilities(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """能力探测：当前安装里哪些实验函数真正可用。

        背景：本机 lqms 被 .pyd 遮蔽（sq_nodes.pyd 2026-04-21 遮蔽 sq_nodes.py 2026-09-08），
        导致 sq.spectroscopy_iq / time_rabi / iqcenter 等源码里有、运行时没有，
        且**重启服务无效**。本端点用静态 AST 比对给出清单（只读、不碰硬件）。
        """
        from services.common.capabilities import capability_report

        report = capability_report()
        return {"success": True, **report}

    def _handle_qubit_probe_transition(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """探测比特跃迁频率（Qubit Port 语义操作）。

        请求：{"name": "q7ld3", "df": 0.3, "method": "pidf", "task_id": "..."}
        默认走 sq.pidf(update=False)：不让厂商函数回写 f10/fread（避免静默副作用）。
        受 allow_execute 写闸门与硬件通道约束。
        """
        from .port import QubitPort

        qubit = data.get("name") or data.get("qubit")
        if not qubit:
            return {"success": False, "error": "name (qubit) is required"}
        try:
            df = float(data.get("df", 0.3))
        except (TypeError, ValueError):
            return {"success": False, "error": "df must be a number"}
        port = QubitPort(self)
        result = port.probe_transition(
            qubit,
            df=df,
            task_id=data.get("task_id"),
            timeout=int(data.get("timeout", 300)),
            method=str(data.get("method", "pidf")),
        )
        return result

    def _handle_qubit_runs(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """最近的执行审计记录（RunRecord 列表，可按条件过滤）。

        用于回答"那次实验对应哪份数据 / 有没有绕过治理"。
        过滤条件（阶段 18）：`qubit`、`status`（规范状态或生命周期值）、`source`、
        `dataset_id`、`trace_id`、`since`/`until`（epoch 秒或 ISO 串）。
        """
        from services.common.runrecord import (
            RunRecordWriter,
            collapse_records,
            filter_records,
        )
        from services.common.governance import summarize_governance

        try:
            limit = int(data.get("limit", 50))
        except (TypeError, ValueError):
            limit = 50
        limit = max(1, min(limit, 2000))
        criteria = {
            "qubit": data.get("qubit") or data.get("qubits"),
            "status": data.get("status"),
            "source": data.get("source"),
            "dataset_id": data.get("dataset_id") or data.get("dataset"),
            "trace_id": data.get("trace_id") or data.get("traceId"),
            "since": data.get("since"),
            "until": data.get("until"),
        }
        active = {k: v for k, v in criteria.items() if v not in (None, "", [])}
        writer = RunRecordWriter()
        # 一次异步执行会先落 queued、跑完再追加完成记录（同一个 run_id）；
        # 读侧按 run_id 取最后一条，否则同一执行会出现两次。
        # list_records 是"新→旧"，先翻成时间顺序再去重，最后再翻回来保持响应顺序。
        # 有过滤条件时多读一些再筛（否则一条老 trace 会被 limit 截掉、查不到）。
        scan = limit * 10 if active else limit * 3
        scan = max(1, min(scan, 5000))
        created_order = list(reversed(writer.list_records(limit=scan)))
        records = collapse_records(created_order)
        if active:
            records = filter_records(records, **criteria)
        records = records[-limit:]
        records.reverse()

        return {
            "success": True,
            "count": len(records),
            "directory": writer.directory,
            "governance": summarize_governance(records),
            "trace_id": active.get("trace_id"),
            "filters": active,
            "records": records,
        }

    def _handle_qubit_writer(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """单写者状态（阶段 2 第三批）。

        返回当前模式、队列深度、影子观测统计与最近 RunRecord 的治理覆盖率。
        """
        from services.quantum_service.writer import resolve_writer_mode

        mode = resolve_writer_mode(self._actuation_flags())
        stats = self._writer.stats(mode=mode)
        shadow = self._writer.shadow_summary()
        return {
            "success": True,
            "mode": mode,
            "modes": ["off", "shadow", "enforce"],
            "stats": stats,
            "shadow": shadow,
            # 写闸门当前状态（allow_execute / allow_set_params）：单写者模式之外
            # 的另一道闸，一并暴露，方便调用方一眼看出「现在能不能写」。
            "actuation": self._actuation_flags(),
            "hint": (
                "writer_mode 在 config/fallback_config.json 的 quantum_service.actuation 下配置，"
                "每请求读取（热生效）；默认 shadow 只观测不改变执行路径"
            ),
        }

    def _handle_qubit_profile(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """设备画像（阶段 3 第一批；阶段 3 后续 ② 支持自动刷新）。

        读 `config/device_profile.json`（只读文件，不连设备、不下发实验）：
        - `?name=<qubit>` 返回该比特的画像条目；
        - 不带 name 返回画像摘要（版本、session、比特列表、校验问题）；
        - `?refresh=1` 额外从 `/qubit/registry` 回填画像（只读寄存器，不改硬件），
          结果写到 data 目录快照文件，**不改 config 目录**（配置目录由人维护）。
        """
        from services.common.profile import load_profile, profile_report, qubit_entry

        profile = load_profile()
        name = str(data.get("name") or data.get("qubit") or "").strip()

        refresh = str(data.get("refresh") or "").strip().lower() in ("1", "true", "yes", "on")
        if refresh:
            refresh_result = self._refresh_device_profile(profile, name)
            profile = refresh_result["profile"]
            if name:
                entry = qubit_entry(profile, name)
                return {
                    "success": True,
                    "name": name,
                    "entry": entry,
                    "session": profile.get("session", []),
                    "refreshed": refresh_result["refreshed"],
                    "snapshot_path": refresh_result["snapshot_path"],
                    "errors": refresh_result["errors"],
                }
            report = profile_report(profile)
            return {
                "success": True,
                **report,
                "refreshed": refresh_result["refreshed"],
                "snapshot_path": refresh_result["snapshot_path"],
                "errors": refresh_result["errors"],
            }

        if name:
            entry = qubit_entry(profile, name)
            if not entry:
                return {
                    "success": False,
                    "error": f"画像里没有比特 {name}",
                    "available": profile_report(profile)["qubits"],
                }
            return {"success": True, "name": name, "entry": entry, "session": profile.get("session", [])}
        report = profile_report(profile)
        return {"success": True, **report}

    def _refresh_device_profile(
        self,
        profile: Dict[str, Any],
        only: str = "",
    ) -> Dict[str, Any]:
        """从 /qubit/registry 回填设备画像，写 data 目录快照（不改 config）。

        只读寄存器，不下发实验，不改硬件。
        """
        import json as _json
        import os as _os
        import tempfile as _tempfile

        from services.common.profile import merge_registry

        qubits = list((profile.get("qubits") or {}).keys())
        if only:
            qubits = [only]
        refreshed: List[str] = []
        errors: List[str] = []
        for qubit in qubits:
            try:
                payload = self._handle_qubit_registry({"name": qubit})
                # 注意：_handle_qubit_registry 成功时返回 {"name","session_path","registry","source"}，
                # **没有 success 字段**；早期这里误判 payload["success"]，导致真机上画像刷新全部
                # 被当成"读取失败"，profile 永远不会更新。
                if not isinstance(payload, dict) or payload.get("error"):
                    errors.append(
                        f"{qubit}: registry 读取失败"
                        + (f"（{payload.get('error')}）" if isinstance(payload, dict) else "")
                    )
                    continue
                if not isinstance(payload.get("registry"), dict):
                    errors.append(f"{qubit}: registry 内容为空")
                    continue
                merge_registry(profile, qubit, payload, overwrite=True)
                refreshed.append(qubit)
            except Exception as exc:  # 读不到就跳过，不影响其它比特
                errors.append(f"{qubit}: {exc}")

        profile["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        # 快照写到 data 目录（可写、可随时重生成）；data 目录不可写时降级到临时目录
        snapshot_path = ""
        server_dir = _os.path.dirname(
            _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
        )
        candidates = [
            _os.path.join(server_dir, "data", "device_profile_snapshot.json"),
            _os.path.join(_tempfile.gettempdir(), "qmclaw-device-profile",
                         "device_profile_snapshot.json"),
        ]
        for candidate in candidates:
            try:
                _os.makedirs(_os.path.dirname(candidate), exist_ok=True)
                with open(candidate, "w", encoding="utf-8") as fh:
                    _json.dump(profile, fh, ensure_ascii=False, indent=2)
                snapshot_path = candidate
                break
            except Exception as exc:
                errors.append(f"快照写入失败({candidate}): {exc}")
        if not snapshot_path:
            snapshot_path = ""

        return {
            "profile": profile,
            "refreshed": refreshed,
            "errors": errors,
            "snapshot_path": snapshot_path,
        }

    def _get_replay_store(self):
        """整个服务共用一个 ReplayStore 实例。

        必须是**同一个实例**：写侧一旦降级（目录不可写 → 临时目录），
        读侧也要跟着读那个目录；每次新建实例会让"刚录的 fixture 读不到"。
        """
        from services.common.replay import ReplayStore

        store = getattr(self, "_replay_store_obj", None)
        if store is None:
            store = ReplayStore()
            self._replay_store_obj = store
        return store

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
        from services.common.replay import (
            ReplayStore,
            parse_calls,
            record_fixture,
            replay_fixture,
            simulate,
        )

        action = str(data.get("action") or data.get("mode") or "simulate").strip().lower()
        store = self._get_replay_store()

        if action == "list":
            return {
                "success": True,
                "directory": store.directory,
                "fixtures": store.list_fixtures(int(data.get("limit", 50) or 50)),
            }

        if action == "record":
            fixture = record_fixture(
                code=str(data.get("code") or ""),
                registry_before=data.get("registry_before"),
                registry_after=data.get("registry_after"),
                qubits=data.get("qubits"),
                dataset_ids=data.get("dataset_ids"),
                run_id=data.get("run_id"),
                trace_id=data.get("trace_id"),
                task_id=data.get("task_id"),
                source=str(data.get("source") or "execute"),
                status=str(data.get("status") or "unknown"),
                stdout=str(data.get("stdout") or ""),
            )
            path = store.save(fixture)
            return {
                "success": path is not None,
                "fixture_id": fixture["fixture_id"],
                "path": path,
                "directory": store.directory,
                "recorded": True,
            }

        if action == "replay":
            fixture_id = str(data.get("fixture_id") or "").strip()
            fixture = store.load(fixture_id) if fixture_id else None
            if not fixture:
                return {
                    "success": False,
                    "error": f"找不到 fixture {fixture_id}",
                    "available": [f.get("fixture_id") for f in store.list_fixtures(50)],
                }
            return {"success": True, **replay_fixture(fixture)}

        # simulate
        code = str(data.get("code") or "")
        if not code:
            return {"success": False, "error": "code is required"}
        result = simulate(
            code,
            data.get("registry"),
            session=data.get("session"),
        )
        return {
            "success": True,
            "action": "simulate",
            "parsed_calls": parse_calls(code),
            **result,
        }

    def _handle_mode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理模式切换请求

        切到 online/auto 时清掉永久降级并实际尝试连接，响应带 connected 与失败原因，
        不再静默假成功。
        """
        # GET 请求（无 mode 参数）返回当前状态
        if "mode" not in data:
            return {
                "success": True,
                "mode": self._get_mode(),
                "connected": self._labrad is not None and self._labrad.connected,
                "offline_available": self._offline_provider is not None and self._offline_provider.is_available,
            }

        mode = data["mode"]
        if not self._set_mode(mode):
            return {
                "success": False,
                "error": f"Invalid mode: {mode}",
                "current_mode": self._get_mode(),
            }

        result: Dict[str, Any] = {
            "success": True,
            "mode": self._get_mode(),
            "offline_available": self._offline_provider is not None and self._offline_provider.is_available,
        }

        if mode == self.Mode.OFFLINE:
            result["connected"] = False
            return result

        # 清掉 DEGRADED_PERMANENT，否则 _ensure_connected 第一行就 return False
        if self._fallback.is_degraded:
            self._fallback.reset()

        connected = self._ensure_connected()
        result["connected"] = connected
        if not connected:
            result["success"] = False
            result["error"] = self._labrad._init_error if self._labrad and self._labrad._init_error else (
                self._fallback.last_error or "LabRAD connection failed"
            )
        return result

    def _get_fallback_message(self) -> str:
        """获取降级模式提示信息"""
        if self._fallback.is_connected:
            return ""
        if self._fallback.is_permanently_degraded:
            return f"LabRAD 不可用（已停止重连）。最后错误：{self._fallback.last_error or '未知错误'}"
        if self._fallback.is_degraded:
            return f"LabRAD 连接中断，正在尝试重连（{self._fallback.retry_count}/{self._fallback._max_retry_attempts}）..."
        return "LabRAD 未连接"

    def _handle_connect(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """手动触发连接或重连"""
        from ..common.session import parse_session_path

        session_path, session_error = parse_session_path(data.get("session_path"))
        if session_error:
            return {
                **error_envelope("validation_error", session_error, success=False),
            }

        timeout = data.get("timeout", 60)

        # 人工确认现场安全后，允许清除卡死标记
        if data.get("reset_stuck"):
            if self._exec_stuck:
                _log(f"[STUCK] Cleared by operator request: {self._exec_stuck}")
                self._exec_stuck = None
            self._release_busy()

        with self._labrad_lock:
            # 如果已经连接且用户没有指定新路径，直接返回成功
            if self._labrad is not None and self._labrad.connected and session_path is None:
                return {
                    "success": True,
                    "message": "Already connected to LabRAD",
                    "session_path": self._labrad.session_path,
                    "qubit_count": len(self._labrad.qubits),
                }

            # 手动重连（重置重试计数）
            if self._labrad is None:
                try:
                    from .labrad_client import LabRADClient
                    self._labrad = LabRADClient()
                except Exception as e:
                    return {"success": False, "error": f"Failed to create LabRAD client: {e}"}

            # 重置降级状态
            self._fallback.reset()
            self._fallback.set_state(ConnectionState.CONNECTING)

            success = self._labrad.initialize(session_path, timeout)

            if success:
                self._init_started = True
                self._fallback.on_connection_success()
                self._load_fallback_data()
                return {
                    "success": True,
                    "message": "Connected to LabRAD",
                    "session_path": self._labrad.session_path,
                    "qubit_count": len(self._labrad.qubits),
                }
            else:
                error_msg = self._labrad._init_error or "Unknown error"
                self._fallback.on_connection_failed(error_msg)
                self._fallback.start_reconnect_timer(self._do_reconnect)
                return {
                    "success": False,
                    "error": error_msg,
                    "fallback_mode": True,
                    "fallback_message": self._get_fallback_message(),
                }

    def _handle_status(self) -> Dict[str, Any]:
        """获取连接状态"""
        fallback_info = self._fallback.get_status_info()
        extra = self._connection_fields()
        if self._labrad is None:
            return {
                "connected": False,
                "initialized": False,
                "session_path": None,
                "qubit_count": len(self._fallback_qubits),
                "fallback_mode": self._fallback.is_degraded,
                "fallback_state": fallback_info["state"],
                "last_error": self._fallback.last_error,
                **extra,
            }

        return {
            "connected": self._labrad.connected,
            "initialized": self._labrad._initialized,
            "session_path": self._labrad.session_path,
            "qubit_count": len(self._labrad.qubits) if self._labrad.connected else len(self._fallback_qubits),
            "init_error": self._labrad._init_error,
            "fallback_mode": self._fallback.is_degraded,
            "fallback_state": fallback_info["state"],
            "last_error": self._fallback.last_error,
            "ray_ready": self._labrad.ray_ready,
            **extra,
        }

    def _demo_backend_active(self) -> bool:
        """当前是否靠 qiskit 模拟撑着。

        演示比特 / 演示实验词表**只在这种情况**下给。真机掉线时（online 模式连不上、
        或 auto 下真机可达但握手失败）必须如实报"没有比特"，不能拿假数据糊弄
        现场人员 —— 那比报错危险得多。
        """
        return self._policy.active(self._get_mode()) == BACKEND_QISKIT

    def _qubits_fallback_payload(self) -> Dict[str, Any]:
        """拿不到真机时的比特列表：离线数据 → 演示比特 → 空。

        顺序有讲究：真实离线数据永远优先于演示比特，演示比特只是最后的兜底，
        而且只在"这台机器本来就没有真机栈、当前靠 qiskit 模拟"时才用。
        """
        if self._fallback_qubits:
            return {
                "qubits": self._fallback_qubits,
                "count": len(self._fallback_qubits),
                "source": "fallback",
                "fallback_message": self._get_fallback_message(),
            }
        if self._demo_backend_active() and self._demo_qubits:
            return {
                "qubits": self._demo_qubits,
                "count": len(self._demo_qubits),
                "source": "demo",
                "fallback_message": "本机没有真机与离线数据，返回演示比特（模拟后端）",
                "note": self._demo_qubits_note,
            }
        return {
            "qubits": [],
            "count": 0,
            "source": "fallback",
            "fallback_message": self._get_fallback_message(),
        }

    def _demo_experiments(self) -> List[Dict[str, Any]]:
        """从 ``config/experiment_configs.json`` 派生实验列表（演示用）。

        前端用的是硬编码的 13 个按钮，不依赖这个接口；但返回空列表会让人
        以为"没有实验可跑"，所以模拟后端生效时才用配置里的词表顶上。
        """
        if self._fallback_experiments:
            return self._fallback_experiments
        if not self._demo_backend_active():
            return []
        path = Path(__file__).parent.parent.parent / "config" / "experiment_configs.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            experiments = raw.get("experiments") or {}
            if isinstance(experiments, dict):
                return [
                    {
                        "name": name,
                        "description": (meta or {}).get("description", ""),
                        "function": (meta or {}).get("function", f"sq.{name}"),
                    }
                    for name, meta in experiments.items()
                ]
        except Exception as exc:
            _log(f"Failed to derive demo experiments: {exc}")
        return []

    def _handle_qubits(self) -> Dict[str, Any]:
        """获取量子比特列表"""
        # 离线模式优先返回离线数据
        if self._is_offline_mode and self._offline_provider is not None:
            qubits = self._offline_provider.get_qubits()
            return {
                "qubits": qubits,
                "count": len(qubits),
                "source": "offline",
                "mode": self._get_mode(),
            }

        # 不走真机（显式 offline / AUTO 落到 qiskit / 已降级）：
        # 直接给兜底列表，**不要**再去试探连接 —— 试了也是白试，还刷日志。
        if self._is_offline_mode or self._fallback.is_degraded:
            payload = self._qubits_fallback_payload()
            payload.setdefault("mode", self._get_mode())
            return payload

        if not self._ensure_connected():
            payload = self._qubits_fallback_payload()
            payload.setdefault("mode", self._get_mode())
            return payload

        with self._labrad_lock:
            qubits = self._labrad.get_qubits()
            session_path = self._labrad.session_path
            return {"qubits": qubits, "count": len(qubits), "sessionPath": session_path, "source": "live"}

    def _handle_experiments(self) -> Dict[str, Any]:
        """获取可用实验列表"""
        # 离线模式优先返回离线数据
        if self._is_offline_mode and self._offline_provider is not None:
            experiments = self._offline_provider.get_experiments()
            return {
                "experiments": experiments,
                "count": len(experiments),
                "source": "offline",
                "mode": self._get_mode(),
            }

        if self._is_offline_mode or self._fallback.is_degraded:
            experiments = self._demo_experiments()
            return {
                "experiments": experiments,
                "count": len(experiments),
                "source": "demo" if experiments and not self._fallback_experiments else "fallback",
                "mode": self._get_mode(),
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            experiments = self._demo_experiments()
            return {
                "experiments": experiments,
                "count": len(experiments),
                "source": "demo" if experiments and not self._fallback_experiments else "fallback",
                "fallback_message": self._get_fallback_message(),
            }

        with self._labrad_lock:
            experiments = self._labrad.list_experiments()
            return {"experiments": experiments, "count": len(experiments), "source": "live"}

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
        from services.quantum_service import qiskit_backend

        try:
            result = qiskit_backend.run(data or {})
        except Exception as exc:  # noqa: BLE001 - 端点绝不能 500
            _log(f"[QISKIT] 未捕获异常: {exc}")
            return error_envelope(
                "internal_error",
                f"qiskit 执行失败: {type(exc).__name__}: {exc}",
                error_type="qiskit_error",
            )

        # 绘图：复用离线合成那套，图标题里带 "(qiskit 模拟)" 标记来源
        if result.get("data"):
            result.setdefault("exp_type", result.get("experiment"))
            try:
                plot_path = self._generate_simulation_plot(result)
                if plot_path:
                    result["plotPath"] = plot_path
            except Exception as exc:  # noqa: BLE001 - 画不出图不该让执行失败
                _log(f"[QISKIT] 绘图失败（不影响结果）: {exc}")

        _log(
            f"[QISKIT] experiment={result.get('experiment')} "
            f"qubit={result.get('qubit')} status={result.get('status')} "
            f"elapsed_ms={result.get('elapsed_ms')} error={result.get('error')}"
        )
        return self._json_safe(result)

    def _handle_qiskit_experiments(self) -> Dict[str, Any]:
        """GET /qiskit/experiments — qiskit 后端支持的实验目录。

        不需要装 qiskit 也能调（目录是静态声明），所以前端可以据此
        把入口列出来，再用 /qiskit/health 判断能不能真跑。
        """
        from services.quantum_service import qiskit_backend

        try:
            payload = qiskit_backend.list_experiments()
        except Exception as exc:  # noqa: BLE001
            _log(f"[QISKIT] 实验目录读取失败: {exc}")
            return error_envelope(
                "internal_error",
                f"qiskit 实验目录读取失败: {exc}",
                error_type="qiskit_error",
            )

        payload["success"] = True
        return self._json_safe(payload)

    def _handle_qiskit_health(self) -> Dict[str, Any]:
        """GET /qiskit/health — qiskit 后端可用性 / 版本 / 执行方式。

        永远返回 200 + 结构化信息（available 真或假），
        不因为"没装 qiskit"就报错 —— 前端要靠这个字段决定置灰入口。
        """
        from services.quantum_service import qiskit_backend

        try:
            status = qiskit_backend.status()
        except Exception as exc:  # noqa: BLE001
            _log(f"[QISKIT] 健康检查失败: {exc}")
            return {
                "success": True,
                "backend": "qiskit",
                "available": False,
                "error": f"{type(exc).__name__}: {exc}",
            }

        status["success"] = True
        _log(f"[QISKIT] health: available={status.get('available')} "
             f"execution={status.get('execution')}")
        return self._json_safe(status)

    # ── 控制台演示剧本（单比特 → CZ）────────────────────────────────────
    #
    # 目的：让 /control 控制台一键把「状态转移 → QWF 流程 → CZ 门」整条演示出来，
    # 不用人手动一条条敲命令。剧本定义在 services/common/demo_scenario.py，
    # 编排器在 services/quantum_service/demo_runner.py。
    #
    # 红线：这条路径只写「演练证据」通道；CZ 指标一律 source=sim，
    # 脚本口径一律 source=script/demo，**不冒充台账实测**。

    def _handle_demo_scenario(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /demo/scenario — 起一个演示作业（后台线程跑）。

        请求：``{"qubit": "q0", "qubits": ["q0", "q1"], "coupler": "c2",
                 "mode": "run" | "script", "stages": "all" | "single" | "cz"}``
        返回：``{"success": true, "job_id": ..., "stages": 17, ...}``
        """
        from services.quantum_service import demo_runner

        try:
            result = demo_runner.start_job(self, data or {})
        except Exception as exc:  # noqa: BLE001
            _log(f"[DEMO] 起作业失败: {exc}")
            return {"success": False, **error_envelope("internal_error", f"演示作业起不来：{exc}")}

        if not result.get("success"):
            return {"success": False, **error_envelope("validation_error", result.get("error") or "演示参数不合法")}
        _log(f"[DEMO] 作业 {result.get('job_id')} 已启动：{result.get('stages')} 个阶段")
        return self._json_safe(result)

    def _handle_demo_scenario_status(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """GET /demo/scenario/status — 取演示作业进度。

        请求：``{"job_id": "demo_..."}``（缺省取最近一个作业）。
        """
        from services.quantum_service import demo_runner

        job_id = str((data or {}).get("job_id") or "").strip()
        try:
            if job_id:
                job = demo_runner.get_job(job_id)
                if not job:
                    return {"success": False, **error_envelope("not_found", f"作业不存在：{job_id}")}
                return self._json_safe({"success": True, "job": job})
            jobs = demo_runner.list_jobs(limit=1)
            if not jobs:
                return {"success": True, "job": None, "jobs": []}
            job = demo_runner.get_job(jobs[0]["job_id"]) if jobs[0].get("job_id") else None
            return self._json_safe({"success": True, "job": job, "jobs": jobs})
        except Exception as exc:  # noqa: BLE001
            _log(f"[DEMO] 读作业状态失败: {exc}")
            return {"success": False, **error_envelope("internal_error", f"读作业状态失败：{exc}")}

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
        prefer = data.get("prefer", None)
        if prefer is not None:
            name = str(prefer).strip().lower()
            if name in ("", "auto", "clear", "none", "null"):
                self._policy.clear_preference()
            else:
                try:
                    self._policy.prefer(name)
                except ValueError as exc:
                    return {
                        **error_envelope("validation_error", str(exc)),
                        "success": False,
                        "order": self._policy.order,
                        "choosable": list(ALL_BACKENDS),
                    }

        refresh = str(data.get("refresh", "")).strip().lower() in ("1", "true", "yes", "on")
        report = self._policy.report(self._get_mode(), force=refresh)
        report["success"] = True
        report["config_source"] = "config/fallback_config.json → quantum_service.backends"
        report["note"] = (
            "prefer 只影响进程内 auto 顺序，不写回配置文件；"
            "online/offline 是硬指定，不受 prefer 影响"
        )
        return self._json_safe(report)

    def _handle_datasets(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取数据集列表"""
        path = data.get("path")
        qubit = data.get("qubit")
        experiment_type = data.get("experiment_type")
        date = data.get("date")

        # 离线模式返回离线数据
        if self._is_offline_mode and self._offline_provider is not None:
            datasets = self._offline_provider.get_datasets(
                qubit=qubit,
                experiment_type=experiment_type,
                date=date
            )
            return {
                "datasets": [
                    {
                        "id": ds.id,
                        "name": ds.name,
                        "qubit": ds.qubit,
                        "experiment_type": ds.experiment_type,
                        "date": ds.date,
                        "file_size": ds.file_size,
                    }
                    for ds in datasets
                ],
                "count": len(datasets),
                "source": "offline",
            }

        # 在线模式返回 LabRAD 数据
        _log(f"datasets: path={path}, type={type(path)}")

        if self._fallback.is_degraded:
            return {
                "error": "LabRAD 不可用",
                "datasets": [],
                "groups": [],
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            return {
                "error": "Not connected to LabRAD",
                "datasets": [],
                "groups": [],
                "fallback_message": self._get_fallback_message(),
            }

        with self._labrad_lock:
            dv = self._labrad.dv
            try:
                clean_path = []  # 默认空路径
                if path:
                    # path may be string like "LQHL/test" or array
                    if isinstance(path, str):
                        path = path.strip('/').split('/')
                    # 先 cd 到根目录，再 cd 到目标路径（绝对路径）
                    dv.cd('')  # go to root first
                    clean_path = path[1:] if path and path[0] == '' else path
                    _log(f"datasets: clean_path={clean_path}")
                    if clean_path:
                        dv.cd(clean_path)
                else:
                    dv.cd('')  # go to root
                dirs = dv.dir()
                _log(f"datasets: dirs[0]={dirs[0]}, dirs[1]={dirs[1][:10] if dirs[1] else []}...")
                datasets = dirs[1] if len(dirs) > 1 else []
                _log(f"datasets: found {len(datasets)} datasets")
                # Return path as string for frontend compatibility
                current_path = clean_path if clean_path else ['']
                path_str = '/'.join(current_path)

                # Convert to Dataset format for frontend
                datasets_formatted = [
                    {
                        "id": ds_name,
                        "name": ds_name,
                        "path": path_str + '/' + ds_name if path_str else ds_name,
                    }
                    for ds_name in sorted(datasets)
                ]

                return {
                    "datasets": datasets_formatted,
                    "groups": sorted(dirs[0]) if dirs[0] else [],
                    "path": path_str,
                    "current_path": path_str,
                    "source": "live",
                }
            except Exception as e:
                _log(f"datasets: error = {e}")
                return {"error": str(e), "datasets": [], "groups": [], "path": ""}

    def _submit_job(self, code: str, task_id: str, timeout,
                    wait_event: Optional[threading.Event] = None) -> str:
        """提交执行任务，立即返回 job_id（进入单消费者通道，不立刻执行）。

        为什么是"排队"而不是"起线程 + busy 锁直接拒"：硬件通道只有一条，
        撞车时把调用方打回 `busy` 会逼上层自己重试拼顺序，谁都拼不出全局最优。
        这里统一排成 FIFO，由唯一的 worker 线程逐个执行——并发度恒为 1，
        第二个提交者拿到的是"排队中 + 位置"，而不是失败。

        调用方通过 `GET /jobs/{job_id}` 轮询；超时可
        `POST /jobs/{job_id}/abandon` 放弃（线程无法强杀，但会标记 stuck 并
        拒绝后续下发，避免真机上并发两条指令）。
        """
        job_id = f"job_{int(time.time() * 1000)}_{__import__('uuid').uuid4().hex[:6]}"
        job: Dict[str, Any] = {
            "job_id": job_id,
            "task_id": task_id,
            "status": "queued",
            "created_at": time.time(),
            "started_at": None,
            "finished_at": None,
            "result": None,
            "error": None,
            "abandoned": False,
            "code": code,
            "timeout": timeout,
        }
        with self._jobs_lock:
            self._jobs[job_id] = job
            self._evict_jobs()
            # 同步调用方的完成信号必须在入队**之前**登记，否则快实验可能在
            # 登记前就跑完，事件永远等不到（会白白等到超时）
            if wait_event is not None:
                self._job_events[job_id] = wait_event
        self._enqueue_job(job_id)
        _log(f"[JOB] queued {job_id} for task {task_id} (pos={self._job_position(job_id)})")
        return job_id

    # ── 单消费者通道 ──────────────────────────────────────────────────────
    def _enqueue_job(self, job_id: str) -> None:
        with self._job_cond:
            self._job_queue.append(job_id)
            self._job_cond.notify_all()

    def _job_position(self, job_id: str) -> int:
        with self._job_cond:
            try:
                return list(self._job_queue).index(job_id)
            except ValueError:
                return -1

    def _lane_worker(self) -> None:
        """唯一的执行线程：一次只跑一条实验，跑完再取下一个。"""
        _log("[LANE] quantum hardware lane worker started")
        while not self._lane_stop.is_set():
            with self._job_cond:
                while not self._job_queue and not self._lane_stop.is_set():
                    self._job_cond.wait(0.5)
                if self._lane_stop.is_set():
                    return
                job_id = self._job_queue.popleft()
            job = self._jobs.get(job_id)
            if job is None or job.get("abandoned"):
                if job is not None:
                    job["status"] = "abandoned"
                    job["finished_at"] = time.time()
                continue
            self._run_job(job)

    def _run_job(self, job: Dict[str, Any]) -> None:
        task_id = job.get("task_id")
        code = job.get("code")
        timeout = job.get("timeout")
        job["status"] = "running"
        job["started_at"] = time.time()

        # 服务已被判定卡死（上一条实验超时后 worker 仍在真机上跑）→ 拒绝放行
        if self._exec_stuck:
            job["status"] = "failed"
            job["error"] = f"service stuck: {self._exec_stuck}"
            job["finished_at"] = time.time()
            return

        if not self._try_acquire_busy(task_id):
            job["status"] = "failed"
            job["error"] = "another task is currently executing"
            job["finished_at"] = time.time()
            return
        record = job.get("run_record")
        datasets_before = None
        pre_snapshot = None
        if record is not None:
            # 数据集基线与 registry 前快照必须在**真正下发实验前**取（异步排队期间
            # 别的 job 可能已经产出数据集 / 改过寄存器）。
            datasets_before = self._probe_dataset_numbers()
            try:
                from services.common.config import _replay_auto_record

                if _replay_auto_record() == "full" and getattr(record, "qubits", None):
                    pre_snapshot = self._safe_registry_snapshot(record.qubits[0])
            except Exception:
                pre_snapshot = None
        try:
            res = self._run_exec_task(code, task_id, timeout)
        except Exception as exc:
            self._release_busy()
            res = {
                **error_envelope("internal_error", f"{type(exc).__name__}: {exc}"),
                "stdout": "",
                "stderr": "",
            }
        job["result"] = res
        job["error"] = res.get("error")
        job["status"] = res.get("status") or "completed"
        job["finished_at"] = time.time()
        if job["abandoned"]:
            job["status"] = "abandoned"
        job.pop("code", None)
        if record is not None:
            self._finalize_async_job(job, res, datasets_before, pre_snapshot)
        event = self._job_events.get(job["job_id"])
        if event is not None:
            event.set()

    def _evict_jobs(self) -> None:
        """内存回收：只保留最近 N 个 job（调用方持有 _jobs_lock）。"""
        limit = self._max_jobs
        if limit <= 0 or len(self._jobs) <= limit:
            return
        finished = sorted(
            (j for j in self._jobs.values() if j.get("finished_at")),
            key=lambda j: j.get("finished_at") or 0,
        )
        for job in finished[: max(0, len(self._jobs) - limit)]:
            self._jobs.pop(job["job_id"], None)

    def _handle_jobs(self, path: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """查询 / 放弃异步执行任务。

        - GET  /jobs             → 任务列表（不含 result 明细）
        - GET  /jobs/{id}        → 单个任务状态与结果
        - POST /jobs/{id}/abandon → 放弃任务
        """
        parts = [p for p in path.split("/") if p]
        with self._jobs_lock:
            if len(parts) <= 1:
                jobs = sorted(self._jobs.values(),
                              key=lambda j: j.get("created_at") or 0, reverse=True)
                return {"jobs": [
                    {k: v for k, v in j.items() if k not in ("result", "run_record")}
                    for j in jobs
                ]}
            job = self._jobs.get(parts[1])

        if job is None:
            return error_envelope("not_found", f"unknown job {parts[1]}")

        action = parts[2] if len(parts) > 2 else ""
        if action == "abandon":
            job["abandoned"] = True
            if job.get("status") in ("queued", "running"):
                job["status"] = "abandoned"
                job["error"] = "abandoned by caller"
                # 执行线程可能仍在真机上跑：标记 stuck，禁止后续下发
                self._exec_stuck = (
                    f"Job {job['job_id']} abandoned while running; "
                    "worker thread may still be running on hardware"
                )
                _log(f"[STUCK] {self._exec_stuck}")
            return {"job_id": job["job_id"], "status": job["status"], "abandoned": True}

        payload = dict(job)
        # 阶段 16a：默认异步后 /jobs/{id} 是取结果的主入口，必须能直接对上审计与 trace，
        # 否则调用方还要切到 /qubit/runs 去猜哪个 run_id 是自己这一条。
        payload.setdefault("run_id", job.get("run_id"))
        # trace_id 优先取记录上的；老 job（或记录未写）退回结果里带的那份。
        payload["trace_id"] = job.get("record_trace_id") or (payload.get("result") or {}).get("trace_id")
        payload.pop("record_code", None)
        payload.pop("record_trace_id", None)
        payload.pop("record_task_id", None)
        # 运行期 job 上挂着 RunRecord 对象（`_attach_record` 写入、worker 结束时
        # `_finalize_job_record` 才 pop）——它不可 JSON 序列化，不摘掉就会让
        # `GET /jobs/{id}` 在**实验进行中**直接 500，调用方（:3008 DSL 轮询）
        # 拿不到非 JSON 响应就把节点判成 failed，真机实验却还在跑。
        payload.pop("run_record", None)
        # 排队中的 job 要能看到"前面还有几条"，否则调用方只能盲等
        if payload.get("status") == "queued":
            payload["queue_position"] = self._job_position(payload["job_id"])
        payload["lane"] = self._lane_snapshot()
        # result 里可能混进 LabRAD 对象/符号：直接 dict(job) 会把整个接口打成 500，
        # 调用方连"任务其实成功了"都看不到（真机探活踩过）。
        if "result" in payload:
            try:
                json.dumps(payload["result"])
            except (TypeError, ValueError) as exc:
                payload["result"] = {
                    "note": "result not JSON-serializable, dropped",
                    "reason": str(exc)[:200],
                }
        return payload

    def _lane_snapshot(self) -> Dict[str, Any]:
        """硬件通道观测：排队长度、当前 job、卡死标记。"""
        with self._job_cond:
            queued = list(self._job_queue)
        return {
            "queue_length": len(queued),
            "queued_jobs": queued[:20],
            "running_task": self._current_task_id,
            "busy": self._busy.is_set(),
            "stuck": self._exec_stuck is not None,
            "concurrency": 1,
        }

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
        from services.common.dataset_ids import (
            dataset_source_label,
            merge_dataset_ids,
            new_dataset_numbers,
        )
        from services.common.runrecord import (
            RunRecord,
            RunRecordWriter,
            derive_verdict,
            diff_snapshots,
            extract_metrics,
        )
        from services.common.trace import ensure_trace

        code = data.get("code") or ""
        explicit_task = data.get("task_id")
        # traceId：调用方可带 trace_id/traceId 透传，没带就生成一个并回传，
        # 让"谁下发的 → 跑了什么 → 出了哪个数据集"能按一条 id 串起来。
        trace_id, trace_is_new = ensure_trace(data)
        # 执行契约（阶段 16a）：wait / async / 默认三态。默认值来自配置
        # （quantum_service.actuation.execute_default，环境变量 QMCLAW_EXECUTE_DEFAULT 优先）。
        # 老调用方显式写 async 的照旧；都没表态的按默认（默认 async = producer 化）。
        from services.common.exec_policy import describe_execute_policy, resolve_execute_mode

        exec_mode = resolve_execute_mode(data)
        is_async = exec_mode == "async"
        # 下游 `_handle_execute_impl` 只认 data["async"]，这里把解析结果钉进去，
        # 免得"默认 async"在内外两层各判一次、判出不同答案。
        call_data = dict(data)
        call_data["async"] = is_async
        record = RunRecord.from_execute(
            code,
            task_id=explicit_task,
            qubits=self._extract_qubit_names(code),
            inputs={
                "timeout": data.get("timeout", 300),
                "async": is_async,
                "execute_mode": exec_mode,
            },
            trace_id=trace_id,
        )
        # --- 程序清单（阶段 7：直发侧也有 manifest，roadmap §2.3/§3 #8）------
        # 纯本地计算：把代码折成函数序列 + 厂商可能静默回写的键 + 缺必填参数。
        # 不读设备、不下发实验，异常也不影响执行。
        try:
            from services.common.program_manifest import build_program_manifest

            record.manifest = build_program_manifest(code, record.qubits)
        except Exception:
            record.manifest = None
        result = None

        # --- 单写者（阶段 2 第三批）-----------------------------------------
        # mode 由 config/fallback_config.json 的 quantum_service.actuation.writer_mode
        # 决定，每请求读取 → 可热切：
        #   shadow（默认）：只记录"本应经由单写者"，执行路径完全不变；
        #   enforce：真正把实验交给唯一 worker 线程串行执行；
        #   off：关闭。
        from services.quantum_service.writer import resolve_writer_mode

        mode = resolve_writer_mode(self._actuation_flags())

        # full 模式需要"执行前"的 registry 快照，必须在真正下发实验之前取。
        # 异步提交时此刻还没轮到这个 job 上机，快照与数据集基线都会过期，
        # 交给 worker 在真正开始执行前再取（见 _run_job）。
        pre_snapshot = None
        try:
            from services.common.config import _replay_auto_record

            if (not is_async) and _replay_auto_record() == "full" and record.qubits:
                pre_snapshot = self._safe_registry_snapshot(record.qubits[0])
        except Exception:
            pre_snapshot = None

        # 数据集归属（阶段 7）：执行前列一次 DataVault 目录，执行后差集即本次产出。
        # 只读、单次 dir 调用（毫秒级），失败返回 None → 本次不记编号，不猜。
        datasets_before = None if is_async else self._probe_dataset_numbers()

        if mode == "shadow":
            result = self._handle_execute_impl(call_data)
            self._writer.observe(
                "execute",
                task_id=explicit_task,
                run_id=record.run_id,
                governed=record.governed,
            )
        elif mode == "enforce":
            # 真正的单写者：实验本体交给唯一 worker 串行执行。
            # 注意 _handle_execute_impl 内部还会把任务排进"通道 lane"，此处是外层串行化，
            # 不会与 lane 的并发恒 1 冲突（lane 只保证硬件独占，这里保证调用序列）。
            enforced = self._writer.submit(
                lambda: self._handle_execute_impl(call_data),
                op="execute",
                timeout=None,
                task_id=explicit_task,
            )
            if enforced.get("status") == "success":
                result = enforced.get("result")
            else:
                result = normalize_error({
                    "status": enforced.get("status") or "error",
                    "error": enforced.get("error") or "单写者执行失败",
                })
        else:  # off
            result = self._handle_execute_impl(call_data)
        if isinstance(result, dict):
            result.setdefault("writer_mode", mode)

        # 异步提交（producer 化）：立即回 job_id，审计记录在 worker 跑完时补齐。
        if isinstance(result, dict) and result.get("async") and result.get("job_id"):
            return self._handle_async_submission(
                record, result, code, trace_id, trace_is_new, explicit_task,
                not record.governed,
            )

        # 同步路径：结果已经拿到，一次性补齐记录并落盘（与异步共用 _complete_record）。
        result = self._complete_record(
            record, result, datasets_before, pre_snapshot, code, trace_id, explicit_task
        )

        if isinstance(result, dict):
            result = dict(result)
            result["run_id"] = record.run_id
            result["governed"] = record.governed
            result["trace_id"] = trace_id
            result["execute_mode"] = "sync"
            if record.dataset_ids:
                result["dataset_ids"] = list(record.dataset_ids)
                result["dataset_source"] = record.dataset_source
            if record.warnings:
                result["warnings"] = list(result.get("warnings") or []) + record.warnings
            if not record.governed:
                result["governance_hint"] = (
                    "本次执行未带 task_id，未经过 task_queue 额度/票据/审计；"
                    "正式路径见 :3008/workflows/run_ir"
                )
            if trace_is_new:
                result.setdefault(
                    "trace_hint",
                    "本次 trace_id 由服务端生成（调用方未透传 trace_id）",
                )

        return result

    def _complete_record(
        self,
        record: Any,
        result: Any,
        datasets_before: Any,
        pre_snapshot: Optional[Dict[str, Any]],
        code: str,
        trace_id: Optional[str],
        task_id: Optional[str],
    ) -> Any:
        """把一次执行的结果写回 RunRecord 并落盘（同步路径与异步 job 共用）。

        覆盖：状态/错误码、数据集归属（stdout ∪ DataVault 差集）、可判定指标与
        verdict、registry 前后快照与 diff（仅 replay full）、审计落盘、回放 fixture。
        任何异常都不影响执行结果。
        """
        from services.common.dataset_ids import (
            dataset_source_label,
            merge_dataset_ids,
            new_dataset_numbers,
        )
        from services.common.runrecord import (
            RunRecordWriter,
            derive_verdict,
            diff_snapshots,
            extract_metrics,
        )

        if not isinstance(result, dict):
            return result
        status = str(result.get("status") or ("success" if not result.get("error") else "error"))
        record.status = status
        if result.get("error"):
            record.error = str(result.get("error"))[:2000]
            record.error_code = str(result.get("error_code") or "internal_error")

        # 数据集归属：stdout 里厂商打印的编号 ∪ DataVault 目录差集。
        # 后者补上 sq.iqraw/sq.pidf/sq.t1 这些"只写盘不说话"的实验。
        stdout_ids = self._extract_dataset_ids(result)
        probed_ids = new_dataset_numbers(datasets_before, self._probe_dataset_numbers())
        record.dataset_ids = merge_dataset_ids(stdout_ids, probed_ids)
        record.dataset_source = dataset_source_label(stdout_ids, probed_ids)

        # 结果里有判定指标就记账，并用 Metric Registry 给 verdict —— 不编造。
        record.metrics = extract_metrics(result)
        record.verdict = derive_verdict(record.metrics, status=record.status)
        record.finished_at = time.time()

        post_snapshot = None
        if pre_snapshot is not None and record.qubits:
            post_snapshot = self._safe_registry_snapshot(record.qubits[0])
            if post_snapshot:
                record.snapshot_before = pre_snapshot
                record.snapshot_after = post_snapshot
                try:
                    record.diff = diff_snapshots(pre_snapshot, post_snapshot)
                except Exception:
                    record.diff = {}

        try:
            RunRecordWriter().append(record)
        except Exception:
            pass

        self._maybe_record_replay_fixture(
            code, record, result, trace_id, task_id, pre_snapshot, post_snapshot
        )
        return result

    def _handle_async_submission(
        self,
        record: Any,
        result: Dict[str, Any],
        code: str,
        trace_id: Optional[str],
        trace_is_new: bool,
        task_id: Optional[str],
        governed_hint: bool,
    ) -> Dict[str, Any]:
        """异步提交（producer 化）：先落一条 queued 记录，跑完由 worker 补完成记录。

        返回给调用方的最小契约：`{status:"queued", job_id, run_id, trace_id, poll}`；
        真正的结果只能通过 `GET /jobs/{job_id}`（或 `GET /qubit/runs/{run_id}`）取。
        """
        from services.common.runrecord import RunRecordWriter

        job_id = str(result.get("job_id") or "")
        record.job_id = job_id
        record.status = "queued"
        record.finished_at = None

        # 把记录挂到 job 上，worker 跑完时用真实结果补齐（含数据集、metrics）。
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job["run_record"] = record
                job["run_id"] = record.run_id
                job["record_code"] = code
                job["record_trace_id"] = trace_id
                job["record_task_id"] = task_id

        try:
            RunRecordWriter().append(record)
        except Exception:
            pass

        result = dict(result)
        result["run_id"] = record.run_id
        result["trace_id"] = trace_id
        result["governed"] = record.governed
        result["execute_mode"] = "async"
        result["poll"] = f"/jobs/{job_id}"
        result["hint"] = (
            "异步执行中：结果用 GET /jobs/{job} 轮询（或用 GET /qubit/runs 按 run_id 查审计）"
        ).format(job=job_id)
        if record.warnings:
            result["warnings"] = list(result.get("warnings") or []) + list(record.warnings)
        if governed_hint:
            result["governance_hint"] = (
                "本次执行未带 task_id，未经过 task_queue 额度/票据/审计；"
                "正式路径见 :3008/workflows/run_ir"
            )
        if trace_is_new:
            result.setdefault(
                "trace_hint", "本次 trace_id 由服务端生成（调用方未透传 trace_id）"
            )
        return result

    def _finalize_async_job(self, job: Dict[str, Any], result: Any,
                            datasets_before: Any, pre_snapshot: Any) -> None:
        """worker 跑完一条异步 job 后补齐 RunRecord（异常只记日志，不影响 job 结果）。

        除了落审计，还要把**完成态结果回写给 job["result"]**：默认异步之后，
        `GET /jobs/{id}` 就是调用方拿结果的唯一入口，如果它还只是 worker 的原始
        返回值（没有 run_id/dataset_ids/execute_mode），异步契约就等于没 producer 化。
        """
        record = job.pop("run_record", None)
        if record is None:
            return
        # trace_id 留在 job 上（不 pop）：/jobs/{id} 要用它对上审计记录。
        trace_id = job.get("record_trace_id")
        code = str(job.pop("record_code", "") or "")
        task_id = job.pop("record_task_id", None)
        try:
            completed = self._complete_record(
                record, result, datasets_before, pre_snapshot, code, trace_id, task_id
            )
            if isinstance(completed, dict) and isinstance(job.get("result"), dict):
                enriched = dict(completed)
                enriched.setdefault("run_id", record.run_id)
                enriched.setdefault("trace_id", trace_id)
                enriched.setdefault("dataset_ids", list(getattr(record, "dataset_ids", None) or []))
                enriched.setdefault("dataset_source", getattr(record, "dataset_source", "unknown"))
                enriched.setdefault("execute_mode", "async")
                job["result"] = enriched
        except Exception as exc:  # pragma: no cover - 审计增强不允许打断执行
            _log(f"[JOB] run record finalize failed for {job.get('job_id')}: {exc}")

    def _maybe_record_replay_fixture(
        self,
        code: str,
        record: Any,
        result: Any,
        trace_id: Optional[str],
        task_id: Optional[str],
        registry_before: Optional[Dict[str, Any]] = None,
        registry_after: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """按 replay_auto_record 模式自动录 fixture；返回 fixture 路径（未录返回 None）。

        任何异常都吞掉——录制是审计增强，绝不能影响真机实验的结果。
        """
        try:
            from services.common.config import _replay_auto_record

            mode = _replay_auto_record()
            if mode == "off":
                return None

            from services.common.replay import ReplayStore, record_fixture

            qubits = list(getattr(record, "qubits", None) or [])
            dataset_ids = list(getattr(record, "dataset_ids", None) or [])
            stdout = ""
            if isinstance(result, dict):
                stdout = str(result.get("stdout") or result.get("output") or "")[:4000]

            if registry_after is None and mode == "full" and qubits:
                registry_after = self._safe_registry_snapshot(qubits[0])

            fixture = record_fixture(
                code=str(code or ""),
                registry_before=registry_before,
                registry_after=registry_after,
                qubits=qubits,
                dataset_ids=dataset_ids,
                run_id=getattr(record, "run_id", None),
                trace_id=trace_id,
                task_id=task_id,
                source="execute",
                status=str(getattr(record, "status", None) or "unknown"),
                stdout=stdout,
            )
            path = self._get_replay_store().save(fixture)
            if path and isinstance(result, dict):
                result["replay_fixture"] = fixture.get("fixture_id")
            return path
        except Exception:
            return None

    def _safe_registry_snapshot(self, qubit: str) -> Optional[Dict[str, Any]]:
        """取一个比特的 registry 快照；失败返回 None（不影响主流程）。

        注意：`_handle_qubit_registry` 返回的是 `{"name", "session_path", "registry", "source"}`
        —— **没有 "success" 键**（成功与否看有没有 "error"）。早前这里按 `payload.get("success")`
        判断，导致快照永远是 None，`full` 模式下 fixture 的 registry_before/after 全是 {}，
        值级漂移检测形同虚设。
        """
        try:
            payload = self._handle_qubit_registry({"name": qubit})
            if not isinstance(payload, dict):
                return None
            if payload.get("error"):
                return None
            reg = payload.get("registry")
            if isinstance(reg, dict) and reg:
                return reg
            return None
        except Exception:
            return None

    @staticmethod
    def _extract_qubit_names(code: Any) -> List[str]:
        """从实验代码里粗略提取比特名（sq.xxx(<name>, ...) 形式）。"""
        import re as _re

        if not isinstance(code, str):
            return []
        found = _re.findall(r"sq\.[A-Za-z_0-9]+\(\s*([A-Za-z_0-9]+)\s*[,)]", code)
        seen: List[str] = []
        for name in found:
            if name not in seen:
                seen.append(name)
        return seen[:20]

    def _probe_dataset_numbers(self) -> Optional[List[int]]:
        """列一次当前 session 的 DataVault 目录（只读，失败返回 None）。

        用于"执行前后取差集 → 本次产出了哪些数据集"（roadmap §2.3/§3 #8）。
        约束：

        - 单次 ``data_vault.dir`` 调用，毫秒级，不写设备；
        - 连接不可用 / session 不可用 / 任何异常 → 返回 ``None``（本次不记编号）；
        - 需要临时关闭时设环境变量 ``QMCLAW_DATASET_PROBE=0``。
        """
        try:
            import os as _os

            if str(_os.environ.get("QMCLAW_DATASET_PROBE", "1")).strip() in ("0", "false", "off"):
                return None
            labrad = self._labrad
            cxn = getattr(labrad, "_cxn", None)
            if cxn is None or not getattr(labrad, "connected", False):
                return None
            from services.common.dataset_ids import read_session_dataset_numbers

            data_vault = cxn.data_vault
            ids, err = read_session_dataset_numbers(
                data_vault.cd,
                data_vault.dir,
                getattr(labrad, "session_path", None) or [],
            )
            if err:
                return None
            return ids
        except Exception:
            return None

    @staticmethod
    def _extract_dataset_ids(result: Any) -> List[int]:
        """从执行结果里尽力提取数据集编号（stdout 里常见 'Dataset: 123'）。"""
        import re as _re

        if not isinstance(result, dict):
            return []
        text = ""
        for key in ("stdout", "output", "result", "log"):
            val = result.get(key)
            if isinstance(val, str):
                text += "\n" + val
        nums = _re.findall(r"dataset[:\s#]*(\d{2,6})", text, flags=_re.I)
        out: List[int] = []
        for n in nums:
            try:
                val = int(n)
            except ValueError:
                continue
            if val not in out:
                out.append(val)
        return out[:50]

    def _handle_execute_impl(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """执行实验代码

        带 busy 锁，防止并发执行。
        离线模拟不碰硬件、不受写闸门限制；在线执行受 actuation.allow_execute 约束。
        """
        code = data.get("code")
        task_id = data.get("task_id", f"task_{int(time.time() * 1000)}")
        timeout = data.get("timeout", 300)

        if not code:
            return {"error": "code is required"}

        # 单次请求强制指定后端（只有 /experiments/run 这个语义入口会带）：
        # 语义层承诺"我说了用哪个后端就用哪个"，不能让它被策略悄悄换成别的。
        # qiskit / offline_sim 都是不碰硬件的模拟路径，因此不经过写闸门；
        # force=lqcs 不做特殊处理 —— 真机执行照旧走下面的闸门与治理。
        force_backend = str(data.get("_force_backend") or "").strip().lower() or None
        if force_backend == "qiskit":
            forced = self._execute_with_qiskit(code, task_id, data)
            if forced is None:
                return {
                    **error_envelope("backend_unavailable",
                                     "qiskit 词表里没有这个实验，或 qiskit 不可用", task_id=task_id),
                    "backend": "qiskit",
                }
            return forced
        if force_backend == "offline_sim":
            return self._execute_offline_simulation(code, task_id, {**data, "_skip_qiskit": True})

        # 离线模式下执行模拟实验（不碰硬件，不受闸门限制）
        if self._is_offline_mode:
            return self._execute_offline_simulation(code, task_id, data)

        # 上次执行超时后守护线程可能仍在跑，拒绝后续执行
        if self._exec_stuck:
            return {
                **error_envelope("stuck", self._exec_stuck, task_id=task_id),
                "hint": "上一次执行超时后工作线程可能仍在真机上运行，已拒绝并发下发。"
                        "请人工确认现场安全后重启服务，或调用 /connect 并带 reset_stuck=true。",
            }

        # 写闸门：在线执行需显式翻开 allow_execute
        if not self._actuation_flags()["allow_execute"]:
            return {
                **error_envelope(
                    "read_only",
                    "当前为只读联调，禁止向真机下发实验",
                    task_id=task_id,
                    actuation_allowed=False,
                ),
                "hint": "如需执行请将 fallback_config.json 的 quantum_service.actuation.allow_execute 设为 true，"
                        "或设置环境变量 QMCLAW_ALLOW_EXECUTE=1（须人工确认并记录）",
            }

        # 治理闸门（默认关，可热切）：require_task=true 时，真机执行必须带 task_id，
        # 以保证每次实验都经过 task_queue 的额度/票据/审计（单写者原则，见
        # docs/ARCHITECTURE_ROADMAP.md §2.1）。不带 task_id 的直发请求一律拒绝。
        from services.common.governance import evaluate_require_task

        blocked = evaluate_require_task(data, self._actuation_flags())
        if blocked is not None:
            blocked = dict(blocked)
            blocked["task_id"] = task_id
            return blocked

        # 降级模式下拒绝执行实验
        if self._fallback.is_degraded:
            return {
                **error_envelope(
                    "degraded",
                    "LabRAD 不可用，无法执行实验",
                    task_id=task_id,
                    fallback_message=self._get_fallback_message(),
                ),
            }

        if not self._ensure_connected():
            return {
                **error_envelope("not_connected", "Not connected to LabRAD", task_id=task_id),
            }

        # 异步模式：立即返回 job_id + 排队位置，由通道 worker 执行，调用方轮询 /jobs/{id}
        # 这样调用方超时可以真正“放弃”任务，而不是客户端断开、服务端照跑
        if data.get("async"):
            job_id = self._submit_job(code, task_id, timeout)
            return {
                "task_id": task_id,
                "job_id": job_id,
                "status": "queued",
                "queue_position": self._job_position(job_id),
                "async": True,
            }

        # 同步模式：同样排进通道，再等它跑完（保持旧的调用契约）
        # 以前是"抢不到 busy 锁就回 busy"，会把并发方逼成自己重试；现在排队。
        event = threading.Event()
        job_id = self._submit_job(code, task_id, timeout, wait_event=event)
        try:
            try:
                wait_s = float(timeout) + 30.0
            except (TypeError, ValueError):
                wait_s = 330.0
            finished = event.wait(timeout=wait_s)
        finally:
            self._job_events.pop(job_id, None)
        job = self._jobs.get(job_id) or {}
        if not finished:
            return {
                **error_envelope(
                    "timeout",
                    f"waited {wait_s:.0f}s in hardware lane without finishing",
                    task_id=task_id,
                    job_id=job_id,
                    queue_position=self._job_position(job_id),
                ),
            }
        return job.get("result") or normalize_error({
            "task_id": task_id,
            "job_id": job_id,
            "status": job.get("status") or "error",
            "error": job.get("error") or "",
        })

    def _run_exec_task(self, code: str, task_id: str, timeout) -> Dict[str, Any]:
        """真正执行实验代码：同步路径与异步 job 的 worker 共用这一段。

        调用方必须已经拿到 busy 锁（同步路径在 `_handle_execute` 里拿，
        异步路径在 job worker 里拿）；正常结束时本方法负责释放 busy。
        """
        _log(f"=" * 60)
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = 300.0
        _log(f"[EXECUTE] Task: {task_id}")
        _log(f"[EXECUTE] Code:\n{code}")
        _log(f"[EXECUTE] Timeout: {timeout}s")
        _log(f"=" * 60)

        # 结果容器
        result_container: Dict[str, Any] = {
            "status": "idle",
            "stdout": "",
            "stderr": "",
            "error": "",
        }

        # 重定向 stdout/stderr
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        string_out = __import__("io").StringIO()
        string_err = __import__("io").StringIO()
        sys.stdout = string_out
        sys.stderr = string_err

        def _execute():
            # 看门狗必须在**拿锁之前**启动：最常见的卡死位置恰恰是"等 LabRAD 锁"
            # 或"取执行上下文"（qubits/couplers 刷新要走 LabRAD），两者都在 exec 之前。
            # 之前把它放在 exec 前面几行，卡在这些位置时就什么也打不出来（已踩过一次）。
            _real_stderr = sys.__stderr__
            _watchdog_seconds = float(__import__("os").environ.get("QMCLAW_TASK_WATCHDOG", "120"))
            _phase = {"name": "waiting for labrad lock"}

            def _dump_stacks():
                try:
                    import io as _io

                    buf = _io.StringIO()
                    buf.write(
                        f"[Quantum][WATCHDOG] task {task_id} still running after "
                        f"{_watchdog_seconds:.0f}s at phase={_phase['name']!r}, "
                        f"dumping thread stacks: code={code[:120]!r}\n"
                    )
                    for tid, frame in sys._current_frames().items():
                        buf.write(f"--- thread {tid} ---\n")
                        traceback.print_stack(frame, file=buf)
                    report = buf.getvalue()
                    # 先落盘：终端可能已经彻底卡死（假死那一类故障），文件是唯一可回收的证据
                    try:
                        _dump_dir = Path(__file__).parent.parent.parent / "data" / "debug"
                        _dump_dir.mkdir(parents=True, exist_ok=True)
                        _dump_file = _dump_dir / f"quantum_watchdog_{task_id}_{int(time.time())}.txt"
                        _dump_file.write_text(report, encoding="utf-8", errors="replace")
                        report += f"\n[file] {_dump_file}\n"
                    except Exception:
                        pass
                    print(report, file=_real_stderr, flush=True)
                    _real_stderr.flush()
                    # 同时走 _log：终端用的是日志过滤器，且 stdout/stderr 可能被重定向，
                    # 只打 stderr 会出现"看起来什么都没发生"。
                    for line in report.splitlines()[:200]:
                        _log(line)
                except Exception:
                    pass

            _watchdog = threading.Timer(_watchdog_seconds, _dump_stacks)
            _watchdog.daemon = True
            _watchdog.start()
            try:
                with self._labrad_lock:
                    _phase["name"] = "labrad lock held; building exec globals"
                    # 获取执行上下文变量（参考 agent_runner_server.py）
                    cxn = self._labrad.cxn
                    s = self._labrad.s
                    sq = self._labrad.sq
                    data = self._labrad.data
                    qter = self._labrad.qter
                    sample = self._labrad.s

                    # 从 BasicTuner 获取配置
                    BasicTuner = self._labrad._BasicTuner
                    generate_qubit = self._labrad._generate_qubit
                    generate_coupler = self._labrad._generate_coupler

                    # 构建执行上下文（参考 agent_runner_server.py 第247-261行）
                    exec_globals = {
                        "__name__": "__agent__",
                        # 基础对象
                        "cxn": cxn,
                        "s": s,
                        "sq": sq,
                        "data": data,
                        "qter": qter,
                        # numpy 供实验命令里的扫参使用，例如
                        # sq.spectroscopy(q, freq=np.arange(-0.1, 0.1, 0.002) + q.regs.f10)
                        "np": __import__("numpy"),
                        "BasicTuner": BasicTuner,
                        "generate_qubit": generate_qubit,
                        "generate_coupler": generate_coupler,
                        "__builtins__": __builtins__,
                    }

                    # 注入所有 q* 变量（来自量子比特和耦合器）
                    all_qobjs = self._labrad.qubits.copy()
                    all_qobjs.update(self._labrad.couplers)
                    for qname, qobj in all_qobjs.items():
                        exec_globals[qname] = qobj

                # 执行上下文已构建完毕，这里**主动离开 LabRAD 锁**再跑实验。
                # 理由：实验动辄几十秒到几分钟，若整段持锁，`/health`、`/jobs`、
                # 参数读取全部会被堵死——这正是"服务假死、端口还在 LISTENING"的成因。
                # 硬件独占由 busy 锁保证（同一时刻只允许一个任务）。
                _phase["name"] = "exec"

                # 执行代码
                # 注意：不能写成 exec(code, exec_globals, exec_result) 这种"两个命名空间"形式。
                # 分离 globals/locals 会让顶层定义（例如注入片段里的 _qm_ds_max）只落在 locals，
                # 而函数体内的名字查找走 globals → NameError: name '_qm_ds_max' is not defined，
                # 于是数据集探针每次都打 QMCLAW_DATASET_ERR：实验明明成功写出数据，却被判失败。
                _ns_before = set(exec_globals)
                # 便于排查"前端到底下发了什么命令"（例如 spectroscopy 漏传 freq）。
                # 只打前 400 字符：整段代码动辄几千字符，直接把终端/管道写满就会
                # 让写日志变成阻塞操作（假死的另一种成因）。
                _code_preview = code if len(code) <= 400 else code[:400] + f"... <{len(code)} chars total>"
                _log(f"[Quantum] exec: {_code_preview}")
                try:
                    exec(code, exec_globals)

                    # 只回传本次代码新定义的变量，且**只回传能 JSON 序列化的**。
                    # 单命名空间后，lqms 内部往 globals 里塞的东西（LabRAD Symbol、qubit 对象）
                    # 也会出现在这里，直接把 `/jobs/{id}` 打成
                    # `{"error": "Object of type Symbol is not JSON serializable"}` 500。
                    def _json_safe(value) -> bool:
                        if value is None or isinstance(value, (str, int, float, bool)):
                            return True
                        if isinstance(value, (list, tuple)):
                            return all(_json_safe(item) for item in value)
                        if isinstance(value, dict):
                            return all(
                                isinstance(key, str) and _json_safe(item)
                                for key, item in value.items()
                            )
                        return False

                    exec_result = {
                        key: value
                        for key, value in exec_globals.items()
                        if key not in _ns_before
                        and not key.startswith("_")
                        and _json_safe(value)
                    }
                    result_container["status"] = "success"
                    result_container["result"] = exec_result if exec_result else "executed"
                    _log(f"Task {task_id} executed successfully")
                except SyntaxError as e:
                    result_container["status"] = "error"
                    result_container["error"] = f"Syntax error: {e}"
                except NameError as e:
                    result_container["status"] = "error"
                    result_container["error"] = f"Name error: {e}"
                except Exception as e:
                    result_container["status"] = "error"
                    result_container["error"] = traceback.format_exc()
                    _log(f"Task {task_id} error: {e}")
                finally:
                    try:
                        _watchdog.cancel()
                    except Exception:
                        pass

            except Exception as e:
                result_container["status"] = "error"
                result_container["error"] = f"Lock error: {e}"
                try:
                    _watchdog.cancel()
                except Exception:
                    pass

        # 启动执行线程
        exec_thread = threading.Thread(target=_execute)
        exec_thread.daemon = True
        exec_thread.start()
        exec_thread.join(timeout=timeout)

        # 恢复 stdout/stderr
        sys.stdout = old_stdout
        sys.stderr = old_stderr

        # 获取输出
        result_container["stdout"] = string_out.getvalue()
        result_container["stderr"] = string_err.getvalue()

        # 检查是否超时
        if exec_thread.is_alive():
            result_container["status"] = "timeout"
            result_container["error"] = f"Execution timed out after {timeout}s"
            # 标记卡死并保留 busy：守护线程仍在真机上跑，绝不能放行第二条指令
            self._exec_stuck = (
                f"Task {task_id} timed out after {timeout}s; "
                "worker thread may still be running on hardware"
            )
            _log(f"[STUCK] {self._exec_stuck}")
            return {
                **error_envelope(
                    "timeout",
                    result_container["error"],
                    task_id=task_id,
                    stdout=result_container["stdout"],
                    stderr=result_container["stderr"],
                    stuck=True,
                ),
                "hint": "服务已标记卡死，后续执行/改参将被拒绝，直到人工 reset_stuck 或重启。",
            }

        # 释放 busy 锁（仅正常结束时）
        self._release_busy()

        # 打印执行结果摘要
        status = result_container["status"]
        stdout_len = len(result_container["stdout"])
        stderr_len = len(result_container["stderr"])
        _log(f"=" * 60)
        _log(f"[RESULT] Task: {task_id} | Status: {status}")
        _log(f"[RESULT] stdout: {stdout_len} chars | stderr: {stderr_len} chars")
        if status == "error" and result_container["error"]:
            _log(f"[RESULT] Error: {result_container['error'][:500]}")
        # 打印 stdout 最后几行
        stdout_lines = result_container["stdout"].strip().split('\n')
        if stdout_lines and stdout_lines[-1]:
            last_lines = stdout_lines[-3:] if len(stdout_lines) >= 3 else stdout_lines
            for line in last_lines:
                _log(f"[STDOUT] {line}")
        # 打印 stderr 最后几行
        stderr_lines = result_container["stderr"].strip().split('\n')
        if stderr_lines and stderr_lines[-1]:
            last_lines = stderr_lines[-3:] if len(stderr_lines) >= 3 else stderr_lines
            for line in last_lines:
                _log(f"[STDERR] {line}")
        _log(f"=" * 60)

        return {
            "task_id": task_id,
            "status": result_container["status"],
            "stdout": result_container["stdout"],
            "stderr": result_container["stderr"],
            "error": result_container["error"],
            "result": result_container.get("result"),
        }

    def _handle_switch_session(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """切换会话"""
        from ..common.session import parse_session_path

        session_path, session_error = parse_session_path(data.get("session_path"))
        if session_error:
            return {
                **error_envelope("validation_error", session_error, success=False),
            }
        if session_path is None:
            return {
                **error_envelope("validation_error", "session_path is required", success=False),
            }

        if not self._ensure_connected():
            return {
                **error_envelope("not_connected", "Not connected to LabRAD", success=False),
            }

        with self._labrad_lock:
            success = self._labrad.switch_session(session_path)

            if success:
                return {
                    "success": True,
                    "message": "Session switched",
                    "session_path": session_path,
                    "qubit_count": len(self._labrad.qubits),
                }
            else:
                return {
                    **error_envelope("internal_error", "Session switch failed", success=False),
                }

    def _handle_sessions(self) -> Dict[str, Any]:
        """获取会话列表"""
        if self._fallback.is_degraded:
            return {
                "error": "LabRAD 不可用",
                "sessions": [],
                "current": None,
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            return {
                "error": "Not connected to LabRAD",
                "sessions": [],
                "current": None,
                "fallback_message": self._get_fallback_message(),
            }

        with self._labrad_lock:
            dv = self._labrad.dv
            if dv is None:
                return {"error": "DataVault not available", "sessions": [], "current": None}

            try:
                dv.cd('')  # go to root first
                current_path = dv.pwd()
                _log(f"sessions: root pwd={current_path}")
            except Exception as e:
                _log(f"sessions: pwd error: {e}")
                current_path = "unknown"

            try:
                dirs = dv.dir()
                _log(f"sessions: root dirs[0]={dirs[0]}, dirs[1]={dirs[1][:5] if dirs[1] else []}...")
                groups = [d for d in dirs[0] if not d.startswith('.')]
                sessions = [{"name": g, "path": ['', g]} for g in sorted(groups)]
            except Exception as e:
                _log(f"sessions: dir error: {e}")
                groups = []
                sessions = []

            _log(f"sessions: found {len(sessions)} sessions: {sessions[:3]}...")

            return {
                "current": {
                    "conn_id": str(id(self._labrad)),
                    "name": self._labrad.name,
                    "host": self._labrad.host,
                    "port": self._labrad.port,
                    "connected": self._labrad.connected,
                    "current_dv_path": current_path,
                },
                "sessions": sessions,
            }

    def _handle_session_tree(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取会话目录树"""
        max_depth = data.get("max_depth", 5)

        if self._fallback.is_degraded:
            _log("session_tree: running in degraded mode")
            return {
                "error": "LabRAD 不可用",
                "tree": [],
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            _log("session_tree: LabRAD not connected")
            return {
                "error": "Not connected to LabRAD",
                "tree": [],
                "fallback_message": self._get_fallback_message(),
            }

        with self._labrad_lock:
            dv = self._labrad.dv
            if dv is None:
                _log("session_tree: dv is None")
                return {"error": "DataVault not available", "tree": []}

            _log(f"session_tree: Getting tree from DataVault, max_depth={max_depth}")

            # 测试 DataVault 基本操作
            try:
                _log(f"session_tree: dv type = {type(dv)}")
                _log(f"session_tree: dv str = {str(dv)[:100]}")

                # 尝试 pwd
                try:
                    current = dv.pwd()
                    _log(f"session_tree: current path = {current}")
                except Exception as pwd_err:
                    _log(f"session_tree: pwd error = {pwd_err}")

                # 尝试 cd 到根目录
                try:
                    dv.cd('')
                    pwd_after_cd = dv.pwd()
                    _log(f"session_tree: after cd('') pwd = {pwd_after_cd}")
                except Exception as cd_err:
                    _log(f"session_tree: cd('') error = {cd_err}")

                # 尝试 dir
                try:
                    dirs = dv.dir()
                    _log(f"session_tree: dir() = {dirs}")
                    _log(f"session_tree: dirs[0] (dirs) = {dirs[0]}")
                    _log(f"session_tree: dirs[1] (files) = {dirs[1][:5] if dirs[1] else []}...")
                except Exception as dir_err:
                    _log(f"session_tree: dir() error = {dir_err}")

            except Exception as e:
                _log(f"session_tree: debug error = {e}")

            def get_dir_tree(path: List[str], depth: int = 0) -> List[Dict[str, Any]]:
                """递归获取目录树"""
                if depth >= max_depth:
                    return []
                result = []
                try:
                    # 先 cd 到根目录
                    dv.cd('')
                    # 处理路径 - 去掉开头的空字符串
                    clean_path = path[1:] if path and path[0] == '' else path
                    if clean_path:
                        dv.cd(clean_path)

                    # 检查当前路径
                    try:
                        current = dv.pwd()
                        _log(f"session_tree: pwd={current}")
                    except Exception as pwd_err:
                        _log(f"session_tree: pwd error: {pwd_err}")

                    dirs = dv.dir()
                    _log(f"session_tree: path={path}, dirs[0]={dirs[0]}, dirs[1]={dirs[1][:5] if dirs[1] else []}...")

                    for name in sorted(dirs[0]):
                        if name.startswith('.'):
                            continue
                        child_path = path + [name] if path else ['', name]
                        try:
                            dv.cd('')  # go to root first
                            dv.cd(child_path[1:] if child_path[0] == '' else child_path)
                            subdirs = dv.dir()[0]
                            has_children = any(not d.startswith('.') for d in subdirs)
                            dv.cd('')  # go back to root
                            if clean_path:
                                dv.cd(clean_path)
                        except:
                            has_children = False
                        result.append({
                            "name": name,
                            "path": child_path,
                            "hasChildren": has_children,
                        })
                except Exception as e:
                    _log(f"session_tree error at {path}: {e}")
                return result

            tree = get_dir_tree([''])
            _log(f"session_tree: Returning {len(tree)} top-level entries")

        return {"tree": tree}

    def _handle_qubit_params(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """获取量子比特参数"""
        qname = data.get("name")
        if not qname:
            return {"error": "Qubit name required"}

        if self._fallback.is_degraded:
            # 降级模式下尝试从本地数据获取
            for q in self._fallback_qubits:
                if q.get("name") == qname:
                    return {
                        "name": qname,
                        "session_path": [],
                        "params": q,
                        "source": "fallback",
                        "fallback_message": self._get_fallback_message(),
                    }
            return {
                "error": f"Qubit {qname} not found in fallback data",
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            return {"error": "Not connected to LabRAD"}

        with self._labrad_lock:
            s = self._labrad.s
            if not s or qname not in s.keys():
                return {"error": f"Qubit {qname} not found"}

            # 唯一读路径：registry 树（与 /qubit/registry 同源），只投影历史键集
            tree, reg_error = self._read_registry_tree(qname)
            if not reg_error and tree:
                flat = self._flatten_registry_tree(tree)
                params = {
                    key: self._legacy_param_value(flat.get(key))
                    for key in self.PARAM_KEYS
                    if key in flat
                }
                return {
                    "name": qname,
                    "session_path": self._labrad.session_path,
                    "params": params,
                    "params_source": "registry",
                }

            # registry 打不开时退回 qubit 对象投影（老路径），并说明来源
            qobj = s[qname]
            return {
                "name": qname,
                "session_path": self._labrad.session_path,
                "params": self._params_from_qubit_object(qobj),
                "params_source": "qubit_object",
                "registry_error": reg_error or "registry 为空",
            }

    # `/qubit/params` 的历史键集：面板按这些键展示/回写，**不要**随手加键
    # （前端会把整个 params 原样 parseFloat 回写，非数值键会变成 NaN 写进 registry）。
    PARAM_KEYS: Tuple[str, ...] = (
        "f10",
        "fread",
        "fc",
        "f21",
        "bias_z",
        "PiGate.amp",
        "PiGate.length",
        "PiGate.alpha",
        "PiGate.zpa",
        "PiHalf.amp",
        "PiHalf.length",
        "PiHalf.alpha",
        "PiHalf.zpa",
        "ReadIn.power",
        "ReadIn.length",
        "ReadIn.ring_power",
        "ReadIn.ring_length",
        "ReadIn.zpa",
        "ReadOut.amp",
        "ReadOut.length",
        "ReadOut.window_type",
        "discriminator.center0",
        "discriminator.center1",
        "discriminator.measure_f0",
        "discriminator.measure_f1",
        "discriminator.method",
        "discriminator.radius0",
        "discriminator.threshold",
    )

    @staticmethod
    def _legacy_param_value(value: Any) -> Optional[float]:
        """registry 值 → `/qubit/params` 的历史形状（数值或 None）。

        老实现用 `float()` 强转：字符串（`window_type`/`method`）与列表
        （`discriminator.center0`）都变成 None。这里保持同样的可见结果，
        免得前端面板把字符串 `parseFloat` 成 NaN 再写回 registry。
        """
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, (int, float)):
            return float(value)
        return None

    @staticmethod
    def _params_from_qubit_object(qobj: Any) -> Dict[str, Any]:
        """从厂商 qubit 对象投影老键集（registry 不可用时的退路）。"""

        def get_param(obj: Any, key: str) -> Optional[float]:
            try:
                val = getattr(obj, key, None)
                if val is not None:
                    return float(val)
            except Exception:  # noqa: BLE001
                pass
            return None

        def get_nested_param(obj: Any, parent: str, child: str) -> Optional[float]:
            try:
                parent_obj = getattr(obj, parent, None)
                if parent_obj is not None:
                    val = getattr(parent_obj, child, None)
                    if val is not None:
                        return float(val)
            except Exception:  # noqa: BLE001
                pass
            return None

        params: Dict[str, Any] = {
            "f10": get_param(qobj, "f10"),
            "fread": get_param(qobj, "fread"),
            "fc": get_param(qobj, "fc"),
            "f21": get_param(qobj, "f21"),
            "bias_z": get_param(qobj, "bias_z"),
        }
        for parent in ("PiGate", "PiHalf"):
            for child in ("amp", "length", "alpha", "zpa"):
                params[f"{parent}.{child}"] = get_nested_param(qobj, parent, child)
        for child in ("power", "length", "ring_power", "ring_length", "zpa"):
            params[f"ReadIn.{child}"] = get_nested_param(qobj, "ReadIn", child)
        for child in ("amp", "length", "window_type"):
            params[f"ReadOut.{child}"] = get_nested_param(qobj, "ReadOut", child)
        for child in (
            "center0",
            "center1",
            "measure_f0",
            "measure_f1",
            "method",
            "radius0",
            "threshold",
        ):
            params[f"discriminator.{child}"] = get_nested_param(qobj, "discriminator", child)
        return params

    # ── D2：只读 registry 快照端点 ────────────────────────────────────────
    @staticmethod
    def _unwrap_registry_value(v: Any) -> Any:
        """registry 值 -> JSON 友好类型（numpy 标量 / 容器 / 其它转字符串）。"""
        try:
            import numpy as np
        except Exception:
            np = None
        if np is not None:
            if isinstance(v, np.floating):
                return float(v)
            if isinstance(v, np.integer):
                return int(v)
            if isinstance(v, np.bool_):
                return bool(v)
        if isinstance(v, (list, tuple)):
            return [QuantumService._unwrap_registry_value(x) for x in v]
        if isinstance(v, dict):
            return {str(k): QuantumService._unwrap_registry_value(x) for k, x in v.items()}
        if isinstance(v, (int, float, str, bool)) or v is None:
            return v
        return str(v)

    def _registry_handle(self, qname: str):
        """拿某个 qubit 的 registry wrapper。

        `cxn.registry_wrapper` 在 labrad.client.Client 上不存在；正确入口是
        `lqms.pyle.registry_wrapper2.RegistryWrapper(cxn, session)[qubit]`
        （registry_wrapper2 是编译好的 .pyd，只能用不能改）。
        """
        from lqms.pyle import registry_wrapper2

        cxn = getattr(self._labrad, "_cxn", None)
        if cxn is None:
            raise RuntimeError("LabRAD 连接句柄不可用")
        session = self._labrad.session_path or []
        return registry_wrapper2.RegistryWrapper(cxn, session)[qname]

    # ── registry 读取（唯一实现：/qubit/registry、/qubit/params 共用）──────
    def _read_registry_tree(self, qname: str) -> Any:
        """读某个 qubit 的完整 registry 树，返回 `(tree, error)`。

        **调用方必须已持有 `self._labrad_lock` 且已确认连接**（本函数不加锁，
        避免和 `_handle_qubit_params` 的锁嵌套）。单个键读失败不整体失败，
        该键记为 `<unreadable: ...>`，其余照常返回。
        """
        try:
            reg = self._registry_handle(qname)
        except Exception as e:  # noqa: BLE001
            return None, f"registry open failed: {e}"

        out: Dict[str, Any] = {}
        try:
            keys = list(reg.keys())
        except Exception as e:  # noqa: BLE001
            return None, f"registry keys failed: {e}"

        for k in sorted(keys):
            try:
                v = reg[k]
            except Exception as e:  # noqa: BLE001
                out[str(k)] = f"<unreadable: {e}>"
                continue
            if hasattr(v, "keys"):
                # registry_wrapper2 的 keys() 只返回键名，取值要用 v[name]
                try:
                    out[str(k)] = {
                        str(sk): self._unwrap_registry_value(v[sk]) for sk in v.keys()
                    }
                except Exception as e:  # noqa: BLE001
                    out[str(k)] = f"<unreadable: {e}>"
            else:
                out[str(k)] = self._unwrap_registry_value(v)
        return out, ""

    def _handle_qubit_registry(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读：摊平某个 qubit 的完整 registry（含 timing.* 等 /qubit/params 拿不到的键）。

        D2：以前 `reg_snapshot.py` 自己连 LabRAD，绕过了本服务的串行锁、忙/卡死判断、
        写闸门与 P3 审计链。现在统一走这个端点。
        """
        qname = data.get("name")
        if not qname:
            return {"error": "Qubit name required"}

        if self._fallback.is_degraded:
            return {
                "error": "LabRAD 不可用（降级模式），无法读取 registry",
                "fallback_message": self._get_fallback_message(),
            }

        if not self._ensure_connected():
            return {"error": "Not connected to LabRAD"}

        with self._labrad_lock:
            out, error = self._read_registry_tree(qname)
            if error:
                return {"error": error, "name": qname}
            return {
                "name": qname,
                "session_path": self._labrad.session_path,
                "registry": out,
                "source": "labrad",
            }

    def _handle_qubit_set_params(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """设置量子比特参数"""
        qname = data.get("name")
        params = data.get("params", {})

        if not qname:
            return {"success": False, "error": "Qubit name required"}

        # 写闸门：只读联调期间禁止改参
        if not self._actuation_flags()["allow_set_params"]:
            return {
                **error_envelope(
                    "read_only",
                    "当前为只读联调，禁止修改 qubit 参数",
                    success=False,
                    actuation_allowed=False,
                ),
                "hint": "如需改参请将 fallback_config.json 的 quantum_service.actuation.allow_set_params 设为 true，"
                        "或设置环境变量 QMCLAW_ALLOW_SET_PARAMS=1（须人工确认并记录）",
            }

        if self._exec_stuck:
            return {
                **error_envelope("stuck", self._exec_stuck, success=False),
                "hint": "上一次执行超时后工作线程可能仍在真机上运行，已拒绝改参。",
            }

        if self._fallback.is_degraded:
            return {
                **error_envelope(
                    "degraded",
                    "LabRAD 不可用，无法设置参数",
                    success=False,
                    fallback_message=self._get_fallback_message(),
                ),
            }

        if not self._ensure_connected():
            return {
                **error_envelope("not_connected", "Not connected to LabRAD", success=False),
            }

        with self._labrad_lock:
            s = self._labrad.s
            if not s or qname not in s.keys():
                return {"success": False, "error": f"Qubit {qname} not found"}

            res = self._write_qubit_params(qname, params)

            return {
                "success": len(res["errors"]) == 0,
                "name": qname,
                "updated": res["updated"],
                "errors": res["errors"] if res["errors"] else None,
            }

    # ── 只读分析：读出对比度（contrast） ─────────────────────────────────
    def _handle_qubit_contrast(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """只读：计算某个比特的读出对比度（contrast）。

        只读豁免写闸门（口径同 /qubit/registry）：它只从 DataVault 读历史
        数据集 + 查 discriminator 标定值，不向真机下发任何指令。
        但仍走同一条执行通道（busy 串行 + 看门狗），避免与真机实验并发。

        口径代码不在本仓：来自上游 vendor/OpenQWF/adapters/lqcs.py 的
        build_contrast_code / annotate，本仓只做转发与判据。
        """
        from ..common.metrics import evaluate_contrast, resolve_threshold
        from .experiments.codegen import SAFE_QUBIT_RE

        name = str(data.get("name") or "").strip()
        if not name:
            return {
                **error_envelope("validation_error", "Qubit name required", success=False),
                "hint": 'POST /qubit/contrast {"name": "<qubit>"}',
            }
        if not SAFE_QUBIT_RE.match(name):
            return {
                **error_envelope("validation_error", f"Invalid qubit name: {name!r}", success=False),
                "hint": "比特名只允许 A-Za-z0-9_%-（上游片段会把名字写进下发代码）",
            }
        kind = str(data.get("kind") or "IQraw").strip()
        if not SAFE_QUBIT_RE.match(kind):
            return {
                **error_envelope("validation_error", f"Invalid dataset kind: {kind!r}", success=False),
                "hint": "kind 只允许 A-Za-z0-9_%-",
            }
        dataset_id = data.get("dataset_id", data.get("dataset"))
        if dataset_id in (None, ""):
            dataset_id = None
        else:
            try:
                dataset_id = int(dataset_id)
            except (TypeError, ValueError):
                return {
                    **error_envelope("validation_error", f"Invalid dataset id: {dataset_id!r}", success=False),
                }
        # 门限默认取 lab_criteria.json 的 weak_but_usable（与上游 0.4 同源）
        raw_threshold = data.get("threshold")
        if raw_threshold is None:
            resolved = resolve_threshold("contrast", "weak_but_usable")
            raw_threshold = resolved.get("value")
            if raw_threshold is None:
                raw_threshold = 0.4
        try:
            threshold = float(raw_threshold)
        except (TypeError, ValueError):
            return {
                **error_envelope("validation_error", f"Invalid threshold: {raw_threshold!r}", success=False),
            }

        if self._exec_stuck:
            return {
                **error_envelope("stuck", self._exec_stuck, success=False),
                "hint": "上一次执行超时后工作线程可能仍在真机上运行，已拒绝新的只读分析。",
            }
        if self._fallback.is_degraded:
            return {
                **error_envelope(
                    "degraded",
                    "LabRAD 不可用（降级模式），无法读取历史数据集",
                    success=False,
                    fallback_message=self._get_fallback_message(),
                )
            }
        if not self._ensure_connected():
            return {
                **error_envelope("not_connected", "Not connected to LabRAD", success=False)
            }

        try:
            from services.workflow_service.dsl.backends.lqcs import (
                annotate,
                build_contrast_code,
            )
        except Exception as exc:  # 上游 submodule 没初始化 / 上游改坏了
            return {
                **error_envelope(
                    "backend_unavailable",
                    f"对比度口径不可用：{type(exc).__name__}: {exc}",
                    success=False,
                ),
                "hint": "上游 submodule 未初始化：git submodule update --init --recursive vendor/OpenQWF",
            }

        code = build_contrast_code(dataset_id, name, kind)
        task_id = str(data.get("task_id") or f"contrast_{int(time.time() * 1000)}")
        try:
            timeout = float(data.get("timeout") or 300)
        except (TypeError, ValueError):
            timeout = 300.0

        event = threading.Event()
        job_id = self._submit_job(code, task_id, timeout, wait_event=event)
        try:
            wait_s = timeout + 30.0
            finished = event.wait(timeout=wait_s)
        finally:
            self._job_events.pop(job_id, None)
        job = self._jobs.get(job_id) or {}
        if not finished:
            return {
                **error_envelope(
                    "timeout",
                    f"waited {wait_s:.0f}s in hardware lane without finishing",
                    success=False,
                    task_id=task_id,
                    job_id=job_id,
                ),
                "hint": "任务仍在排队或执行中，可用 GET /jobs/{job_id} 查进度。",
            }

        res = job.get("result") or {}
        if res.get("error") or res.get("status") not in (None, "success", "completed"):
            return {
                **error_envelope(
                    "internal_error",
                    res.get("error") or f"contrast execution failed: {res.get('status')}",
                    success=False,
                    task_id=task_id,
                    job_id=job_id,
                ),
                "stdout": res.get("stdout", ""),
                "stderr": res.get("stderr", ""),
            }

        parsed = annotate("contrast", {"threshold": threshold}, res)
        if parsed.get("error"):
            return {
                **error_envelope(
                    "validation_error", str(parsed["error"]), success=False,
                    task_id=task_id, job_id=job_id,
                ),
                "hint": "常见原因：没有匹配的 IQraw 数据集 / 数据集形状不是 IQraw(shape[1]>=5)。",
            }

        contrast = parsed.get("contrast")
        assessment = evaluate_contrast(contrast) if contrast is not None else None
        return {
            "success": True,
            "name": name,
            "dataset_id": parsed.get("dataset_id"),
            "contrast": contrast,
            "metrics": parsed.get("metrics") or {},
            "passed": bool(parsed.get("passed")),
            "threshold": threshold,
            "verdict": (assessment or {}).get("verdict"),
            "assessment": assessment,
            "source": "lqcs",
            "task_id": task_id,
            "job_id": job_id,
        }

    # ── 寄存器写入（set_params / apply_dataset 共用） ─────────────────────
    def _write_qubit_params(self, qname: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """把 {key: value} 写进 qubit 寄存器；键形如 'f10' / 'PiGate.amp' / 'timing.xy'。

        先写 qubit 对象（厂商对象的正常路径），拿不到的键（timing.* / channels.* /
        correction.* 只存在于 registry）再退回 registry 写 —— 厂商实验改的就是 registry。
        """
        s = self._labrad.s
        if not s or qname not in s.keys():
            return {"updated": [], "errors": [f"Qubit {qname} not found"]}

        qobj = s[qname]
        updated: List[str] = []
        errors: List[str] = []

        for key, value in params.items():
            if value is None:
                continue
            qobj_ok = False
            qobj_err = None
            try:
                parts = key.split(".")
                if len(parts) == 1:
                    setattr(qobj, key, value)
                    qobj_ok = True
                elif len(parts) == 2:
                    parent = getattr(qobj, parts[0], None)
                    if parent is not None:
                        setattr(parent, parts[1], value)
                        qobj_ok = True
                    else:
                        qobj_err = f"{key}: parent not found on qubit object"
                else:
                    qobj_err = f"{key}: unsupported key depth"
            except Exception as e:
                qobj_err = f"{key}: {str(e)}"

            if qobj_ok:
                updated.append(key)
                continue

            # D2：qubit 对象上拿不到的键（timing.* / correction.* / channels.*）
            # 退回 registry 写 —— 厂商实验改的就是 registry。
            try:
                reg = self._registry_handle(qname)
                if "." in key:
                    parent, child = key.split(".", 1)
                    reg[parent][child] = value
                else:
                    reg[key] = value
                updated.append(key)
            except Exception as e:
                errors.append(f"{qobj_err or key}; registry write failed: {e}")

        return {"updated": updated, "errors": errors}

    # ── 数据集参数快照写回（D2 的延伸：现场对齐 / 实验后回滚） ─────────────
    @staticmethod
    def _flatten_registry_tree(tree: Dict[str, Any]) -> Dict[str, Any]:
        """registry 树 -> 扁平 {key: value}（'PiGate.amp' 这种两点键）。"""
        flat: Dict[str, Any] = {}
        for k, v in tree.items():
            if isinstance(v, dict):
                for sk, sv in v.items():
                    flat[f"{k}.{sk}"] = sv
            else:
                flat[str(k)] = v
        return flat

    @staticmethod
    def _values_equal(a: Any, b: Any) -> bool:
        """数值按相对误差比，列表逐元素比，其余按字符串比。"""
        if isinstance(a, bool) or isinstance(b, bool):
            return str(a) == str(b)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            try:
                return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)))
            except Exception:  # noqa: BLE001
                return False
        if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
            return len(a) == len(b) and all(
                QuantumService._values_equal(x, y) for x, y in zip(a, b))
        return str(a) == str(b)

    def _read_dataset_parameters(self, dataset_id: int) -> Dict[str, Any]:
        """读数据集 parameters（厂商实验把整份寄存器快照写在这里）。"""
        from lqms.data_process import dataAnalysisCore as dc

        cxn = getattr(self._labrad, "_cxn", None)
        if cxn is None:
            raise RuntimeError("LabRAD 连接句柄不可用")
        session = self._labrad.session_path or []
        dl = dc.DataLab(session, cxn.data_vault, dv_type="data_vault")
        dl.loadDataset(int(dataset_id))
        params = getattr(dl, "parameters", None) or {}
        return {str(k): self._unwrap_registry_value(v) for k, v in params.items()}

    def _handle_qubit_apply_dataset(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """把数据集里记录的寄存器快照写回量子比特（实验后对齐现场 / 回滚）。

        厂商实验（s21_zpa2d / iqraw / pidf …）会静默改寄存器 —— 例如 s21 的
        auto-update 回写 fread、宽频 pidf 把 f10 写到错误频点，而数据集的
        `parameters` 里留有实验当时的完整 registry 快照（键形如 `q7ld3.f10`）。
        本端点取出该比特前缀的键，与当前 registry 比对后**只写回有差异的键**。

        请求体：
          name      必填，比特名（如 q7ld3）
          dataset   必填，数据集编号（如 1032）
          skip      可选，跳过的键前缀列表，默认 ["discriminator."]
                    （discriminator 中心是测量拟合产物，会被 iqraw 自动重算，
                      默认不写回；要写回就把它加进 include）
          include   可选，强制写回的键前缀列表（覆盖 skip，并且即使值相同也重写）
          dry_run   可选，true 时只 diff 不写
        """
        qname = data.get("name")
        dataset_id = data.get("dataset")
        if not qname:
            return {"success": False, "error": "Qubit name required"}
        if dataset_id is None:
            return {"success": False, "error": "Dataset id required"}

        try:
            dataset_id = int(dataset_id)
        except (TypeError, ValueError):
            return {"success": False, "error": f"Invalid dataset id: {dataset_id!r}"}

        skip = list(data.get("skip") or ["discriminator."])
        include = list(data.get("include") or [])
        dry_run = bool(data.get("dry_run", False))

        # 写闸门：只读联调期间禁止改参
        if not self._actuation_flags()["allow_set_params"]:
            return {
                **error_envelope(
                    "read_only",
                    "当前为只读联调，禁止修改 qubit 参数",
                    success=False,
                    actuation_allowed=False,
                ),
                "hint": "如需改参请将 fallback_config.json 的 quantum_service.actuation.allow_set_params 设为 true，"
                        "或设置环境变量 QMCLAW_ALLOW_SET_PARAMS=1（须人工确认并记录）",
            }

        if self._exec_stuck:
            return {
                **error_envelope("stuck", self._exec_stuck, success=False),
                "hint": "上一次执行超时后工作线程可能仍在真机上运行，已拒绝改参。",
            }

        if self._fallback.is_degraded:
            return {
                **error_envelope(
                    "degraded",
                    "LabRAD 不可用，无法写回数据集参数",
                    success=False,
                    fallback_message=self._get_fallback_message(),
                ),
            }

        if not self._ensure_connected():
            return {
                **error_envelope("not_connected", "Not connected to LabRAD", success=False),
            }

        with self._labrad_lock:
            try:
                params = self._read_dataset_parameters(dataset_id)
            except Exception as e:
                return {"success": False, "error": f"read dataset failed: {e}",
                        "name": qname, "dataset": dataset_id}

            prefix = f"{qname}."
            snapshot = {k[len(prefix):]: v for k, v in params.items() if k.startswith(prefix)}
            if not snapshot:
                return {
                    "success": False,
                    "error": f"数据集 {dataset_id} 里没有 {prefix}* 键",
                    "name": qname, "dataset": dataset_id,
                    "dataset_keys": sorted(params.keys())[:20],
                }

            try:
                reg = self._registry_handle(qname)
                current: Dict[str, Any] = {}
                for k in sorted(reg.keys()):
                    try:
                        v = reg[k]
                    except Exception as e:  # noqa: BLE001
                        current[str(k)] = f"<unreadable: {e}>"
                        continue
                    if hasattr(v, "keys"):
                        try:
                            for sk in v.keys():
                                current[f"{k}.{sk}"] = self._unwrap_registry_value(v[sk])
                        except Exception as e:  # noqa: BLE001
                            current[str(k)] = f"<unreadable: {e}>"
                    else:
                        current[str(k)] = self._unwrap_registry_value(v)
            except Exception as e:
                return {"success": False, "error": f"registry open failed: {e}",
                        "name": qname, "dataset": dataset_id}

            todo: Dict[str, Any] = {}
            unchanged: List[str] = []
            skipped: List[str] = []
            for k, v in sorted(snapshot.items()):
                forced = any(k.startswith(p) for p in include)
                if any(k.startswith(p) for p in skip) and not forced:
                    skipped.append(k)
                    continue
                if not forced and k in current and self._values_equal(current[k], v):
                    unchanged.append(k)
                    continue
                todo[k] = v

            result = {
                "success": True,
                "name": qname,
                "dataset": dataset_id,
                "dry_run": dry_run,
                "compared": len(snapshot),
                "to_apply": len(todo),
                "unchanged": len(unchanged),
                "skipped": skipped,
                "changes": {k: {"from": current.get(k, "<缺失>"), "to": v} for k, v in todo.items()},
                "session_path": self._labrad.session_path,
            }

            if dry_run or not todo:
                result["updated"] = []
                result["errors"] = None
                result["note"] = "dry-run，未写回" if dry_run else "没有需要写回的差异"
                return result

            res = self._write_qubit_params(qname, todo)
            result["updated"] = res["updated"]
            result["errors"] = res["errors"] or None
            result["success"] = not res["errors"]

            # 写后校验：重新摊平 registry 再比
            try:
                reg2 = self._registry_handle(qname)
                after: Dict[str, Any] = {}
                for k in sorted(reg2.keys()):
                    try:
                        v = reg2[k]
                    except Exception as e:  # noqa: BLE001
                        after[str(k)] = f"<unreadable: {e}>"
                        continue
                    if hasattr(v, "keys"):
                        try:
                            for sk in v.keys():
                                after[f"{k}.{sk}"] = self._unwrap_registry_value(v[sk])
                        except Exception as e:  # noqa: BLE001
                            after[str(k)] = f"<unreadable: {e}>"
                    else:
                        after[str(k)] = self._unwrap_registry_value(v)
                bad = [k for k, v in todo.items() if not self._values_equal(after.get(k), v)]
                result["verified"] = len(todo) - len(bad)
                result["mismatch"] = bad
            except Exception as e:  # noqa: BLE001
                result["verified"] = None
                result["verify_error"] = str(e)

            return result

    def _backend_summary(self) -> Dict[str, Any]:
        """``/health`` 用的后端摘要：**只看缓存，不探测**。

        ``/health`` 会被网关和其它服务高频轮询，而 qiskit 探测可能要起子进程、
        lqcs 探测可能吃一次 TCP 超时。完整（含实时探测）的信息走 ``GET /backends``。
        """
        mode = self._get_mode()
        return {
            "order": self._policy.resolve(mode),
            "active": self._policy.peek_active(mode),
            "preferred": self._policy.preferred,
            "cached": self._policy.cache_snapshot(),
            "detail_endpoint": "/backends",
        }

    def get_health(self) -> Dict[str, Any]:
        """获取健康状态

        可用性判据只有一份：``services/common/availability.py``。
        这里只负责把本服务的现场字段喂进去，并把 ``availability`` 连同历史
        ``status`` / ``labrad_connected`` 等字段一起回给调用方（老消费者不受影响）。
        """
        labrad_ok = self._labrad is not None and self._labrad.connected
        fallback_info = self._fallback.get_status_info()
        busy = self._busy.is_set()
        stuck = self._exec_stuck is not None
        availability = build_availability(
            device="labrad",
            device_connected=labrad_ok,
            mode=self._get_mode(),
            fallback_state=fallback_info["state"],
            offline_available=self._offline_provider is not None
            and self._offline_provider.is_available,
            stuck=stuck,
            busy=busy,
            session_path=self._labrad.session_path if self._labrad else None,
            initializing=not self._init_started,
        )

        return {
            "status": derive_legacy_status(availability),
            "availability": availability,
            "service": "quantum_service",
            # 后端层面的"能不能干活"：没有真机但 qiskit 可用时，
            # status 仍是 degraded（没连上设备，语义正确），但实验是可执行的。
            "backend_active": self._policy.peek_active(self._get_mode()),
            "execution_available": self._policy.peek_active(self._get_mode()) is not None,
            "labrad_connected": labrad_ok,
            "fallback_mode": self._fallback.is_degraded,
            "fallback_state": fallback_info["state"],
            "init_started": self._init_started,
            "ready": not busy,
            "busy": busy,
            "current_task": self._current_task_id,
            "running_tasks": len(self._running_tasks),
            "session_path": self._labrad.session_path if self._labrad else None,
            "fallback_message": self._get_fallback_message(),
            "mode": self._get_mode(),
            "backends": self._backend_summary(),
            "lane": self._lane_snapshot(),
            "stuck": stuck,
            "stuck_reason": self._exec_stuck,
            **log_stats(),
            **self._connection_fields(),
        }

    def shutdown(self):
        """关闭服务"""
        # 停止重连定时器
        self._fallback._cancel_retry_timer()
        if self._labrad:
            self._labrad.shutdown()
        super().shutdown()


def _optional_int(value: Any) -> Optional[int]:
    """``None`` / 空串 / 非数字 → ``None``（不抛错，语义层参数尽量宽容）。"""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main():
    """主入口"""
    service = QuantumService(port=3003)
    run_service(service)


if __name__ == "__main__":
    main()
