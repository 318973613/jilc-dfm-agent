# 约 120 秒比赛演示素材

`scripts/demo/make_demo.py` 从本地 quickstart 工程、`bad_board` 夹具及仓库内记录生成静音、带中文字幕的 1920×1080 MP4 草稿，目标总长约 120 秒。除 CLI 检查、修复试算、报告截图和变异基准外，新增合成 EPRJ2 工程的 `fix --apply -o` 写回副本与前后复检、从 `docs/field-test.md` 动态读取的实地测试数字，以及展示真实 MCP 记录中 Codex 调用 `dfm_check` 的镜头。写回镜头清楚标注“演示用合成工程”；不写回用户工程。片尾显示 GitHub 地址。基准镜头从 `benchmarks/results.json` 读取七类规则的检出率及自动修复复检通过率，并标注“变异基准，非真实缺陷分布”。

## 运行

从仓库根目录准备 Python 3.10+、Pillow、Playwright/Chromium、FFmpeg 和可用的中文系统字体。例：

```bash
python -m pip install -e .
python -m pip install Pillow playwright
python -m playwright install chromium
# Debian/Ubuntu 缺少中文字体时安装系统字体；不要把字体文件复制进仓库
sudo apt-get install fonts-noto-cjk
python scripts/demo/make_demo.py --quickstart ./示例工程_快速入门.eprj2
```

如果系统没有 FFmpeg，可安装 `python -m pip install imageio-ffmpeg`；脚本会自动使用其 FFmpeg。中文字体可由 `DEMO_FONT` 指向系统已安装字体文件。缺少 Playwright/Chromium 或字体时，脚本会停止并提示安装方式。Playwright 的 390 px 截图只是响应式浏览器视口，不是手机实机验证。

终端正文优先使用系统的 **Noto Sans Mono CJK SC**（通过 fontconfig 读取 TTC 字体集合的正确索引），不可用时使用中文正文字体。每帧绘字前，Pillow 会逐字符比较实际字形与缺字字形，发现缺字立即停止；校验记录写入 `demo/out/glyph_audit.json`。终端命令会在临时工作目录中运行，画面只显示相对目录、工程文件名和 `out/board.svg` 等短路径；过长命令会自动换行。CLI 输出中的机器路径也会清理后再制帧。

演示中的常规检查与修复试算运行 `check --format text` 和 `fix --dry-run --format text`，展示中文摘要、毫米值、试算状态与原因；每次最多展示六条，剩余数量明确标出。写回段落按 `tests/test_writer_eprj2.py` 的合成 SQLite EPRJ2 方式创建一条窄线，在 `demo/out/work/synthetic_writeback/` 依次运行写回前检查、`fix --apply -o demo_synthetic_fixed.eprj2`、副本复检；原件和副本并存，画面明确标注“演示用合成工程”。完整检查 JSON 保存在 `demo/out/work/<样例>/check.json`，供板图渲染使用；中文摘要保存在同目录下的 `check.txt`、`fix.txt`。实地测试镜头从 `docs/field-test.md` 的样本表和解析修复记录提取工程数、崩溃数与解析问题数；MCP 镜头摘录 `samples/mcp_e2e/codex_gpt-6.1-sol.md` 中 Codex 请求及 `dfm_check` 调用回执。桌面/窄屏报告截图由 Chromium 实际生成。每次运行会重建 `demo/out/`；生成物已加入 `.gitignore`。

quickstart 默认从 `~/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2` 读取；也可传入本地工程路径或设置 `DFM_DEMO_QUICKSTART`：

```bash
python scripts/demo/make_demo.py --quickstart ./示例工程_快速入门.eprj2
# 或：export DFM_DEMO_QUICKSTART=./示例工程_快速入门.eprj2
```

`bad_board` 使用仓库内的 `tests/fixtures/bad_board.json`。

```bash
ffprobe -v error -show_entries format=duration,size   -of default=noprint_wrappers=1 demo/out/demo_draft.mp4
```

## 时间线与待录桌面镜头

