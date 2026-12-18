"""chip_registry 单测：拓扑推导 / 人工校正 / dryRun 剔除 / 时间窗 / 判级一致性。

全程临时目录 + sqlite in-memory 数据，不连真 LabRAD、不碰真 registry、
不写真实 run-records。用 ``python -m pytest server/tests/test_chip_registry.py -q`` 跑。
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from itertools import count
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SERVER_DIR = _REPO_ROOT / "server"
for _candidate in (str(_SERVER_DIR), str(_REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

# 本沙箱下 tempfile.mkdtemp() 建出的目录不允许再建子目录，所以这里用 mkdir
# 直接在工作区的 .gitignore 临时区里造平铺目录（含子目录），绕开该限制。
_TMP_COUNTER = count()


@pytest.fixture
def tmp_path():
    directory = Path(tempfile.gettempdir()) / f"chip-registry-test-{os.getpid()}-{next(_TMP_COUNTER)}"
    (directory / "run-records").mkdir(parents=True, exist_ok=True)
    (directory / "workflow-runs").mkdir(parents=True, exist_ok=True)
    try:
        yield directory
    finally:
        shutil.rmtree(str(directory), ignore_errors=True)

from services.common.metrics import evaluate_contrast  # noqa: E402
from services.quantum_service import chip_registry as cr  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# fixtures
# ─────────────────────────────────────────────────────────────────────────────


def make_registry(path: Path, names) -> Path:
    """建一个临时 sqlite registry，只含 dirs 表（schema 与真库一致）。"""
    connection = sqlite3.connect(str(path))
    try:
        connection.execute("CREATE TABLE dirs (id INTEGER PRIMARY KEY, parent_id INTEGER, name TEXT)")
        connection.execute("CREATE TABLE keys (id INTEGER PRIMARY KEY, dir_id INTEGER, name TEXT, type TEXT, data BLOB)")
        for idx, name in enumerate(names, start=1):
            connection.execute("INSERT INTO dirs (id, parent_id, name) VALUES (?, ?, ?)", (idx, 0, name))
        connection.execute("INSERT INTO dirs (id, parent_id, name) VALUES (?, ?, ?)", (9999, 0, "not_a_qubit"))
        connection.commit()
    finally:
        connection.close()
    return path


def make_runrecord(tmp_path: Path, filename: str, record: dict) -> None:
    """直接写一行 RunRecord json（不经过 RunRecordWriter，避免碰真目录）。"""
    directory = tmp_path / "run-records"
    directory.mkdir(exist_ok=True)
    with open(directory / filename, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def sample_record(qubits, contrast, at, source="execute", **extra) -> dict:
    record = {
        "run_id": f"run-{at}-{qubits[0] if qubits else 'none'}",
        "status": "success",
        "source": source,
        "qubits": list(qubits),
        "started_at": at,
        "finished_at": at,
        "metrics": {"contrast": contrast},
    }
    record.update(extra)
    return record


# ─────────────────────────────────────────────────────────────────────────────
# ① 名字解析
# ─────────────────────────────────────────────────────────────────────────────


def test_parse_qubit_name_valid_and_invalid():
    assert cr.parse_qubit_name("<QUBIT_ID>") == {
        "name": "<QUBIT_ID>",
        "family": "ld",
        "col": 2,
        "row": 3,
    }
    assert cr.parse_qubit_name("<QUBIT_ID>")["col"] == 12
    assert cr.parse_qubit_name("<QUBIT_ID>")["row"] == 13
    for bad in ("<QUBIT_ID>", "q2ld", "2ld3", "q-2ld3", "", None, 123):
        assert cr.parse_qubit_name(bad) is None


# ─────────────────────────────────────────────────────────────────────────────
# ② 网格相邻边推导
# ─────────────────────────────────────────────────────────────────────────────


def test_derive_edges_grid_adjacency_same_family_only():
    qubits = [
        cr.parse_qubit_name(n)
        for n in ("<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>")
    ]
    edges = cr.derive_edges(qubits)
    pairs = {tuple(sorted((e["a"], e["b"]))) for e in edges}
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs  # 横向相邻
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs  # 纵向相邻
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs  # 同列相邻
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs  # 横向相邻（col 2→3）
    assert not any("lu" in a or "lu" in b for a, b in pairs)  # 不跨族
    assert not any("<QUBIT_ID>" in e and "<QUBIT_ID>" in e for e in pairs)  # 不对角
    assert all(e["derived"] is True for e in edges)
    # 每条无向边只出现一次
    assert len(pairs) == len(edges)


# ─────────────────────────────────────────────────────────────────────────────
# ③ chip_topology.json 覆盖生效
# ─────────────────────────────────────────────────────────────────────────────


def test_topology_config_override(tmp_path):
    registry = make_registry(tmp_path / "r.sqlite", ["<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>"])
    config_path = tmp_path / "chip_topology.json"
    config_path.write_text(
        json.dumps(
            {
                "chips": [
                    {
                        "family": "ld",
                        "label": "LD-人工校正",
                        "cols": 9,
                        "rows": 7,
                        "qubits": [{"name": "<QUBIT_ID>", "col": 5, "row": 5}],
                        "remove_qubits": ["<QUBIT_ID>"],
                        "edges": [{"a": "<QUBIT_ID>", "b": "<QUBIT_ID>", "derived": False}],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = cr.load_topology(registry_path=str(registry), config_path=str(config_path))
    assert result["ok"] is True
    assert result["source"] == "config"
    ld = next(c for c in result["chips"] if c["family"] == "ld")
    assert ld["label"] == "LD-人工校正"
    assert ld["cols"] == 9 and ld["rows"] == 7
    names = {q["name"] for q in ld["qubits"]}
    assert "<QUBIT_ID>" not in names
    assert "<QUBIT_ID>" in names
    by_name = {q["name"]: q for q in ld["qubits"]}
    assert by_name["<QUBIT_ID>"]["col"] == 5 and by_name["<QUBIT_ID>"]["row"] == 5
    edge_map = {tuple(sorted((e["a"], e["b"]))): e for e in ld["edges"]}
    assert edge_map[("<QUBIT_ID>", "<QUBIT_ID>")]["derived"] is False


def test_topology_config_remove_qubits_and_extent(tmp_path):
    """remove_qubits 删掉比特后，cols/rows 应随剩余比特回落。"""
    registry = make_registry(
        tmp_path / "r.sqlite",
        ["<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>"],
    )
    config_path = tmp_path / "chip_topology.json"
    config_path.write_text(
        json.dumps(
            {
                "chips": [
                    {"family": "ru", "remove_qubits": ["<QUBIT_ID>"]},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = cr.load_topology(registry_path=str(registry), config_path=str(config_path))
    assert result["ok"] is True
    assert result["source"] == "config"
    ru = next(c for c in result["chips"] if c["family"] == "ru")
    names = {q["name"] for q in ru["qubits"]}
    assert "<QUBIT_ID>" not in names
    assert len(names) == 3
    assert ru["cols"] == 12  # 不再是 21
    assert ru["rows"] == 13


def test_topology_config_remove_qubits_cleans_dangling_edges(tmp_path):
    """删掉的比特若原本连着边，悬空边必须一并清理。"""
    registry = make_registry(
        tmp_path / "r.sqlite",
        ["<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>"],
    )
    config_path = tmp_path / "chip_topology.json"
    config_path.write_text(
        json.dumps(
            {
                "chips": [
                    {"family": "ld", "remove_qubits": ["<QUBIT_ID>"]},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = cr.load_topology(registry_path=str(registry), config_path=str(config_path))
    ld = next(c for c in result["chips"] if c["family"] == "ld")
    names = {q["name"] for q in ld["qubits"]}
    assert "<QUBIT_ID>" not in names
    # 所有边两端都必须仍在剩余比特里
    for edge in ld["edges"]:
        assert edge["a"] in names, edge
        assert edge["b"] in names, edge
    # 原 <QUBIT_ID>-<QUBIT_ID> / <QUBIT_ID>-<QUBIT_ID> 被清掉，保留下来的只有 <QUBIT_ID>-<QUBIT_ID> 与 <QUBIT_ID>-<QUBIT_ID>
    pairs = {tuple(sorted((e["a"], e["b"]))) for e in ld["edges"]}
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs
    assert ("<QUBIT_ID>", "<QUBIT_ID>") in pairs
    assert all("<QUBIT_ID>" not in pair for pair in pairs)


# ─────────────────────────────────────────────────────────────────────────────
# ④ registry 缺失时降级不抛
# ─────────────────────────────────────────────────────────────────────────────


def test_load_topology_missing_registry_returns_structured_failure(tmp_path):
    result = cr.load_topology(registry_path=str(tmp_path / "does_not_exist.sqlite"))
    assert result["ok"] is False
    assert result["reason"]
    assert result["chips"] == []
    assert result["warnings"]


def test_derive_edges_from_online_qubits_fallback():
    chips = cr.build_chips_from_qubit_names(["<QUBIT_ID>", "<QUBIT_ID>", "<QUBIT_ID>", "nonsense"])
    ld = next(c for c in chips if c["family"] == "ld")
    lu = next(c for c in chips if c["family"] == "lu")
    assert {q["name"] for q in ld["qubits"]} == {"<QUBIT_ID>", "<QUBIT_ID>"}
    assert {q["name"] for q in lu["qubits"]} == {"<QUBIT_ID>"}
    assert len(ld["edges"]) == 1


# ─────────────────────────────────────────────────────────────────────────────
# ⑤ dryRun 假值剔除
# ─────────────────────────────────────────────────────────────────────────────


def test_dryrun_contrast_excluded(tmp_path):
    base = datetime(2026, 12, 10, 12, 0, 0).timestamp()
    records = tmp_path / "run-records"
    workflow = tmp_path / "workflow-runs"

    # 真实测 0.81
    (records / "20261210.jsonl").write_text(
        json.dumps(sample_record(["<QUBIT_ID>"], 0.81, base), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    # dryRun 占位 0.72：RunRecord 里标 dryRun=True
    (records / "20261210.jsonl").open("a", encoding="utf-8").write(
        json.dumps(sample_record(["<QUBIT_ID>"], 0.72, base + 10, dryRun=True), ensure_ascii=False) + "\n"
    )
    # source=simulation 的 0.63：也算模拟，剔除
    (records / "20261210.jsonl").open("a", encoding="utf-8").write(
        json.dumps(sample_record(["<QUBIT_ID>"], 0.63, base + 20, source="simulation"), ensure_ascii=False) + "\n"
    )
    # workflow-runs 里顶层 dryRun=True 的 0.72（真库就是这种占位）
    (workflow / "run_iqraw_dry.json").write_text(
        json.dumps(
            {
                "taskId": "dry-1",
                "dryRun": True,
                "startedAt": base + 30,
                "ir": {"env": {"qubit": "<QUBIT_ID>"}},
                "nodes": [{"input": {"config": {"qubit": "<QUBIT_ID>"}}, "output": {"metrics": {"contrast": 0.72}}}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = cr.aggregate_state(
        "today",
        records_dir=str(records),
        workflow_dir=str(workflow),
        now=base + 100,
    )
    assert result["ok"] is True
    names = [q["name"] for q in result["history"]["qubits"]]
    assert "<QUBIT_ID>" in names
    summary = next(q for q in result["history"]["qubits"] if q["name"] == "<QUBIT_ID>")
    assert summary["latest_contrast"] == 0.81
    assert summary["samples"] == 1  # 三条假值 + 一条真值 → 只算一条


# ─────────────────────────────────────────────────────────────────────────────
# ⑥ window 过滤边界
# ─────────────────────────────────────────────────────────────────────────────


def test_window_boundaries(tmp_path):
    now = datetime(2026, 12, 10, 15, 0, 0).timestamp()
    midnight = datetime(2026, 12, 10, 0, 0, 0).timestamp()
    records = tmp_path / "run-records"
    (records / "20261210.jsonl").write_text(
        "\n".join(
            [
                json.dumps(sample_record(["<QUBIT_ID>"], 0.9, midnight + 1), ensure_ascii=False),
                json.dumps(sample_record(["<QUBIT_ID>"], 0.8, midnight - 60), ensure_ascii=False),
                json.dumps(sample_record(["<QUBIT_ID>"], 0.7, now + 60), ensure_ascii=False),
            ]
        ),
        encoding="utf-8",
    )

    today = cr.aggregate_state(
        "today",
        records_dir=str(records),
        workflow_dir=str(tmp_path / "workflow-runs"),
        now=now,
    )
    assert today["ok"] is True
    current_names = {q["name"] for q in today["current"]["qubits"]}
    assert "<QUBIT_ID>" in current_names
    assert "<QUBIT_ID>" not in current_names  # 昨天
    assert "<QUBIT_ID>" not in current_names  # 未来
    # 响应必须回带实际窗口，让人核对
    assert today["window"]["since"]
    assert today["window"]["until"]

    explicit = cr.aggregate_state(
        "today",
        since=midnight - 3600,
        until=midnight + 5,
        records_dir=str(records),
        workflow_dir=str(tmp_path / "workflow-runs"),
        now=now,
    )
    explicit_names = {q["name"] for q in explicit["current"]["qubits"]}
    assert explicit_names == {"<QUBIT_ID>", "<QUBIT_ID>"}

    invalid = cr.aggregate_state("bogus", records_dir=str(records), now=now)
    assert invalid["ok"] is False
    assert invalid["reason"]


# ─────────────────────────────────────────────────────────────────────────────
# ⑦ verdict 与 evaluate_contrast 一致
# ─────────────────────────────────────────────────────────────────────────────


def test_verdict_matches_evaluate_contrast(tmp_path):
    values = [0.10, 0.30, 0.60, 0.85]
    records = tmp_path / "run-records"
    base = datetime(2026, 12, 10, 12, 0, 0).timestamp()
    lines = [
        json.dumps(sample_record([f"q{i + 1}ld1"], value, base), ensure_ascii=False)
        for i, value in enumerate(values)
    ]
    (records / "20261210.jsonl").write_text("\n".join(lines), encoding="utf-8")

    result = cr.aggregate_state("today", records_dir=str(records), now=base + 60)
    by_name = {q["name"]: q for q in result["history"]["qubits"]}
    for i, value in enumerate(values):
        name = f"q{i + 1}ld1"
        expected = evaluate_contrast(value)["verdict"]
        assert by_name[name]["verdict"] == expected


# ─────────────────────────────────────────────────────────────────────────────
# ⑧ F1：批次外历史与本轮批次比特必须不相交
# ─────────────────────────────────────────────────────────────────────────────


def test_history_outside_excludes_current_batch_qubits(tmp_path):
    """F1 回归：同一个比特不能同时出现在「本轮批次」与「批次外历史」。

    复现路径：run-records 路径产出的样本**没有 batch_id**，而批次是从
    workflow-runs 派生的。只按 `batch_id != selected_id` 过滤时，
    run-records 里的本轮比特会被误算成批次外历史。
    """
    base = datetime(2026, 12, 10, 12, 0, 0).timestamp()
    records = tmp_path / "run-records"
    workflow = tmp_path / "workflow-runs"

    # run-records：本轮比特 <QUBIT_ID> / <QUBIT_ID> 也有实测记录（无 batch_id）
    (records / "20261210.jsonl").write_text(
        "\n".join(
            [
                json.dumps(sample_record(["<QUBIT_ID>"], 0.81, base, source="execute"), ensure_ascii=False),
                json.dumps(sample_record(["<QUBIT_ID>"], 0.55, base + 5, source="execute"), ensure_ascii=False),
                # 真正属于批次外的比特
                json.dumps(sample_record(["<QUBIT_ID>"], 0.42, base + 10, source="execute"), ensure_ascii=False),
            ]
        ),
        encoding="utf-8",
    )

    # workflow-runs：派生出一个批次（workflowName + session + 时间邻近）
    for idx, qubit in enumerate(("<QUBIT_ID>", "<QUBIT_ID>")):
        (workflow / f"run_{idx}.json").write_text(
            json.dumps(
                {
                    "id": f"run-{idx}",
                    "workflowId": f"wf-{idx}",
                    "workflowName": "calib",
                    "taskId": f"task-{idx}",
                    "startedAt": base + idx,
                    "completedAt": base + idx + 1,
                    "ir": {"env": {"qubit": qubit, "session": "s1"}},
                    "nodes": [
                        {
                            "input": {"config": {"qubit": qubit}},
                            "output": {"metrics": {"contrast": 0.8, "snr": 12.5}},
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    result = cr.aggregate_state(
        "today",
        records_dir=str(records),
        workflow_dir=str(workflow),
        now=base + 100,
    )
    assert result["ok"] is True

    batch_names = {q["name"] for q in result["batch_qubits"]}
    outside_names = {q["name"] for q in result["history_outside"]["qubits"]}

    # 本轮批次确实包含这两个比特
    assert {"<QUBIT_ID>", "<QUBIT_ID>"} <= batch_names
    # 不变式：批次外历史与本轮批次比特不相交（F1）
    assert not (outside_names & batch_names)
    # 批次外的比特仍然保留
    assert "<QUBIT_ID>" in outside_names


def test_history_outside_keeps_properties_for_display(tmp_path):
    """F2 回归：历史比特也要回带最近一次 run 的性质指标 / 其它数值指标。"""
    base = datetime(2026, 12, 10, 12, 0, 0).timestamp()
    records = tmp_path / "run-records"
    workflow = tmp_path / "workflow-runs"

    (records / "20261210.jsonl").write_text(
        json.dumps(
            sample_record(
                ["<QUBIT_ID>"],
                0.42,
                base,
                source="execute",
                metrics={"contrast": 0.42, "snr": 7.25, "separation": 0.31, "T1_us": 120.5},
            ),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    # 造一个本轮批次（否则没有 selected 批次，history_outside 口径不适用）
    (workflow / "run_0.json").write_text(
        json.dumps(
            {
                "id": "run-0",
                "workflowId": "wf-0",
                "workflowName": "calib",
                "taskId": "task-0",
                "startedAt": base,
                "completedAt": base + 1,
                "ir": {"env": {"qubit": "<QUBIT_ID>", "session": "s1"}},
                "nodes": [
                    {
                        "input": {"config": {"qubit": "<QUBIT_ID>"}},
                        "output": {"metrics": {"contrast": 0.8, "snr": 12.5}},
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = cr.aggregate_state(
        "today",
        records_dir=str(records),
        workflow_dir=str(workflow),
        now=base + 100,
    )
    assert result["ok"] is True
    entry = next(q for q in result["history_outside"]["qubits"] if q["name"] == "<QUBIT_ID>")
    assert entry["properties"].get("snr") == 7.25
    assert entry["properties"].get("separation") == 0.31
    assert entry["other"].get("T1_us") == 120.5
    # history 侧同样回带
    hist = next(q for q in result["history"]["qubits"] if q["name"] == "<QUBIT_ID>")
    assert hist["properties"].get("snr") == 7.25
    assert hist["other"].get("T1_us") == 120.5
