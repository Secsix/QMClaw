# REBUILD.md — QMClaw 最小重建包施工说明书

> 本文件是「最小重建包」的**唯一权威施工说明**。
> 目标：在一台全新的 Windows 电脑上，把本包从「骨架」变成「能跑的 QMClaw」。
> 阅读对象：目标机上的 DSH 智能体（执行者）与人类负责人（授权与验收）。

---

## 0. 定位与使用

### 0.1 本包是什么

最小重建包 = **接口契约 + 配置模板 + 代码骨架 + 本文件**。

- **不包含**真实实现代码（`server/services/**` 的业务实现体、量子后端实现、离线仿真实现等）。
- 骨架文件顶部统一带 `# SKELETON` 注释标记，表示「签名/路由/契约已定，实现体待补」。
- **实现由目标机上的 DSH 智能体按本文件补全**，补全后骨架文件里的 `# SKELETON` 标记应当被替换为真实实现或删除该标记。

### 0.2 三份权威文档的分工与优先级

| 文档 | 权威范围 | 生成方式 |
|---|---|---|
| `REBUILD.md`（本文件） | 施工流程、前置、配置、验收、故障排查 | 人工维护 |
| `skills/qmclaw-service-endpoints/SKILL.md` | **153 个端点的「服务 / 端口 / 网关前缀 / path」总表** | 由 `server/tools/gen_service_endpoints.py` 自动生成；CI 用 `--check` 拦过期 |
| `skills/_shared/core/experiment-output-contract.md` | 实验返回值 `{"data": {...}, "meta": {...}}` 的逐 kind 字段契约 | 人工维护 |

冲突时的优先级：`SKILL.md`（端点路径）> `experiment-output-contract.md`（返回字段）> 本文件（流程与验收）。
若三者互相矛盾，**以本文件为准并立即记录到 `REBUILD_PROGRESS.md`**，同时向负责人上报。

### 0.3 施工进度记录

施工期间把进度写进**包根目录的 `REBUILD_PROGRESS.md`**（目标机自建，格式见 §13.4）。
本文件本身是只读契约：施工过程中**不要改写本文件**，发现问题记到 `REBUILD_PROGRESS.md` 的「偏差记录」段落。

### 0.4 本包不要求、也不允许做的事

- 不要求（也不建议）在目标机上做 `git commit` / `git push`；本包以「目录拷贝 / 解压」形式交付。
- 唯一必须用 git 的动作是**恢复 4 个私有 submodule**，且仅在拿到凭证后执行 —— 详见 `docs/VENDOR_MAP.md`。
- **不改写被跟踪的契约文件**（`SKILL.md`、`experiment-output-contract.md`、23 个配置模板、测试与自检脚本）；它们是「考卷」。

---

## 1. 目标机前置条件

### 1.1 运行时版本要求

| 组件 | 要求 | 依据 | 说明 |
|---|---|---|---|
| Python（服务层） | **3.11 或 3.12** | `AGENTS.md` 约定用 `py -3.12`；CI 用 3.11；`pyproject.toml` `requires-python>=3.10` | 不建议 3.13：私有轮子没有 cp313 轮 |
| Python（lqcs 环境） | **必须 3.11** | lqms 私有轮子为 `cp311-cp311-win_amd64` | `lqcs_gateway` 必须用这个解释器起（`external_python: true`） |
| Node（server / web） | **≥ 18** | `server/package.json` `engines.node>=18` | `npm ci` 前先确认 `node -v` |
| Node（hermes-agent 上游） | **22.22 / 24.11 / ≥26** | `vendor/hermes-agent/package.json` `engines`；其 `.nvmrc` 为 26 | 仅在启用 hermes 时需要 |
| Git | 任意近期版本 | 需要拉 4 个私有 submodule | 未装则 submodule 无法恢复 |
| pytest | **需单独安装** | 4 个 `requirements*.txt` 都没有列 pytest | `python -m pip install pytest` |

> 版本约定的自证：`python --version`、`node -v`、`git --version`、`python -m pytest --version`。

### 1.2 依赖安装命令（相对仓库根执行）

```
python -m pip install -r requirements.txt
python -m pip install -r server/python/requirements.txt
python -m pip install -r server/python/requirements-qiskit.txt
python -m pip install -r server/python/requirements-demo.txt
python -m pip install -r server/services/qubitclient_service/requirements.txt
python -m pip install pytest

cd server && npm ci
cd web    && npm ci
```

补充说明：

- `server/python/requirements-qiskit.txt` 与 `requirements-demo.txt` 是**可选依赖**：没装 qiskit 不影响服务启动，只是 `/qiskit/run` 返回明确的 `qiskit_unavailable`。
- **lqms 是私有包，公开索引里没有**。从本机拷贝的轮子目录 `<LQM_WHEEL_DIR>` 里安装：
  `python -m pip install <LQM_WHEEL_PATH>`（文件名必须含 `cp311`，与 lqcs 环境 Python 3.11 对应）。
  旧版 `server/python/requirements.txt` 注释里出现过别人的机器绝对路径，重建时必须替换成 `<LQM_WHEEL_PATH>` 占位。
- `cd server; npm ci` 之后还要在 `server/` 目录里准备 `server/.env`（见 §1.3），否则网关启动会打印 `.env file not found`。

### 1.3 凭证清单

#### 1.3.1 `server/.env`（从 `server/.env.example` 复制；**不入库**）

| 变量 | 必填 | 用途 |
|---|---|---|
| `MINIMAX_API_KEY` | 是 | 默认 LLM 提供方（MiniMax） |
| `MINIMAX_GROUP_ID` | 是 | MiniMax 账号组 |
| `OPENAI_API_KEY` | 否 | 备用 LLM |
| `ANTHROPIC_API_KEY` | 否 | 备用 LLM |
| `DEEPSEEK_API_KEY` | 否 | 备用 LLM（`model_configs.json` 里 `baseUrl` 走 `${QMCLAW_DEEPSEEK_BASE_URL}` 环境变量） |
| `HERMES_HOME` | 否 | Hermes 运行态根目录（默认取仓库根，移走会坏 agent） |
| `PYTHON_BIN` | 否 | Hermes 侧调用的 Python 解释器 |
| `PLOTS_DIR` | 否 | 绘图输出目录 |
| `PORT` | 否 | Express 网关端口，默认 3002 |

要点：

- 服务端读的是 **`server/.env`**（不是仓库根的 `.env`），加载时 `override=True`。
- 因此 **服务必须从 `server/` 目录启动**，否则读不到 `.env`。
- 根目录的 `.env.example.demo` 是 Hermes 的 demo 模板，只含占位符，与本节无关。

#### 1.3.2 GitHub 私有 submodule 凭证

4 个上游全是私有仓（`github.com/Secsix/*`）。目标机必须先具备下列之一：

- 系统已配置 git credential helper（Windows：Git Credential Manager），且已登录有权限的 GitHub 账号；或
- 一个对该 4 个仓有读权限的 PAT，通过环境变量或 credential store 提供。

`OPENQWF_TOKEN` 只在 CI 里生效（CI 用 `url.<base>.insteadOf` 重写 URL 注入 token），**在目标机上不依赖它**，按 `docs/VENDOR_MAP.md` 的两种方式之一配置即可。

#### 1.3.3 实验室侧凭证（不在本包内）

LabRAD 连接参数（主机、用户名、密码）来自目标机的本地配置与 `server/config/system.json` 的 `lqcs.connection` 段；实验室账号**不入库**，由人本机填写。

### 1.4 人工拷贝数据清单（**不在 git 里，必须手工搬运**）

