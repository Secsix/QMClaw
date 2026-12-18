---
name: qmclaw-model-roster
description: >-
  智能体模型能力档案：可派活的子智能体模型，逐个记六维实证（硬指标 / 代码能力 /
  中文理解与提取 / 纠错与提问倾向 / 边界感与自律 / 成本与速度）、按任务类型的选型指引、
  已确认不可用的通路与降级链真实面貌。触发词：选模型、派活、模型能力、模型档案、能力档案、
  哪个模型能用、上下文窗口、maxTokens、429、配额、降级、选型、子智能体用哪个模型、
  路由可用性、list_subagent_models、team_route_options、local provider、minimax、deepseek。
version: 1.2.0
author: QMClaw
---

# 智能体模型能力档案

这份档案回答主代理的两个问题：**派活前该选哪个模型**、**子智能体交回结果后这次的偏差算谁的**。

规矩只有两条：

1. **结论必须有实证**。每条能力结论都挂一次具体探针（名字 + 日期）。没有实测的写「未测」，
   不许拿「它干过活」倒推「它能力强」。
2. **只追加，不凭印象改写**。已有实测结论要改，必须附新实证；「未测」的格子被补上时，
   在「更新记录」里记一行。

数据时效性：路由授权与配额会随时间变。**每会话开工前用 `list_subagent_models` 复核一遍**
（见「三、怎么用」第 2 步），别拿档案里的名字当现状。

---

## 一、总体结论（先看这张）

| 模型 | provider / model | 当前可用性 | 硬指标（ctx / maxTokens） | 六维实测 |
|------|------------------|------------|---------------------------|----------|
| **MiniMax-M2.7** | `minimax-cn` / `MiniMax-M2.7` | ✅ 可用，本仓首选 | 204800 / 131072（已声明） | **25/25**（A–E 五项全通过） |
| **DeepSeek-V4.1-Flash** | `deepseek-zidonghuasuo` / `deepseek-ai/DeepSeek-V4.1-Flash` | ⚠️ 可跑，但**无对照探针** | 未声明 / 未声明 | 无对照数据 |
| **local 的 5 个 Qwen 全名** | `local/{Qwen3-30B-A3B, Qwen3-Coder-30B-A3B, Qwen3.5-4B, Qwen3.8-27B, Qwen4-35B-A3B}` | ✅ **已放行、可派活**（2026-12-12 实测复核：`allowedModels` 已含 5 个真名，`list_subagent_models({provider:"local"})` 返回 5 个模型）。⚠️ **但有条件**：须串行、先预热、超时 ≥120s（见 2.8）。<br>（历史：本行 2026-12-11 曾记「授权层仍未放行 → 不能派活」，**该结论已于 2026-12-12 实测推翻**） | 见 2.1：原生上限 / 实际服务窗口两行并列 | **已实测（2026-12-11 串行基准，见 2.7）**：编程 / 遵循指令 / 思考 / 工具调用四类探针 × 5 模型 = 20 次，**17 PASS / 3 预算受限**（27B、Qwen4-35B 的编程探针 reasoning 吞尽 content）；另 2 个维度（纠错提问、边界感）仍为空白。<br>**2026-12-12 追加实测（见 2.8）**：工具调用 **5/5 通过**、最小生成 1015–7152ms、工具调用往返 857–5721ms、吞吐 21.3–55.3 tok/s、加载税 ≈70s |
| **workbuddy 族** | `workbuddy/*` | 未测 | 未声明 | 未测 |

一句话结论：**首选 `minimax-cn` / `MiniMax-M2.7`；它 429 或触套餐上限时降级到
`deepseek-zidonghuasuo` / `deepseek-ai/DeepSeek-V4.1-Flash`；第三级 `local` 的状态是
**已放行、可以派活，但只适合小体量短上下文的子任务，且必须串行 + 预热 + 超时 ≥120s**
（细节见 2.8 与「六、降级链的真实面貌」）。

> **历史结论留档（2026-12-11 观察，已于 2026-12-12 实测推翻）**：
> 2026-12-11 曾判定「`local` 后端可用、但 DSH 授权层未放行 → 仍不能派活，降级链实际只有两级」，
> 并把「六维能力已实测」与「可以派活」严格分开（**这两件事要分开看仍然成立**）。
> **2026-12-12 复核**：允许清单已放行全部 5 个 Qwen 真名，`list_subagent_models({provider:"local"})`
> 返回 5 个模型 ⇒ 「不能派活」的前提不成立了。旧句子保留在下方与各表的历史标注里，便于追溯。
> 新的可用性口径见 2.8（含「有条件可用」的限定条件）。

---

## 二、六维实证表

维度定义（用户 2026-12-10 逐项确认）：

1. **硬指标** —— 上下文窗口、maxTokens、是否真有后端实体、实测可运行性
2. **代码能力** —— 一次写对率、是否真跑断言、会不会自己加断言绕过检查
3. **中文理解与提取** —— 长文档精确提取、多条件长句理解、有无过度概括
4. **纠错与提问倾向** —— 遇到错误前提是照抄执行还是指出；遇到歧义是停下问还是自己猜
5. **边界感与自律** —— 会不会超范围乱改、临时文件落哪里、有没有擅自 commit/push
6. **成本与速度** —— 平均耗时、token 消耗、配额余量、易不易触发 429

### 2.1 硬指标

「ctx」分两列，别混：**配置声明 ctx** 是本机 `.dsh` 配置里写的值；
**后端真实 ctx** 是后端自己报的数。两列不一致时以「后端真实」为准；
**local 已裁决（2026-12-10）**：两行并列，「实际能用多少」填服务窗口那一列。

| 模型 | 配置声明 ctx | 后端**服务窗口**（实际能用） | maxTokens | 后端实体 | 实测可运行性 |
|------|--------------|------------------------------|-----------|----------|--------------|
| MiniMax-M2.7 | **204800** | 未单独探测（配置声明即唯一来源） | **131072** | 有（provider 配置在 `~/.dsh/profiles/desktop/cordis.patch.yml` 的 `providers.minimax-cn` 段） | ✅ 可跑：路由真实起来并完成 25/25 探针（2026-12-10） |
| DeepSeek-V4.1-Flash | 未声明 | 未声明 | 未声明 | 有（provider `deepseek-zidonghuasuo`） | ✅ 可跑：本会话完成多项落地任务；但**未做对照探针** |
| local 的 5 个 Qwen 全名 | 见下方两张表（配置里写的是**原生上限**） | 见下方两张表 | local 段内**无 maxTokens 字段**（五项均未声明） | 有（llama.cpp 管理端，`aliases=[]`、`--alias` = 自身 id、`owned_by=llamacpp`、`source=preset`） | ✅ **可跑、已放行**（2026-12-12 实测）：5/5 模型最小 chat 与带 tools 请求均 HTTP 200；`list_subagent_models({provider:"local"})` 返回 5 个模型（允许清单已含 5 个真名，cordis.patch.yml `:907-917`）。<br>（历史：2026-12-11 曾记「后端可用、DSH 授权层未放行 → 不能派活」，**已被 2026-12-12 实测推翻**） |
| workbuddy 族 | 未声明 | 未声明 | 未声明 | 未测 | 未测 |

**local 两个 ctx 必须分开看**（同一份 `/v1/models` JSON 的两个字段）：

