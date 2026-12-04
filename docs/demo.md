# 112 秒比赛演示草稿

`scripts/demo/make_demo.py` 生成静音、中文字幕、1920×1080 / 30 fps 的 MP4，时间线为 **111.4 秒**。开场从评委视角直接运行 `dfm-agent try -o out/`，展示真实终端输出及违规 **6 → 4**，随后展示该命令生成的 `report.html` **修复前后对比**节：桌面 1920 px 与手机宽度 390 px。脚本同时验证 `summary.json` 的前后违规数、原件未改动，以及 HTML 对比表的实际计数；不会把手写示意图当作报告截图。

## 生成

从仓库根目录准备 Python 3.10+、Pillow、Playwright/Chromium、FFmpeg 和中文系统字体：

```bash
python -m pip install -e .
python -m pip install Pillow playwright
python -m playwright install chromium
# Debian/Ubuntu 缺少中文字体时：
sudo apt-get install fonts-noto-cjk
python scripts/demo/make_demo.py
```

真实 quickstart 工程默认读取 `~/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2`；也可指定 `--quickstart ./示例工程_快速入门.eprj2` 或设置 `DFM_DEMO_QUICKSTART`。开场的 `try` 不依赖该工程，会自行生成原创双层演示工程。每次生成重建已忽略的 `demo/out/`。

没有系统 FFmpeg 时可安装 `python -m pip install imageio-ffmpeg`。中文字体可用 `DEMO_FONT` 指向系统字体；不将字体文件复制进仓库。终端使用 Noto Sans Mono CJK SC（读取正确的字体集合索引），或回退到中文正文字体。Pillow 在绘制每个字符前检查缺字，结果写入 `glyph_audit.json`；文本帧发现沙箱绝对路径会停止。

开场在 `demo/out/work/one_command/` 执行命令，制帧时仅将环境绝对路径替换为相对路径，保留真实输出内容。证据保存在 `try.txt` 和 `out/` 中，包括原始工程、修复副本、前后检查 JSON、修复记录、报告和摘要。`try_comparison_report_desktop.png` 与 `try_comparison_report_mobile.png` 是 Chromium 滚动至 `#fix-comparison` 后的实际视口截图。手机宽度代表响应式预览，不是手机实机验证。

后续保留真实 quickstart 的统计、检查、修复试算、板图及报告，合成 EPRJ2 的 `fix --apply -o` 副本写回与复检，实地测试、MCP、可信度镜头，以及三张 Windows 桌面占位卡。实地测试数字读取 `docs/field-test.md`；MCP 摘录 `samples/mcp_e2e/codex_gpt-6.1-sol.md`；可信度镜头只读取 `benchmarks/results.json` 中选取的七类规则数据，并标注“变异基准，非真实缺陷分布”。

## 时间线与配音

| 时间（秒） | 画面 | 旁白建议 |
| --- | --- | --- |
| 0–10 | `dfm-agent try -o out/` 真实输出，违规 6 → 4 | 评委只需一条命令，就能离线完成检查、修复副本、复检和报告。这里违规从六条降到四条，剩余项仍需人工复核。 |
| 10–18 | `report.html` 修复前后对比，桌面宽度 | 报告对原板与实际写回副本分别检查，列出违规数量和尺寸变化。 |
| 18–26 | 同一对比节，手机宽度 | 同一份报告也支持窄屏浏览；这里展示浏览器响应式预览。 |
| 26–56.5 | quickstart 五条真实 CLI 命令与桌面/窄屏报告 | 真实工程可逐步查看统计、违规证据、修复试算和板图。安全闸门未通过的动作留给人工复核，报告可离线查看。 |
| 56.5–62.5 | 七类规则可信度表 | 这是变异标注样本的检出率及自动修复复检通过率，不代表真实工程缺陷分布。 |
| 62.5–75.4 | 演示用合成 EPRJ2：检查、写回副本、复检 | 合成工程清楚展示写回前后检查。修复写入独立副本，原工程保留。 |
| 75.4–80.9 | 实地测试 | 实地记录覆盖八个公开开源工程，本轮零崩溃；解析问题与修复记录均可复核。 |
| 80.9–86.4 | Codex 经 MCP 调用 `dfm_check` 的真实记录 | 模型通过 MCP 读取工具结果，这里展示实际调用回执。 |
| 86.4–106.4 | Windows 桌面占位：修复前 DRC、修复后复验、Gerber 导出 | 待补真实 Windows 桌面录屏，按实际操作和结果配音。 |
| 106.4–111.4 | GitHub 地址与比赛标签 | 源码与使用说明见 github.com/318973613/jilc-dfm-agent。 |

Windows 段落仍是明确标注的占位卡，需要实际工程的原生 DRC 修复前后结果、修改/保存和 Gerber 文件落盘录屏替换。离线检查不等于原生 DRC，当前草稿也不宣称已完成 Windows 实机验证。草稿无音轨。

## 核验

```bash
python -m ruff check scripts/demo
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,width,height,r_frame_rate -of json demo/out/demo_draft.mp4
# 抽查开场及两种宽度的报告；查看解码后的图片：
ffmpeg -y -ss 5 -i demo/out/demo_draft.mp4 -frames:v 1 demo/out/check_terminal.png
ffmpeg -y -ss 14 -i demo/out/demo_draft.mp4 -frames:v 1 demo/out/check_desktop.png
ffmpeg -y -ss 22 -i demo/out/demo_draft.mp4 -frames:v 1 demo/out/check_mobile.png
```

人工抽查这三帧的中文、违规计数和路径显示；逐字缺字审计覆盖全部脚本绘字，浏览器截图中文还需目视核对。`timeline.json` 记录每个源帧的起始秒数、持续时间及相对路径，便于替换和复核。