| # | 目标机路径（占位） | 用途 | 为何不入库 | 漏拷的症状 |
|---|---|---|---|---|
| 1 | `<REPO_ROOT>/server/config/memory/` | agent 长期记忆：`episodes/*.json`、`skills/*.json`、`index.json` | 每轮对话都被改写；`index.json` 单独存在没有意义（引用的是未跟踪实体文件） | `GET /memory/stats` 的 `orphanCount>0`（索引有记录、实体文件丢失）；记忆检索全部落空 |
| 2 | `<REPO_ROOT>/server/config/*.local.json`（`session.local.json`、`system.local.json`） | 本机差异覆盖：会话路径、本机解释器、LabRAD 连接 | 含本机绝对路径与实验室账号 | 服务起得来但找不到真机/会话目录；查找顺序 `*.local.json` → 被跟踪 `*.json` → 代码默认 |
| 3 | `<REPO_ROOT>/server/config/device_profile.json` | 单比特参数档案（比特×参数表） | 含真实比特与真实参数值 | 测控回写、阈值判定、状态推导全部失准 |
| 4 | `<REPO_ROOT>/server/config/qubitclient.json` | VLM/图像侧 LLM 配置 | `api_key` 等敏感项 | 图像/波形识别类功能不可用 |
| 5 | `<REPO_ROOT>/server/config/memory/` 之外的 `server/data/` | 离线数据、历史 dataset、workflow-runs、run-records | 体量大（数百 MB）、是实测产物 | 离线回放无数据；`/backends` 的 `offline_available` 为 false；历史对比无基线 |
| 6 | `<LQCS_ROOT>`（lqcs 发行包目录） | lqcs 栈 + lqms 私有轮子 | 私有发行物 + 二进制，不可公开 | 私有 submodule 的依赖缺失；lqcs_gateway 无法起 |
| 7 | `<USER_HOME>/.lqcs/registry.sqlite` | 本机 registry 快照 | 本机运行态数据库 | 历史参数不可查，registry 回滚无基线 |
| 8 | `<REPO_ROOT>/_local/startup/` | 本机启动脚本（含 lqcs_gateway 单独启动脚本） | 本机专属部署脚本 | lqcs_gateway 没人拉起（它 `external_python: true`，`start_all_services.py` 不自动起） |
| 9 | `<REPO_ROOT>/.pylibs/` | 离线 OCR 等附加 wheel 解包目录 | 大体积第三方产物 | OCR/图像类工具 ImportError |
| 10 | 仓库根运行态目录：`state.db`、`sessions/`、`memories/`、`models/`、`logs/`、`images/`、`hooks/`、`cron/`、`pairing/`、`audio_cache/`、`image_cache/`、`cache/`、`.memsearch/`、`.dsh-orders/`、`auth.lock` | Hermes 的 `HERMES_HOME` 运行态（会话、记忆、模型、定时任务、配对） | 运行态数据，每轮都在变；`auth.lock` 属敏感凭据文件 | **必须整体保留**：这些目录一旦被移走，agent 侧的会话、长期记忆、定时任务全部失效（Hermes 把 `HERMES_HOME` 指向仓库根） |
| 11 | `<REPO_ROOT>/_local/`（除 `startup/` 外：私有设计文档、过程产物） | 本机私有文档与自检归档 | 按仓库卫生约定，设计/计划/评审记录只留本地 | 无功能影响；丢失的是私有知识沉淀 |
| 12 | `<REPO_ROOT>/.Codex/progress.md` | 开发进展流水 | 过程记录 | 无功能影响；丢失的是决策历史 |

> 顺序建议：先做 §1.2 安装，再按本表 1→5 拷配置与数据（决定功能完整度），最后做 6→12（决定真机与 agent 能力）。

---

## 2. 仓库布局契约（路径级）

### 2.1 本包保留的目录与文件

| 路径 | 作用 | 重建要求 |
|---|---|---|
| `REBUILD.md` | 本文件 | 只读 |
| `docs/` | 运维/架构/契约类文档 | 只读（含本包新增的 `docs/VENDOR_MAP.md`） |
| `skills/qmclaw-service-endpoints/SKILL.md` | 153 端点总表 | 只读；改动必须用 `server/tools/gen_service_endpoints.py` 重新生成 |
| `skills/_shared/core/experiment-output-contract.md` | 实验返回字段契约 | 只读 |
| `skills/`（其余技能目录） | 领域技能说明 | 只读 |
| `checks/` | 仓库自检脚本（离线 24 套 + 在线 3 套） | 只读；作为验收考卷 |
| `server/tests/` | pytest 用例 | 只读；作为验收考卷 |
| `server/config/` | 23 个被跟踪配置模板 | 只读；本机差异另写 `*.local.json` |
| `server/services/**/server.py` | 11 个服务入口骨架 | **可实现**（补全骨架中的 `# SKELETON` 部分） |
| `server/services/base/base_service.py` | HTTP 基类与请求契约 | **可实现**（签名固定） |
| `server/services/common/**` | 公共契约层（纯函数） | **可实现**（签名固定，禁止引入 HTTP/IO） |
| `server/services/workflow_service/dsl/**` | OpenQWF 门面（薄壳 re-export） | **可实现**，但**禁止在本仓写 DSL 语义** |
| `server/src/index.ts`、`server/src/services/serviceProxy.ts` | Express 网关与后端代理表 | **可实现** |
| `web/src/lib/api.ts`、`web/src/lib/controlApi.ts` | 前后端字段契约（interface 段） | **可实现**（interface 优先保留） |
| `server/python/` | 仅少量脚本与 4 个 requirements | 视实现需要补 |
| `server/tools/` | 工具脚本（端点表生成器、OpenQWF 同步器等） | **可实现** |
| `requirements*.txt`、`server/package.json`、`web/package.json`、`*lock*.json`、`.env.example*`、`.gitignore`、`.gitattributes`、`.github/workflows/` | 依赖与 CI | 只读 |
| `vendor/` | **本包不含源码，也不含 gitlink** | 见 `docs/VENDOR_MAP.md` |

### 2.2 服务入口与端口表

| 服务 | 入口文件（相对仓库根） | 端口 | 网关前缀 | 端点数 |
|---|---|---|---|---|
| quantum | `server/services/quantum_service/server.py` | 3003 | `/api/quantum` | 69 |
| analysis | `server/services/analysis_service/server.py` | 3004 | `/api/analysis` | 28 |
| agent | `server/services/agent_service/server.py` | 3005 | `/api/agent` | 7 |
| llm | `server/services/llm_service/server.py` | 3006 | `/api/llm` | 3 |
| image | `server/services/image_service/server.py` | 3007 | `/api/image` | 6 |
| workflow | `server/services/workflow_service/server.py` | 3008 | `/api/workflow` | 19 |
| task_queue | `server/services/task_queue/server.py` | 3009 | （内部） | — |
| qubitclient | `server/services/qubitclient_service/server.py` | 3010 | （不对外） | 10 |
| qca | `server/services/qca_service/server.py` | 3011 | （内部） | — |
| hermes | `server/services/hermes_service/server.py` | 3012 | `/api/hermes` | 11 |
| lqcs_gateway | `server/services/lqcs_gateway/server.py` | 3013 | （内部） | — |
| Express 网关 | `server/src/index.ts` | 3002 | `/api/*` | 149 条路由 |
| 前端 | `web/`（Next.js） | 8081 | — | — |

端口与脚本路径的**唯一真源**是 `server/config/services.json`；`server/services/common/service_groups.py` 里的 `SERVICE_PORTS` 必须与之一致（三处一致性：配置、代码、文档）。
`lqcs_gateway` 条目带 `external_python: true`：它**不由主解释器拉起**，必须用 lqcs 环境的解释器单独启动（§9）。