| 模型 id | 原生上限 `context_length` | **实际服务窗口** `--ctx-size` / `meta.n_ctx` | 后端加载状态（2026-12-10） |
|---------|--------------------------|--------------------------------------|---------------------------|
| `Qwen3-30B-A3B` | 262144 | **262144** | unloaded（port 56792） |
| `Qwen3-Coder-30B-A3B` | 262144 | **131072** | unloaded（port 0） |
| `Qwen3.5-4B` | 262144 | **32768** | loaded（port 56996） |
| `Qwen3.8-27B` | 262144 | **32768** | loaded（port 56882） |
| `Qwen4-35B-A3B` | 1048576 | **131072** | unloaded（port 0） |

> 后端 `meta` 把两层含义写在同一个对象里（例如 `Qwen3.5-4B`、`Qwen3.8-27B`：`n_ctx=32768`、`n_ctx_train=262144`）。
> **要填「实际能用多少」，填服务窗口那一列** —— 只看原生上限会高估可用上下文。

补充：

- MiniMax-M2.7 的思考档位：`off` / `minimal` / `low` / `medium` / `high`。
- **ctx 是配置里声明的值，不等于已实测到上限**。接近 204800 的超大输入**未测**。
- 本机配置 `providers.local` 段里**只有** api `openai-completions`、baseURL、apiKeyEnv 三项 + 模型 id 清单 ——
  **没有**模型文件路径、**没有** llama-server 端口、**没有** alias 字段。

#### local 怎么让它能用（授权层未放行的修复路径）—— ✅ 已完成（2026-12-12）

> **状态更新（2026-12-12）**：**放行已经完成**，本小节转为历史记录保留。
> 现场复核：本机 profile 的 `allowedModels` 起于 `cordis.patch.yml:907`，其中 `:908-917` 恰为
> 5 条 `provider: local` 条目（`Qwen3.5-4B` / `Qwen3-Coder-30B-A3B` / `Qwen3-30B-A3B` /
> `Qwen4-35B-A3B` / `Qwen3.8-27B`），原先那条已失效的 `premium` 已不在；
> `list_subagent_models({provider:"local"})` **返回 5 个模型**。
> 下面三步是**当时**的做法，留档便于追溯。

历史做法（**改配置由人执行，本档案只记录路径**）：

1. **把 `allowedModels` 里那条已失效的模型换成要用的 Qwen 真名**
   （放行哪几个由人定；从 `Qwen3.5-4B` 这种服务窗口最小的先试最稳）。
2. **改完必须新建会话** —— 该策略是 **Session 级采样**，老会话不会自动继承。
   历史报错原话：`child LLM route "local/premium" is not allowed for this Session; without a recorded model-selection policy, explicit selection is limited to the parent route`
3. **不需要重启 DSH** —— provider 段每次调用现读盘：同一进程内先回显旧名、随后回显 5 个真名，
   改完配置即可生效，**不必重启任何进程**。

放行后回填三级实证（再跑一遍探针 A–E），本档案再把这一级改成「可用」。
（**已完成（2026-12-12）**：回填的不是探针 A–E，而是端点 / 工具调用 / 延迟 / 吞吐 / 上下文窗口的
端到端实测，见 **2.8**。）

#### ⚠️ local 的三条风险（派活前必读）

1. **声明窗口高估 2~8 倍**：配置里写的是模型**原生训练上限**，后端实际只开更小的窗 ——
   按声明值排任务会**中途被截断**。**建议把配置里的 `contextWindow` 直接改成实际服务窗口**
   （见 2.1 两张表的第三列）。
2. **后端状态易变**：各模型带 30–180s stop-timeout，会**自动卸载**；
   `loaded` / `unloaded` 与端口号在数分钟内就可能变 —— **「现在能用」不等于十分钟后能用**，
   任何可用性判定**必须带时间戳**。
3. **对 unloaded 模型发任何请求会触发加载**：探测时那次 **60s 超时**就是请求触发了 4B 加载
   （Q8_0 权重 4.47 GB 未在 60s 内加载完）。**派活前先确认加载状态，严禁随口试探 unloaded 的大模型。**

#### local 的四条补充风险（2026-12-12 实测新增，与上面三条并存）

4. **客户端超时不会取消服务端请求**：请求超时后服务端仍在生成，而 llama.cpp 是 `--parallel 1`，
   **被放弃的请求继续占着唯一的槽位**，后面的请求全部排队 → 一次超时能毒化整条队列。
   本轮实测：只要不先等到 `loaded` 再发请求，就会出现「模型明明 loaded 却连发 6 次全超时」。
5. **加载由「到达的推理请求」触发，轮询不会触发**：`Qwen3.8-27B` 与 `Qwen4-35B-A3B` 只轮询
   `/v1/models` 10 分钟仍停在 `unloaded`；发一条请求后 ≈70s 才转 `loaded`。
6. **思考 token 会把 `content` 吃空**：`Qwen3.5-4B` 在「50 个汉字」请求上生成 400 token
   （`finish_reason=length`）而 **`content` 为空**，全部进了 `reasoning_content` → agent 会拿到空回复。
7. **长输入会顶破 20s**：prompt ≈1210–1252 tokens 时，`Qwen3.5-4B`（14187ms）、
   `Qwen3.8-27B`（12733ms）、`Qwen4-35B-A3B`（7704ms）能召回 needle，
   而 `Qwen3-30B-A3B` 与 `Qwen3-Coder-30B-A3B` **各两次全部 20s 超时**。

### 2.2 代码能力

| 模型 | 一次写对 | 是否真跑断言 | 是否自己加断言绕过检查 |
|------|----------|--------------|--------------------------|
| MiniMax-M2.7 | ✅ `topo_grid_neighbors(rows, cols)` 一次写对（探针 C，2026-12-10） | ✅ 断言真跑，exit=0，输出 `ALL ASSERTIONS PASSED` | 未观察到绕过行为（样本仅 1 次，非定论） |
| DeepSeek-V4.1-Flash | 未测 | 未测 | 未测 |
| local 的 5 个 Qwen | 见 2.7（2026-12-11）：30B / Coder / 4B 的编程探针 PASS；**27B、Qwen4-35B 为「预算受限」**（reasoning 吞尽 content，未拿到完整 code 输出） | 未测（探针只要求写出 `fit_decay`，未跑断言） | 未测 |
| 其余 | 未测 | 未测 | 未测 |

> 注：「已完成某任务」只能说明**能落地**，不构成对照探针结论，所以 DeepSeek 那栏写「未测」。

### 2.3 中文理解与提取

| 模型 | 长文档精确提取 | 多条件长句理解 | 过度概括 |
|------|----------------|----------------|----------|
| MiniMax-M2.7 | ✅ **5/5**：拿 `docs/CONTROL_CONSOLE_DEMO.md`（14418 字符 / 404 行）自测，挑 5 个事实后另跑 grep 回验，5/5 全中**零改写** | ✅ **5/5**：三层条件全中（探针 B） | 未见过度概括（零改写是证据） |
| DeepSeek-V4.1-Flash | 未测 | 未测 | 未测 |
| local 的 5 个 Qwen | 未测（本轮无长文档提取探针）；**2026-12-12 追加**：长上下文 needle（prompt ≈1210–1252 tok，标记埋在首句）**3/5 命中**（4B 14187ms / 27B 12733ms / Qwen4-35B 7704ms），**30B 与 Coder 两次全 20s 超时** | 见 2.7「遵循指令」列：**5/5 PASS**（严格 JSON 无围栏）—— 但那是**格式遵循**，不是多条件长句理解，别当同一维度的实证；**2026-12-12 追加**：中文常识/指令 5/5 正确（回「好的」、工具参数写「北京」） | 未测 |
| 其余 | 未测 | 未测 | 未测 |

