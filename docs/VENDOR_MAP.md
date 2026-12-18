# VENDOR_MAP.md — 私有依赖（submodule）指针表

> **本文件是 `main` 分支口径。**
> `main` 分支保留 `.gitmodules` 与 4 条 `160000` gitlink 指针，走**标准 submodule 机制**；
> 本仓**不含** `vendor/**` 的任何源码副本，上游源码只由 submodule 引用。
> 最小重建包（`rebuild-minimal` 分支）不带 `.gitmodules` 与 gitlink，以本表的指针号为准自行拉取 —— 见本文最后一节与 `REBUILD.md`。

---

## 0. 机制说明（main 口径）

1. 4 个上游全部是私有仓（`github.com/Secsix/*`），由 `.gitmodules` + gitlink 引用。
2. 本仓索引里 `vendor/<name>` **只能有一条 `160000` 条目**，且 `vendor/**` 下不应出现任何普通文件
   （`server/tests/test_openqwf_drift.py` 会盯这条红线）。
3. 目标机拿到凭证后执行 `git submodule update --init --recursive` 即可对齐指针；
   指针 commit 号同时记录在本文表里，便于离线核对。

---

## 1. 指针表（main 分支实际 gitlink）

| 本仓路径 | 上游仓库 URL | 分支 | 本仓指针 commit（gitlink） | 门面 / 落点路径 | 恢复命令 |
|---|---|---|---|---|---|
| `vendor/OpenQWF` | `https://github.com/Secsix/OpenQWF.git` | `main` | `d12ffae8fc99bca94881c5098ba936dd25e5b485` | 门面 `server/services/workflow_service/dsl/` | `git submodule update --init --recursive vendor/OpenQWF` 或 `python tools/sync_openqwf.py --init` |
| `vendor/Quantum-Calibration-Agent-Blueprint` | `https://github.com/Secsix/Quantum-Calibration-Agent-Blueprint` | 默认分支 | `d8d37bc4de28d2347d8e21405903b29a2891f793` | `server/services/qca_service/`（校准智能体） | `git submodule update --init --recursive vendor/Quantum-Calibration-Agent-Blueprint` |
| `vendor/hermes-agent` | `https://github.com/Secsix/hermes-agent` | 默认分支 | `c4a5deeffa959f8ebc891e02c5bcf767aff1dd2a` | `server/services/hermes_service/`（对话/工具调用） | `git submodule update --init --recursive vendor/hermes-agent` |
| `vendor/QubitClient` | `https://github.com/Secsix/QubitClient` | 默认分支 | `3da70fe01d8a873418ed84915d4a05c35f07082a` | `server/services/qubitclient_service/`（VLM / 图像识别） | `git submodule update --init --recursive vendor/QubitClient` |

指针 commit 的实测来源：本仓索引里的 4 条 `160000` gitlink 条目（`git ls-tree main vendor/`）。
`vendor/OpenQWF` 的指针即 AGENTS.md 记载的同步指针（`python tools/sync_openqwf.py --update` 更新，**提交由人做**）。

---

## 2. 目标机恢复步骤

### 2.1 前置：有凭证

私有仓需要下列之一：

- **方式 A（推荐）**：系统已配置 git credential helper（Windows 上是 Git Credential Manager），并已登录对该 4 个仓有**读权限**的 GitHub 账号。
- **方式 B**：使用 PAT。可用一次性 URL 形式（把 `<GITHUB_USER>` / `<GITHUB_TOKEN>` 换成目标机自己的值），或交给 credential helper 保存：

```
git config --global url."https://<GITHUB_USER>:<GITHUB_TOKEN>@github.com/".insteadOf "https://github.com/"
```

> `OPENQWF_TOKEN` **只在 CI 里生效**（CI 用 `url.<base>.insteadOf` 注入 token 拉子模块）；目标机上不要依赖它，按方式 A / B 之一配置。

### 2.2 恢复（submodule 形式，main 推荐）

本分支自带 `.gitmodules`，直接：

```
git submodule update --init --recursive
```

OpenQWF 还可用仓库自带的同步脚本完成初始化：

```
python tools/sync_openqwf.py --init     # 初始化子模块
python tools/sync_openqwf.py --status   # 看状态
python tools/sync_openqwf.py --check    # 离线自检：指针 == 本地 HEAD 且工作区干净
python tools/check_openqwf_drift.py     # 查指针是否落后上游（需要上游访问权限）
```

### 2.3 恢复（直接 clone，降级形式）

若目标机**不打算用 git submodule 机制**（例如只是要一份可运行的工作区）：

```
git clone https://github.com/Secsix/OpenQWF.git vendor/OpenQWF
git -C vendor/OpenQWF checkout d12ffae8fc99bca94881c5098ba936dd25e5b485
```

代价（必须知道）：

- 该工作区里**没有** `160000` gitlink，因此 `python tools/sync_openqwf.py --check` 这类「指针 == 本地 HEAD」的自检**不再成立**（会因缺子模块元数据而报错）；
- 「上游漂移」类自检同样失效；
- 运行期不受影响：门面是按 `sys.path` 指向 `vendor/` 目录取模块的，只要目录内容与指针 commit 一致即可。