### 2.3 handler 签名约定

所有微服务继承同一个基类（`server/services/base/base_service.py`），签名固定：

```
class BaseService(ABC):
    def handle_request(self, method: str, path: str, data: Dict[str, Any], query: Dict[str, List[str]]) -> Dict[str, Any]: ...
    def support_streaming(self) -> bool: ...
    def handle_stream_request(self, path: str, data: Dict[str, Any], write_fn: Callable[[str], None]): ...
    def get_health(self) -> Dict[str, Any]: ...

def run_service(service: BaseService): ...

class BaseHTTPRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self): ...          # 把 query 解析成 query dict 传给 handle_request
    def do_POST(self): ...         # 把 body 解析成 data dict
    def do_DELETE(self): ...
    def send_json_response(self, status_code: int, data: Dict[str, Any]): ...
```

约定（各服务重建时必须遵守）：

1. **路由分发**统一在 `handle_request` 内，按 `path` 匹配；每个 path 对应一个私有方法 `_handle_<name>(self, data) -> Dict[str, Any]`。
2. **返回值**统一为 `dict`；HTTP 状态码由基类根据返回值内容决定（成功 200，校验失败 400/405，未找到 404，闸门拦截 403）。
3. **服务自检**：`GET /health` 返回服务名、版本、依赖就绪状态、当前后端状态。
4. **量子服务**：路由关键方法见 `server/services/quantum_service/server.py` 的 `_handle_qubit_state` / `_handle_qubit_scopes` / `_handle_qubit_route` / `_handle_qubit_registry` / `_handle_qubit_registry_write` / `_handle_backends` / `_handle_mode` / `_handle_experiments_catalog` / `_handle_experiments_run`。
5. **工作流服务**：`register_executor(node_type, executor)` 注册节点执行器；`_handle_validate_ir` / `_handle_run_ir` / `_handle_create_workflow` / `_handle_run_workflow` / `_handle_workflow_status` / `_handle_get_stats`；数据类 `Workflow` / `WorkflowNode` / `WorkflowRun` / `WorkflowRunNode` / `WorkflowRunNodeInput` / `WorkflowRunNodeOutput` 与 `NodeStatus` 枚举。
6. **QCA 服务是唯一的 FastAPI 应用**（`@app.get /health /capabilities /schema/{name} /history /history/{experiment_id} /history/{experiment_id}/arrays /history/{experiment_id}/array/{array_name} /workflows`，`@app.post /chat`）。
7. **lqcs_gateway** 的异常统一返回 `{"error": ..., "gate": "closed"}`。

---

## 3. HTTP 接口契约

### 3.1 契约来源

- **端点总表（153 条）**：`skills/qmclaw-service-endpoints/SKILL.md`。该文件由 `server/tools/gen_service_endpoints.py` 生成；重建后如果端点集有变，必须重新生成而不是手改。
- **返回字段契约**：`skills/_shared/core/experiment-output-contract.md`（逐 kind 的 `data`/`meta` 字段）。
- **A 档端点（本包必须实现）**见 §3.2；**B 档端点（可后补）**见 §3.3。

### 3.2 A 档：语义端点（重建必须实现）

| method | path | 关键请求字段 | 关键响应字段 |
|---|---|---|---|
| GET | `/api/quantum/experiments/catalog` | — | kind 列表 + 参数 schema + 后端支持矩阵 |
| POST | `/api/quantum/experiments/run` | kind, qubit, params | dataset_id / 结果 |
| GET | `/api/quantum/qubit/scopes` | — | scopes, qubits, edges, state_index, prerequisites, validity |
| POST | `/api/quantum/qubit/state` | evidence, limit, name, qubit, scope | state, success, qubit, plan, evidence, evidence_sources, records, conflicts, state_version |
| POST | `/api/quantum/qubit/route` | actions, evidence, limit, name, qubit | decision, branch, allowed_edges, chosen_action, fn, edge_id, reason, needs_human, gates, actions |
| GET | `/api/quantum/qubit/templates` | — | 模板库 |
| POST | `/api/quantum/qubit/templates/write` | — | 回写结果 |
| GET | `/api/quantum/criteria` | — | 判据阈值（原始结构；写方法一律 405） |
| POST | `/api/analysis/fit` | kind, qubit, engine, do_plot | x, y, evidence, metrics, data_source, dataset_id, experiment_type, conversion_notes |
| GET | `/api/analysis/fit/kinds` | — | 可拟合 kind |
| POST | `/api/analysis/metrics/convert` | metrics | evidence（指标→证据键换算） |
| POST | `/api/analysis/replay/plot` | dataset_id | 复现图 |
| GET | `/api/quantum/qubit/registry` | name, params | registry, session_path, source |
| POST | `/api/quantum/qubit/registry/write` | actor, confirm, dry_run, name, params | ok, applied, rejected, current, target, from, to, unit, key, detail, reason, errors, dry_run, actor, time |
| GET | `/api/quantum/backends` | prefer, qubit, experiment_type | 后端顺序与探测状态 |
| POST | `/api/quantum/mode` | reset_stuck, session_path, timeout | mode, current_mode, offline_available |
| GET / POST | `/api/analysis/mode` | — | 模式切换 |
| POST | `/api/agent/chat` | message, session_id, model, mode, context, task_id | response, steps, iterations, tools, charts, dataset_id, react |
| POST | `/api/llm/chat` | messages, model, temperature | choices, usage |
| POST | `/api/workflow/run`（IR） | ir, backend, context, dryRun, requireWrites | ok, status, nodes, result, dataset_id, passed, needs_human, outcome |
| POST | `/api/hermes/chat` | message, session_id, model | 会话回复 |

### 3.3 B 档：排障 / 内部端点（**本包不要求重建，可后补**）

`/execute`（自由代码字符串）、`/plot/offline/v2`、`/jobs/*`、`/qwf/snap`、`/qwf/rollback`、`/qubit/set_params`、`/qubit/apply_dataset`、`/qubit/chips/*`、`/qubit/tier3/evidence/*`、`/qubit/templates/{outcome,refresh,retire,reset,catalog,enable,update_scope,delete}`、`/demo/scenario*`、`/tuneup/*`、`/qiskit/*`、`/plot/*`、`/analyze`、`/datasets/*`、lqcs_gateway 的 `/stack/*` `/uwave/*` `/registry/*` `/data/*`、task_queue 的 `/lane` `/lease/*` `/submit` `/ticket` `/manifest` `/authorize` `/charge`。

判定规则：**本包只保证 A 档可用**；B 档在 `REBUILD_PROGRESS.md` 里标注「可后补」。
`SKILL.md` 自己已经标注：这类端点要求调用方会写厂商代码，换一台机器就失效。

### 3.4 行为契约（不写清会导致重建后行为漂移）

1. **量子服务不按 method 区分路由**：`handle_request` 内同一 `path` 走同一 handler；method 由基类 `do_GET/do_POST/do_DELETE` 传入。
2. **GET 的 query 参数会被并入 `data`**：即 handler 只从 `data` 取值。
3. 实验类端点的返回体是 `{"data": {...}, "meta": {...}}`（字段见 `experiment-output-contract.md`）。
4. `/api/quantum/criteria` 只读：任何写方法返回 **405**。
5. 错误统一信封：`{"error": ..., "detail": ..., "gate": "closed"}`（lqcs_gateway 固定带 `gate`）。

---

## 4. 配置契约

### 4.1 `server/config/` 被跟踪的 23 个配置模板

