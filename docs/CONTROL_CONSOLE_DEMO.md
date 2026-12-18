# 测控控制台（/control）实测演示说明

> 想让「下一步做什么」由状态机决定而不是照本跑：见 [MEASUREMENT_LOOP.md](MEASUREMENT_LOOP.md)。

面向 `/control` 页面的一次"能看见状态在动"的演示：状态转移、QWF 流程图变化、
每一步实验的结果图。配套脚本 `server/tools/demo_control_console.py`。

---

## 1. 为什么需要"演练证据"通道

状态机的证据有两类来源：

| 来源 | 通道 | 说明 |
|------|------|------|
| 真实台账 | `data/run-records/*.json` → `evidence_from_records` | 只认**成功且有 `dataset_ids`** 的记录 |
| 演练证据 | `data/state_ledger/evidence.json` → `EvidenceStore` | 演示/联调用，`source=manual`，带 TTL，可一键清空 |

模拟后端（qiskit / offline_sim）产出的指标键是 `T1`(秒) / `T2` / `separation` / `SNR` /
`pi_amplitude` / `f10` / `readout_fidelity` / `gate_fidelity`，而状态机认的是
`contrast` / `t1_us` / `t2_star_us` / `xeb_p` / `xeb_gate_fidelity`；而且模拟运行**不产数据集**。
两条都不满足时，状态会永远停在 `unknown` —— 所以演示必须有一条显式的"演练证据"通道。

**边界（重要）**：

- 判定口径没有放宽：状态仍由 `services/common/qubit_state.derive_state` 按 `config/lab_criteria.json`
  的阈值计算，演练证据只是"把证据换成演示值"；
- **真实台账证据优先**：同一 key 真实有值时，演练值被丢弃，并在 `/qubit/state` 的 `conflicts` 里写清楚；
- 前端会把演练证据标出来（状态图横幅上的「演练证据 N 条（manual）」），不会被当成实测；
- 演练证据**只影响状态判定**，不参与真机写闸门（`allow_execute` / `allow_set_params` 仍是独立开关，默认关）。

---

## 2. 端点

| 方法 | 路径 | 作用 |
|------|------|------|
| GET | `/qubit/evidence?name=q0` | 读该比特当前有效的演练证据（`count` / `entries` / `summary` / `path`） |
| POST | `/qubit/evidence` | 写入（`{name, entries:{...}, source, ttl_s, note, run_id}`；也可把证据键直接写在顶层） |
| POST | `/qubit/evidence/reset` | 清空（给 `name` 只清该比特，否则清全表） |

网关前缀 `/api`（Express :3002）：`/api/quantum/qubit/evidence`、`/api/quantum/qubit/evidence/reset`。

```bash
# 写入（freq_locked + contrast 走到 state_discriminated）
curl -s -X POST http://localhost:3002/api/quantum/qubit/evidence \
  -H 'Content-Type: application/json' \
  -d '{"name":"q0","entries":{"freq_locked":true,"contrast":0.85},"ttl_s":28800,"note":"手动演示"}'

# 看当前证据
curl -s -X POST http://localhost:3002/api/quantum/qubit/evidence -H 'Content-Type: application/json' -d '{"name":"q0"}'

# 清空
curl -s -X POST http://localhost:3002/api/quantum/qubit/evidence/reset -H 'Content-Type: application/json' -d '{"name":"q0"}'
```

落盘位置：`server/data/state_ledger/evidence.json`（原子写；目录不可写时降级到临时目录，
响应里的 `path` 会说实际位置）。

**键归一化**：写入时 key 一律 `strip().lower()`（`T1_us` → `t1_us`），避免大小写造出无关键。

---

## 3. 演示剧本

```bash
cd "server"

# 全流程（6 个阶段，每阶段提交一份 QWF → 等运行结束 → 把 metrics 换算成证据写入 → 打印状态转移）
python tools/demo_control_console.py --qubit q0

# 只看某一段
python tools/demo_control_console.py --stage 3

# 直接写脚本口径（QWF 不跑，或模拟后端指标对不上时）
python tools/demo_control_console.py --mode script

# 清空重来
python tools/demo_control_console.py --reset
```

