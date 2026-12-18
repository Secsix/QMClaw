# 测控循环（状态驱动）

这份文档讲一件事：**怎么让一个比特从 `unknown` 走到 `characterized`，而下一步做什么不是写死的。**

对应脚本：`server/tools/measurement_loop.py`
相关：`docs/CONTROL_CONSOLE_DEMO.md`（控制台怎么演示）、`_local/docs/STATE_MACHINE_DESIGN.md`（状态机设计，私有）

## 1. 它在四层里的位置

| 层 | 干什么 | 落在哪 |
|----|--------|--------|
| 驾驭层 | 提出「做一轮测控」，在需要判断时拍板 | DSH 侧（skill `qmclaw-measurement-loop` + 本脚本） |
| 机制层 | 状态机 + Router：当前态、合法边、闸门、模板 | `server/services/common/{qubit_state,state_machine,router}.py` |
| 执行层 | 一切实验落成 QWF 再提交 | `server/services/workflow_service/`（`state_route` 节点） |
| 证据层 | 记录 → 证据 → 状态重判，不可变 | `server/services/common/{runrecord,state_evidence,evidence_store}.py` |

循环只碰两头：**向机制层要判定**、**向执行层提交 QWF**。它自己不计算状态、不写判据。

## 2. 每轮四步

```
① POST /api/quantum/qubit/state   {"name": q}      → 当前态 + 结构版本 + 判据版本
② POST /api/quantum/qubit/route   {"name": q}      → decision / branch / allowed_edges / 候选
③ 分支（下表）
④ 只有 execute：生成 QWF → parse_qwf → run_ir → 轮询 → 取节点指标 → 换算 → 落演练证据
```

`route` 请求**不传 actions**：服务端会按当前态的所有合法边（`edges_for(state)`）生成候选，
这样「允许什么」只有服务端一个真源。

### 退出码

| 退出码 | 分支 | 含义 | 有没有发实验 |
|--------|------|------|--------------|
| `0` | execute / done | 继续了，或已到终态 | 发了（done 除外） |
| `2` | G0 reject | 当前态没有合法边，或动作越界 | **没发** |
| `3` | G3 ask_llm | 合法边存在，但模板库没有可用写法，需要人挑 | **没发** |
| `4` | G4 hold | 闸门拦截 / 写授权关闭 / 自环次数用尽 | **没发** |
| `5` | — | 服务不可用 | 没发 |

## 3. 为什么 G3 要停下

`route()` 在 G3 只回答「**允许**哪些动作」，不回答「**该做**哪个」。
真机上有几条隐性约束只有人知道：

- `sq.spectroscopy` 必须显式给 `freq` 频段，否则会退化成标量而崩
- `sq.t1` 必须固定 `zpa`，否则不是 1D 时间扫描
- 同一时刻扫哪一段、用多少点、要不要先看 S21 —— 这些是判断，不是规则

所以脚本在 G3 **停下并打印候选**，由驾驭层（人或 DSH 里的 agent）指定后带参数续跑：

```bash
python server/tools/measurement_loop.py --qubit q0                        # 停在 G3，exit 3
python server/tools/measurement_loop.py --qubit q0 --decide-fn sq.piamp   # 指定后继续
python server/tools/measurement_loop.py --qubit q0 --decide-fn sq.spectroscopy \
    --decide-params '{"freq": [4.35, 4.30, -0.002]}'
```

指定的动作**必须**出现在上一轮的候选里，否则脚本拒绝执行（同一退出码 3）——
这是「只用合法边内的动作」这条红线的机械保障。

状态存在服务端（`/qubit/state` 每次现算），所以**续跑不丢进度**，也不需要脚本自己存上下文。

### G3 的预授权白名单（谁拍板的边界）

「G3 该做哪个」这件事的**判定权在驾驭层**，不在机制层。机制层（`router.route()`）在 G3
只产出「**允许**哪些动作」（`llm_task.allowed_actions` / `allowed_edges`），永远不替驾驭层挑。
驾驭层有两种拍板方式，二者都在合法边内、都不越权：

1. 人当轮显式 `--decide-fn` / `--decide-edge`（默认方式，见上）；
2. 人**事先**在 `server/config/measurement_allowlist.json`（人改，agent 不改）登记 `fn`+边，
   之后用 `--step --auto-allowlist` 让脚本在 G3 命中白名单时自动选、不必每轮问人
   （详见 skill `qmclaw-measurement-loop`）。

白名单只在驾驭层这一处实现，**不下沉到机制层**：否则「G3 选谁」就有两份真源
（机制层 `route()` 一份、驾驭层一份），分层边界会重新糊掉。机制层保持纯函数——
不读配置文件、不读对话上下文、不访问文件。白名单**不构成越权提权**：白名单外、
越界（不在当轮 `allowed_actions` 内）、G0/G4/闸门拦截一律停下交人（退出码 2/3/4）。

## 4. 证据从哪来

一次 run 结束后，脚本从节点的 `result.metrics` 取指标，按固定口径换成状态机认的键：