| 文件 | 顶层键 | 语义 | 模板处置 |
|---|---|---|---|
| `services.json` | mode, services | 微服务注册表（script/port/health_path/host） | 原样保留（`lqcs_gateway` 的 `external_python: true` 注释要留） |
| `system.json` | system, description, backends, qiskit, lqcs, memory | 后端选择 + LabRAD 连接 + 闸门 + 记忆窗口 | `qiskit.python_executable` 留空串；`lqcs.gateway.*` 路径全空；`lqcs.connection.host` 用 `127.0.0.1`；**`backends.qiskit.enabled` 必须 false** |
| `session.json` | session | DataVault 会话路径 | 原样保留（已是占位用户名） |
| `fallback_config.json` | quantum_service, lqcs_gateway, analysis_service | 离线策略 + **写闸门** + 重试 | **写闸门必须全 false**；删除任何临时授权字段 |
| `state_machine.json` | _doc, version, scopes, states, edges, pair_states, pair_edges, gates, action_semantics, templates … | 状态机定义（核心契约） | 原样保留（无绝对路径） |
| `lab_criteria.json` | _doc, version, metrics, calibration_gates, registry_facts, capabilities | 判据阈值 | 原样保留 |
| `device_capabilities.json` | _doc, version, chip, capabilities, scopes, edge_overrides, criteria_overrides | 芯片能力档案 | `chip.name` 与 `qubits` 计数泛化为占位 |
| `device_profile.example.json` | version, session, qubits, updated_at | 单比特参数模板 | 原样保留（值全 0） |
| `chip_topology.json` | _comment, chips | 芯片拓扑 / remove_qubits | 删掉带真实芯片名的注释字段，只留结构 |
| `demo_qubits.json` | note, enabled, qubits | 演示假比特 | 原样保留（明确标 demo） |
| `measurement_allowlist.json` | _note, enabled, entries | G3 自动动作白名单（人维护） | 原样保留 |
| `writeback_policy.json` | _doc, _version, mode, allowed_qubits, levels | 回写分级（low/critical/forbidden） | `allowed_qubits` 换 `<QUBIT_ID>` 占位 |
| `writeback_thresholds.json` | _doc, _version, default, tiers, never_rollback, report_only | 回写前后阈值 | 原样保留 |
| `registry_bounds.json` | _doc, bounds, _units | 参数量程 | 原样保留 |
| `registry_rollback_policy.json` | _doc, mode, enabled, always_skip, report_only, require_ticket, max_keys, bounds_file | registry 回滚策略 | 原样保留 |
| `registry_writeback_map.json` | _doc, _version, allowed_qubits, defaults, dataset_rules, metric_rules, extra_bounds | registry 回写映射 | `allowed_qubits` 换占位 |
| `experiment_configs.json` | experiments, vendor_capabilities | 绘图/实验命令模板 | 原样保留 |
| `model_configs.json` | models | 模型定义 | 原样保留（密钥走 `api_key_env` / 环境变量，无明文） |
| `mcp_tools.json` | mcp_servers, mcp_tools | MCP 服务注册 | 原样保留 |
| `qubitclient.example.json` | _comment, url, api_key, llm, generate, llm_decision, llm_decision_minimax | VLM 配置 | 原样保留（`api_key` 全空，密钥走 `api_key_env`） |
| `rules.json` | rules | 诊断规则（condition/symptom/recommendations） | 原样保留 |
| `skills.json` | skills | 技能定义 | 原样保留 |
| `skills_config.json` | disabled_skills, enabled_skills | 技能开关 | 原样保留 |

### 4.2 目标机必须新建的配置

| 新建文件 | 从哪来 | 字段填写说明 |
|---|---|---|
| `server/.env` | 复制 `server/.env.example` | 见 §1.3.1；**不要提交** |
| `server/config/session.local.json` | 复制 `session.json` 的结构 | 会话路径、`user`、LabRAD 相关字段改成目标机真值 |
| `server/config/system.local.json` | 复制 `system.json` 的结构 | 本机 Python 解释器路径、LabRAD 主机/账号、绘图目录；**深合并**进 `system.json` |
| `server/config/device_profile.json` | 复制 `device_profile.example.json` 的结构 | 每比特的真实参数（f10、幅度、耦合等），按目标芯片填写 |
| `server/config/qubitclient.json` | 复制 `qubitclient.example.json` 的结构 | VLM 服务地址与密钥（密钥走 `api_key_env`） |
| `server/config/memory/` | 从旧机整体拷贝（§1.4 第 1 项） | 不新建，是搬运 |

查找顺序（**代码硬约定**）：`*.local.json` → 被跟踪的 `*.json` → 代码默认值；`system.local.json` 对 `system.json` 做**深合并**。

### 4.3 两条不可违反的配置红线

1. **`system.json` → `backends.qiskit.enabled` 必须保持 `false`**。
   `backends.qiskit` 是后端**插件槽位**，对应的 `QiskitBackend` 类并不存在；改成 `true` 会让作业运行器找不到类而失败。
   （顶层另一个 `qiskit` 块是 `quantum_service` 的 qiskit/Aer 本地模拟后端配置，与它不是一回事。）
2. **写闸门默认全部关闭**：`fallback_config.json` 的 `quantum_service.actuation` / `analysis_service.actuation` 的 `allow_execute` 与 `allow_set_params` 默认为 `false`；`lqcs_gateway.actuation` 同理。

---

## 5. 实现重建指引（按层）

重建顺序固定：**层 0 → 层 1 → 层 2 → 层 3 → 层 4**。每层必须先通过本层的「最小行为集」自证，再进入下一层。

### 层 0：公共契约层（`server/services/common/**`）

- **最小行为集**：本文件 §2.3 与 §5.1 列出的函数签名全部存在、可导入、返回结构语义正确；纯函数结果可复现（同样输入两次调用结果一致）。
- **越界禁令**：
  - **不得** import HTTP 框架（fastapi/flask/uvicorn）、**不得**发起网络请求、**不得**直接读文件、**不得**写文件、**不得**读环境变量。
  - 状态机与判据只从**传入参数**或**显式传入的 config dict** 取；配置读取由 `config.py` 单独负责。
  - 不得在契约层里硬编码比特名、绝对路径、端口。
- **自证**：`python -c "import sys;sys.path.insert(0,'server');from services.common import state_machine, router, qubit_state, pair_state, metrics, templates, writeback_policy, writeback_rollback, writeback_trust, runrecord;print('ok')"` 输出 `ok`。

#### 5.1 common 关键函数签名（骨架已给出，实现体待补）