| 阶段 | 实验 | 写入的证据 | 目标状态 |
|------|------|-----------|----------|
| 1 | `sq.spectroscopy` 扫频 | `freq_locked: true` | `freq_locked` |
| 2 | `sq.piamp` 幅度扫描 | `contrast: 0.30` | `amp_calibrated`（弱可用） |
| 3 | `sq.iqraw` 态区分 | `contrast: 0.85` | `state_discriminated` |
| 4 | `sq.t1` | `t1_us: 45` | `coherence_measured`（缺 T2* 时不到） |
| 5 | `sq.ramsey_df` | `t2_star_us: 32` | `coherence_measured` |
| 6 | `sq.xeb` | `xeb_p: 0.995` + `xeb_gate_fidelity: 0.995` | `characterized` |

`--mode run`（默认）先看这次运行的真实 metrics，能换算的用换算值，换算不出来才补脚本口径，
并在输出的 `notes` 里逐条写明"这个数是哪来的"（口径不做隐式转换）。

### 换算口径（`metrics_to_evidence`）

| 后端指标 | 状态机证据 | 口径 |
|----------|-----------|------|
| `contrast` | `contrast` | 直取 |
| `separation` | `contrast` | `>1` 时除以 2 归一，`<=1` 直取 |
| `SNR` | `contrast` | `SNR / 20`，截到 `[0,1]`（仅演示口径） |
| `T1` / `T2`（秒） | `t1_us` / `t2_star_us` | ×1e6 |
| `xeb_gate_fidelity` / `gate_fidelity` | `xeb_gate_fidelity` | 直取 |
| `xeb_p` / `p_xeb` | `xeb_p` | 直取 |

---

## 4. 页面上看什么

打开 <http://localhost:8081/control>（每 3 秒轮询，脚本推进后自动刷新）：

1. **① 测控状态转移图**
   - 当前态高亮；`A(s)`（当前态允许的边）用强调色加粗，其余边降透明度 —— 状态一动，高亮的边就换一批；
   - 自环（灰虚线，节点上方）/ 回退（红虚线，节点下方）/ 前向（实线）三类边；
   - 顶部横幅「状态有效 · 有效期至 …」，过期会变红并说明 GATE-TTL 会拦动作；
   - 出现「**演练证据 N 条（manual）**」chip = 现在的状态里有演示值（悬停可看键与来源）。
2. **② QWF 流程图**（@xyflow/react 只读）
   - 每次 `run_ir` 提交的 QWF 都会渲染成节点图；运行中节点闪烁；节点按状态着色；
   - 拿不到画布时（临时工作流 id）回退用运行节点链绘制，带「按运行节点回退绘制」角标。
3. **③ 实验动态**
   - 新加的「**本次运行图**」卡片：把本次运行**每个节点**产出的图（`run.nodes[].output.plotPath`）
     按节点顺序铺成缩略图，**点开看大图，Esc 关闭** —— 这是"每一步实验都出图"的地方；
   - 下面保留「当前运行中 / 上一个已结束 / 近期作业」三张老卡片（只看最后一张图）。

---

## 5. 验收命令

```bash
cd "server"
python -m unittest tests.test_evidence_store tests.test_demo_stages tests.test_quantum_evidence_endpoints -v
# 全套（注意：test_qiskit_backend 里 5 例因实验目录新增 cz.dcz 仍是 13 的旧期望，与本次改动无关）
python -m unittest discover -s tests -p "test_*.py"
```

前端类型检查：

```bash
cd "web" && npx tsc --noEmit -p tsconfig.json
```

---

## 6. 边界与红线

- 演练证据**不是**实测数据：正式结论前必须 `POST /qubit/evidence/reset` 清掉，或等 TTL 过期（默认 8 小时）；
- 不改真机写闸门默认值（`allow_execute` / `allow_set_params` 仍为 `false`）；
- 不改 `vendor/openqwf/`（DSL 上游仓）；`services/common/qubit_state.py` 的判定口径不动；
- 服务启停由人操作（:3002 Express、:3003 quantum、:3008 workflow、:8081 Next）。

---

## 7. 单比特 → CZ 双比特全流程演示

§3 的单比特演示是**一个比特、六个阶段**。这一节是**两个比特走完单比特六态，再走 CZ 五态**，
控制台上一键起作业、边跑边看进度。

### 7.1 一句话跑通

```bash
cd "server"
python tools/demo_control_console.py --scope pair --qubits q0,q1 --coupler c2
```

