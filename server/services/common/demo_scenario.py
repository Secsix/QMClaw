"""控制台演示剧本：从单比特标定到 CZ 门的完整阶段链。

**这是剧本的唯一真源**：微服务端（``services/quantum_service/demo_runner.py``）
与 CLI 工具（``tools/demo_control_console.py``）都从这里取阶段定义，避免两处各写一套。

链路设计（与状态机一一对应）：

* 单比特 6 阶段（扫频 → π 脉冲幅度 → 态区分度 → T1 → Ramsey T2* → XEB），
  对 pair 里的**两个比特各跑一遍**，共 12 阶段 ⇒ 两比特都到 ``amp_calibrated`` 以上，
  这是 CZ 的前置条件；
* CZ 5 阶段（零点 zpa → 相位 phase → 框架 frame → 泄漏 leakage → 保真度 fidelity），
  共 5 阶段 ⇒ 双比特状态机从 ``pair_ready`` 走到 ``gate_verified``。

合计 **17 阶段**。

红线：本模块只描述「跑什么、期望什么证据」，不碰硬件、不改配置、不开写闸门。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# ── 单比特阶段 ─────────────────────────────────────────────────────────────

#: 每个单比特阶段实际调用的实验函数 / 超时 / 预算（与 QWF 模板里的数值一致）
STAGE_EXPERIMENTS: Dict[int, Dict[str, Any]] = {
    1: {"fn": "sq.spectroscopy", "timeout": 120, "max_wall": "5m", "var": "s1"},
    2: {"fn": "sq.piamp", "timeout": 300, "max_wall": "8m", "var": "s2"},
    3: {"fn": "sq.iqraw", "timeout": 120, "max_wall": "5m", "var": "c3"},
    4: {"fn": "sq.t1", "timeout": 4200, "max_wall": "90m", "var": "s4"},
    5: {"fn": "sq.ramsey_df", "timeout": 300, "max_wall": "10m", "var": "s5"},
    6: {"fn": "sq.xeb", "timeout": 1500, "max_wall": "40m", "var": "s6"},
}

#: 单比特阶段对应的目标状态（与 state_machine.json 的 states 同名）
SINGLE_TARGET_STATES: Dict[int, str] = {
    1: "freq_locked",
    2: "amp_calibrated",
    3: "state_discriminated",
    4: "coherence_measured",
    5: "coherence_measured",
    6: "characterized",
}

#: 阶段标题
STAGE_TITLES: Dict[int, str] = {
    1: "扫频找 f10",
    2: "幅度扫描（π 脉冲）",
    3: "iqraw 态区分度",
    4: "T1",
    5: "Ramsey T2*",
    6: "XEB 门保真度",
}

#: 脚本口径的证据值（模拟后端跑不出这些指标时用；**不是台账实测**）
STAGE_SCRIPT_EVIDENCE: Dict[int, Dict[str, Any]] = {
    1: {"freq_locked": True},
    2: {"amp_calibrated": True},
    3: {"contrast": 0.85},
    4: {"t1_us": 45.0},
    5: {"t2_star_us": 32.0},
    6: {"xeb_gate_fidelity": 0.995},
}

#: 每个阶段**必须**从本次实测指标里换算出来的证据键。
#:
#: 演练模式（``mode="run"``）只认这些键：从 qiskit 实跑指标里换算出来就写，
#: 换算不出来就是**缺**（记 evidence_missing + degraded），**绝不用脚本值补齐**。
#: 脚本口径（``mode="script"``）才用 STAGE_SCRIPT_EVIDENCE。
STAGE_WANTED_EVIDENCE: Dict[int, Tuple[str, ...]] = {
    1: ("freq_locked",),
    2: ("amp_calibrated",),
    3: ("contrast",),
    4: ("t1_us",),
    5: ("t2_star_us",),
    6: ("xeb_gate_fidelity",),
}

#: QWF 文本模板（``__QUBIT__`` 会被替换成比特名）
QWF_TEMPLATES: Dict[int, str] = {
    1: """# 演示第 1 阶段：扫频找 f10