| 模块 | 关键函数 |
|---|---|
| `state_machine.py` | `load_state_machine(path=None)`、`state_version(machine=None)`、`state_definitions(machine=None)`、`ttl_for(state, machine=None)`、`all_edges(machine=None)`、`edges_for(state, machine=None)`、`edge_by_id(edge_id, machine=None)`、`gate_config(machine=None)`、`templates(machine=None)`、`build_state_record(qubit, state_result, evidence=None, sources=None, conflicts=None, criteria_version=None, ...)`、`record_validity(record, now=None)`、`scope_specs(machine=None)`、`scope_names(machine=None)`、`machine_for_scope(scope, machine=None)`、`pair_machine(machine=None)`、`has_scope(scope, machine=None)`、`scope_states(...)`、`state_table_extended(machine=None, scope=SCOPE_QUBIT)`、`resolve_edges(action, state=None, machine=None)`、`action_matches_edge(action, edge)`、`evaluate_gates(record, action=None, criteria_version=None, now=None, machine=None)` |
| `router.py` | `route(state, actions, criteria=None, history=None, environment=None, machine=None)` → 必须返回 `decision` / `branch` / `allowed_edges` / `chosen_action` / `fn` / `edge_id` / `reason` / `needs_human` / `gates` / `actions` |
| `qubit_state.py` | `evidence_plan(state=None)`、`derive_state(evidence=None, criteria=None)`、`state_table()` |
| `pair_state.py` | `pair_prerequisites(...)`、`derive_pair_state(evidence=None, criteria=None, prerequisites=None)`、`derive_pair_state_declarative(...)`、`build_pair_record(qubits, state_result, evidence=None, sources=None, conflicts=None, criteria_version=None, ...)`、`execution_capability(criteria=None)`、`evidence_from_pair_records(...)`、`state_table_pair()` |
| `state_expr.py` | `flag(evidence, key)`、`has_evidence(evidence, key)`、`evaluate_metric(metric, evidence)`、`eval_when(when, evidence=None, criteria=None, *, prerequisites=None, order=None, scope=None)`、`compile_states(states, order=None)`、`derive_state_declarative(states, evidence=None, criteria=None, *, prerequisites=None, order=None, scope=...)`、`explain_when(...)` |
| `metrics.py` | `load_criteria(path=None)`、`evaluate(metric, value, criteria=None)`、`evaluate_all(evidence, criteria=None)`、`resolve_threshold(metric, level="min", criteria=None)`、`contrast_from_p1(p1_i, p1_x)`、`evaluate_contrast` / `evaluate_snr_readout` / `evaluate_t1` / `evaluate_t2_star` / `evaluate_xeb` / `evaluate_cphase` / `evaluate_drag_delta` / `evaluate_cz_fidelity` / `evaluate_single_qubit_fidelity` |
| `templates.py` | `normalize_template(raw)`、`normalize_applicability` / `normalize_preconditions` / `normalize_param_defaults` / `normalize_param_ranges`、`auto_template_id(edge, fn, params=None)`、`success_rate(template, alpha=None)`、`is_stable(template)`、`evaluate_status(template)`、`apply_outcome(template, success, now=None, run_id=None, alpha=None)`、`retire(template, reason="", now=None)`、`rank(templates, edge=None)`、`match_templates(templates, *, edge=None, fn=None, chip=None, qubit=None, scope=None, params=None, edge_mode="any", ...)`、`templates_from_machine(machine)`、`outcome_from_record(record)`、`infer_outcomes(...)` / `update_from_records(...)` / `from_rules(rules_doc, machine)` / `stats(templates)` |
| `writeback_policy.py` / `writeback_rollback.py` / `writeback_trust.py` | `load_writeback_policy()`、`classify_key(key, policy=None)`、`evaluate_writeback(key, candidate_value=None, evidence=None, policy=None, actuation=None, qubit=None, trust=...)`、`load_thresholds_config()`、`evaluate_parameter_thresholds(before=None, after=None, config=None)`、`evaluate_post_write(metrics_before=None, metrics_after=None, thresholds=None, trust=None, max_degradation_rel=...)`、`evaluate_trust(...)` |
| `runrecord.py` | `new_run_id(prefix="run")`、`program_fingerprint(code)`、`class RunRecord`（`to_dict()` / `from_execute(...)`）、`class RunRecordWriter`（`directory()` / `append(record)` / `list_records(limit=50)`）、`collapse_records(records)`、`filter_records(records, qubit=None, status=None, source=None, dataset_id=None, trace_id=None, since=None, until=None)`、`diff_snapshots(before, after)`、`extract_metrics(result)`、`derive_verdict(metrics=None, status=None)` |
| `machine_profile.py` / `config.py` / `exec_policy.py` / `governance.py` / `session.py` / `errors.py` | `load_capabilities(path=None, *, refresh=False)`、`scope_status(scope, machine=None, caps=None)`、`enabled_scopes(machine=None, caps=None)`、`resolve_machine(scope=SCOPE_QUBIT, machine=None, caps=None)`、`load_system_config()`、`get_labrad_params()`、`get_labrad_paths()`、`get_actuation_flags(service_name="quantum_service")`、`resolve_execute_mode(data, default=None)`、`describe_execute_policy()`、`summarize_governance(records=None)`、`evaluate_require_task(data=None, flags=None)`、`parse_session_path(value)`、`normalize_session_path(path)`、`session_key(path)`、`error_envelope(...)` / `normalize_error(payload)` |
| `quantum_tools/` | `base.py`：`ToolResult`（`ok` / `err` / `to_dict` / `to_api_response`）、`QuantumTool`（`name` / `description` / `schema` / `execute(**kwargs)` / `get_openai_definition()`）；`registry.py`：`ToolRegistry`（`register_tool` / `unregister_tool` / `get_instance` / `reset_instance`）、`APIExecutor`（`execute_tool(name, args, request_id=None)` / `list_routes()`）；`types.py`：`ExperimentType` / `QubitType` / `SessionInfo` / `ConnectionStatus` / `ToolCall` / `AgentMessage` / `ExperimentSchema` / `QubitParams` / `ExecutionContext` / `APIResponse`；`errors.py`：`ErrorCode` 枚举 + `QMClawError` / `ValidationError` / `NotFoundError` / `ExperimentNotFoundError` / `QubitNotFoundError` / `TimeoutError` / `LabRADError` / `ExecutionError` |

### 层 1：各微服务 HTTP 层（`server/services/<svc>/server.py`）

- **最小行为集**：
  1. 服务进程能启动，`GET /health` 返回就绪信息；
  2. A 档端点（§3.2）在本服务内全部可路由，返回字段齐全；
  3. 非法输入返回 4xx + 错误信封，不返回 500 堆栈；
  4. 不可用的后端**就地转成「不可用 + 原因」**，不影响其它服务。
- **越界禁令**：
  - 业务判定逻辑必须调用层 0 的公共函数，**不得**在服务层里另写一套状态机/判据逻辑；
  - 服务层**不得**直接读厂商库（lqms/qter/labrad）——真机访问一律经 `lqcs_gateway` 或后端适配层；
  - **不得**在服务层硬编码比特名、绝对路径；
  - **不得**绕过写闸门（`allow_execute` / `allow_set_params` 为 false 时，所有写路径必须拒绝并给出原因）。
- **自证**：逐个 A 档端点发一次请求并核对 §3.2 的响应字段。

### 层 2：Express 网关（`server/src/index.ts` + `server/src/services/serviceProxy.ts`）

- **最小行为集**：`/api/<svc>/<path>` 按前缀代理到对应微服务；`GET /health` 汇总各服务状态；CORS 与静态资源正常；错误统一信封。
- **越界禁令**：
  - 网关**只做转发与聚合**，不得实现业务判定；
  - 代理目标端口必须来自 `server/config/services.json`，**不得**硬编码端口；
  - 不得把 `server/.env` 里的密钥透传到前端响应体。
- **自证**：`curl http://127.0.0.1:3002/health` 与 `curl http://127.0.0.1:3002/api/quantum/experiments/catalog`。

### 层 3：前端（`web/`）

- **最小行为集**：能连网关、能看到服务健康状态与后端列表、控制台页面可加载。
- **越界禁令**：
  - **前后端字段契约以 `web/src/lib/api.ts` 与 `web/src/lib/controlApi.ts` 的 interface 段为准**——重建时优先保留 interface，实现体可重写；
  - 前端**不得**直连微服务端口，统一走网关；
  - 前端**不得**写死比特名、绝对路径、真实芯片参数。
- **自证**：`cd web && npm run dev` 后访问控制台页面无报错。

### 层 4：工具与脚本（`server/tools/`、`server/scripts/`）