然后打开 <http://localhost:8081/control>，切到 **「双比特 CZ」** scope：
左边是 CZ 状态链（`pair_ready → cz_point_found → phase_locked → frame_corrected → leakage_bounded → gate_verified`），
右边是演示进度（17 个阶段逐条显示状态、证据来源标签、写入的证据值）。

也可以从控制台右上角的 **「演示：单比特 → CZ」** 按钮起同一个作业（按钮在比特下拉旁边，
多两个下拉：第二比特、耦合器）。

### 7.2 端点

| 方法 | 路径 | 作用 |
|------|------|------|
| POST | `/demo/scenario` | 起一个演示作业（后台线程跑），返回 `job_id` 与阶段数 |
| GET | `/demo/scenario/status` | 取作业进度；带 `job_id` 取指定作业，不带取最近一个 |

网关前缀 `/api`（Express :3002）：`/api/quantum/demo/scenario`、`/api/quantum/demo/scenario/status`。

```bash
# 起作业（17 个阶段：12 单比特 + 5 CZ）
curl -s -X POST http://localhost:3002/api/quantum/demo/scenario \
  -H 'Content-Type: application/json' \
  -d '{"qubits":["q0","q1"],"coupler":"c2","mode":"run","stages":"all"}'

# 看进度
curl -s "http://localhost:3002/api/quantum/demo/scenario/status?job_id=demo_20261130_161500_1234"
```

请求参数：

| 字段 | 取值 | 缺省 |
|------|------|------|
| `qubits` | 两个比特名，如 `["q0","q1"]` | `["q0","q1"]` |
| `coupler` | 耦合器名 | `c2` |
| `mode` | `run`（跑模拟并按真实 metrics 换算）/ `script`（全脚本口径） | `run` |
| `stages` | `all` / `single`（只跑单比特 12 段）/ `cz`（只跑 CZ 5 段） | `all` |
| `reset_before_run` | `true` / `false`：起作业前是否清空演练通道的证据 | `true` |

`reset_before_run=true` 只清**演练通道**（`evidence_store` 里 q0/q1 与 `q0+q1` 名下的条目，
走 `POST /qubit/evidence/reset`），**不碰台账**（`data/run-records/*.json`）。
不清的话上一轮的演练证据还在（TTL 8 小时、只补缺不重置），状态图一开始就停在终态，看着没动静。
控制台右上角「演练前重置」复选框对应这个开关，默认勾选。

作业报告落盘 `server/data/demo_reports/<job_id>.json`（进程内也缓存；进程重启后仍可从盘上读回）。

### 7.3 剧本（17 阶段）

剧本唯一真源是 `server/services/common/demo_scenario.py`，服务端与 CLI 共用同一份定义。

**单比特部分（12 段 = 6 阶段 × 2 比特）**：每个比特按 §3 的六阶段跑一遍
（`sq.spectroscopy` → `sq.piamp` → `sq.iqraw` → `sq.t1` → `sq.ramsey_df` → `sq.xeb`），
证据写在**各自比特名下**（`q0` / `q1`），这决定 CZ 的前置条件是否满足。

**CZ 部分（5 段，跑在 `q0+q1` 这一对命名空间下）**：

| 阶段 | 实验 | 写入的证据 | 目标状态 | 来源 |
|------|------|-----------|----------|------|
| CZ 零点扫描（DCZ） | `cz.dcz(probe=zpa)` | `zpa_point: true`（+ `zpa_offset`） | `cz_point_found` | `sim` |
| CZ 相位标定 | `cz.dcz(probe=phase)` | `cphase` | `phase_locked` | `sim` |
| CZ 框架校正 | `cz.dcz(probe=frame)` | `frame_residual_rad` | `frame_corrected` | `sim` |
| CZ 泄漏检查 | `cz.dcz(probe=leakage)` | `cz_leakage` | `leakage_bounded` | `sim` |
| CZ 门保真度 | `cz.dcz(probe=fidelity)` | `cz_gate_fidelity` | `gate_verified` | `sim` |

#### 7.3.1 每段是一个复合剧本（不是单条实验）

演示要展示的是**执行层的编排能力**，所以每一段 QWF 都不是"一条实验 + 一句话"，
而是把 DSL 支持的节点类型都跑到：同一段里有多个 `measure`、`read`（对比度）、
`analyze`（拟合/换算）、`assert`（质量闸门）、`say`/`notify`（播报）、
`apply`（参数建议，只记录不下发）、`decide`（LLM 决策）+ `if/else` 分支、
`repeat` 有限循环、`classify`/`vlm`（图像节点），最后一段以 `ask` 收尾（等人回答）。