### 2.4 自证

```
python -c "import sys;sys.path.insert(0,r'<REPO_ROOT>/server/services/workflow_service');import dsl;print(dsl.capabilities is not None)"
```

判据：打印 `True`（门面可导入且能取到上游能力）。

---

## 3. 各上游的作用与缺失降级

| 上游 | 作用 | 被哪些服务/模块依赖 | 缺失时症状 | 缺失时降级 | 服务能否起来 |
|---|---|---|---|---|---|
| `vendor/OpenQWF` | DSL 核心 + 适配器（实验 DSL 的**语义实现**在本仓之外） | `server/services/workflow_service/dsl/**`（33 个门面文件）、根级 `qwf_gen.py` / `qwf_run.py` / `qwf_lint.py`（薄壳，委派上游 `tools/`）、`server/tools/qwf_exp.py`、`server/tools/qwf_sweep.py` | `import dsl` 失败；依赖 DSL 的自检脚本直接失败退出（**不是跳过**）；QWF 节点工作流不可用 | 工作流的非 DSL 节点仍可跑；**本仓禁止补写 DSL 语义实现**（语义只能在上游改） | 能（workflow 的 DSL 能力不可用） |
| `vendor/hermes-agent` | Hermes agent 运行时（对话、工具调用、ReAct 推理） | `server/services/hermes_service/`（含 SSE 流式响应）、仓库根的运行态目录（`sessions/`、`memories/`、`models/`、`cron/`、`auth.lock` 等） | Hermes 对话与工具调用不可用；运行态目录无法被正确管理 | 用 `/api/llm/chat` 或 `/api/agent/chat` 兜底做简单问答 | 能 |
| `vendor/QubitClient` | 芯片客户端 / VLM 图像识别 | `server/services/qubitclient_service/`（服务入口会主动到 `vendor/` 目录找它） | qubitclient 服务无实现体；波形/图像识别类功能不可用 | 图像类功能降级为不可用（诚实报错），不伪造识别结果 | 能 |
| `vendor/Quantum-Calibration-Agent-Blueprint` | 量子校准智能体的实现蓝图/实现 | `server/services/qca_service/` | 校准智能体不可用 | 测控循环改走状态机 + 模板库路径（`server/tools/measurement_loop.py`），白名单外动作仍停下由人指定 | 能 |

**降级纪律**：缺依赖时一律**如实返回「不可用 + 原因」**，不得用模拟数据冒充实测结果（详见 `REBUILD.md` §10）。

---

## 4. 门面规则（OpenQWF）

- `server/services/workflow_service/dsl/*.py` 全部是**薄壳**：形如 `sys.modules[__name__] = upstream("qwf.<module>")`，不含 DSL 语义实现。
- `server/services/workflow_service/dsl/_upstream.py` 负责：把上游目录挂到 `sys.path`，并注入三个环境变量契约
  - `QWF_CONFIG_DIR` → 指向 `server/config`
  - `QWF_VOCAB_PATH` → 指向 `server/config/experiment_configs.json`
  - `QWF_DATA_DIR` → 指向 `server/data/workflow-runs`
- 根级 `qwf_gen.py` / `qwf_run.py` / `qwf_lint.py` 是薄壳，委派上游 `vendor/OpenQWF/tools/` 同名脚本；补丁层只做三件事：budget 恒写 `max_datasets`、`get()` 非 2xx 也读 body、audit/RunRecord 目录指向本仓 `server/data/`。
- 细节（路径表、故障排查、上游更新流程）见 `docs/OPENQWF_SYNC.md`。

---

## 5. 最小重建包（`rebuild-minimal` 分支）口径

`rebuild-minimal` 分支是**最小重建包**（对外展示 / 重建规格用），它**不带** `.gitmodules` 与 gitlink：

- 那条分支上 `vendor/<name>` 没有 `160000` 条目，私有上游源码也不在包里；
- 目标机按**本表 §1 的指针 commit 号**自行把上游拉到 `vendor/<name>` 并 checkout 对应 commit（见 §2.3）；
- 该分支的完整取包与重建流程见 **`REBUILD.md`**（含降级纪律与红线）；
- 本文件（`docs/VENDOR_MAP.md`）在两条分支上都是**指针信息的唯一来源**：`main` 上它是 submodule 指针的说明，`rebuild-minimal` 上它是手动恢复指针的操作手册。

---

## 6. 与本仓相关的红线（重建时不得违反）

1. **本仓不保存上游源码副本**：门面里不许出现 DSL 语义实现；改 DSL 一律改上游仓，再同步 vendor。
2. **`vendor/**` 下不得有普通文件**（否则漂移自检会红，也违反上游私有性）。
3. **qiskit 只转发、不复刻**：上游的 qiskit 适配器走 HTTP 打到本仓 `quantum_service`（端口 3003，`/qiskit/*`）；实现在本仓，上游不复制第二份；`system.json` 的 `backends.qiskit.enabled` 仍必须保持 `false`。
4. **指针更新由人决定**：拉上游新版本后，提交动作由人执行（智能体只做 `checkout`/`status`/`check`）。