- **最小行为集**：`server/tools/gen_service_endpoints.py` 能重新生成端点表并与 `skills/qmclaw-service-endpoints/SKILL.md` 一致；`server/scripts/start_all_services.py --all` 能拉起全部可自启服务。
- **越界禁令**：
  - 端点表**必须由生成器产出**，禁止手改 SKILL.md；
  - 启动脚本**不得**写死绝对路径，仓库根由 `$PSScriptRoot` 上溯推导；
  - 子进程必须强制 UTF-8（见 §11 的编码条目），否则 Windows 默认 GBK 控制台会杀掉子服务。
- **自证**：`python server/tools/gen_service_endpoints.py --check` 与 SKILL.md 无差异。

---

## 6. 私有依赖与降级矩阵

### 6.1 四个私有 submodule

| 本仓路径 | 上游仓库 | 分支 | 本仓指针 commit | 门面路径 | 恢复命令 |
|---|---|---|---|---|---|
| `vendor/OpenQWF` | `https://github.com/Secsix/OpenQWF.git` | main | `cc9be39ad9a1dc0812bd261b3574cde7af8ec0b3` | `server/services/workflow_service/dsl/` | `git submodule update --init --recursive vendor/OpenQWF`（或 `python tools/sync_openqwf.py --init`） |
| `vendor/Quantum-Calibration-Agent-Blueprint` | `https://github.com/Secsix/Quantum-Calibration-Agent-Blueprint` | — | `d8d37bc4de28d2347d8e21405903b29a2891f793` | `server/services/qca_service/` | `git submodule update --init --recursive vendor/Quantum-Calibration-Agent-Blueprint` |
| `vendor/hermes-agent` | `https://github.com/Secsix/hermes-agent` | — | `c4a5deeffa959f8ebc891e02c5bcf767aff1dd2a` | `server/services/hermes_service/` | `git submodule update --init --recursive vendor/hermes-agent` |
| `vendor/QubitClient` | `https://github.com/Secsix/QubitClient` | — | `3da70fe01d8a873418ed84915d4a05c35f07082a` | `server/services/qubitclient_service/` | `git submodule update --init --recursive vendor/QubitClient` |

细节（门面规则、路径表、故障排查）见 **`docs/VENDOR_MAP.md`**。

### 6.2 缺失时的降级矩阵

| 缺失项 | 受影响服务 | 降级行为 | 服务能否起来 |
|---|---|---|---|
| `vendor/OpenQWF` | workflow（3008） | DSL 相关端点不可用；`import dsl` 失败的自检脚本直接报错退出（非跳过）。**本仓不得补写 DSL 语义实现** —— DSL 语义只在上游 | 能（其余服务不受影响）；workflow 的 DSL 节点不可用 |
| `vendor/hermes-agent` | hermes（3012） | 对话/工具调用能力降级；可用 LLM 端点兜底 | 能 |
| `vendor/QubitClient` | qubitclient（3010） | VLM/图像识别能力降级 | 能 |
| `vendor/Quantum-Calibration-Agent-Blueprint` | qca（3011） | 校准智能体不可用；测量循环改走其它后端 | 能 |
| lqcs 私有轮子 / lqcs 环境 | lqcs_gateway（3013）、quantum（3003）真机路径 | 真机不可用 → 按后端策略落到 qiskit 或离线回放 | 能（`start_all_services.py` 不起 lqcs_gateway，需人工单独起） |

**降级纪律**：缺依赖时**如实报「不可用 + 原因」**，不得用模拟数据冒充实测（见 §10）。

---

## 7. lqcs 版本差异验收清单（A1–A18）

目标机的 lqcs/lqms 版本**高于**当前开发机，因此以下 18 条是**重建后必须逐条实测**的验收项。
占位：`<REPO_ROOT>` = 仓库根；`<LQCS_PY>` = lqcs 环境 Python 解释器；`<LQCS_TUNERS>` = lqms tuners 目录。

| # | 验证动作（命令原文） | 判据 |
|---|---|---|
| A1 | `python -c "import sys,json;sys.path.insert(0,r'<REPO_ROOT>/server');from services.common.capabilities import capability_report;print(json.dumps(capability_report(probe=True,python_executable=r'<LQCS_PY>'),ensure_ascii=False,indent=2))"` | `runtime_source == "probe"`（不是 `"baseline"`）；`missing_in_runtime` 与新基线一致 |
| A2 | `python -c "import sys;sys.path.insert(0,r'<REPO_ROOT>/server');from services.common.capabilities import probe_runtime_exports as p;[print(m,len(p(m,python_executable=r'<LQCS_PY>') or [])) for m in ['lqms.measure.tuners.sq_nodes','lqms.measure.tuners.base_experiment','lqms.measure.tuners.cz_nodes']]"` | 三个模块的导出名数量与能力基线一致（基线：sq_nodes 35 / base_experiment 21 / cz_nodes 9）；新版多出的名字**必须回写能力基线** |
| A3 | 用 A2 的探针列出单比特实验函数名（`iqraw` / `iqcenter` / `piamp` / `pidf` / `impa_gain` / `t1` / `ramsey_df` / `ramsey_t2` / `spinecho_t2` / `xeb` / `time_rabi` / `test_timing_xyz` / `spectroscopy` / `spectroscopy_auto` / `spectroscopy_iq` / `s21` / `s21_dis` / `s21_power2d` / `s21_zpa2d` / `pulse_shape` / `pulse_shape_ramsey` / `set_pi`） | 全部存在；已知缺失项（如 `pidf21`）若被上游补上，必须同步能力表 |
| A4 | `python -c "import sys;sys.path.insert(0,r'<LQCS_TUNERS>');from lqms.measure.tuners import cz_nodes;print(cz_nodes.DCZTuner.__init__.__doc__)"` | 双比特厂商实现的构造签名与方法集与本仓能力表一致（`coupler_index` 与 `gate_name` 参数），并同步 `experiment_configs.json` 的 `vendor_capabilities.two_qubit` |
| A5 | `python -c "import sys;sys.path.insert(0,r'<REPO_ROOT>/server');from services.common.capabilities import discover_shadowed;print(discover_shadowed(r'<LQCS_TUNERS>'))"` | 输出中「同名但来源更新」的 `.pyd` 条目必须逐个人工确认（新版安装里旧 `.pyd` 遮蔽新源码是最隐蔽的故障源） |
| A6 | `python -c "import lqms, ray; print('ok')"` | 输出 `ok`；**必须先 lqms 后 ray**，反序会触发 DLL 加载失败（Windows 侧表现为 WinError 1114） |
| A7 | 启动 `lqcs_gateway` 后检查启动日志 | **不得**出现「not available, skipping Ray init」类静默降级；出现即视为失败（说明上游导入路径变了） |
| A8 | `python -c "import qter;d=qter.fitData(-1,collect=True,do_plot=False);print(d[1][-2][0])"` | 返回结构与取数下标与本仓流程代码一致；**并与旧机基线数值对照** —— 结构变了会静默取到错的值 |
| A9 | 检查 XEB 结果键名 | `error_Pauli_per_cycle` 键仍存在于 dataset 结果中 |
| A10 | 在 lqcs 环境里构造厂商对象做一次冒烟 | `util.setWiringInfo(cxn)`、`dc.DataLab(session_path, cxn.data_vault, dv_type="data_vault")`、`QubitUpdater(data, info)`、`generate_qubit({"s": s}, info=info, sample=s)`、`BasicTuner(stats=300, correctX=False, correctZ=False, reset=False, apply_21=False, run_mode="local")` 均可构造；`BasicTuner._sample` / `_all_qobjs` 仍可访问 |
| A11 | 切会话冒烟 | `switchSession(cxn, user=...)` 在 30s 内返回；`data_vault.cd("")` / `cd(path)` 可用 |
| A12 | 观察 lqcs 栈启动顺序与 Ray actor | 顺序为 LabRAD manager → Ray head（detached）→ Device Manager → Data Store → Uwave Server；**不得**有 actor 永久停在 `PENDING_CREATION`；LabRAD(7682)/Ray(6479) 端口不冲突 |
| A13 | `curl http://127.0.0.1:3003/qubit/capabilities` 、`curl http://127.0.0.1:3003/backends` 、`curl http://127.0.0.1:3003/qubits` 、`curl http://127.0.0.1:3002/health` | `missing_in_runtime` 与 A1 一致；**lqcs 不可用时 `/qubits` 返回空列表 + 原因，不得返回演示比特** |
| A14 | 读 `server/config/fallback_config.json` | `quantum_service.actuation.allow_execute == false` 且 `allow_set_params == false` |
| A15 | `cd server && python -m services.common.offline_data_provider --generate-index` | 索引生成成功；online/offline 两种模式下的指标口径一致 |
| A16 | `GET /memory/stats` | `orphanCount == 0`（记忆索引与实体文件一致；否则说明 §1.4 第 1 项没拷全） |
| A17 | `python tools/sync_openqwf.py --check` 与 `python -c "import sys;sys.path.insert(0,r'<REPO_ROOT>/server/services/workflow_service');import dsl;print(dsl.capabilities is not None)"` | 离线自检：指针 == 本地 HEAD 且工作区干净；门面可导入且能取到上游能力 |
| A18 | `python -c "print('✅')"` 在默认 GBK 控制台执行；并以 `PYTHONIOENCODING=utf-8` 起服务 | 不出现 `UnicodeEncodeError`；启动脚本必须保留强制 UTF-8 的设置 |