以 03 阶段（`sq.iqraw`）为例，它一条 workflow 里就有：

```text
measure c3a (iqraw) → read r3 → decide d3 (onError continue)
  → if r3.contrast >= 0.4
       ├─ then: measure c3b → read r3b → say
       └─ else: say
  → say
```

节点覆盖表（哪一段跑哪些类型）：

| 段 | 实验节点 | 其它节点 |
|----|---------|---------|
| 01 扫频 | `measure`×2 | `analyze`×2 / `say` |
| 02 π 脉幅 | `measure`×2（`repeat` 多跑一轮，共 3 次实验） | `analyze`×2 / `repeat`(max 2) / `say` |
| 03 IQ 采集 | `measure`×2 | `read`×2 / `decide` / `if-else` / `say` |
| 04 T1 | `measure`×2 | `analyze`×2 / `assert` / `apply` / `say` |
| 05 Ramsey | `measure`×2 | `analyze`×2 / `assert` / `notify` |
| 06 XEB | `measure`×2 | `analyze`×2 / `assert` / `vlm` / `classify` / `notify` / `ask` |
| CZ 五段 | `measure`×2（`cz.dcz` 不同 probe） | `say` / `notify` |

- `read`（对比度）**只允许紧跟 `sq.iqraw`**，其它实验一律用 `analyze`（见 §7.3.2）；
- `classify` 带 `onError continue`：演示机上图像模型没加载（`:3007 model_loaded=false`），
  节点失败不该把整段带挂；
- `ask` 一定放在**最后**：`ask` 节点的语义是"停下来等人"，执行器会终止其后的所有节点；
- `assert` 一律 `else continue`：质量闸门不达标只记警告，不 fail 整条 workflow。

### 7.3.2 剧本合法性的三条硬规矩

2026-12-01 的演示事故里，前两个节点就失败、后面全部 SKIPPED，图像也只剩兜底的一张。
根因都在剧本文本上，现在由 `server/tests/test_demo_scenario_composite.py` 的
`TemplateLegalityTest` 守着：

1. **`read` 只能接在 `sq.iqraw` 之后**。`read`（宿主 `contrast` 节点）只会从上游
   metrics 里折 `separation` / `SNR`；扫频给的是 `f10`、幅度给 `pi_amplitude`、
   T1 给 `T1`、Ramsey 给 `T2`、XEB 给 `gate_fidelity`，接在后面必然报
   `上游指标里没有可换算成 contrast 的量`。
2. **`assert` 只能比数值证据**（`t1_us` / `t2_star_us` / `xeb_gate_fidelity` / `contrast`）。
   `freq_locked` / `amp_calibrated` 是布尔量，比较会让执行器 `Halt`。
3. **分支条件不要依赖外部大模型**。`decide` 节点走 MiniMax，实测出现过
   `HTTP 529 overloaded_error`；节点失败会让后续节点全 SKIPPED，即使加了
   `onError continue`，`if d3.choice` 也会因引用不存在抛 `UndefinedRef`。
   所以 `decide` 只当"LLM 建议"记在节点结果里，`if` 用数值证据判断。

#### 成本估算按后端口径（`_plan_ir`）

执行器在下发前会用宿主 `_plan_ir(ir)` 估一遍"这步预计跑多久"，超过语句 `timeout`
就 `raise Halt`，一个节点都不会跑。这张耗时表是**厂商知识**，原先只有 lqcs 一份
（按真机小时级估），拿来估 Aer 上的秒级实验当然全超时。

现在 `_handle_run_ir` 会把后端声明写进 `IR.meta.backend`，`_plan_ir` 看到
`qiskit` 就改用 `server/services/workflow_service/qiskit_channel.py` 里的
`SimPlanAdapter`（每个实验 6~25 秒的实测口径，扫描点数线性微增），lqcs 路径不变。
回归用例：`server/tests/test_workflow_sim_plan.py`。


### 7.4 证据来源标注（`demo` / `script` / `sim`）

演示证据写在 `source` 上，控制台进度列表会把它显示成一个小标签。**三种来源含义不同**：

