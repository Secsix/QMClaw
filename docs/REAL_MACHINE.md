# 真机接通说明（只读联调）

> 本文是运维/联调手册。设计稿 `_local/docs/REAL_MACHINE_PLAN.md` 与待办总表 `_local/docs/BACKLOG.md` 属**私有文档（不在版本库）**，
> 仅存在于本地开发机。
> **当前阶段：只读联调。写闸门默认关闭，禁止向真机下发实验或改参。**

## 一、拓扑

```
[本机 QMClaw]  ──TCP 7682──►  [远程测控机 LabRAD manager]
     │                              │
     │                              ├─ DataVault
     │                              ├─ lqms / lqcs
     │                              └─ Ray cluster（可选）
     └─ 10 个微服务 + Next.js 前端
```

本机是**客户端**，不托管 LabRAD manager（因此不需要本机 Java，除非做协议层本地验证）。

## 二、配置键怎么填

### 2.1 LabRAD 连接（`config/system.json`）

```json
"lqcs": {
  "connection": { "host": "<测控机 IP 或主机名>", "port": 7682, "timeout": 30 },
  "paths": {
    "measure_scripts": null,
    "backend_dir": null
  }
}
```

| 键 | 说明 | 覆盖顺序 |
|---|---|---|
| `connection.host` | 测控机地址 | `LABRADHOST` env → 本键 → `localhost` |
| `connection.port` | LabRAD manager 端口 | `LABRADPORT` env → 本键 → `7682` |
| `connection.timeout` | 连接超时（秒） | `LABRADTIMEOUT` env → 本键 → `30` |
| `paths.measure_scripts` | 实验脚本目录 | `MEASURE_SCRIPTS` env → 本键 → 按仓库根推导 |
| `paths.backend_dir` | 后端目录 | `BACKEND_DIR` env → 本键 → `<仓库根>/measure_scripts` 或 `<仓库根>/_local/legacy/measure_scripts` |

临时切地址不必改文件：

```powershell
$env:LABRADHOST = "10.0.0.5"
$env:LABRADPORT = "7682"
```

### 2.2 数据来源模式（`config/fallback_config.json`）

```json
"quantum_service": {
  "offline_mode": { "default_mode": "auto" },
  "actuation": { "allow_execute": false, "allow_set_params": false }
}
```

| 模式 | 含义 |
|---|---|
| `online` | 强制 LabRAD |
| `offline` | 强制离线数据 |
| `auto`（默认） | LabRAD 可达则在线，否则干净回落离线 |

运行时切换：`POST /mode` `{"mode": "online"|"offline"|"auto"}`。  
响应带 `connected` 与失败原因，**不再静默假成功**。

### 2.3 写闸门（`actuation`）

| 键 | 管什么 | env 覆盖 |
|---|---|---|
| `allow_execute` | `POST /execute`、agent 实验工具 | `QMCLAW_ALLOW_EXECUTE=1` |
| `allow_set_params` | `POST /qubit/set_params`、`POST /qubit/apply_dataset` | `QMCLAW_ALLOW_SET_PARAMS=1` |

**默认全 `false`。** 服务端强制，不依赖 LLM 自觉。离线模拟不受闸门限制（不碰硬件）。

**入库值就是 `false`**（`server/config/fallback_config.json` → `quantum_service.actuation` /
`analysis_service.actuation`，2026-12-02 起与本文档一致）。要开只能由人显式做，二选一：

- 临时开（不落盘）：设环境变量 `QMCLAW_ALLOW_EXECUTE=1` / `QMCLAW_ALLOW_SET_PARAMS=1` 再启服务；
- 长期开（留痕）：改 `fallback_config.json` 的对应值并重启服务，同时在运行记录里写明是谁、何时、为什么开的。

`/qubit/writer` 可查询服务端当前闸门状态。**闸门开着时，别人在真机上跑 QWF 的写操作不会被挡** ——
所以「默认关」不是形式，是唯一的防线。`server/tests/test_actuation_gate.py` 把这个默认值钉住。

### 2.4 其它前置

| 项 | 说明 |
|---|---|
| `~/.lqcs` | lqcs 按用户配置（拓扑真相来源）。**优先从测控机整目录拷贝** |
| TEMP 可写 | lqms `.pyd` 导入需要，否则在线分支启动即失败 |
| DataVault 会话 | `config/session.json` 的路径必须在**远程** DataVault 上存在 |
| lqms/lqcs 版本 | 以测控机为准；本机保持 `lqms 0.3.1`（见 BACKLOG E1） |

## 三、启动顺序

1. 确认测控机 LabRAD manager 已运行，`~/.lqcs` 已就位
2. 填好 `system.json` 的 `connection`（或设 env）
3. **人工启动**后端与前端（agent 不代启）：
   - `python -m scripts.start_all_services --all`（或按现有 run-dev.cmd）
   - Next.js `:8081`
4. 自检：

```powershell
python "server\scripts\check_readonly_regression.py"
```

5. 看 `/health` 是否带 `data_source: "labrad"`、`actuation_allowed: false`

## 四、从只读到可写的提权步骤（须人工执行并记录）

> 每次打开写权限都是**可审计事件**。禁止在未确认现场安全时打开。

