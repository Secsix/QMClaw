# LQCS Gateway —— 代码接管厂商测控栈

`lqcs_gateway`（:3013）把这两天逆向出的厂商测控接管能力固化成一个标准 QMClaw 微服务，
经 Express 网关（:3002 `/api/lqcs/*`）暴露给 control panel 的「测控操作台」卡片。
前端 `/control` 的测控操作台是重量级运维台（栈状态 + 日志 + LO 遥控 + registry + 历史数据），
DSH 插件只做轻监控（状态灯 + 告警，另案）。

## 1. 设计边界

- **独立微服务**：`server/services/lqcs_gateway/`，继承 `services/base/base_service.py` 的
  `BaseService`，与 quantum/analysis 等服务同构；Express 通过 `services/serviceProxy.ts`
  的 `SERVICES` 表加 `lqcs_gateway: {port: 3013}` 转发。
- **运行环境硬约束**：`/stack/start` 与 `/uwave/*` 要 import 厂商包（lqcs/lqms/ray/torch），
  必须用 **lqcs conda 解释器**启动。**只读端点**（`/stack` 状态、`/registry/status`、
  `/data/*`）延迟 import，在普通解释器下也能工作。
  import 顺序红线：`lqms`（含 torch）必须先于 `ray` import，否则 torch `c10.dll`
  初始化失败（WinError 1114）。
- **不自启**：`start_all_services.py` 用主解释器，故意跳过 lqcs_gateway（配置里
  `external_python: true`），由人用 `_local/startup/start-lqcs-gateway.ps1` 单独拉起；
  `start-qmclaw.ps1` 的健康检查仍探测 :3013。

## 2. 端点

| 方法 | 路径 | 功能 | 闸门 |
|---|---|---|---|
| GET | `/stack` | 5 组件（LabRAD manager / ray head / Data Store / Device Manager / Uwave Server）alive + 启动方式（固化逆向知识）；`?log=component` 附日志尾 | 只读 |
| POST | `/stack/start` | 按依赖序起组件（`component` 或 `all`） | `allow_execute` |
| POST | `/stack/stop` | 停组件（需 `confirm == component` 二次确认） | `allow_execute` |
| GET | `/uwave/channels` | STX 微波源五通道 freq/power/output（设备 `.201_D`/`.114`/`.115`） | 只读 |
| POST | `/uwave/set_freq` / `set_power` / `set_output` | LO 遥控（device + ch + 值），走 Uwave Server actor | `allow_execute` |
| GET | `/registry/status` | live / 副本 registry 路径、指向、差异摘要 | 只读 |
| POST | `/registry/switch` | 切 `LABRADREGISTRY` 指向 / 从 live 恢复副本键值（`target` = sandbox/live/restore） | `allow_registry_write`（独立高危闸门） |
| GET | `/data/sessions` | 枚举 DataVault 用户 / sample（`?user=`） | 只读 |
| GET | `/data/datasets` | 列 session 下数据集（`?path=`，hdf5） | 只读 |
| GET | `/data/dataset` | 读单个 hdf5，列化 `/DataVault` 结构化数组 + 预览（`?path=&id=&max_rows=`） | 只读 |

`/health` 报告 `lqcs_interpreter`（是否 lqcs 环境）与闸门状态。

## 3. 写闸门与审计

闸门配置在 `server/config/fallback_config.json` → `lqcs_gateway.actuation`：

- `allow_execute`（默认 `false`）：`/stack/start|stop`、`/uwave/*`
- `allow_registry_write`（默认 `false`）：`/registry/switch`
- 允许用 `QMCLAW_ALLOW_EXECUTE=1` 临时放开 `allow_execute`（须人工确认并记录）
- 闸门只在**服务端**强制；前端按钮在闸门关闭时置灰只是提示
- 所有写操作（含闸门拒绝）记入 `server/data/lqcs_gateway/audit.jsonl`：时间、动作、是否放行、原因、详情

三条红线：

1. **live registry 永远只读**，写操作只落副本（sandbox）
2. 任一后端探测/执行异常**就地转「不可用 + 原因」**，不冒泡影响别的服务
3. 不拿模拟数据冒充实测

## 4. 本机配置

被跟踪的 `server/config/system.json` 的 `lqcs` 块只放通用默认值；机器相关路径一律写
`server/config/system.local.json`（已在 `.gitignore`，不入库）的 `lqcs.gateway`：

| 键 | 说明 | 本机示例 |
|---|---|---|
| `lqcs_env_python` | lqcs conda 解释器 | `<conda-root>/envs/<lqcs-env>/python.exe` |
| `datavault_root` | DataVault 根目录 | `<datavault-root>` |
| `registry_live` | live registry（只读） | `<user-home>/.lqcs/registry.sqlite` |
| `registry_sandbox` | 副本 registry（可写） | 本地沙箱路径 |
| `ray_head_ip` / `ray_port` / `ray_custom_resource` | ray head 启动参数 | `<ray-head-ip>` / `6479` / `2` |
| `stack_logs_dir` | 栈组件日志目录 | 本地日志路径 |

注意 DataVault 物理目录带 `.dir` 后缀（`<user>.dir/test.dir/<session>.dir`），
API 用逻辑名（`<user>/test/<session>`），`datavault_fs._resolve` 逐段自动补 `.dir`。
具体取值见不入库的 `server/config/system.local.json`。

## 5. 启动与验证

```powershell
# 独立启动 gateway（人操作，lqcs conda 环境）
_local\startup\start-lqcs-gateway.ps1
_local\startup\start-lqcs-gateway.ps1 -Status   # 只探测 :3013

# 全家桶（人操作；lqcs_gateway 不自动起，只健康检查 :3013）
_local\startup\start-qmclaw.cmd

# 只读端点自检（普通解释器即可）
python -m services.lqcs_gateway.server   # 前台起服务
curl http://127.0.0.1:3013/stack
curl http://127.0.0.1:3013/data/sessions
curl "http://127.0.0.1:3013/data/datasets?path=<user>/test/<session>"
```

前端测控操作台：`/control` 第 05 张卡，上半区 = 栈组件状态/LO/registry，
下半区 = 历史实验浏览器（session → 数据集 → 列统计 + 预览）。
网关路由：`/api/lqcs/stack`、`/api/lqcs/uwave/*`、`/api/lqcs/registry/*`、
`/api/lqcs/data/*`。

## 6. 服务生命周期（常驻层 / 迭代层）

- **常驻层**（开机自启 + 崩溃重启）：Express :3002、Next.js 前端 :8081
- **迭代层**（Express 拉起 / 人手动重启，不自动重启）：Python 微服务 :3003–:3013
  （含 lqcs_gateway）——保护进行中的真机标定不被自启打断
- DSH 重启只影响 DSH 插件自身；服务是独立进程，不受影响，插件重连即可
