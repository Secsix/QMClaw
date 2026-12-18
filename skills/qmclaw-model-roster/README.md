# qmclaw-model-roster

智能体模型能力档案 Skill —— 派活前查它选模型，收结果后对照它判偏差。

## 内容

- `SKILL.md`：六维实证表（硬指标 / 代码能力 / 中文理解与提取 / 纠错与提问倾向 /
  边界感与自律 / 成本与速度）、选型指引、怎么用、怎么更新、降级链真实面貌、
  踩过的坑、未测清单；其中 **2.8 节是 local 五模型 2026-12-12 的端点 / 工具调用 / 延迟 / 吞吐实测**
- `README.md`：本文件

## 适用场景

- 派子智能体之前要定「用哪个模型、reasoning 档位设多少」
- 想查某个模型到底能不能干某件事（上下文多大、会不会照抄错前提、配额还剩多少）
- 某个模型报了 400 / 429 / not allowed，不知道该换谁
- 子智能体交回结果后，想判断「这次偏差是模型短板还是任务描述问题」
- 要查 `local` provider 的模型 id、服务窗口与授权状态

## 三条规矩

1. 结论必须有实证（挂探针 + 日期）；没实测的写「未测」。
2. 只追加，不凭印象改写已有实测结论。
3. 判断路由可用性以 `list_subagent_models` 为准 —— `team_route_options` 只反映配置里写着的名字，
   配置与实际可用性脱节时它照样列得出名字。

## 安装

```bash
cp -R skills/qmclaw-model-roster ~/.claude/skills/    # Claude 端
cp -R skills/qmclaw-model-roster ~/.codex/skills/     # Codex
```

DeepSeek Harness：拷到用户技能目录 `~/.dsh/skills/`，或做目录联接指回本目录；
装完**重启会话**才会被加载。

**本机安装状态（2026-12-12）**：⚠️ **本次安装未完成** —— 写入用户技能目录
（`%USERPROFILE%\.dsh\skills\`）被 DSH 工作区沙箱拒绝（workspace-write 只允许改仓库根），
提权申请也被拒。目标目录 `~/.dsh/skills/qmclaw-model-roster/` **尚不存在**，需人工执行：

```powershell
# 在仓库根执行（先 cd 到仓库根）
Copy-Item -Path (Join-Path $PWD 'skills\qmclaw-model-roster') -Destination (Join-Path $env:USERPROFILE '.dsh\skills\qmclaw-model-roster') -Recurse -Force
```

装完**重启会话**才会被加载。

## 相关资源

- 子智能体模型降级顺序约定：`AGENTS.md` 第 13 条
- 技能包总索引与安装说明：`skills/README.md`
- 仓库约定与开发进展：`AGENTS.md`、`.Codex/progress.md`
