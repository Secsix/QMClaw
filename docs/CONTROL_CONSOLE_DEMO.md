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

作业报告落盘 `server/data/demo_reports/<job_id>.json`（进程内也缓存；进程重启后仍可从盘上读回）。

### 7.3 剧本（17 阶段）

剧本唯一真源是 `server/services/common/demo_scenario.py`，服务端与 CLI 共用同一份定义。

**单比特部分（12 段 = 6 阶段 × 2 比特）**：每个比特按 §3 的六阶段跑一遍
（`sq.spectroscopy` → `sq.piamp` → `sq.iqraw` → `sq.t1` → `sq.ramsey_df` → `sq.xeb`），
证据写在**各自比特名下**（`q0` / `q1`），这决定 CZ 的前置条件是否满足。

**CZ 部分（5 段，跑在 `q0+q1` 这一对命名空间下）**：

| 阶段 | 实验 | 写入的证据 | 目标状态 | 来源 |
|------|------|-----------|----------|------|
| CZ 零点扫描（DCZ） | `cz.dcz(probe=zpa)` | `zpa_point: true` | `cz_point_found` | `script` |
| CZ 相位标定 | `cz.dcz(probe=phase)` | `cphase` | `phase_locked` | `sim` |
| CZ 框架校正 | `cz.dcz(probe=frame)` | `frame_residual_rad` | `frame_corrected` | `sim` |
| CZ 泄漏检查 | `cz.dcz(probe=leakage)` | `cz_leakage` | `leakage_bounded` | `sim` |
| CZ 门保真度 | `cz.dcz(probe=fidelity)` | `cz_gate_fidelity` | `gate_verified` | `sim` |

### 7.4 证据来源标注（`demo` / `script` / `sim`）

演示证据写在 `source` 上，控制台进度列表会把它显示成一个小标签。**三种来源含义不同**：

| 标签 | 含义 |
|------|------|
| `demo` | 跑了模拟实验，证据值来自本次运行的 metrics 换算 |
| `script` | 没跑（或跑不了），证据值是脚本口径的演示值 |
| `sim` | CZ 阶段的模拟结果（qiskit 后端，`cz.dcz` 的各项探针） |

**为什么 CZ 零点扫描是 `script`**：`probe=zpa` 需要真机 DCZ 零点扫描节点（`cz_nodes`），
模拟后端不提供，会直接报错。因此这一段按脚本口径标记 `zpa_point`，
其余四段是真跑模拟得到的值（相位、框架残差、泄漏、门保真度）。

判定口径仍然由 `config/lab_criteria.json` 管：
`cphase` 目标 π（容差 0.05 rad）、`cz_leakage` 上限 0.01、`cz_gate_fidelity` 下限 0.98。
`pair` 状态链是**逐级解锁**的：前置不满足（两个比特没到 `amp_calibrated`）就停在 `pair_ready`；
`zpa_point` 缺失、`cphase` 不达标、框架残差超差、泄漏超标、保真度不达标，逐级卡住。

### 7.5 页面上看什么

1. **双比特 CZ 状态链**（`PairStateGraph`）：六态单链，当前态高亮，已过的态打勾，没到的灰着；
   下面一行元信息给当前状态的判据（缺什么证据、阈值多少）。
2. **演示进度**（`DemoProgress`）：17 行，每行显示阶段标题、状态标记
   （✓ 完成 / ✗ 失败 / - 跳过 / … 进行中 / · 待跑）、来源标签（`demo` / `script` / `sim`）、
   写入的证据值，以及该阶段的**实验图像缩略图**（点击看大图）；最下面是终态（两个比特的终态 + pair 的终态）。
3. **实验动态卡**（`LiveExperimentPanel`）：除工作流节点图外，多一块「演示阶段图」，
   按阶段顺序铺开演示跑出来的每一张图。
3. **单比特那 12 段**在 `qubit` scope 的状态转移图上照样看得见（两个比特各一份）。

### 7.5.1 图像从哪来（别当成台账实测）

演示每一步的图**不是** workflow dryRun 出的 —— dryRun 只给合成指标、不出图，
上游 dry-run 门面在 `vendor/OpenQWF` 里改不动。所以每个单比特阶段会在同一进程里
**另跑一次同族 qiskit 模拟实验**（`demo_runner.SIM_KIND_BY_FN`：`sq.spectroscopy`→`spectroscopy`、
`sq.piamp`→`piamp`、`sq.iqraw`→`iqraw`、`sq.t1`→`t1`、`sq.ramsey_df`→`ramsey_df`、`sq.xeb`→`xeb`），
用它产出的 `plot_path` 作为该阶段的图；CZ 阶段的图直接取 `cz.dcz` 的 `plot_path`。

因此图与指标都是**模拟数据**，界面上标「实验图像（模拟）」，汇报时不能当台账数据说。

### 7.6 验收命令

```bash
cd "server"
python -m pytest tests/test_demo_scenario.py tests/test_demo_stages.py -q
# 端到端（需要 :3003 quantum 与 :3008 workflow 在跑）
python tools/demo_control_console.py --scope pair --qubits q0,q1 --coupler c2 --stages cz
```

前端类型检查：

```bash
cd "web" && npx tsc --noEmit -p tsconfig.json
```

### 7.7 边界与红线

- **CZ 一律 `source=sim`**：演示里的 CZ 结论来自 qiskit 模拟，不是真机实测，汇报时不能当台账数据说；
- `probe=zpa` 不做假模拟：模拟后端给不了 DCZ 零点，就明写 `script`，不编一个数；
- 演练证据同样带 TTL（默认 8 小时），正式结论前要 `POST /qubit/evidence/reset` 清掉；
- 不改真机写闸门默认值，不改 `vendor/openqwf/`，不改 `services/common/pair_state.py` 的判定口径；
- 服务启停由人操作（:3002 Express、:3003 quantum、:3008 workflow、:8081 Next）。