---

## 8. 自检与测试入口

`checks/` 与 `server/tests/` 是**随包带来的验收考卷**，重建过程中**不得修改**（否则失去验收意义）。

### 8.1 静态关（不需要起服务；目标机上应全部 exit 0）

```
python checks/run_all_checks.py --only _syntax_check
python checks/run_all_checks.py --only _docs_paths_check
python checks/run_all_checks.py --only _web_proxy_check
python checks/run_all_checks.py --only _repo_hygiene_check
python checks/run_all_checks.py --only _service_groups_check
python checks/run_all_checks.py --only _layer_boundary_check
python checks/run_all_checks.py --only _repo_boundary_check
python -m pytest server/tests -p no:cacheprovider -q
```

说明：

- `--only <name>` 可单独跑某一关；不带参数则跑全部（离线关 + 在线关）。
- `checks/run_all_checks.py` 的离线关清单共 24 套、在线关 3 套；**缺文件记 SKIP 而不是 FAIL**。
- **不要把「PASS 数量」写成验收标准**：本包不含旧机上的私有脚本与数据，某些关在目标机上必然是 SKIP。验收看的是 **exit code 与失败项清单**。
- 退出码规则：runner 的退出码 **0 当且仅当所有关卡 exit_code == 0**。

### 8.2 依赖 submodule 的关卡

```
python checks/run_all_checks.py --only _p1_check
python checks/run_all_checks.py --only _p2_check
python checks/run_all_checks.py --only _qwf_gen_goal_check
python checks/run_all_checks.py --only _autorevert_check
```

这些关会 `import dsl`，**必须有 `vendor/OpenQWF` 可用**；缺 vendor 时它们是 FAIL（不是 SKIP）。

### 8.3 已知误报白名单（目标机预期现象）

| 关卡 / 用例 | 目标机上的预期现象 | 处置 |
|---|---|---|
| `checks/_docs_paths_check.py` | 会 FAIL：它校验文档里出现的本机绝对路径在本机存在，目标机没有那些文件 | 记录为已知误报，不修改脚本 |
| `server/tests/test_smoke.py` | 无旧机私有模块时整体 skip，pytest 退出码 **5** | 记录为已知误报（退出码 5 = 无用例执行） |
| `server/tests/test_openqwf_drift.py` | 缺 `vendor/OpenQWF` 时 FAIL | 恢复 submodule 后再跑 |
| `checks/_derived_key_check.py` | 需要 `127.0.0.1:3019` 的活服务，**却列在离线关** → 目标机上必然 FAIL | 归类错误已知；跑前先起对应服务，或记为已知误报 |
| Windows 控制台 GBK | 中文/emoji 输出可能 `UnicodeEncodeError` | 用 `python -X utf8` 或设置 `PYTHONIOENCODING=utf-8` |

---

## 9. 启动与停止

> **启停由人控制**（仓库约定：不得由智能体自行启动或杀死前后端服务）。以下命令是给人执行的施工脚本。

### 9.1 启动顺序

```
# 1) 服务层（从 server/ 目录起，才能读到 server/.env）
cd server
python scripts/start_all_services.py --all
```

- `start_all_services.py --all` 会先幂等跑一次技能安装，再逐个拉起服务；子进程用 `[sys.executable, "-m", <module>]` 方式启动。
- 脚本会强制 `PYTHONIOENCODING=utf-8` 并把子进程 stdout/stderr 重设为 UTF-8 —— **重建时必须保留这两处**，否则中文输出会连带杀掉子服务。
- 缺 `server/.env` 时脚本只打印提示，不中断；此时 LLM 相关端点会失败。

```
# 2) Express 网关（:3002）
cd server
npm run dev

# 3) 前端（:8081）
cd web
npm run dev

# 4) lqcs_gateway（:3013）—— 必须用 lqcs 环境解释器单独起
#    （services.json 里 external_python: true，启动脚本不会自动拉起它）
#    用 <REPO_ROOT>/_local/startup/ 下的本机脚本，或等价命令：
python <LQCS_PY> -m services.lqcs_gateway.server
```

### 9.2 停止

- 先停前端与网关，再停服务层；**不要**在有写操作进行中强杀服务（写闸门超时后服务会把目标标记为 `stuck` 并拒绝后续下发）。
- 出现 `stuck` 时：人工确认现场安全后调用 `reset_stuck`（或重启对应服务）。

### 9.3 启停自证

- `curl http://127.0.0.1:3002/health` 返回各服务状态汇总。
- 每个服务 `GET http://127.0.0.1:3003/health`（依此类推）返回就绪信息。
- A 档端点各发一次请求，字段与 §3.2 一致。

---

## 10. 安全闸门与真机纪律

1. **写闸门默认关闭**：`fallback_config.json` 中 `quantum_service.actuation` / `analysis_service.actuation` 的 `allow_execute` 与 `allow_set_params` 默认 `false`；`lqcs_gateway.actuation` 同理。
2. **提权必须人工**：打开写权限只能由**人**显式执行（改配置或设 `QMCLAW_ALLOW_EXECUTE` / `QMCLAW_ALLOW_SET_PARAMS`，然后重启服务），并记录在案。智能体不得自行提权。
3. **`mode=online` 连不上真机时只报错**，不许拿模拟数据冒充实测。
4. **真机掉线时 `/qubits` 返回空 + 原因**，不许返回演示比特（演示比特只在 qiskit 后端生效时给）。
5. **任一后端的探测/执行异常就地转成「不可用 + 原因」**，不许冒泡影响别的服务。
6. **执行层唯一入口**：任何实验都必须先落成 QWF 再提交，不直接拼厂商代码执行。
7. **证据只来自本次 run 的指标**，不手写证据推状态；模拟后端的演练证据必须标 `source=loop`，汇报时不得说成台架实测。

---

## 11. 常见故障排查

