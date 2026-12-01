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
#:
#: 每个阶段都是**复合剧本**：至少两个实验，并把宿主支持的节点类型铺开
#: （experiment / contrast / analyze / quality_gate / print / notify /
#: adjust_params / decision / image_analysis / image_classification / ask），
#: 再用 ``if`` 分支与 ``repeat`` 有限循环把它们串起来。
#:
#: 两条硬约束（写模板前必须知道）：
#:
#: * ``ask`` 一定返回 ``needs_human``，执行器会**终止后面的所有节点** ⇒ 只能放最后；
#: * 节点失败默认 ``halt``（后续 pending 全部 SKIPPED）⇒ 可能失败的节点要么放末尾，
#:   要么显式 ``onError continue``（``classify`` 就属于这种：演示机 :3007 模型未加载）。
QWF_TEMPLATES: Dict[int, str] = {
    1: """# 演示第 1 阶段：扫频找 f10（粗扫 → 读出 → 分析 → 细扫 → 断言 → 播报）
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
    max_wall     10m
    max_writes   6
    max_datasets 4
  }
  measure as s1a {
    fn      sq.spectroscopy
    qubit   $env.qubit
    timeout 120
    params {
      span_mhz 400
      points   101
    }
    note    "粗扫：全频段找谐振峰"
  }
  read s1a as r1a { kind IQraw  threshold 0.3 }
  analyze s1a as a1 { command "qter.fitData(do_plot=False)" }
  measure as s1b {
    fn      sq.spectroscopy
    qubit   $env.qubit
    timeout 120
    params {
      span_mhz 40
      points   201
    }
    note    "细扫：在粗扫峰位附近加密"
  }
  read s1b as r1b { kind IQraw  threshold 0.3 }
  assert r1b.contrast >= 0.1 else continue as g1
  say "扫频完成：粗扫 contrast=${r1a.contrast}｜细扫 contrast=${r1b.contrast}｜数据集 ${s1b.dataset}"
}
""",
    2: """# 演示第 2 阶段：幅度扫描（粗扫 → repeat 有限循环加密 → 播报）
workflow demo02_piamp {
  meta {
    name        "demo02_piamp"
    description "幅度扫描标定 π 脉冲（amp_calibrated）"
    tags        ["demo", "piamp", "loop"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     12m
    max_writes   8
    max_datasets 6
  }
  measure as s2a {
    fn      sq.piamp
    qubit   $env.qubit
    timeout 240
    params {
      points 25
    }
    note    "粗扫：找到 π 脉冲幅度大概位置"
  }
  read s2a as r2a { kind IQraw  threshold 0.4 }
  repeat max 2 stop_when r2a.contrast >= 0.85 export r2b {
    measure as s2b {
      fn      sq.piamp
      qubit   $env.qubit
      timeout 240
      params {
        points 41
      }
      note    "加密：在粗扫最优点附近细化"
    }
    read s2b as r2b { kind IQraw  threshold 0.4 }
    say "加密一轮：contrast=${r2b.contrast}（数据集 ${s2b.dataset}）"
  }
  say "piamp 完成：初始 contrast=${r2a.contrast}｜最优幅度见运行记录"
}
""",
    3: """# 演示第 3 阶段：iqraw 态区分度（读出 → LLM 决策 → if/else 分支 → 再测）
workflow demo03_iqraw {
  meta {
    name        "demo03_iqraw"
    description "iqraw 测态区分度（state_discriminated）"
    tags        ["demo", "iqraw", "decide", "branch"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     10m
    max_writes   8
    max_datasets 4
  }
  measure as c3a {
    fn      sq.iqraw
    qubit   $env.qubit
    timeout 120
    params {
      samples 120
    }
    note    "演示：重写 discriminator"
  }
  read c3a as r3 { kind IQraw  threshold 0.4 }
  decide "当前对比度 ${r3.contrast}，是复测 iqraw 还是直接进 T1" as d3 {
    mode    "intent"
    choices ["re_measure", "go_t1"]
    from    ["$r3"]
  }
  if d3.choice == "re_measure" {
    measure as c3b {
      fn      sq.iqraw
      qubit   $env.qubit
      timeout 120
      note    "决策=re_measure：复测一次"
    }
    read c3b as r3b { kind IQraw  threshold 0.4 }
    say "分支=re_measure：复测 contrast=${r3b.contrast}｜数据集 ${c3b.dataset}"
  }
  else {
    say "分支=go_t1：对比度够用，直接进 T1"
  }
  say "决策=${d3.choice}｜初始 contrast=${r3.contrast}｜数据集 ${c3a.dataset}"
}
""",
    4: """# 演示第 4 阶段：T1（实验 → 读出 → 分析 → 建议参数 → 播报）
workflow demo04_t1 {
  meta {
    name        "demo04_t1"
    description "测 T1（coherence_measured 的一半）"
    tags        ["demo", "t1", "apply"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     20m
    max_writes   6
    max_datasets 4
  }
  measure as s4 {
    fn      sq.t1
    qubit   $env.qubit
    timeout 240
    params {
      points 41
    }
    note    "T1 是固定 zpa 的 1D 时间扫描"
  }
  read s4 as r4 { kind IQraw  threshold 0.3 }
  analyze s4 as a4 { command "qter.fitData(do_plot=False)" }
  measure as s4b {
    fn      sq.t1
    qubit   $env.qubit
    timeout 240
    params {
      points 61
    }
    note    "复测：加密时间轴再扫一遍，看 T1 是否稳"
  }
  read s4b as r4b { kind IQraw  threshold 0.3 }
  say "T1 复测：数据集 ${s4b.dataset}｜contrast=${r4b.contrast}"
  apply {
    t1_note "demo：只记录建议值，不下发硬件"
  } as p4
  say "T1 完成：数据集 ${s4.dataset}｜contrast=${r4.contrast}｜建议参数已记录（未写硬件）"
}
""",
    5: """# 演示第 5 阶段：Ramsey 测 T2*（实验 → 读出 → 分析 → 通知）
workflow demo05_ramsey {
  meta {
    name        "demo05_ramsey"
    description "Ramsey 测 T2*（与 T1 一起达标 → coherence_measured）"
    tags        ["demo", "ramsey", "notify"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     12m
    max_writes   6
    max_datasets 4
  }
  measure as s5 {
    fn      sq.ramsey_df
    qubit   $env.qubit
    timeout 240
    params {
      points 41
    }
    note    "Ramsey 自由演化，拟合 T2*"
  }
  read s5 as r5 { kind IQraw  threshold 0.3 }
  analyze s5 as a5 { command "qter.fitData(do_plot=False)" }
  measure as s5b {
    fn      sq.ramsey_df
    qubit   $env.qubit
    timeout 240
    params {
      points 61
    }
    note    "复测：换更密的时间轴，看 T2* 是否稳"
  }
  read s5b as r5b { kind IQraw  threshold 0.3 }
  say "Ramsey 复测：数据集 ${s5b.dataset}｜contrast=${r5b.contrast}"
  say "Ramsey 完成：数据集 ${s5.dataset}｜contrast=${r5.contrast}｜T2* 证据已出" channel notify
}
""",
    6: """# 演示第 6 阶段：XEB + 图像分析 + 图像分类 + 人工确认（节点类型收尾）
#
# classify 在演示机上必然失败（:3007 模型未加载），所以显式 onError continue；
# ask 会把流程收成 needs_human —— 这是"演示结束、等人拍板"，不是失败。
workflow demo06_xeb {
  meta {
    name        "demo06_xeb"
    description "XEB 门保真度（characterized 的最后一环）+ VLM/分类/人工确认"
    tags        ["demo", "xeb", "vlm", "classify", "ask"]
  }
  env {
    qubit "__QUBIT__"
  }
  budget {
    max_wall     15m
    max_writes   6
    max_datasets 4
  }
  measure as s6 {
    fn      sq.xeb
    qubit   $env.qubit
    timeout 240
    params {
      depth 8
    }
    note    "随机化基准，得到门保真度"
  }
  read s6 as r6 { kind IQraw  threshold 0.3 }
  measure as s6b {
    fn      sq.xeb
    qubit   $env.qubit
    timeout 240
    params {
      depth 12
    }
    note    "复测：更深一层随机线路，看保真度是否随深度掉得太快"
  }
  read s6b as r6b { kind IQraw  threshold 0.3 }
  vlm $s6.artifacts.plot as v6 { family "xeb" }
  classify $s6.artifacts.plot as k6 { threshold 0.75  onError continue }
  say "XEB 完成：数据集 ${s6.dataset}｜复测 ${s6b.dataset}｜contrast=${r6.contrast}｜图像分析已记录" channel notify
  ask "演示结束：是否把这颗比特的标定结果写入台账？" as q6 {
    options ["写入台账", "只留演练记录"]
  }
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


#: CZ 阶段的 QWF 模板（``__Q0__`` / ``__Q1__`` / ``__COUPLER__`` / ``__PROBE__``）
#:
#: 每段跑两次同一个 probe：第一次是标定，第二次是复测确认 —— 一次演示里
#: CZ 也是「多个实验 + 播报」，不是单条干跑。
_CZ_TEMPLATE = """# CZ 阶段：{title}（probe={probe}，标定 + 复测）
workflow {wid} {{
  meta {{
    name        "{wid}"
    description "{title}（{probe}）"
    tags        ["demo", "cz", "{probe}"]
  }}
  budget {{
    max_wall     20m
    max_writes   8
    max_datasets 6
  }}
  measure as {wid}_a {{
    fn      cz.dcz
    qubits  ["__Q0__", "__Q1__"]
    coupler "__COUPLER__"
    timeout 240
    params {{
      probe "{probe}"
    }}
    note    "标定：{probe} 探针"
  }}
  say "CZ/{probe} 标定完成：数据集 ${{{wid}_a.dataset}}"
  measure as {wid}_b {{
    fn      cz.dcz
    qubits  ["__Q0__", "__Q1__"]
    coupler "__COUPLER__"
    timeout 240
    params {{
      probe "{probe}"
    }}
    note    "复测：同一 probe 再跑一次确认"
  }}
  say "CZ/{probe} 复测完成：数据集 ${{{wid}_b.dataset}}" channel notify
}}
"""

#: probe → 模板文本（probe 与 ``CZ_STAGES`` 的 probe 一一对应）
CZ_QWF_TEMPLATES: Dict[str, str] = {
    probe: _CZ_TEMPLATE.format(
        title=title,
        probe=probe,
        wid=f"cz_{probe}",
    )
    for probe, title in (
        ("zpa", "CZ 零点扫描"),
        ("phase", "CZ 相位标定"),
        ("frame", "CZ 框架校正"),
        ("leakage", "CZ 泄漏检查"),
        ("fidelity", "CZ 门保真度"),
    )
}


def cz_stage_qwf(probe: str, qubits: "Sequence[str]", coupler: Optional[str]) -> str:
    """把某 CZ 阶段的 QWF 模板填上比特名与耦合器名。"""
    names = list(qubits or ())
    q0 = names[0] if names else "q0"
    q1 = names[1] if len(names) > 1 else "q1"
    return (
        CZ_QWF_TEMPLATES[probe]
        .replace("__Q0__", q0)
        .replace("__Q1__", q1)
        .replace("__COUPLER__", coupler or "")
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
                    "qwf": cz_stage_qwf(cz["probe"], pair, coupler),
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
