# QMClaw — 最小重建包

本仓库**不是**可直接运行的完整 QMClaw，而是「重建用最小包」：
接口契约、配置模板、代码骨架、验收考卷与重建指南。

## 怎么用

1. 先读 **[REBUILD.md](REBUILD.md)** —— 重建目标、前置条件、接口/配置契约、验收清单。
2. 私有依赖与子模块恢复见 **[docs/VENDOR_MAP.md](docs/VENDOR_MAP.md)**。
3. 代码骨架在 `server/`（函数签名与 docstring 保留，实现体留空）；
   前端契约在 `web/src/lib/*.contract.ts`；验收考卷在 `server/tests/` 与 `checks/`。
4. 自检入口：`python checks/run_all_checks.py`（离线部分）。

## 目录速查

| 路径 | 内容 |
|------|------|
| `REBUILD.md` | 重建指南（先读这个） |
| `docs/VENDOR_MAP.md` | 私有子模块 / 依赖 / 凭证恢复方式 |
| `server/config/` | 配置模板（真机闸门默认关闭） |
| `server/services/` | 服务层骨架（签名 + docstring） |
| `server/tests/`、`checks/` | 验收考卷与自检脚本 |
| `skills/` | 技能包文档 |

## 说明

- 写闸门（`allow_execute` / `allow_set_params`）默认全为 `false`。
- 包内不含真机数据、个人路径、内部地址与密钥。
- 具体实现请在本地重建，不要把重建产物直接提交到本包。