| 症状 | 可能原因 | 处理 |
|---|---|---|
| 缺 submodule / `import dsl` 失败 | `vendor/OpenQWF` 未恢复，或恢复时无凭证 | 见 `docs/VENDOR_MAP.md`；`git submodule update --init --recursive vendor/OpenQWF` 或 `python tools/sync_openqwf.py --init` |
| `ImportError` / 轮子版本不匹配 | lqms 私有轮子与 Python 版本不匹配（轮子是 cp311） | lqcs 环境必须 Python 3.11；重新用匹配解释器安装轮子 |
| `lqcs_env_python` 为空 / 找不到解释器 | `system.json` 里 lqcs 解释器路径未填 | 填 `system.local.json` 的 lqcs 解释器路径（用占位写成本机真值） |
| Ray actor 永远 `PENDING_CREATION` | 集群 `ray_custom_resource` < 3 | 提高该资源的 custom_resource，或降低并发需求 |
| 日志出现「not available, skipping Ray init」 | 上游 `system_config` 导入路径变了（静默降级） | 视为失败（A7）：确认上游版本与导入路径，更新适配层 |
| 同名 `.pyd` 遮蔽新版源码 | 安装目录里残留旧二进制 | 用 A5 探针列出遮蔽项，人工确认后清理 |
| `UnicodeEncodeError` / 子服务被静默杀掉 | 控制台 GBK 编码 | 用 `python -X utf8` 或 `PYTHONIOENCODING=utf-8`；确认启动脚本保留 UTF-8 强制 |
| 端口占用 | 旧进程未退 | 查占用进程，人工结束；不要盲目杀 |
| `orphanCount > 0` | 记忆目录没拷全（索引在、实体文件丢） | 重新整体拷贝 `server/config/memory/` |
| 服务起来了但连不上真机 | `session.local.json` / `system.local.json` 未填本机真值；LabRAD 凭据缺失 | 填本机覆盖配置与实验室凭据（§1.3.3、§4.2） |
| `/qiskit/run` 返回 `qiskit_unavailable` | 未装可选依赖 | 属预期行为，不影响服务启动 |
| 作业运行器找不到后端类 | `backends.qiskit.enabled` 被误设为 `true` | 改回 `false`（§4.3 红线 1） |

---

## 12. 完成定义（DoD）与移交清单

### 12.1 DoD（全部满足才算重建完成）

1. 11 个服务的入口文件存在、可启动；`GET :3002/health` 汇总正常。
2. A 档端点（§3.2）逐条实测通过，响应字段齐全。
3. `python checks/run_all_checks.py` 的**静态关**全部 exit 0，且 §8.3 白名单内的已知误报已被逐条记录在 `REBUILD_PROGRESS.md`。
4. `python -m pytest server/tests -p no:cacheprovider -q` 的失败项全部在白名单内（`test_smoke` skip 属预期）。
5. §7 的 A1–A18 全部执行过并记录结论（不通过的必须写明处置）。
6. 配置红线成立：`backends.qiskit.enabled == false`、写闸门全部 `false`。
7. 记忆目录完整：`GET /memory/stats` 的 `orphanCount == 0`。
8. `REBUILD_PROGRESS.md` 记录了：完成项、未完成项、偏差、遗留风险。

### 12.2 移交清单

- [ ] `REBUILD_PROGRESS.md`（含偏差记录与遗留风险）
- [ ] 环境版本清单（Python/Node/Git/pytest 实测值）
- [ ] `server/.env` 的**键名清单**（不含值）
- [ ] 已恢复的 submodule 及其 commit（对照 `docs/VENDOR_MAP.md`）
- [ ] A1–A18 验收记录
- [ ] 自检与 pytest 的执行记录与失败项归因
- [ ] 未实现/后补的端点清单（B 档）
- [ ] 需要人工介入的遗留项（真机联调、写闸门提权流程等）

---

## 13. 附录

### 13.1 证据 / 文件路径索引

| 主题 | 路径 |
|---|---|
| 端点总表（153 条） | `skills/qmclaw-service-endpoints/SKILL.md` |
| 实验输出字段契约 | `skills/_shared/core/experiment-output-contract.md` |
| 端点表生成器 | `server/tools/gen_service_endpoints.py` |
| 服务注册表 / 端口真源 | `server/config/services.json` |
| 端口表（三处一致性之一） | `server/services/common/service_groups.py` |
| HTTP 基类与请求契约 | `server/services/base/base_service.py` |
| 状态机定义 | `server/config/state_machine.json` |
| 判据阈值 | `server/config/lab_criteria.json` |
| 写闸门与后端策略 | `server/config/fallback_config.json` |
| 系统配置与 LabRAD 段 | `server/config/system.json` |
| 能力探针 | `server/services/common/capabilities.py` |
| 启动脚本 | `server/scripts/start_all_services.py`、`server/scripts/start_group.py` |
| 自检 runner | `checks/run_all_checks.py`、`checks/README.md` |
| 私有依赖指针表 | `docs/VENDOR_MAP.md` |
| 运维手册 | `docs/OPERATIONS.md` |
| 测控循环契约与退出码 | `docs/MEASUREMENT_LOOP.md` |
| 服务落点边界 | `docs/SERVICE_BOUNDARY.md` |
| 厂商栈接管 | `docs/LQCS_GATEWAY.md` |
| 真机只读联调 | `docs/REAL_MACHINE.md` |
| OpenQWF 门面规则 | `docs/OPENQWF_SYNC.md` |
| 开发约定（唯一） | `AGENTS.md` |

### 13.2 已知文档坏链（重建时顺手修）

以下相对链接在原仓中指向不存在的文件，重建包若收录对应文档，请改成有效路径或删除链接：

- `docs/DEMO_NO_LQCS.md` → 指向一个不存在的 qiskit 后端文档路径
- `install.md` → 指向 `skills/qmclaw-service-endpoints/SKILL.md` 的相对路径写法有误（该文件实际存在）
- `qwf_scripts/examples/README.md` → 指向 `docs/OPENQWF_SYNC.md`、`docs/REAL_MACHINE.md`、`qwf_scripts/` 的相对路径有误
- `README.md` 中对 `skills/lqms-*` 的通配描述 → 仓内没有对应目录

> 校验方式：`python checks/run_all_checks.py --only _docs_paths_check`（注意 §8.3 的白名单：它还会因本机文件缺失而 FAIL）。

### 13.3 本包未包含、需另行获取的资产

- 4 个私有 submodule 的源码（见 `docs/VENDOR_MAP.md`）
- lqcs 发行包与 lqms 私有轮子（`<LQCS_ROOT>`、`<LQM_WHEEL_DIR>`）
- 本机配置与数据（§1.4 全表）
- 实验室凭据（§1.3.3）

### 13.4 自证模板（`REBUILD_PROGRESS.md`）

```markdown
# REBUILD 进度

## 环境
- Python（服务）: <version>
- Python（lqcs）: <version>
- Node: <version>
- Git: <version>
- pytest: <version>

## 逐层完成情况
- [ ] 层 0 common 契约层（自证命令 + 输出）
- [ ] 层 1 微服务 HTTP 层（A 档端点逐条结果）
- [ ] 层 2 Express 网关
- [ ] 层 3 前端
- [ ] 层 4 工具与脚本

## A1–A18 验收
| # | 结论 | 证据 | 处置 |
|---|---|---|---|
| A1 | pass/fail | <输出片段> | |

## 自检与测试
- 命令: <command>
- 退出码: <code>
- 失败项归因: <白名单内 / 真实缺陷>

## 偏差记录
| 日期 | 偏差 | 原因 | 处置 |

## 遗留风险
- <条目>
```