| 时间 | 内容 | 画面来源 |
| --- | --- | --- |
| 00:00–00:04 | 项目名与比赛标签 | 生成帧 |
| 00:04–00:34.5 | quickstart：统计、检查、修复试算、板图预览、报告命令、桌面/窄屏报告 | 真实 CLI 输出与 Playwright 截图 |
| 00:34.5–01:05 | bad_board：同一组五条命令与报告截图 | 真实 CLI 输出与 Playwright 截图 |
| 01:05–01:11 | 七类规则检出率与自动修复复检通过率 | `benchmarks/results.json` 动态生成；变异基准提示 |
| 01:11–01:24 | 合成 EPRJ2 写回副本：前置检查、`fix --apply -o`、写回后复检 | 脚本生成合成工程并运行真实 CLI；画面标注“演示用合成工程” |
| 01:24–01:29.5 | 8 个公开开源工程、0 崩溃、解析修复项统计 | `docs/field-test.md` 动态读取 |
| 01:29.5–01:35 | Codex 经 MCP 调用 `dfm_check` | `samples/mcp_e2e/codex_gpt-6.1-sol.md` 真实记录摘录 |
| 01:35–01:55 | 嘉立创 EDA 专业版桌面实录：修复前后原生 DRC、Gerber 导出 | **需用户在 Windows 桌面端录制并替换占位卡** |
| 01:55–02:00 | GitHub 地址与片尾 | 生成帧 |

桌面段落请录实际工程的原生 DRC 修复前后结果、实际修改/保存操作，以及 Gerber 导出对话框和输出文件。计数、工程状态和导出成功与否均按实录展示。当前仓库提供的是待替换占位卡；离线规则报告不代表原生 DRC，报告截图也不代表 Windows 客户端验证。草稿无音轨，配音时将录好的三段桌面素材替换到同时间位置，并按下方台词录制旁白。

## 配音稿（约 120 秒）

按自然语速朗读，时间码用于剪辑定位；可根据实际录屏稍作停顿或裁切。

| 时间 | 旁白 |
| --- | --- |
| 00:00–00:04 | 这是 DFM Agent：嘉立创EDA AI辅助可制造性检查与自动修复。#嘉立创EDA AI生态热身赛。 |
| 00:04–00:19 | 先看 quickstart 工程统计，再运行规则检查。每条结果都保留对象、测量值和规则来源，方便回到板上核对。这里检查完成只代表规则执行成功，不等于制造验收。 |
| 00:19–00:34 | 接着生成修复计划并在内存副本中试算，未通过安全闸门的动作会留给人工复核。随后生成 SVG 预览和中文 HTML 报告，并在桌面和窄屏视口查看布局。 |
| 00:34–00:49 | 第二个样例是故意包含问题的 bad_board 夹具。统计和检查结果可以帮助定位细线、间距及板边问题；修复命令仍然是 dry-run，不会写回工程。 |
| 00:49–01:05 | 继续查看试算验证、板图和单文件报告。报告适合离线评审，手机宽度截图只展示响应式排版，不代表真实手机测试，也不替代嘉立创 EDA 的原生检查。 |
| 01:05–01:11 | 这里汇总七类变异规则的检出率和自动修复复检通过率；这是变异基准，不代表真实缺陷分布。 |
| 01:11–01:24 | 接着用演示用合成工程验证离线写回：先检查原件，再用 fix --apply -o 写入独立副本，最后复查副本。原工程保留，前后结果可以直接对比。 |
| 01:24–01:29.5 | 实地记录覆盖八个公开开源工程，本轮零崩溃，并发现和修复了文档所列的解析问题。样本、修复说明和限制都可以在报告中复核。 |
| 01:29.5–01:35 | 这里展示 Codex 通过 MCP 调用 dfm_check 的真实记录。模型从工具读取检查结果，演示记录中的检查发现六条违规。 |
| 01:35–01:55 | 下面切到 Windows 桌面端：先展示原生 DRC 修复前结果，再完成实际修复、保存并复验，最后导出 Gerber 并检查文件落盘。画面只记录本次真实操作和实际结果。 |
| 01:55–02:00 | 了解项目与源码，请访问 github.com/318973613/jilc-dfm-agent。#嘉立创EDA AI生态热身赛。 |
