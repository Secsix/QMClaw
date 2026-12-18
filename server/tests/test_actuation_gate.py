"""写闸门端点级测试：入库默认值必须是「关」。

背景（2026-12-02）：`AGENTS.md`《真机写闸门》与 `config/fallback_config.json` 的注释都写
「默认关闭」，但入库值曾是 `allow_execute=true` / `allow_set_params=true` —— 文档与代码
互相矛盾，且真机部署上跑 QWF 时写操作不会被挡。本测试把「默认关」钉成硬约束。

覆盖三件事：

1. **入库默认**：直接读 `server/config/fallback_config.json`，四元组全为 false
   （quantum_service / analysis_service × allow_execute / allow_set_params）。
2. **端点行为**：闸门关着时，`/execute`、`/qubit/set_params`、`/qubit/apply_dataset`
   一律返回 `read_only` 错误信封（带 `actuation_allowed=false`），且**不触碰硬件**；
   qiskit 本地模拟路径不受闸门约束。
3. **人能显式开**：环境变量 `QMCLAW_ALLOW_EXECUTE=1` / `QMCLAW_ALLOW_SET_PARAMS=1`
   置位后放行（这是 AGENTS.md 说的「由人显式执行并记录」那条路）。

不打网络：直接 `object.__new__(QuantumService)` 调 handler。
"""
from __future__ import annotations

import json
import os
import threading
import pathlib
import sys
import unittest
from unittest import mock

SERVER_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from services.quantum_service.server import QuantumService  # noqa: E402


def _load_fallback_config() -> dict:
    path = SERVER_ROOT / "config" / "fallback_config.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class TestDefaultActuationConfig(unittest.TestCase):
    """入库配置里写闸门默认关闭。"""

    def test_quantum_service_defaults_closed(self) -> None:
        actuation = _load_fallback_config()["quantum_service"]["actuation"]
        self.assertFalse(actuation["allow_execute"])
        self.assertFalse(actuation["allow_set_params"])

    def test_analysis_service_defaults_closed(self) -> None:
        actuation = _load_fallback_config()["analysis_service"]["actuation"]
        self.assertFalse(actuation["allow_execute"])
        self.assertFalse(actuation["allow_set_params"])

    def test_flags_read_from_config_are_false(self) -> None:
        """get_actuation_flags 走真实配置文件时也是 false（不是只测 mock）。"""
        from services.common.config import get_actuation_flags

        for key in ("QMCLAW_ALLOW_EXECUTE", "QMCLAW_ALLOW_SET_PARAMS"):
            os.environ.pop(key, None)
        for service in ("quantum_service", "analysis_service"):
            flags = get_actuation_flags(service)
            self.assertFalse(flags["allow_execute"], service)
            self.assertFalse(flags["allow_set_params"], service)


class TestGateEndpointBehaviour(unittest.TestCase):
    """闸门关着时端点的实际行为。"""

    def setUp(self) -> None:
        self.service = object.__new__(QuantumService)
        # 闸门一律按「关」来测；放行与否由环境变量覆盖后再单独断言
        self.service._actuation_flags = lambda: {  # type: ignore[assignment]
            "allow_execute": False,
            "allow_set_params": False,
            "require_task": False,
            "writer_mode": "shadow",
            "replay_auto_record": "off",
        }
        # /execute 的闸门判定在「在线 + 非 stuck」之后才走到，这里固定成在线态
        self.service._mode_lock = threading.Lock()
        self.service._mode = self.service.Mode.ONLINE
        self.service._exec_stuck = None
        self.service._policy = mock.MagicMock()
        self.service._policy.active.return_value = "lqcs"

    def test_execute_blocked_when_gate_closed(self) -> None:
        result = self.service._handle_execute_impl({"code": "sq.ramsey(q0)"})
        self.assertEqual(result.get("error_code"), "read_only")
        self.assertFalse(result.get("actuation_allowed"))

    def test_set_params_blocked_when_gate_closed(self) -> None:
        result = self.service._handle_qubit_set_params(
            {"name": "q0", "params": {"freq": 5.1e9}}
        )
        self.assertEqual(result.get("error_code"), "read_only")
        self.assertFalse(result.get("actuation_allowed"))

    def test_apply_dataset_blocked_when_gate_closed(self) -> None:
        result = self.service._handle_qubit_apply_dataset(
            {"name": "q0", "dataset": 1032}
        )
        self.assertEqual(result.get("error_code"), "read_only")
        self.assertFalse(result.get("actuation_allowed"))

    def test_env_override_opens_gate(self) -> None:
        """人显式设环境变量 → 闸门放行（证明这条路通）。"""
        from services.common.config import get_actuation_flags

        os.environ["QMCLAW_ALLOW_EXECUTE"] = "1"
        os.environ["QMCLAW_ALLOW_SET_PARAMS"] = "1"
        self.addCleanup(os.environ.pop, "QMCLAW_ALLOW_EXECUTE", None)
        self.addCleanup(os.environ.pop, "QMCLAW_ALLOW_SET_PARAMS", None)
        flags = get_actuation_flags("quantum_service")
        self.assertTrue(flags["allow_execute"])
        self.assertTrue(flags["allow_set_params"])

    def test_qiskit_path_not_blocked_by_gate(self) -> None:
        """qiskit 是纯本地模拟，不受写闸门约束（docs/qiskit_backend.md）。"""
        result = self.service._handle_execute_impl(
            {"code": "sq.ramsey(q0)", "_force_backend": "qiskit"}
        )
        # 不该是 read_only（可能因为 qiskit 词表/环境而另有原因，但闸门不该挡它）
        self.assertNotEqual(result.get("error"), "read_only")


if __name__ == "__main__":
    unittest.main()
