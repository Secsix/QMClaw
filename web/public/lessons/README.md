# lessons/ —— 静态讲义目录

本目录下的页面是**本项目自有的静态讲义**，由 `web/public/` 直接静态服务，
由 Next.js 承载页用 `<iframe>` 嵌入：

| 承载页 | 讲义文件 |
|---|---|
| `web/src/app/lessons/cz/page.tsx` | `/lessons/cz-workshop.html` |
| `web/src/app/lessons/qubit/page.tsx` | `/lessons/qubit-calibration.html` |

## `cz-workshop.html`

- **性质**：本项目重设计版本。原始教案素材由外部作者分享（页面底部致谢：**逻辑比特**），
  本项目在此基础上重新组织了文字、口播、示例与图示，并按 QMClaw 前端风格重制，
  页面中已移除原始素材中的内部标识与设备/数据集细节；页面内一律使用示意名
  （比特 A / 比特 B、qA…qF、cAB…cEF），不出现任何真机比特名。
- **形态**：单文件自包含（CSS/JS 全内联，无外链脚本与样式）；外链只有公开文献参考
  （arxiv / doi），另有 4 张页面内自绘的 SVG 示意图。
- **挂载方式**：静态挂载，承载页只用一个 `<iframe src="/lessons/cz-workshop.html">`，
  不拆成 React 组件。

## `qubit-calibration.html`

- **性质**：单比特调控讲义，内容与数据属于本项目自有素材；本次仅统一了前端视觉风格
  （改为 QMClaw 设计令牌），正文文字、口播、图表与数据未作改动。
- **形态**：单文件自包含；图示为页面内 base64 位图，**唯一的外部文件引用是同目录的
  `iqraw_cloud.webm`**（`<video>` 的 src），必须与本 html 保持同目录、同名，不得改名或移动。

## ⚠️ 重要：讲义不接执行层

讲义里的 `sq.` / `acz.` 等代码块**只是教学演示**，不接本仓执行层：

- 页面上的代码示例、参数滑块与波形图都在浏览器里跑，不会调用 `quantum_service`，
  也不会下发任何真机指令；
- 想真跑实验必须走 QWF（`qwf_gen.py` / `qwf_run.py`）+ 写闸门，见 `AGENTS.md`；
- 所以「讲义里的按钮点不动/点了没反应」通常是浏览器侧演示逻辑，不是后端故障。

## 维护约定

- 两个页面的配色都走 QMClaw 令牌（页面内 `:root` 定义的 `--qm-*`，对齐
  `web/src/theme/tokens.css`），不要再写死浅色 hex；
- 改动后请同步更新下面登记的文件大小与 SHA256，并确认 base64 图与 `iqraw_cloud.webm`
  引用仍然有效；
- 页面里不要写个人机器的绝对路径。

| 文件 | 字节 | SHA256 |
|---|---|---|
| `cz-workshop.html` | 106421 | `90F7BDBEEB74FFA16D6FBF73B2F5DEAEA1B519E0B8F47FC45DBCB775F169118E` |
| `qubit-calibration.html` | 1111016 | `8303CBCE20E184BAF2CBFBACFACD9DFDFC4F8DEF9483E9D3B3AADE02B4B5D8BC` |
| `iqraw_cloud.webm` | 1636784 | `ED634E220D57966D099986F0417F4F1D3E78CFF433B01B344647C206A0DB65A7` |