| 标签 | 含义 |
|------|------|
| `demo` | 单比特阶段：跑了模拟实验，证据值来自本次 qiskit 实跑 metrics 的换算 |
| `script` | 只有 `mode=script` 才会出现：没跑实验，证据值是脚本口径的演示值（**不是台账实测**） |
| `sim` | CZ 阶段：qiskit 后端 `cz.dcz` 各探针的实跑结果 |

**指标只来自本次 workflow 实跑**：`mode=run` 时每一段走的是**真跑**（`dryRun=false`），
执行器把 `experiment` 节点打到 `POST :3003/qiskit/run`（宿主 `services/workflow_service/qiskit_channel.py`），
拿回真实 metrics 与图像；`read`/`analyze` 节点用的也是这次实跑的数据集。
证据再由 `services/common/metric_convert.py` 从这些 metrics 换算成状态机认的键，
换算不出来的键**不补值**（`evidence_missing` 会写明缺哪些），状态就停在真实位置。

**为什么不再用 dryRun**：dryRun 的合成指标是上游 `FN_METRICS` 里写死的一个常数，
既不出图也不反映本次运行。现在每段流程图里每个实验节点都真的跑了一次，
进度行会显示本段实到的指标与图像张数（「本次指标」/「图 N 张」徽标）。

**只在一种情况下回退**：本段 workflow 一个指标都没拿到（例如执行层异常），
`demo_runner` 才在同一进程里直接跑一条同族 qiskit 实验补图，并在该段 `notes` 里写明"回退"。

**CZ 零点扫描现在是 `sim`**：模拟后端新增了 `probe=zpa` 探针 ——
扫耦合器相位旋钮，每点跑一条干涉序列实测条件相位 φ(u)，再由
`services/quantum_service/cz_metrics.fit_zpa_working_point` 拟合工作点，
给出 `zpa_point`（是否找到）与 `zpa_offset`（工作点偏移量，rad）。
真机上同一段走 DCZ 零点扫描（`cz_nodes`），模拟侧是等价建模，**不是台账实测**。

判定口径仍然由 `config/lab_criteria.json` 管：
`cphase` 目标 π（容差 0.05 rad）、`cz_leakage` 上限 0.01、`cz_gate_fidelity` 下限 0.98。
`pair` 状态链是**逐级解锁**的：前置不满足（两个比特没到 `amp_calibrated`）就停在 `pair_ready`；
`zpa_point` 缺失、`cphase` 不达标、框架残差超差、泄漏超标、保真度不达标，逐级卡住。

### 7.5 页面上看什么

1. **双比特 CZ 状态图**（`PairStateGraph`）：复用单比特那套 SVG（`QubitStateGraph`），
   画的是 pair 表里真实的 13 条边 —— 前向 5 条（`pair_ready→cz_point_found→phase_locked→
   frame_corrected→leakage_bounded→gate_verified`）、自环 1 条（`phase_locked` 交替收敛，
   最多 3 次）、回退 7 条（掉档回 `phase_locked`，前置退化回 `pair_ready`）。
   当前态高亮、已过的态「已达成」、没到的灰虚线；当前态的合法边 A(s) 用强调色加粗，
   下方展开面板列出这些边与「状态→缺失证据→产出实验」。
   节点用中文短标签（`前置齐备` / `找到工作点` / `相位锁定` / `帧补偿` / `泄漏受控` / `门已验证`），
   原始状态名留在节点 title 里 —— `cz_point_found` 这种长串塞不进 132px 的节点框。
   图下面一行元信息是 pair 独有的：两比特前置条件（各比特到没到 `amp_calibrated`）+ 下一步。
2. **演示进度**（`DemoProgress`）：17 行，每行显示阶段标题、状态标记
   （✓ 完成 / ✗ 失败 / - 跳过 / … 进行中 / · 待跑）、来源标签（`demo` / `script` / `sim`）、
   写入的证据值、该阶段**跑完后的状态快照**（`q0→freq_locked · pair→cz_point_found`），
   以及本段实到的指标与节点摘要（`experiment×2／contrast×2／analyze`）。
   **点某一行**，右上角流程图就切到那一段的工作流（卡片头出现「聚焦演示阶段 · 取消」），
   这样才看得清"这一段到底跑了几个实验、走了哪个分支"；不点时流程图自动跟随最近一次运行。
   缺证据键的阶段会打「缺 xxx」红字 + 「降级」徽标 —— 缺就是缺，不补值，状态就停在真实位置。