1. **完成 BACKLOG B4 相关确认**：上一次执行若曾 timeout，先确认现场已安全
2. **确认硬件归属**：当前联调窗口内只有你有权下发指令
3. 翻开闸门（二选一，推荐改配置文件以便留痕）：
   - `fallback_config.json` → `quantum_service.actuation.allow_execute: true`（`allow_set_params` 同理）
   - 或临时 `$env:QMCLAW_ALLOW_EXECUTE = "1"`
4. **重启受影响的 Python 服务**（不热重载）
5. 在本地待办 `_local/docs/BACKLOG.md`（私有文档，不在版本库）或实验日志里**记录**：时间、操作人、打开范围、预计关闭时间
6. 用完立即改回 `false` 并重启服务

## 五、故障排查

| 症状 | 可能原因 | 处理 |
|---|---|---|
| `/mode` 切 online 后 `connected: false` | host/port 错、防火墙、manager 未起 | 看响应 `error`；跑 `_local/scripts/deploy_diff_tools/check_labrad_link.py` 看卡在哪一步 |
| TCP 通但 `labrad.connect` 失败 | TLS 模式不匹配、密码 | 对齐测控机 manager 配置 |
| `initialize` 卡在 `switchSession` | DataVault 会话不存在 | 改 `session.json` 为远程已存在的路径 |
| `FileNotFoundError: temporary directory` | TEMP 不可写 | 修好 TEMP 再启动 |
| `~/.lqcs` 缺失 / `PermissionError` | 未从测控机拷贝 | 整目录拷到用户主目录 |
| `/execute` 返回 `read_only` | **预期**（闸门关闭） | 只读阶段忽略；需写时按第四节提权 |
| `/execute` 返回 `stuck` | 上次超时后工作线程可能仍在跑 | 确认现场安全后 `POST /connect {"reset_stuck": true}` 或重启服务 |
| 离线结果与改前不一致 | 误动了离线路径 | 用 `git revert` 回退对应提交 |

## 六、健康字段速查

`GET /health` 与 `GET /status` 关键字段：

| 字段 | 含义 |
|---|---|
| `mode` | online / offline / auto |
| `data_source` | `labrad` / `offline` / `fallback` —— **数据来自哪里** |
| `labrad_connected` | 是否已连上 LabRAD |
| `labrad_host` / `labrad_port` | 实际连接目标 |
| `actuation_allowed` | 是否允许任意写 |
| `allow_execute` / `allow_set_params` | 两个独立闸门 |
| `stuck` / `stuck_reason` | 是否因超时卡死 |
| `ray_ready` | Ray/DeviceManager 是否就绪（只读不依赖） |

## 七、双比特能力在哪（2026-11-19 实测内省）

真机**有**双比特能力，但它不在 `sq_nodes` 里：

| | 单比特 | 双比特 |
|---|---|---|
| 模块 | `lqms.measure.tuners.sq_nodes`（编译版 `.pyd`） | `lqms.measure.tuners.cz_nodes`（`.py` 源码） |
| 形态 | 模块级函数 `sq.t1(...)` | **类方法** `DCZTuner.swap11to20(...)` |
| 对象 | 1 个比特 | **2 个比特 + 1 个耦合器**（`DCZTuner(qubits)` 里 `qubits[2]` 是 coupler） |
| 主要实验 | t1 / ramsey_df / xeb / s21 / spectroscopy … | `swap11to20`（11↔20 SWAP 振荡）、`interaction`、`zpa_q_m` / `zpa_c_m`、`zpa_q_czecho` / `zpa_c_czecho`、`gate_time_m` / `gate_time_czecho`、`sq_phase_xeb` / `run_xeb`、`Swap11to20Entanglement`（部分迹测纠缠） |
| 前置 | 直接调 | 还要 `initialize_gate()` 建 registry 键 + `find_zpa_*` 标定 |

`DCZTuner.__init__(qubits, gate_name="DCZGate")` 里 `qubits[:2]` 是两个比特、
`qubits[2]` 是耦合器；底层实验类在 `cz_experiment`（`TQExperiment` 存
P00/P01/P10/P11）。批量并行用 `MultiDCZTuner` / `SMTRunner`。

**当前 DSL 的缺口**（上游已于 2026-11-24 补齐大部分）：

1. ~~后端链只会拼 `sq.xxx(...)` 模块级函数 → 调不到类方法~~ —— 上游已落地 CZ 通路
   （`vendor_capabilities.two_qubit.dsl_support=true`，IR/RunRequest/compile/host/canvas
   全链路带独立 `coupler` 字段，词表有 `cz.dcz` 入口）；
2. ~~`.qwf` 的 `qubits ["q0","q1"]` 描述不了**耦合器**~~ —— 已用独立 `coupler` 字段表达
   （见 `qwf_scripts/experiments/cz.dcz.qwf`）；
3. 词表里只覆盖 `cz.dcz` 一个双比特入口，厂商 `DCZTuner` 的其余类方法
   （`sweep_sq_phase` / `run_xeb` 等）仍无一一对应的词表项 —— 宿主侧用同一个
   `cz.dcz` 入口 + 边的 `probe` 参数分阶段取证据。

建议的下一步（待拍板）：把 `cz.dcz` 的分阶段探针下沉到上游词表，
让各厂商类方法有一一对应的可执行入口。

## 八、明确不在本期

- 不打开写权限、不跑真机实验
- 不改离线模拟器、不升级 `lqms`
- 无硬件时无法验证真实比特参数与数据质量（需硬件恢复后单独验收）
- 不实现 `cz_nodes` 双比特适配（见第七节，等拍板）
