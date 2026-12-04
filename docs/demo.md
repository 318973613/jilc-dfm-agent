# 3 分钟演示视频分镜脚本（不露脸）

全程录屏、配旁白与字幕，建议 1920×1080、终端字号至少 20。总长 180 秒，开头和结尾清晰展示 **#嘉立创EDA AI生态热身赛**。可剪掉命令等待时间，保留真实结果；不要在录屏中显示 API 密钥。以下展示离线可复现能力，真实桌面闭环以“待验证”展示。

## 录制准备（不计入时长）

在仓库根目录激活 Python 虚拟环境，执行：

```bash
python -m pip install -e '.[dev]'
mkdir -p /tmp/dfm-agent-demo
export OPENAI_API_KEY=''
unset DFM_VENDOR DFM_API_KEY_ENV
```

打开 README、`docs/desktop-verify.md`、终端和报告预览，准备浏览器手机视口（约 390 px 宽）；这只能证明响应式布局展示，不能标作手机实机验证。Agent 命令会生成或覆盖 `reports/bad_board_agent_report.md`；如需保留旧报告，录制前另行备份。无需 EDA 客户端或模型网络服务。

## 分镜

| 时间 | 画面 | 旁白 | 命令/操作 |
| --- | --- | --- | --- |
| 00:00–00:12（12 秒） | 标题卡：项目名、标签；切到 README 简介 | “这是 AI 辅助 DFM 检查与自动修复 Agent，参加嘉立创 EDA AI 生态热身赛。今天用离线样例展示检查、修复试算和中文报告。” | 展示 `#嘉立创EDA AI生态热身赛`，无需命令 |
| 00:12–00:30（18 秒） | README Mermaid 架构图，突出路径 A，虚线标出路径 B | “模型负责理解和解释，规则引擎负责判定。离线路径无需桌面；桌面写回、原生 DRC 和 Gerber 导出仍待验证。” | 在 README 架构图处停留 |
| 00:30–00:48（18 秒） | 终端展示双入口帮助与 stats JSON | “安装后可以使用 dfm-agent，也可以用 Python 模块入口。样例包含三条走线和一个过孔，最小线宽零点零八毫米。” | 执行命令 A |
| 00:48–01:12（24 秒） | 检查 JSON，框选 `rule_id`、`object`、`measured_mm`、`source` | “检查返回结构化证据，包括细线、间距和焊环问题。退出码零表示检查完成，是否存在违规要看 violations，不能据此认定可生产。” | 执行命令 B；滚动展示关键字段，不口播固定违规总数 |
| 01:12–01:38（26 秒） | 修复结果 `plan` 与 `verification`，突出 `applied`、`manual_review`、前后数量 | “过孔外径调整在内存副本中通过现有规则闸门；风险动作转人工。applied 只代表试算接受，没有改写真实工程，也没有完成原生 DRC 验证。” | 执行命令 C |
| 01:38–01:58（20 秒） | BOM 报告，标出 `is_sample`、R1、C1、U1 | “BOM 使用手工快照，检查缺编号、零库存和封装不符。这里不是实时库存或报价，也不会自动换料。” | 执行命令 D |
| 01:58–02:10（12 秒） | Agent 离线 Markdown 与模型兼容表 | “没有密钥时使用明确标记的离线模板。当前开发中转只允许编程客户端；四家官方模型预设已加入，真实模型调用仍待验证。” | 执行命令 E；展示 status=offline |
| 02:10–02:30（20 秒） | 打开 report.html，切到手机宽度，滚动违规表、板图、修复建议 | “单文件报告可离线浏览，窄屏纵向排列，违规表可以横向滚动。这里展示浏览器手机视口，实机镜头录制时再补。” | 执行命令 E2；打开 `/tmp/dfm-agent-demo/report.html`，切换约 390 px 宽视口 |
| 02:30–02:46（16 秒） | pytest 结果；README 五例表与目标验收表 | “五类命令都通过子进程测试，覆盖两个入口。CI 配置了三个 Python 版本；真实示例工程缺失时相关测试会跳过。Windows 一键验证脚本已提供，待用户桌面实测；制造验收未完成。” | 执行命令 F；以现场实际 passed/skipped 数量为准 |
| 02:46–03:00（14 秒） | 路线图与结尾标签卡 | “下一步验证桌面修复、原生 DRC 和 Gerber 落盘，扩充真实工程与多模型测试。以上是当前可复现的原型能力。” | 再次完整展示 `#嘉立创EDA AI生态热身赛` |

## 对应命令

按 A、B、C、D、E、E2、F 顺序运行；输出文件放在临时目录，便于录屏滚动与预览。

**A：入口与统计**

```bash
dfm-agent --help
python -m dfm_agent --help
dfm-agent stats tests/fixtures/bad_board.json
```

**B：规则检查**

```bash
dfm-agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc > /tmp/dfm-agent-demo/check.json
cat /tmp/dfm-agent-demo/check.json
```

**C：修复试算**

```bash
dfm-agent fix tests/fixtures/bad_board.json --dry-run > /tmp/dfm-agent-demo/fix.json
cat /tmp/dfm-agent-demo/fix.json
```

**D：BOM 检查**

```bash
dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv
```

**E：Agent 离线报告**

```bash
OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'
cat reports/bad_board_agent_report.md
```

**E2：板图与手机宽度 HTML 报告**

```bash
dfm-agent render tests/fixtures/bad_board.json --check /tmp/dfm-agent-demo/check.json -o /tmp/dfm-agent-demo/board.svg
OPENAI_API_KEY='' dfm-agent report tests/fixtures/bad_board.json --profile 2layer --edge cnc --agent -o /tmp/dfm-agent-demo/report.html
```

浏览器打开 `report.html`，先展示桌面宽度，再切到约 390 px 宽视口，滚动查看编号对应的板图、违规表和修复状态。有真实手机时可补录本地文件展示；未录制前不宣称手机实测完成。可补展示 `samples/quickstart/report.html`，旁白说明当前 check.json 为 6 条插件孔焊环建议值警告；其余示例以各自 check.json 为准，无 PCB 文档者不算检查通过。

**F：运行测试**

```bash
python -m pytest tests/test_cli_smoke.py -q
python -m pytest -q -rs
```

若本机没有真实 EDA 示例，完整测试会显示相应 skip，这是缺少外部样本，不是验证成功。录制时保留实际输出，不用历史报告的违规数量替换当前结果。当前没有视频成片，本文件仅为拍摄脚本。