workflow demo01_spectroscopy {
  meta {
    name        "demo01_spectroscopy"
    description "扫频找 f10（状态机第一步：freq_locked）"
    tags        ["demo", "spectroscopy"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     5m
    max_writes   2
    max_datasets 2
  }
  measure as s1 {
    fn      sq.spectroscopy
    qubit   $env.qubit
    timeout 120
    note    "演示：扫频，找到 f10 才算频率锁定"
  }
  say "spectroscopy 完成：数据集 ${s1.dataset}"
}
""",
    2: """# 演示第 2 阶段：幅度扫描标定 pi 脉冲
workflow demo02_piamp {
  meta {
    name        "demo02_piamp"
    description "幅度扫描标定 π 脉冲（amp_calibrated）"
    tags        ["demo", "piamp"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     8m
    max_writes   2
    max_datasets 2
  }
  measure as s2 {
    fn      sq.piamp
    qubit   $env.qubit
    timeout 300
    note    "演示：幅度扫描，最优幅度即 π 脉冲幅度"
  }
  say "piamp 完成：数据集 ${s2.dataset}"
}
""",
    3: """# 演示第 3 阶段：iqraw 测态区分度（contrast）
workflow demo03_iqraw {
  meta {
    name        "demo03_iqraw"
    description "iqraw 测态区分度（state_discriminated）"
    tags        ["demo", "iqraw", "contrast"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     5m
    max_writes   2
    max_datasets 2
  }
  measure as c3 {
    fn      sq.iqraw
    qubit   $env.qubit
    timeout 120
    note    "演示：只重写 discriminator，不动 f10 / 幅度"
  }
  say "iqraw 完成：数据集 ${c3.dataset}（区分度由实验指标给出，脚本不做二次分析）"
}
""",
    4: """# 演示第 4 阶段：T1（相干时间的一半证据）
workflow demo04_t1 {
  meta {
    name        "demo04_t1"
    description "测 T1（coherence_measured 的一半）"
    tags        ["demo", "t1"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     90m
    max_writes   2
    max_datasets 2
  }
  measure as s4 {
    fn      sq.t1
    qubit   $env.qubit
    timeout 4200
    note    "演示：T1 必须固定 zpa 才是 1D 时间扫描"
  }
  say "T1 完成：数据集 ${s4.dataset}"
}
""",
    5: """# 演示第 5 阶段：Ramsey 测 T2*
workflow demo05_ramsey {
  meta {
    name        "demo05_ramsey"
    description "Ramsey 测 T2*（与 T1 一起达标 → coherence_measured）"
    tags        ["demo", "ramsey", "t2"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     10m
    max_writes   2
    max_datasets 2
  }
  measure as s5 {
    fn      sq.ramsey_df
    qubit   $env.qubit
    timeout 300
    note    "演示：Ramsey 自由演化，拟合 T2*"
  }
  say "Ramsey 完成：数据集 ${s5.dataset}"
}
""",
    6: """# 演示第 6 阶段：XEB 门保真度
workflow demo06_xeb {
  meta {
    name        "demo06_xeb"
    description "XEB 门保真度（characterized 的最后一环）"
    tags        ["demo", "xeb"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     40m
    max_writes   2
    max_datasets 2
  }
  measure as s6 {
    fn      sq.xeb
    qubit   $env.qubit
    timeout 1500
    note    "演示：随机化基准，得到门保真度"
  }
  say "XEB 完成：数据集 ${s6.dataset}"
}
""",
}


# ── CZ 阶段 ────────────────────────────────────────────────────────────────

#: CZ 阶段的 probe 与目标状态（probe 直接喂给 ``cz.dcz`` 实验）
CZ_STAGES: Tuple[Dict[str, Any], ...] = (
    {
        "id": "cz_zpa",
        "title": "CZ 零点扫描（DCZ）",
        "probe": "zpa",
        "evidence_key": "zpa_point",
        "script_evidence": {},
        "target_state": "cz_point_found",
        "source": "sim",
        "note": "模拟后端跑 cz.dcz(probe=zpa)：扫耦合器相位旋钮并实测条件相位曲线，工作点来自 qiskit 模拟（source=sim）。",
    },
    {
        "id": "cz_phase",
        "title": "CZ 相位标定",
        "probe": "phase",
        "evidence_key": "cphase",
        "script_evidence": {},
        "target_state": "phase_locked",
        "source": "sim",
        "note": "模拟后端跑 cz.dcz(probe=phase)，相位指标来自 qiskit 模拟（source=sim）。",
    },
    {
        "id": "cz_frame",
        "title": "CZ 框架校正",
        "probe": "frame",
        "evidence_key": "frame_residual_rad",
        "script_evidence": {},
        "target_state": "frame_corrected",
        "source": "sim",
        "note": "模拟后端跑 cz.dcz(probe=frame)，框架残差来自 qiskit 模拟（source=sim）。",
    },
    {
        "id": "cz_leakage",
        "title": "CZ 泄漏检查",
        "probe": "leakage",
        "evidence_key": "cz_leakage",
        "script_evidence": {},
        "target_state": "leakage_bounded",
        "source": "sim",
        "note": "模拟后端跑 cz.dcz(probe=leakage)，泄漏量来自 qiskit 模拟（source=sim）。",
    },
    {
        "id": "cz_fidelity",
        "title": "CZ 门保真度",
        "probe": "fidelity",
        "evidence_key": "cz_gate_fidelity",
        "script_evidence": {},
        "target_state": "gate_verified",
        "source": "sim",
        "note": "模拟后端跑 cz.dcz(probe=fidelity)，保真度来自 qiskit 模拟（source=sim）。",
    },
)


# ── 剧本拼装 ───────────────────────────────────────────────────────────────

def stage_qwf(stage: int, qubit: str) -> str:
    """把某阶段的 QWF 模板填上比特名。"""
    return QWF_TEMPLATES[stage].replace("__QUBIT__", qubit)


def build_scenario(
    qubits: Tuple[str, ...],
    coupler: Optional[str] = None,
    stages: str = "all",
) -> List[Dict[str, Any]]:
    """拼出完整阶段清单。

    参数：
        qubits: 参与演示的比特（pair 场景需要两个）。
        coupler: 耦合器名（CZ 阶段必填）。
        stages: ``all``（单比特 + CZ）/ ``single``（只单比特）/ ``cz``（只 CZ）。

    返回：阶段字典列表，每项含 index / id / scope / title / 期望证据 / 目标状态。
    """
    mode = (stages or "all").strip().lower()
    plan: List[Dict[str, Any]] = []

    if mode in ("all", "single"):
        for qubit in qubits:
            for stage in sorted(STAGE_EXPERIMENTS):
                plan.append(
                    {
                        "index": len(plan) + 1,
                        "id": f"{qubit}_s{stage}",
                        "scope": "qubit",
                        "qubits": [qubit],
                        "coupler": None,
                        "stage": stage,
                        "title": STAGE_TITLES[stage],
                        "fn": STAGE_EXPERIMENTS[stage]["fn"],
                        "qwf": stage_qwf(stage, qubit),
                        "script_evidence": dict(STAGE_SCRIPT_EVIDENCE[stage]),
                        "wanted_evidence": list(STAGE_WANTED_EVIDENCE[stage]),
                        "evidence_key": None,
                        "target_state": SINGLE_TARGET_STATES[stage],
                        "source": "demo",
                        "note": "",
                    }
                )

    if mode in ("all", "cz") and len(qubits) >= 2:
        pair = [qubits[0], qubits[1]]
        for cz in CZ_STAGES:
            plan.append(
                {
                    "index": len(plan) + 1,
                    "id": cz["id"],
                    "scope": "pair",
                    "qubits": list(pair),
                    "coupler": coupler,
                    "stage": None,
                    "title": cz["title"],
                    "fn": "cz.dcz",
                    "qwf": None,
                    "script_evidence": dict(cz.get("script_evidence") or {}),
                    "wanted_evidence": [cz["evidence_key"]],
                    "evidence_key": cz["evidence_key"],
                    "probe": cz["probe"],
                    "target_state": cz["target_state"],
                    "source": cz.get("source", "sim"),
                    "note": cz.get("note", ""),
                }
            )

    return plan


def scenario_labels(plan: List[Dict[str, Any]]) -> List[str]:
    """给人看的阶段清单（一行一个）。"""
    return [
        f"{item['index']:02d}. [{item['scope']}] {item['title']}"
        + (f"（{', '.join(item['qubits'])}）" if item.get("qubits") else "")
        for item in plan
    ]
