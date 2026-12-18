# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/analysis_service/server.py - 数据分析服务

提供数据分析和绘图功能：
- DataLab 集成（参考 dp_config.py）
- 数据绘图
- 统计分析
- 实验代码执行（带 busy 锁，防止并发）
"""
import ast
import json
import time
import threading
import sys
import traceback
import base64
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from ..base import BaseService, ServiceConfig, run_service, _safe_print
from ..common import setup_logging, config, FallbackManager, ConnectionState
from ..common.errors import error_envelope
from ..common.availability import build_availability, derive_legacy_status
from ..common.offline_data_provider import OfflineDataProvider
from ..common.offline_data_lab import OfflineDataLab, OfflineQubitUpdater
from ..common.offline_variant_generator import VariantGenerator
from ..common.plotting import serialized_plot
from ..common.metric_convert import describe as describe_conversion, to_evidence
from . import fitting

def _lqcs_available() -> bool:
    """厂商引擎是否可 import（不 import 就不报错，只回答有没有）。"""
    pass

def _log(msg: str):
    """安全日志输出"""
    pass

def _json_safe(obj: Any) -> Any:
    """把 numpy 类型递归转成可 JSON 序列化的原生类型。

    体检结果里混着 np.float64 / np.bool_，直接 json.dumps 会 500；
    防御性地转一层，别让错误信息本身也变成错误。
    """
    pass

class AnalysisService(BaseService):
    """数据分析服务

    核心功能（参考 dp_config.py 和 agent_runner_server.py）：
    - LabRAD 连接管理
    - DataLab 初始化
    - 数据加载和操作
    - 绘图生成
    - 统计分析
    - 实验代码执行（带 busy 锁）
    - 离线模式支持
    """

    class Mode:
        ONLINE = 'online'
        OFFLINE = 'offline'
        AUTO = 'auto'

    def __init__(self, port: int=3004):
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

    def _find_qmclaw_root(self) -> Path:
        """找到 QMClaw/厂商栈根目录（与 quantum_service/labrad_client.py 对齐）。

        优先级：config/system.json 的 lqcs.paths.backend_dir → env BACKEND_DIR
        → 从本文件向上查找含 measure_scripts 的祖先目录。三者都没有才抛错。
        """
        pass

    def _setup_paths(self):
        """设置 Python 路径（config/env 优先，与 quantum_service/labrad_client.py 对齐）。"""
        pass

    def before_start(self):
        """启动前初始化 - LabRAD 连接失败时进入降级模式"""
        pass

    def _init_info_optional(self, dc, QubitUpdater, get_info_path):
        """初始化 InfoBase 与 QubitUpdater（两者都可缺失，不影响 DataLab 出图）。

        info 文件（registry 的 info path，本机为 <PATH>）可能不存在：
        此时 QubitUpdater 不可用，绘图命令里的 qter.fitData 会退化为原始数据绘图。
        之前在 _do_reconnect / _handle_connect 里这一步没有单独兜底，导致
        "LabRAD 明明连上了，却仍被判定为连接失败"。
        """
        pass

    def _do_reconnect(self) -> bool:
        """执行重连

        AUTO 模式下也允许重试：服务启动瞬间 LabRAD 常被 quantum_service 的
        重初始化占用，首次连接会超时；此前"从未成功连接过就跳过重连"会让
        analysis 永久停在 offline，只能重启进程（2026-11-02 实测）。
        重试上限由 FallbackManager.max_retry_attempts 控制（默认 5 次）。
        """
        pass

    def _load_fallback_data(self):
        """加载降级数据"""
        pass

    def _init_offline_provider(self):
        """初始化离线数据提供器和变体生成器"""
        pass

    @property
    def _is_offline_mode(self) -> bool:
        """检查是否处于离线模式"""
        pass

    def _set_mode(self, mode: str) -> bool:
        """设置运行模式"""
        pass

    def _get_mode(self) -> str:
        """获取当前运行模式"""
        pass

    def _connection_fields(self) -> Dict[str, Any]:
        """健康接口共用的连接与闸门字段"""
        pass

    def _load_session_config(self) -> List[str]:
        """加载会话配置（唯一实现在 services/common/session.py）"""
        pass

    def _switch_session(self, session_path: List[str]):
        """切换会话（参考 dp_config.py switch_session 函数）"""
        pass

    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]:
        """处理分析请求"""
        pass

    def _handle_health(self) -> Dict[str, Any]:
        """健康检查（HTTP 层通常已被 base_service 拦下，这里只做委托）。

        早前这里另写了一份判据（不认 stuck / offline_provider），与
        ``get_health`` 不一致。现在只有 ``get_health`` 一份。
        """
        pass

    def _handle_mode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """处理模式切换请求

        切到 online/auto 时清掉永久降级并实际尝试连接，响应带 connected 与失败原因。
        """
        pass

    def _try_connect(self) -> bool:
        """懒创建并连接 LabRAD（供模式切换使用）"""
        pass

    def _handle_datasets_offline(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        """获取离线数据集列表"""
        pass

    @serialized_plot
    def _handle_plot_offline(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """从离线数据绘制图表"""
        pass

    @serialized_plot
    def _handle_fit_kinds(self) -> Dict[str, Any]:
        pass

    def _handle_health_report(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """DataVault 单比特体检：离线读 HDF5，按比特汇总性质并判活。

        body: {vault_dir, start?, end?}
        返回: {success, count, alive, vault, start, end, rows, csv, markdown}

        这是**只读离线**计算：不连 LabRAD、不下发任何代码，因此不受写闸门约束
        （与 quantum_service 的只读端点同一口径）。
        """
        pass

    def _handle_metrics_convert(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def _series_for(self, data: Dict[str, Any]):
        """拿到 ``(x, y, meta)``。

        取数顺序：

        1. 内联 ``x`` / ``y``（工具与测试用）；
        2. **真机裸号**（如 ``5210``）→ ``series_source`` 直读厂商 DataVault
           （只读；按文件名列名选列、按厂商口径换算单位）；
        3. 回落离线库（``日期_编号`` 形式的离线数据集，如 ``<SESSION_ID>``）。
        """
        pass

    def _resolve_fit_kind(self, requested: str, meta: Dict[str, Any]) -> str:
        """定拟合用的 kind：调用方给的 → 数据集文件名推的 → 数据集自带的。

        真机 run 里 stage 名与厂商实验名可能对不上（``alphafine`` 那一步落的是
        ``Ramsey df`` 数据集），所以允许用数据集自身的实验名兜底。
        """
        pass

    def _handle_fit(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def _render_fit_plot(self, kind: str, x, y, result: Dict[str, Any]) -> str:
        """把散点 + 关键物理量画一张图，存到 web/public/plots 并返回相对 URL。"""
        pass

    def _handle_replay_plot(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """离线复现：按 dataset_id 重新拟合并出图（不依赖厂商 qter.fitData）。"""
        pass

    def _handle_plot_offline_v2(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        新版离线绘图接口

        支持 qter.fitData() 等在线绘图命令格式，
        使用 OfflineDataLab 模拟 DataLab 接口。

        请求格式:
        {
            "dataset_id": "<SESSION_ID>",
            "command": "qter.fitData(collect=True, do_plot=True)"  // 可选
        }

        返回格式:
        {
            "success": true,
            "image": "data:image/png;base64,...",
            "dataset_name": "...",
            "qubit": "...",
            "experiment_type": "..."
        }
        """
        pass

    @serialized_plot
    def _handle_plot_online_v2(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        在线（活数据）拟合接口，形状与 /plot/offline/v2 一致。

        离线接口只认 HDF5 索引里的 id（形如 "<SESSION_ID>"），
        真机刚跑出来的数据集 id 是纯数字实验编号（如 "894"），两者对不上，
        所以活数据必须走这个在线端点（self._data = LabRAD DataLab）。

        请求: {"dataset_id": "894", "command": "qter.fitData(do_plot=False)"}
        返回: {"success": true, "image": "data:image/png;base64,...", "fit_metrics": {...}}
        """
        pass

    def _lqcs_python(self) -> str:
        """lqcs env 解释器路径：env → 配置 → 常见安装路径。"""
        pass

    def _plot_worker_reader_loop(self, proc: subprocess.Popen, generation: int) -> None:
        """常驻 worker 的 stdout 读线程：按 id 把 JSON 响应分发给等待中的请求。"""
        pass

    def _ensure_plot_worker(self, exe: str, root: Path) -> bool:
        """确保常驻 worker 已启动且预热完成（进程存活 + READY 握手）。"""
        pass

    def _stop_plot_worker(self) -> None:
        """停止常驻 worker（服务退出 / 预加载失败时调用）。"""
        pass

    def _call_plot_worker(self, payload: Dict[str, Any], timeout: float=30.0) -> Optional[dict]:
        """通过常驻 worker 执行一次绘图；不可用时返回 None 让调用方降级。"""
        pass

    def _run_fitdata_subprocess(self, payload: Dict[str, Any], exe: str, root: Path) -> dict:
        """兼容旧路径：每次起一个 lqcs env 子进程跑 fitdata_runner.py（worker 降级用）。"""
        pass

    def before_stop(self):
        """服务停止时收掉常驻 lqcs worker，避免孤儿进程。"""
        pass

    def _handle_plot_vendor_fitdata(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """POST /plot/vendor/fitdata — 在 lqcs 环境用厂商工具出图（qter/px）。

        analysis_service 跑在 base 解释器，没有 lqms/labrad，进程内跑不了厂商
        QubitUpdater/px。优先走常驻 lqcs worker（预加载 lqms/torch，单次 <0.3s）；
        worker 不可用/超时/报错时自动降级回每次起子进程的旧路径，保证出图不断。

        请求: {"dataset_num": 4, "session_path": ["", "<LAB_ID>", "test", "..."],
               "tool": "fitdata" | "px", "plot_command": "多行厂商绘图命令"}
        返回: {"success": true, "image_url": "/plots/xxx.png", "fit_metrics": {...},
               "source": "qter.fitData (lqcs env subprocess)"}

        ``tool="px"`` 时在 lqcs env 执行 ``px.XEB(data,[N],collect=True,do_plot=True)``；
        传 ``plot_command`` 则执行任意厂商绘图命令（import + 表达式），两者都
        由 fitdata_runner.py 的 run_plot_request() 统一处理，绝不在 base 主进程 import lqms。
        """
        pass

    def _extract_fit_metrics(self, cmd_result: Any) -> Dict[str, float]:
        """从 fitData 返回值里抽标量指标，并统一成 *_us 命名。"""
        pass

    def _estimate_t1_us(self, arr: Any) -> Optional[float]:
        """指数衰减兜底拟合 A*exp(-t/tau)+c，返回 tau（µs）。

        与 services/common/offline_data_lab.py 的 T1 拟合同一套逻辑，
        保证在线/离线两条路径给出的 T1_us 语义一致（x 轴 ns → µs）。
        """

        def _exp_decay(t, A, tau, c):
            pass
        pass

    def _execute_plot_command(self, command: str, context: Dict[str, Any]) -> Any:
        """执行厂商绘图命令（支持多行 import / px.XEB / qter.fitData 等表达式）。

        旧实现只 regex 解析 ``qter.fitData(...)`` 的参数，``px.XEB``、前置
        import 和任何多行命令都会被静默吞掉并退化为 raw 散点。这里改为
        AST 切分：除最后一条表达式外的语句在命名空间里 exec（import、赋值、
        T1 zpa 注入都可行），最后一条表达式 eval 后作为结果返回。
        """
        pass

    def _handle_variant_types(self) -> Dict[str, Any]:
        """获取支持的变体类型列表"""
        pass

    def _handle_generate_variant(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """生成数据变体"""
        pass

    def _handle_list_variants(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        """列出已生成的变体"""
        pass

    @serialized_plot
    def _handle_plot_variant(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """绘制变体数据"""
        pass

    def _get_fallback_message(self) -> str:
        """获取降级模式提示信息"""
        pass

    def _handle_connect(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """手动触发连接或重连（可用请求里的 session_path 指定会话）"""
        pass

    def _handle_switch_session(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """切换会话"""
        pass

    def _handle_execute(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """执行分析代码（参考 agent_runner_server.py）"""

        def _execute():
            pass
        pass

    @serialized_plot
    def _handle_plot(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """绘制最新数据集"""
        pass

    @serialized_plot
    def _handle_plot_historical(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """绘制历史数据集"""
        pass

    def _parse_dataset_name(self, name: str) -> Dict[str, Any]:
        """解析数据集名称，返回实验元数据

        格式: "00657 - q21_11: IQraw"
        返回: {"exp_num": 657, "qubit": "q21_11", "exp_type": "iqraw"}
        """
        pass

    def _get_experiment_config(self, exp_type: str) -> Optional[Dict[str, Any]]:
        """获取实验配置"""
        pass

    def _substitute_plot_command(self, command: str, exp_num: int, qubit: str) -> str:
        """替换绘图命令中的占位符"""
        pass

    @serialized_plot
    def _handle_plot_experiments(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """根据实验类型绘图（新版）

        流程：
        1. 解析数据集名称获取 {exp_num, qubit, exp_type}
        2. 根据 exp_type 获取绘图配置
        3. 生成绘图命令并执行
        4. 返回 Base64 编码的图像
        """
        pass

    def _handle_stats(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """计算数据统计"""
        pass

    def _handle_analyze(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """分析数据集并返回结果"""

        def gaussian(x, amplitude, mean, sigma):
            pass
        pass

    def _handle_datasets(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        """列出数据集"""
        pass

    def _handle_load(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """加载数据集"""
        pass

    def get_health(self) -> Dict[str, Any]:
        """获取健康状态

        可用性判据只有一份：``services/common/availability.py``。历史字段
        （``status`` / ``datalab_connected`` / …）全部保留，新增 ``availability``。
        """
        pass

    def shutdown(self):
        """关闭服务"""
        pass

def main():
    """主入口"""
    pass