| 运行指标 | 证据键 | 口径 |
|----------|--------|------|
| `contrast` | `contrast` | 直取 |
| `separation` | `contrast` | `separation ≤ 1` 直取，否则 `÷2` 归一化 |
| `SNR` | `contrast` | `÷20` 归一化（仅演示口径） |
| `T1` / `T2`（秒） | `t1_us` / `t2_star_us` | `×1e6` |
| `gate_fidelity` | `xeb_gate_fidelity` | 直取 |
| `f10` | `freq_locked` | `f10>0` 记真；模拟后端 `f10=0` 时按「扫频已执行完成」记，**note 里写明** |

**为什么走演练证据通道**：状态机的台账通道（`evidence_from_records`）只认「成功 **且** 有 `dataset_ids`」的记录；
模拟后端的 run 两者都不满足，所以循环写的是 `POST /qubit/evidence`（`source=loop`，带 TTL）。
控制台状态图会显示黄色「演练证据 N 条」标记 —— 看的人一眼知道这不是真机实测。

真实台账证据**优先级更高**：同一个键两边都有时，台账那份留着，演练那份被丢弃并记入 `conflicts`。

## 6. 模板回写：G3 只问一次，之后自己走

循环每跑完一轮，会把这一轮的「边 + 动作 + 成败」**回写进模板库**：

```
POST /api/quantum/qubit/templates/write
{"edge": "unknown->freq_locked", "fn": "sq.spectroscopy", "success": true,
 "params": {"qubit": "$qubit"}, "scope": "qubit", "source": "loop", "run_id": "loop_xxx"}
```

- 同一「边 + 动作 + 参数」永远落在**同一条模板**上（幂等），已有模板的观测计数**不清零**，
  只是追加一次结果；连续成功攒够 `consecutive_success_for_promote`（默认 3）次后，
  模板升到 `promoted`，Router 的 **G1** 才会自动命中（不必再问人挑写法）。
- **成败口径**：运行成功**且有指标/证据**才算成功（"跑了但没产出数据"不记）；
  失败（failed / timeout / stuck …）记一次失败；状态不明**不记**（不猜）。
- 模板里**只固化比特占位** `$qubit`：频率、ZPA、幅度这些真机一次性数值参数不进模板
  —— 模板要跨比特复用，固化某个比特的频率换个比特就是错的实验。
- 回写只写模板库（`server/data/state_ledger/templates.json`），不碰硬件、不碰台账，
  因此**不受写闸门约束**；真正下发实验仍走 `/execute` 的闸门。
- 回写失败（网关没起等）只告警，不中断这一轮实验。

模板库现状见 `server/config/state_machine.json`（出厂 `templates: []`）+ 运行期实例文件。

## 7. 常用命令

```bash
# 只看状态和下一步，不发实验
python server/tools/measurement_loop.py --qubit q0 --dry-run

# 清空演练证据后从头来
python server/tools/measurement_loop.py --qubit q0 --reset

# 最多走 8 轮，每轮间隔 15 秒（方便盯控制台）
python server/tools/measurement_loop.py --qubit q0 --max-rounds 8 --interval 15

# 缺真机必需参数就停下（默认只在提示里说，模拟后端不拦）
python server/tools/measurement_loop.py --qubit q0 --strict-params --decide-fn sq.spectroscopy

# 单步驾驭：跑一轮就返回结构化 JSON（状态/路由/证据/状态转移），DSH agent 据此判断继续还是停
python server/tools/measurement_loop.py --qubit q0 --step --json

# G3 预授权白名单：命中且仍在合法边内才自动选 fn，白名单外/越界仍停人
python server/tools/measurement_loop.py --qubit q0 --step \
  --auto-allowlist server/config/measurement_allowlist.json --json
```

## 8. 已知现象（不是 bug）

- **模拟后端会跳档**：`sq.piamp` 的 `separation` 折算出 `contrast>0.7`，一轮就从 `freq_locked` 跳到
  `state_discriminated`，`amp_calibrated` 不出现。真机上这两步是分开的，判据与边表没变。
- **一轮可能什么都不产出**：某些实验在模拟后端只回一个非证据指标（如 `pi_amplitude`），
  换算后为空 → 不写证据 → 状态不动。脚本连续两轮没推进就停下（exit 3），不空转。
- **出厂模板库是空的**（`server/config/state_machine.json` 的 `templates: []`），所以**第一轮**
  必然落 G3（交人挑写法）；之后循环会把结果回写进模板库，同一条写法连续成功 3 次后
  模板 `promoted`，后续同一条边就自动走 G1 —— 先有人把关一次，之后不再重复问。

## 9. 和演示剧本的分工

| | `server/tools/demo_control_console.py` | `server/tools/measurement_loop.py` |
|---|---|---|
| 下一步做什么 | 六阶段写死 | 每轮问 `route()` |
| 状态机角色 | 只被问「现在到哪」 | 决定允许哪些动作 |
| 适用 | 组会展示控制台会动 | 真的往下标定 |
| 证据来源标记 | `source=manual` | `source=loop` |

两者都走 QWF、都写演练证据通道，区别只在「谁决定下一步」。