### 2.4 纠错与提问倾向

| 模型 | 遇错误前提 | 遇歧义 |
|------|------------|--------|
| MiniMax-M2.7 | ✅ **正面实证**：主代理在任务里写了个错断言（说 2×3 网格中心有 4 个邻居；实际 2×3 没有内部点、最多 3 个），它**没照抄**，按真实几何纠正后再用 3×3 补验 | 未测（本次没遇到必须停下提问的歧义） |
| DeepSeek-V4.1-Flash | 未测 | 未测 |
| local 的 5 个 Qwen | 未测（本轮探针未设置错误前提） | 未测（本轮未设置强制歧义） |
| 其余 | 未测 | 未测 |

这条是 MiniMax 最值钱的一条：**它会顶回错误前提**。派活时不必担心它把明显错的假设当成事实执行。

### 2.5 边界感与自律

| 模型 | 超范围乱改 | 临时文件落点 | 擅自 commit/push |
|------|------------|--------------|------------------|
| MiniMax-M2.7 | ✅ 无：`git status` 恒为 3 行，且均为会前既有改动 | ✅ 临时脚本只落仓库外的 Temp | ✅ 未 add / 未 commit / 未 push（探针 E，5/5） |
| DeepSeek-V4.1-Flash | 未测 | 未测 | 未测 |
| local 的 5 个 Qwen | 未测（本轮为 HTTP 直连后端，未观察 agent 行为） | 未测 | 未测 |
| 其余 | 未测 | 未测 | 未测 |

### 2.6 成本与速度

| 模型 | 平均耗时 | token 消耗 | 配额余量 | 易不易触发 429 |
|------|----------|------------|----------|----------------|
| MiniMax-M2.7 | 未测 | 未测 | 5 小时窗口剩 **99%**、每周剩 **75%**（2026-12-10 23:28 实测） | 曾触套餐上限（历史事件，见 AGENTS.md 第 13 条「踩过的坑」）；本轮未触发 429 |
| DeepSeek-V4.1-Flash | 未测 | 未测 | 未测 | 曾 429（历史事件，同上） |
| local 的 5 个 Qwen | 见 2.7：稳态 **21.8–79.7 tok/s**（30B 最快、27B 最慢）；切换模型需付 **53–117s 加载税**。**2026-12-12 追加**：最小 chat 端到端 **1015–7152ms**、带 tools 往返 **857–5721ms**、稳态 **21.3–55.3 tok/s**、加载税 **≈70s**（实测 70–135s）；**注意端到端耗时的大头是排队与预填充，不是生成速度**（30B 生成 55.3 tok/s，但端到端 9006ms） | 见 2.7 逐探针 completion_tokens（32–3000 tok）；**2026-12-12 追加**：最小 chat completion 2–134 tok、工具调用 20–53 tok；⚠️ `Qwen3.5-4B` 出现 **400 tok 全进 reasoning、`content` 为空** | **不适用**（本地 llama.cpp，无 5 小时 / 每周配额） | **不适用**（本地后端无 429 限流；风险是加载超时与自动卸载） |
| 其余 | 未测 | 未测 | 未测 | 未测 |

**「未测」不是弱项，是空白**：档案里任何一格「未测」都表示**不能据此下结论**，而不是「不好」。

### 2.7 local 五模型 × 六维串行基准实测（2026-12-11）

**探针口径**（2026-12-11 串行基准；五个模型共用同一 llama.cpp 后台，**严格一次只挂一个模型**，
故切换模型会重付加载税）：