3. **实验动态卡**（`LiveExperimentPanel`）：除工作流节点图外，多一块「演示阶段图」，
   按阶段顺序铺开演示跑出来的每一张图。
3. **单比特那 12 段**在 `qubit` scope 的状态转移图上照样看得见（两个比特各一份）。

### 7.5.1 图像从哪来（别当成台账实测）

每张图都是**这次 workflow 里某个实验节点自己产出的**：`qiskit_channel` 把
`POST :3003/qiskit/run` 返回的 `plotPath` 原样放进节点结果的 `plotPath` 字段，
`demo_runner.collect_plot_paths` 再从运行结果里收集（认 `result.plotPath` 与
`result.artifacts.plot`），按节点顺序去重后写进该段的 `plot_paths`。
因为一段剧本里有多个 `measure`，**每段会有多张图**，进度行显示「图 N 张」。

`vlm` / `classify` 节点消费的正是上游实验的这张图：模板里写 `$s6.artifacts.plot`，
宿主 `image_classification` / `image_analysis` 用 `_local_plot_path()` 把 `/plots/xxx.png`
映射到 `web/public/plots/xxx.png` 再交给图像服务。

因此图与指标都是**模拟数据**，界面上标「实验图像（模拟）」，汇报时不能当台账数据说。

### 7.5.2 一段没跑完时怎么看（`node_digest` / `run_error`）

演示跑完后每段会带两个诊断字段，前端「实验动态 → 演示进度」直接显示：

- **`node_digest`**：这一段**真的执行过**的节点摘要，形如
  `experiment×2／analyze×2／quality_gate×1／print×1`；被跳过的节点不算进去，
  另记 `跳过N`；失败的另记 `失败N`。早期版本把所有节点（含 `skipped`）都算，
  于是"只跑了 2 个节点"的段也显示成一长串，把故障藏了起来。
- **`run_error`**：这一次 workflow 运行的失败原文（基线 `error`），例如
  `r2a: 上游指标里没有可换算成 contrast 的量（现有键：['pi_amplitude']）`、
  `s4(sq.t1): 预计运行 2582.8s，超过语句 timeout=240s`。

`run_status` 的取值口径：`completed`（正常跑完）/ `needs_human`（末尾 `ask`
停下来等人，属设计行为）/ `failed`（某个节点失败，后续被 SKIPPED）。

### 7.6 验收命令

```bash
cd "server"
python -m pytest tests/test_demo_scenario.py tests/test_demo_scenario_composite.py -q
python -m pytest tests/test_demo_metrics_source.py tests/test_cz_metrics.py -q
python -m pytest tests/test_workflow_qiskit_channel.py tests/test_workflow_sim_plan.py -q
python -m pytest tests/test_demo_stages.py -q
# 需要 qiskit 的用例（本机 qiskit 环境无 pytest，用 unittest 跑）
python -m unittest tests.test_qiskit_cz_and_single tests.test_demo_runner_plots -v
# 端到端（需要 :3003 quantum 与 :3008 workflow 在跑）
python tools/demo_control_console.py --scope pair --qubits q0,q1 --coupler c2 --stages cz
```

前端类型检查：

```bash
cd "web" && npx tsc --noEmit -p tsconfig.json
```

### 7.7 边界与红线

- **CZ 一律 `source=sim`**：演示里的 CZ 结论来自 qiskit 模拟，不是真机实测，汇报时不能当台账数据说；
- **指标不补值**：换算不出来的证据键不写进台账状态，阶段标记「降级」，状态停在真实位置；
- **dryRun 合成值不再参与判定**：演示走 `dryRun=false`，指标全部来自本次实跑；
  只有"本段一个指标都没拿到"时才回退跑一条同族实验补图，并在 `notes` 写明；
- 演练证据同样带 TTL（默认 8 小时），正式结论前要 `POST /qubit/evidence/reset` 清掉；
- `reset_before_run` 只清演练通道，不碰台账；
- 不改真机写闸门默认值，不改 `vendor/openqwf/`，不改 `services/common/pair_state.py` 的判定口径；
- 服务启停由人操作（:3002 Express、:3003 quantum、:3008 workflow、:8081 Next）。