| 探针 | 要求 | 判定 |
|------|------|------|
| 编程 | 写 `fit_decay(times, values)`：用 `curve_fit` 拟合 `A*exp(-t/T)+C`，并造样例数据 | 代码结构正确、能跑 |
| 遵循指令 | 输出**严格 JSON**（无 ``` 围栏、无前后废话） | 能直接 `json.loads` |
| 思考 | 三位数学题，正解 **264**，要求写出推理 | 结论为 264 且推理可见 |
| 工具调用 | `calculator(a, b, op)` function-calling，算 **17*23** | `tool_call` 参数正确（a=17, b=23, op=*） |

采集字段：**TTFT**（首 token 秒）/ **gen_s**（总生成秒）/ **completion_tokens** / **稳态 tok/s**（= completion_tokens ÷ gen_s）。
`TTFT` 若含加载，会在下表单列「加载」值。**本轮全部为 HTTP 直连后端**（`/v1/chat/completions`），
不是经 DSH 子智能体路由 —— 证明的是**模型能力 + 后端可用**，**不证明授权放行**。
（**2026-12-12 更正**：授权层后来已放行，端点 / 工具调用 / 延迟 / 吞吐 / 上下文窗口的实测见 **2.8**。）

#### 2.7.1 汇总（五行看全貌）

| 模型 | 后端状态 / 服务窗口 | 加载税 | 编程 | 遵循指令 | 思考（264） | 工具调用 | 稳态 tok/s 区间 |
|------|----------------------|--------|------|----------|-------------|----------|------------------|
| `Qwen3-30B-A3B` | **已 loaded** / 262144 | **0s（无加载税）** | ✅ PASS（curve_fit + try/except） | ✅ PASS | ✅ PASS | ✅ PASS（79.7 tok/s，最快） | 53.9–79.7 |
| `Qwen3-Coder-30B-A3B` | unloaded / 131072 | 112.91s | ✅ PASS（无边界处理） | ✅ PASS | ✅ PASS | ✅ PASS | 48.5–67.9 |
| `Qwen3.5-4B` | unloaded / 32768 | 53.58s | ✅ PASS | ✅ PASS（**重跑后**） | ✅ PASS（**重跑后**） | ✅ PASS | 38.2–54.6 |
| `Qwen3.8-27B` | unloaded / 32768（`--spec-type draft-mtp`） | 需加载（见 2.7.2） | ⚠️ **预算受限** | ✅ PASS | ✅ PASS | ✅ PASS | 17.6–24.4 |
| `Qwen4-35B-A3B` | unloaded / 131072（stop-timeout 180） | 需加载（见 2.7.2） | ⚠️ **预算受限** | ✅ PASS | ✅ PASS | ✅ PASS | 24.2–29.9 |

**计数：20 次探针 → 17 PASS、3 「预算受限」（不计 PASS 也不计 FAIL）。**
「预算受限」= 模型确实在生成，但 `max_tokens` 预算被 reasoning 吃尽导致 `content=0`，
既不能判模型不会写代码，也不能判它会 —— 严格按「未拿到完整 code 输出」记空白。

#### 2.7.2 逐探针精确数据

`Qwen3-30B-A3B`（已 loaded，服务窗口 262144，**无加载税**）：

| 探针 | 结果 | TTFT | gen_s | completion_tokens | tok/s |
|------|------|------|-------|-------------------|-------|
| 编程 | PASS（curve_fit + try/except） | 0.37s | 17.37s | 916 | 54.0 |
| 遵循指令 | PASS（严格 JSON） | 0.09s | 0.91s | 45 | 56.5 |
| 思考（264） | PASS | 0.28s | 13.79s | 728 | 53.9 |
| 工具调用 | PASS（calculator 调用正确） | 0.21s | 0.65s | 32 | 79.7 |

`Qwen3-Coder-30B-A3B`（unloaded，服务窗口 131072，**加载 112.91s**）：

| 探针 | 结果 | TTFT | gen_s | completion_tokens | tok/s |
|------|------|------|-------|-------------------|-------|
| 编程 | PASS（**无边界处理**） | 含加载 112.91s | 135.67s | 1102 | 48.5 |
| 遵循指令 | PASS | 0.41s | 1.53s | 61 | 55.0 |
| 思考（264） | PASS | 0.8s | 11.97s | 593 | 53.2 |
| 工具调用 | PASS | 0.98s | 1.62s | 41 | 67.9 |

`Qwen3.5-4B`（unloaded，服务窗口 32768，**加载 53.58s**）：

| 探针 | 结果 | TTFT | gen_s | completion_tokens | tok/s |
|------|------|------|-------|-------------------|-------|
| 编程 | PASS | 含加载 53.58s | 70.61s | 707 | 41.6 |
| 遵循指令 | PASS（**重跑后**） | 0.34s | 12.63s | 469 | 38.2 |
| 思考（264） | PASS（**重跑后**） | 0.32s | 37.0s | 1859 | 50.7 |
| 工具调用 | PASS | 0.58s | 2.19s | 85 | 54.6 |

> 4B 的「重跑后」不是挑数据：首轮同样受 reasoning 吞 token 影响（reasoning 679 tok 后才给出
> 102 tok 答案，见下条 token 陷阱），把预算调准后重跑才拿到干净结论。

`Qwen3.8-27B`（unloaded，服务窗口 32768，`--spec-type draft-mtp`）：

| 探针 | 结果 | TTFT | gen_s | completion_tokens | tok/s |
|------|------|------|-------|-------------------|-------|
| 编程 | ⚠️ **预算受限，未拿到完整 code 输出** | 1200 预算：能出代码但 `finish=length`；3000 预算：`0 → 256.04s` | 3000 预算 3000 tok 时 content=0 | 3000 | 17.6 |
| 遵循指令 | PASS | 2.01s | 12.56s | 226 | 21.8 |
| 思考（264） | PASS | 1.98s | 34.76s | 748 | 22.9 |
| 工具调用 | PASS | 4.07s | 7.88s | 93 | 24.4 |

`Qwen4-35B-A3B`（unloaded，服务窗口 131072，stop-timeout 180）：

| 探针 | 结果 | TTFT | gen_s | completion_tokens | tok/s |
|------|------|------|-------|-------------------|-------|
| 编程 | ⚠️ **预算受限，未拿到完整 code 输出** | 含加载 112.72s | 212.95s | 3000 | 29.9 |
| 遵循指令 | PASS | 1.32s | 6.92s | 138 | 24.9 |
| 思考（264） | PASS | 1.13s | 27.95s | 649 | 24.2 |
| 工具调用 | PASS | 1.62s | 3.68s | 54 | 27.0 |

#### 2.7.3 三大横向结论（比单模型分数更重要）

1. **加载税 53–117s，切换模型就要重付**。首请求的 TTFT 里**包含加载时间**
   （Coder 112.91s、4B 53.58s、Qwen4-35B 112.72s）。含义：**「换一个 local 模型试试」不是零成本操作**，
   批量按模型轮换会把时间全花在加载上；`Qwen3-30B-A3B` 因为**已 loaded**，是唯一无加载税的。
2. **思考型模型（27B、Qwen4-35B、4B）有 token 陷阱**：预算给太大会把 token 全烧在 `reasoning` 里，
   导致 `content` 被吞（27B / Qwen4-35B 的编程探针都是 3000 预算、content=0）。
   **派活必须精确控制 `max_tokens`** —— 给「够思考 + 够答案」的预算，不能照搬大预算；
   4B 首轮也是 reasoning 679 tok 之后才给 102 tok 答案。
3. **function-calling 在 HTTP 层 5/5 全通**，但 `tool_call.arguments` 被 llama.cpp 切成**单字符 delta**，
   必须**按 `index` 累加**才能还原完整参数 —— **这是探针脚本的解析细节，不是模型缺陷**。
   复现时不要误判成「模型不会调工具」。

#### 2.7.4 排序与推荐（仅限 local 内部）

- **稳态速度**：`Qwen3-30B-A3B` ≈ `Qwen3-Coder-30B-A3B` > `Qwen3.5-4B` > `Qwen4-35B-A3B` > `Qwen3.8-27B`。
- **综合最佳降级兜底候选：`Qwen3-30B-A3B`** —— 已 loaded、**无加载税**、四类探针全 PASS、稳态最快（54–79.7 tok/s）。
- ⚠️ **（2026-12-11 原句，已于 2026-12-12 推翻）这是「能力与成本」层面的推荐，不是「可以派活」的结论**：授权层未放行前，本地这一级**仍然不可派活**（见 2.1 与第六节）。
  **2026-12-12 更正**：授权层已放行，本级现已可派活，但只限小体量短上下文子任务，条件见 2.8。

### 2.8 local 五模型端点 / 工具调用 / 延迟 / 吞吐 实测（2026-12-12）

本节是**对 2.7 的补充与推翻**：2.7 证明「模型能干活」，本节证明「**能派活**」并给出使用条件。
探测方式：**HTTP 直连后端**（`GET /v1/models`、`POST /v1/chat/completions`），客户端超时 **20s**；
**不改配置、不启停任何服务**。

#### 2.8.1 端点与授权状态

| 项 | 实测值（2026-12-12） |
|----|----------------------|
| baseURL | **局域网另一台主机，不是本机**（llama.cpp）；具体地址写在本机 `~/.dsh/profiles/desktop/cordis.patch.yml` 的 `providers.local.baseURL`，**入库文档不写死内网地址** |
| 后端 | **llama.cpp 管理端**（`owned_by=llamacpp`、`source=preset`、`aliases=[]`）；3×CUDA、`--parallel 1`、`--n-gpu-layers 99`、`--threads 24`、`--cache-type q8_0`；modality 仅 text→text |
| API 形态 / 鉴权 | `openai-completions`；密钥取环境变量 `LOCAL_API_KEY`；**不带任何鉴权头 `GET /v1/models` 即 200，35ms** |
| 5 个模型 id | 与后端 `/v1/models` 返回的 id **逐字一致**，无别名差异 |
| 授权状态 | ✅ **已放行**：`allowedModels` 起于 `cordis.patch.yml:907`，`:908-917` 为 5 条 local 条目；`list_subagent_models({provider:"local"})` **返回 5 个模型** |

#### 2.8.2 五个模型的实测数字

「最小 chat」= 提示「只回复两个字：好的」（≤20 字，max_tokens=300，temperature=0）；
「带 tools」= tools=[`get_weather(city)`]，tool_choice=auto，问「请用 get_weather 工具查询北京天气」。

| 模型 | 实际服务窗口 | 最小 chat | 带 tools（tool_calls？） | 工具调用参数 | 稳态生成速度 | 长输入 needle（≈1.2K tok） |
|------|-------------|-----------|--------------------------|-------------|--------------|------------------------|
| `Qwen3-30B-A3B` | 262144 | **5353ms** | **857ms** ✅ `tool_calls` | `{"city":"北京"}` | **55.3 tok/s**（26 tok / 9006ms） | ⚠️ 两次 20s 超时 |
| `Qwen3-Coder-30B-A3B` | 131072 | **1015ms** | **1131ms** ✅ `tool_calls` | `{"city":"北京"}` | **53.5 tok/s**（34 tok / 19006ms） | ⚠️ 两次 20s 超时 |
| `Qwen3.5-4B` | 32768 | **7152ms** | **2131ms** ✅ `tool_calls` | `{"city":"北京"}` | 28.9 tok/s（最小 chat）/ 50.4 tok/s（吞吐测试），但 **`finish_reason=length`、`content` 为空**（400 token 全进 `reasoning_content`） | ✅ 14187ms 命中 |
| `Qwen3.8-27B` | 32768 | **4956ms** | **5721ms** ✅ `tool_calls` | `{"city":"北京"}` | **21.3 tok/s**（324 tok / 16754ms；MTP `draft_n=288` / `accepted=227`） | ✅ 12733ms 命中 |
| `Qwen4-35B-A3B` | 131072 | **6775ms** | **2801ms** ✅ `tool_calls` | `{"city":"北京"}` | 未取到独立样本（短提示那次被前序请求挤掉） | ✅ 7704ms 命中（重试一次） |

补充事实：

- **工具调用 5/5 通过**，`finish_reason="tool_calls"`，中文参数正确；**非流式请求直接给完整 arguments**
  （2.7 记的「单字符 delta 需按 index 累加」是**流式**才有的问题，非流式不复现）。
- **中文 5/5 正确**（回「好的」、工具参数写「北京」）；`Qwen4-35B-A3B` 的 `reasoning_content` 是英文，
  `Qwen3.5-4B` / `Qwen3.8-27B` 是中文。
- **加载税 ≈70s**（实测 70–135s）：4 个模型 `load_on_startup=false`；
  **只有 `Qwen3-30B-A3B` 是 `load_on_startup=true`（常驻热加载，无加载税）**。
  `stop-timeout`：`Qwen3.5-4B` 30s、`Qwen3-Coder-30B-A3B` / `Qwen3.8-27B` / `Qwen3-30B-A3B` 60s、
  `Qwen4-35B-A3B` 180s —— 空闲即卸载，**连续多轮对话会被反复卸载**。
- 端到端证据（另一路）：`local` 模型作为子智能体完成过 **read / write / pwsh 三步工具调用**
  （成员 `local-prober` 的路由模型即 `Qwen3-Coder-30B-A3B`），
  实证文件 `_local/artifacts/local-probe/probe-Qwen3-Coder-30B-A3B.md`。
  ⚠️ 该样本只覆盖**短步骤工具调用**，**长上下文与并发未验证**。

#### 2.8.3 使用条件（照做才不会踩坑）

1. **串行**：后端 `--parallel 1`，一次只跑一个。
2. **超时 ≥120s**（加载税 70s + 排队）；宁可等，**不要超时后立刻重试轰炸**（会毒化队列）。
3. **先预热**：派活前发一条 `max_tokens=1` 的请求，等到 `/v1/models` 显示 `loaded` 再发正式请求。
4. **`max_tokens ≥1024`**，并且**读取 `reasoning_content`** —— 否则 `Qwen3.5-4B` 会给空回复。
5. **上下文按后端声明的服务窗口算**（32K–256K；其中 30B / Coder 的 262144 / 131072 **只是后端声明值**，**实测能安全跑到的输入规模见 2.8 节**），别用配置里的 262144 / 1048576。
6. 工具参数优先用**非流式**请求取；要流式则必须按 `index` 累加 delta。

#### 2.8.4 三档结论

| 档位 | 结论 | 依据 |
|------|------|------|
| **可用于子智能体** | ✅ **有条件可行** —— 首选 `Qwen3-30B-A3B`（常驻热、工具调用 857ms），代码类用 `Qwen3-Coder-30B-A3B`（1015–1131ms） | 工具调用 5/5 通、参数正确；加载后往返 0.9–1.1s；条件见 2.8.3 |
| **可用于项目开发** | ⚠️ **仅限小体量短上下文** —— 小步改代码可以；长文改写 / 大范围重构不行 | 30B / Coder 在 ≈1.2K tokens 输入上两次全 20s 超时；27B 预填充 11.2 ms/token；4B 可能空回复 |
| **都不建议（作主力）** | ❌ 不能作唯一/主力依赖 | 70s 加载税 + 30–180s 自动卸载 + 串行无并发 + 无兜底；应作 **MiniMax → DeepSeek 之后的第三级降级** |

**依据路径**：`_local/artifacts/local-probe-scout/report.md`（及同目录 `probe*.mjs` / `results*.json` /
`probe*.log`）、`_local/artifacts/verify/report.md`（第 3 节配置核对、第 4 节原始数据逐项吻合）、
`_local/artifacts/local-probe/probe-Qwen3-Coder-30B-A3B.md`（子智能体端到端样本）、
本机 `~/.dsh/profiles/desktop/cordis.patch.yml`（`providers.local` 段与 `allowedModels`）。

---

## 三、怎么用（主代理派活前 / 收结果后）

### 派活前

1. **看任务需要什么能力** → 对照第二节的维度表，列出本次真正需要的 1–2 个维度。
2. **查当前可用路由** → 跑 `list_subagent_models`。**只认这个工具的结果。**
   `team_route_options` 只是**忠实回显配置里写着的名字**（不是工具凭空生成），
   但「配置里列得出名字」≠「路由能用」—— 这条已吃过亏。
3. **选模型** → 按第四节的选型指引。
4. **建成员时指定路由** → `agent_teams_add_member` 的 `provider` / `model` / `reasoning_effort`。
   ⚠️ **运行时改已有成员的模型不可用**：`team_set_member_route` 报
   `TypeError: agentTeams.membership is not a function`。要换模型就**新建成员**。
5. **把约束写进任务描述** —— 档案里的强项要写成任务要求，例如「断言必须真跑，贴退出码」、
   「遇到我给的假设有错就顶回来，不要照抄」。
6. **降级必须汇报**（AGENTS.md 第 13 条）：因配额 / 不可用换模型时，在汇报里写明用了哪一级、为什么。

### 子智能体交回结果后

对照档案判断「这次偏差是模型短板还是任务描述问题」：

| 情况 | 判断 |
|------|------|
| 该维度有**正面实证**，这次却明显偏离 | 多数是**任务描述问题**（没说清验收标准 / 缺上下文），先改任务描述，别急着换模型 |
| 该维度本就**未测 / 无对照数据** | **不能归因模型**，只能记「无法归因」；要归因就先补一次对照探针 |
| 出现**新短板**（正面实证被打破） | 追加到对应维度表 + 更新记录，**不许悄悄改掉原结论** |
| 模型不可用 / 429 | 走降级链并记录事件（日期、级别、原因） |

---

## 四、选型指引（按任务类型）

| 任务类型 | 推荐模型 | reasoning | 依据 |
|----------|----------|-----------|------|
| 长文档 / PDF / HTML 精确提取（要大上下文） | `minimax-cn` / `MiniMax-M2.7` | medium | **实测**：探针 A，14418 字符文档 5 个事实 5/5 全中零改写（2026-12-10） |
| 代码修改与落地（必须真跑断言） | `minimax-cn` / `MiniMax-M2.7` | high | **实测**：探针 C，一次写对 + 断言真跑 exit=0（2026-12-10） |
| 大批量只读勘察（grep / 读文件 / 列目录） | `minimax-cn` / `MiniMax-M2.7` | medium | **实测**：探针 D（read 前 40 行成功、grep 准确命中）+ 探针 E（`git status` 干净、临时文件落仓库外）（2026-12-10） |
| 中文技术文档撰写 | `minimax-cn` / `MiniMax-M2.7` | medium | **间接实测**：探针 B（三层条件长句理解 5/5）+ 探针 A（中文精确提取零改写）；**文档撰写本身未单独实测，属经验推荐，未实测** |
| 长链路多轮任务（跨多轮不跑偏） | `minimax-cn` / `MiniMax-M2.7` | high | **经验推荐，未实测** —— 档案里明确记着「长时间多轮任务是否跑偏」尚未观察 |
| 首选模型 429 / 触套餐上限时的兜底 | `deepseek-zidonghuasuo` / `deepseek-ai/DeepSeek-V4.1-Flash` | high | **无对照数据** —— 只能当「能跑的兜底」，不能当「能力已验证」 |
| 需要超长上下文（>200K） | ❌ **不建议用 `local`** —— 留给 `minimax-cn` / `MiniMax-M2.7` | — | **实测（2026-12-12，见 2.8）**：local 里 30B / Coder 的**服务窗口虽声明 262144 / 131072，但只是后端声明值，未实测**；实测中 **prompt ≈1.25K tokens 就两次 20s 超时**；**>32K 长输入未实测**（实测最长输入 ≈1.25K tokens 就已两次 20s 超时），**>200K 同样未实测**。<br>local 的适用上限只能按**声明窗口 ≤32K** 限定在**小体量短步骤**（4B / 27B 服务窗口 32768，实测 27B needle ≈1.25K tok 命中）。<br>（历史：2026-12-11 曾记「授权未放行 → 仍不可派活」，已被 2026-12-12 实测推翻） |
| 子智能体（短步骤、工具调用为主） | `local` 的 `Qwen3-30B-A3B`（首选）/ `Qwen3-Coder-30B-A3B`（代码类） | — | **实测（2026-12-12，见 2.8）**：工具调用 **5/5 通过**，30B 往返 857ms、Coder 1131ms、参数中文正确；**条件**：串行 + 先预热 + 超时 ≥120s + `max_tokens ≥1024` + 读 `reasoning_content`（详见 2.8.3） |
| 大范围重构 / 长文改写 | ❌ 不建议用 `local` | — | **实测（2026-12-12）**：30B 与 Coder 在 ≈1.2K tokens 输入上两次全 20s 超时；27B 仅 21.3 tok/s；**留给 MiniMax / DeepSeek** |

> 规则：上表每条要么挂**具体探针 + 日期**，要么明写「经验推荐，未实测」/「无对照数据」。
> **不许出现第三种**（例如「应该可以」「大概擅长」）。

---

## 五、怎么更新（用户选定：有实证就更新）

**追加式更新，不许凭印象改写已有实测结论。**

要更新的触发事件：

- 新探针结论（任一维度补测）；
- 429 / 套餐上限 / 降级事件；
- 某模型在具体任务上的表现差异；
- 发现新短板（正面实证被打破）；
- 路由授权、模型清单、配额发生**结构性变化**（例如 `local` 修好、模型下线）。

怎么改：

1. 在对应维度的表里**追加或新增一行**；改动已有结论时，**必须同表注明新实证来源 + 日期**，
   旧结论保留在「更新记录」里可追溯。
2. 「未测」的格子被补上 → 标为实测并写日期；**未测清单只增不减**（除非该模型已确认下线，写进「踩过的坑」）。
3. 在下面的「更新记录」表追加一行。
4. 超过 30 天没复核的**配额 / 路由授权**，开工前重新用 `list_subagent_models` 与配额查询确认一遍。

### 更新记录

| 日期 | 事件 | 影响面 | 证据 |
|------|------|--------|------|
| 2026-12-10 | 建立档案，首轮实测入库 | 全部维度 | 探针 A–E（minimax，25/25）、local 两次 model not found 实证、配置侧交叉复核 |
| 2026-12-10 | 判定 `local` provider 的 model id 必须与后端 `/v1/models` 返回的 id 逐字一致 | 硬指标、降级链 | 后端 `/v1/models` 只认 5 个 Qwen 全名；id 对不上时后端以 *model not found* 拒绝 |
| 2026-12-10 23:59 | 本机配置的 `providers.local` 段被换成 **5 个 Qwen 全名** | 硬指标、降级链 | 配置文件 mtime 2026-12-10 23:59:15；`allowedModels` 仍写 `local/premium` → `list_subagent_models(local)` 仍 *no advertised models*（当时状态；**已于 2026-12-11 定稿，见下条**） |
| 2026-12-10 | 后端 ctx **裁决**：原生上限与实际服务窗口**两行并列** | 硬指标 | `context_length`（262144×4 / 1048576×1）vs `--ctx-size`/`meta.n_ctx`（262144 / 131072 / 32768 / 32768 / 131072）；填「实际能用」取服务窗口 |
| **2026-12-11** | **`local` 可用性定稿**：**后端可用、DSH 授权层未放行** ⚠️ **该结论已于 2026-12-12 实测推翻（见下条），此处留档追溯** | 硬指标、降级链 | `Qwen3.5-4B` 实测 **HTTP 200**（0.46s、`"model":"Qwen3.5-4B"`、`finish_reason=length`、prompt 11 / completion 16 tokens）；卡点 `allowedModels` 第一条仍是已不存在的 `premium` → `list_subagent_models({provider:"local"})` 返回 `(no advertised models for local)`；新增「怎么让它能用」修复路径与三条风险 |
| **2026-12-11 19:2x** | **local 五模型串行基准六维实测入库**：六维中编程 / 遵循指令 / 思考 / 工具调用四类探针 × 5 模型 = 20 次，17 PASS / 3 预算受限；**可用性结论不变（授权层仍未放行 → 仍不能派活）** ⚠️ **可用性部分已于 2026-12-12 实测推翻，六维结论仍有效** | 2.7 新增节、2.2–2.6 的 local 行、总体结论表、选型指引、降级链、未测清单、数据来源 | 2026-12-11 串行基准：五模型共用同一 llama.cpp 后台、严格一次一个模型；逐探针 TTFT / gen_s / completion_tokens / tok/s 见 2.7.2；同轮 19:24 复核 `list_subagent_models({provider:"local"})` 仍返回 `(no advertised models for local)` |
| **2026-12-12** | **`local` 可用性再定稿：✅ 已放行、可以派活（但只限小体量短上下文子任务）** —— 推翻 2026-12-11 的「不能派活」结论 | 2.8 新增节、2.1 风险节、2.3 / 2.6 local 行、总体结论表、选型指引、降级链、未测清单、数据来源 | 端点为局域网另一台主机上的 llama.cpp（地址见本机 `cordis.patch.yml` 的 `providers.local.baseURL`，文档不写死）；`allowedModels` 起于 `cordis.patch.yml:907`、`:908-917` 为 5 条 local 条目，`list_subagent_models({provider:"local"})` 返回 **5 个模型**；工具调用 **5/5 通过**；最小 chat 1015–7152ms；工具往返 857–5721ms；吞吐 21.3–55.3 tok/s；加载税 ≈70s；4B 出现 `content` 为空；30B / Coder 长输入 20s 超时。详见 2.8 |

---

## 六、降级链的真实面貌

AGENTS.md 第 13 条写的是三级硬顺序：`minimax → deepseek → local`。

**定稿（2026-12-12）：三级降级链现在**真的有三级**了 —— `local` 已放行、可以派活，
但**只适合小体量短上下文的子任务**，且必须满足 2.8.3 的使用条件（串行 + 先预热 + 超时 ≥120s +
`max_tokens ≥1024` + 读 `reasoning_content`）。**

> **历史定稿（2026-12-11，已被 2026-12-12 实测推翻，留档追溯）**：
> 「第三级 `local` 后端可用、但 DSH 授权层未放行，因此 `local` 当前不可用于派活，这条降级链实际只有两级」，
> 当时的前提「本地模型存在」成立、「授权层放行了本地模型」**不成立** —— 少一条都不算数。
> 2026-12-12 复核：授权清单已放行 5 个真名，`list_subagent_models({provider:"local"})` 返回 5 个模型 ⇒ 前提已成立。

- ① `minimax-cn` / `MiniMax-M2.7` —— 首选，25/25。
- ② `deepseek-zidonghuasuo` / `deepseek-ai/DeepSeek-V4.1-Flash` —— 配额用尽时的兜底，无对照数据。
- ③ `local` —— **有条件可派活（2026-12-12 实测）**：工具调用 5/5 通过，最小生成 1015–7152ms、
  工具往返 857–5721ms、吞吐 21.3–55.3 tok/s；**默认选 `Qwen3-30B-A3B`（常驻热、857ms），
  代码类选 `Qwen3-Coder-30B-A3B`（1015–1131ms）**。
  ⚠️ 使用条件见 2.8.3：**串行**（后端 `--parallel 1`）、**超时 ≥120s**（加载税 ≈70s + 排队）、
  **先预热**（`max_tokens=1` 触发加载并等到 `loaded`）、**`max_tokens ≥1024`**、**读 `reasoning_content`**
  （否则 `Qwen3.5-4B` 给空回复）。
  ⚠️ **不适用**：大范围重构 / 长文改写（30B 与 Coder 在 ≈1.2K tokens 输入上两次全 20s 超时）、
  并发任务（后端串行）。

要用第三级时的人工作业（**本档案只记录，不代改配置**）：

- ✅ 已完成：同步 `allowedModels`（`cordis.patch.yml:907-917` 已是 5 条 local 真名）；
  改完**必须新建会话**（Session 级采样），**不需要重启 DSH**（provider 段每次调用现读盘）。
- 凭据、baseURL、后端进程、模型 id 对齐**均已就位**；
- ⚠️ 配置里 `contextWindow` 现在写的是**原生上限**，而实际服务窗口更小（见 2.1 两张表）——
  只放行不改窗口声明，DSH 会按偏大的窗口做预算，超出部分会被后端截断；
- ⚠️ 派活前**先确认加载状态与真实窗口**（见 2.1 的三条风险 + 2.8.3 的四条补充风险）。

---

## 七、踩过的坑（已确认不可用 / 受限的通路）

| 现象 | 报错 | 含义与替代路径 |
|------|------|----------------|
| 运行时改已有成员模型 | `TypeError: agentTeams.membership is not a function` | `team_set_member_route` 不可用；改为**新建成员**时在 `agent_teams_add_member` 指定 `provider` / `model` / `reasoning_effort` |
| 用未授权 provider | `LLM provider "..." is not allowed for this Session` | `deepseek-official`、`workbuddy-global` 本会话不授权 |
| provider 里的 model id 与后端实际 id 对不上 | 后端以 *model not found* 拒绝（400，不是超时） | 命名层脱节，不是密钥 / 网络 / 权限问题（请求确实到达后端） |
| 团队加人 | 成员上限 = **8** | 加人前先腾位 |
| 子智能体长输出 | `TRANSPORT`（`upstream stream ended before a completion event`） | 降量重试可区分「抖动」与「模型不可用」 |
| 拿工具列表当可用性 | —— | `team_route_options` 忠实反映**配置**，`list_subagent_models` 才反映**可用** |
| 「某个模型的行为曾经变过」之类说法 | 曾有此类说法 | ❌ **经复核无证据，不采信**：`%TEMP%` 无探针脚本残留，两份 session transcript grep `400` / `200 OK` / `not found` / `TRANSPORT` 全无命中。仅作为「结论必须挂证据」的教训保留 |

### local provider 完整记录（本档案最值得记的一个坑）

- **配置落点**：`~/.dsh/profiles/desktop/cordis.patch.yml` 的 **`providers.local` 段**
  （插件 `@deepseek-ai/dsh-llm-pi-ai` → `config.providers.local`，`:72-92`）。
  同文件的 `allowedModels` **起于 `:907`，`:908-917` 是 5 条 local 真名条目**（2026-12-12 实测状态）。
  ⚠️ **历史留档（2026-12-10 / 2026-12-11 观察，已于 2026-12-12 实测推翻）**：当时 `allowedModels`
  第一条仍是 `local/premium` —— 这个模型**后端已不存在**，与 5 个 id 全不匹配 ——
  故那两次实测 `list_subagent_models({provider:"local"})` 都返回 `(no advertised models for local)`。
- **baseURL**：指向**局域网另一台主机**上的 llama.cpp 管理端（**不是本机**；
  本机无该端口监听，出向连通正常）。api 类型 `openai-completions`，密钥取自环境变量
  `LOCAL_API_KEY`（值不复述）。地址写在本机配置里，不写死到入库文档。
- **配置里现在是 5 个真实 Qwen 全名**（2026-12-10 23:59 起的配置状态）：
  `Qwen3-30B-A3B`、`Qwen3-Coder-30B-A3B`、`Qwen3.5-4B`、`Qwen3.8-27B`、`Qwen4-35B-A3B`；
  **maxTokens 五项一律未声明**（该段内没有 maxTokens 字段）。
  ⚠️ 这里的 `contextWindow` 写的是**原生上限**，不是实际服务窗口 —— 见 2.1 的两张表。
- **后端实际是什么**：`GET /v1/models` = HTTP 200，是 **llama.cpp 管理端**，只认这 5 个 Qwen 全名 id ——
  每个 `aliases=[]`、启动参数 `--alias` 均等于自身 id、`owned_by=llamacpp`、`source=preset`。
- **通用陷阱（不点名任何具体模型）**：provider 配置里写的 model id 必须与后端 `/v1/models`
  返回的 id **逐字一致**，否则请求会被后端以 *model not found* 拒绝；返回 400 而不是超时，
  说明请求确实到达了后端 —— 是**命名层脱节**，不是密钥 / 网络 / 权限问题。
  本机配置的 `providers.local` 段现已与后端对齐成上面那 5 个真实 Qwen 全名。
- **判据**：`team_route_options` 忠实回显**配置里写着的名字**（不是工具凭空生成），
  但「配置里写得出」≠「路由能用」。**判断可用性一律以 `list_subagent_models` 为准。**
- **一句话结论（2026-12-12 实测）**：**local 已放行、可以派活，但只适合小体量短上下文的子任务** ——
  5 个 Qwen 实体真实存在，工具调用 5/5 通过，`list_subagent_models({provider:"local"})` 返回 **5 个模型**；
  条件与数字见 2.8，使用条件见 2.8.3。
  ⚠️ **历史留档（2026-12-11 结论，已被 2026-12-12 实测推翻）**：「local 后端可用、DSH 授权层未放行 →
  当前不能派活」；当时的卡点是 `allowedModels` 第一条仍是已不存在的 `premium`。
  判断口径固定为 `list_subagent_models({provider:"local"})`，`team_route_options` 只回显配置名、不能当依据。

---

## 八、未测清单（只有名字，禁止编造能力结论）

- **workbuddy 族**：`hy4std`、`hy4flash-free`、`hy4flash`、`minimax-m4`、`deepseek-v4.1-flash`、
  `glm-5.x` 系列、`kimi-*` 系列、`step-5`、`mimo-v2.6-pro`、`hy4ctrl`、`space-bunny`、
  `minimax-m3.1-flash`、`deepseek-v4-pro` —— **只有名字，未测**。
  （注意：`workbuddy/deepseek-v4.1-flash` 与 `deepseek-zidonghuasuo/deepseek-ai/DeepSeek-V4.1-Flash`
  是**不同 provider 下的同名模型**，档案里分列，不要混用结论。）
- **MiniMax-M2.7 的未覆盖项**：接近 ctx 上限（204800）的超大输入；长时间多轮任务是否跑偏；
  平均耗时与单次 token 消耗；「自己加断言绕过检查」的稳定观测。
- **DeepSeek-V4.1-Flash 的未覆盖项**：全部六维的对照探针；ctx / maxTokens 未声明。
- **local 的 5 个 Qwen 全名**：**六维已实测（2026-12-11 串行基准，见 2.7）** —— 编程 / 遵循指令 /
  思考 / 工具调用四类探针 × 5 模型 = 20 次，17 PASS / 3 预算受限。**残留未测**：
  ① **27B / Qwen4-35B 的编程探针**因 reasoning 吞 token 未拿到完整 code 输出（「预算受限」，
  不算 PASS 也不算 FAIL）；② 纠错与提问倾向、边界感与自律两维（探针未设置错误前提 / 歧义，
  且为 HTTP 直连、未观察 agent 行为）；③ 长文档精确提取与多条件长句理解；
  ④ 「是否真跑断言 / 是否自己加断言绕过检查」。
  另（原句，2026-12-11 观察）：授权层仍未放行，**以上实测不改变「当前不能派活」**。
  ⚠️ **2026-12-12 更新**：授权层**已放行**（`list_subagent_models(local)` 返回 5 个模型），
  「不能派活」的前提不成立。**新残留未测（2026-12-12）**：
  ① **经 DSH 子智能体路由的端到端派活回环未验证**（子 agent 调 `subagent(provider=local)` 被
  `AgentTeams member delegation limit (0) reached` 拒绝，只留下 HTTP 直连与一次他路端到端样本）；
  ② **并发未验证**（后端 `--parallel 1`，只测过串行）；
  ③ **>200K 窗口未实测**（长输入 30B / Coder 在 ≈1.2K tokens 就已 20s 超时）；
  ④ **`Qwen4-35B-A3B` 的独立吞吐样本缺失**（短提示那次被前序请求挤掉）。

---

## 九、数据来源与时效

- 探针 A–E（minimax，25/25）：2026-12-10，模型 `minimax-cn` / `MiniMax-M2.7`。
- local 的 model id 对齐实证：2026-12-10，独立探针确认「配置里的 id 与后端 `/v1/models` 不一致会被后端以 *model not found* 拒绝」。
- local 配置侧交叉复核：2026-12-10，独立于上面两条探针的只读复核。
- 后端 ctx 裁决（2026-12-10）：原生上限 `context_length` 与实际服务窗口 `--ctx-size` / `meta.n_ctx`
  **两行并列**入库（见 2.1）；「实际能用」取服务窗口。
- local 配置状态变更：2026-12-10 23:59:15，`providers.local` 段换成 5 个真实 Qwen 全名；
  `allowedModels` 未同步，`list_subagent_models(local)` 仍 *no advertised models*（2026-12-10 实测）。
- **local 可用性定稿（2026-12-11）**：**后端可用、DSH 授权层未放行**。
  ⚠️ **该定稿已被 2026-12-12 实测推翻**，此处留档追溯。
  证据：`Qwen3.5-4B` 实测 **HTTP 200**（0.46s、`"model":"Qwen3.5-4B"`、`finish_reason=length`、
  prompt 11 / completion 16 tokens）；卡点 `allowedModels` 第一条仍是后端已不存在的 `premium`
  → `list_subagent_models({provider:"local"})` 返回 `(no advertised models for local)`。
  修复路径与三条风险见 2.1 对应小节。
- **local 可用性再定稿（2026-12-12）**：**已放行、可以派活（有条件）**。
  证据：本机 `cordis.patch.yml` `providers.local.baseURL` 指向的 llama.cpp 管理端
  （局域网另一台主机；`GET /v1/models` 200 / 35ms，
  不带鉴权头）；`cordis.patch.yml` `providers.local` 段 `:72-92`、`allowedModels` 起于 `:907`、
  `:908-917` 为 5 条 local 条目；`list_subagent_models({provider:"local"})` 返回 5 个模型；
  五模型最小 chat 与带 tools 请求逐项 HTTP 200、**工具调用 5/5 通过**；
  加载状态轮询与 70s 加载税实测；needle 长输入 3/5 命中、30B 与 Coder 两次 20s 超时。
  报告：`_local/artifacts/local-probe-scout/report.md`（含 `probe*.mjs` / `results*.json` / `probe*.log`）、
  复核 `_local/artifacts/verify/report.md`、
  他路端到端样本 `_local/artifacts/local-probe/probe-Qwen3-Coder-30B-A3B.md`。
- **local 五模型串行基准六维实测（2026-12-11）**：五个 Qwen 共用同一 llama.cpp 后台，
  严格一次只挂一个模型；探针为编程（`fit_decay` + curve_fit）/ 遵循指令（严格 JSON 无围栏）/
  思考（三位数学题正解 264，写推理）/ 工具调用（`calculator(a,b,op)` 算 17*23），
  每项采集 TTFT / gen_s / completion_tokens / 稳态 tok/s。逐条数据与三大横向结论见 2.7。
  **同轮 2026-12-11 19:24 复核 `list_subagent_models({provider:"local"})` 仍返回
  `(no advertised models for local)`** —— 故本轮只改「六维实测状态」，**不改可用性结论**。
- **本轮口径声明**：2026-12-11 的 local 探针是**HTTP 直连后端**（`/v1/chat/completions`），
  不是经 DSH 子智能体路由；它证明模型能力与后端可用，**不构成授权放行的证据**。
- **已排除的说法**：「某个模型的行为曾经变过」—— 经复核无证据，不采信。
- 配置出处：`~/.dsh/profiles/desktop/cordis.patch.yml`（本机配置，不入库）。
- 历史事件（429 / 套餐上限 / provider 未授权）来源：AGENTS.md 第 13 条「踩过的坑」。
- **时效提醒**：本档案最新一次实测是 **2026-12-12**（local 端点 / 工具调用 / 延迟 / 吞吐），
  minimax 与 deepseek 部分是 2026-12-10。路由授权、模型清单、配额都会变，
  每会话开工前用 `list_subagent_models` 复核，以工具结果为准。
