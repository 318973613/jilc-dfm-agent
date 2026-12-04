# 90 秒比赛演示素材

`scripts/demo/make_demo.py` 会从本地 quickstart 工程与 `bad_board` 夹具生成静音、带中文字幕的 1920×1080 MP4 草稿。它顺序运行 `stats`、`check`、`fix --dry-run`、`render`、`report`，为每条命令保存真实终端输出并渲染 PNG 帧；再用 headless Chromium 对两份 HTML 报告分别截取 1920 px 桌面宽度和 390 px 手机宽度。视频约 90 秒，片头片尾均显示 `#嘉立创EDA AI生态热身赛`。

## 运行

从仓库根目录准备 Python 3.10+、Pillow、Playwright/Chromium、FFmpeg 和可用的中文系统字体。例：

```bash
python -m pip install -e .
python -m pip install Pillow playwright
python -m playwright install chromium
# Debian/Ubuntu 缺少中文字体时安装系统字体；不要把字体文件复制进仓库
sudo apt-get install fonts-noto-cjk
python scripts/demo/make_demo.py
```

如果系统没有 FFmpeg，可安装 `python -m pip install imageio-ffmpeg`；脚本会自动使用其 FFmpeg。中文字体可由 `DEMO_FONT` 指向系统已安装字体文件。缺少 Playwright/Chromium 或字体时，脚本会停止并提示安装方式。Playwright 的 390 px 截图只是响应式浏览器视口，不是手机实机验证。

终端正文优先使用系统的 **Noto Sans Mono CJK SC**（通过 fontconfig 读取 TTC 字体集合的正确索引），不可用时使用中文正文字体。每帧绘字前，Pillow 会逐字符比较实际字形与缺字字形，发现缺字立即停止；校验记录写入 `demo/out/glyph_audit.json`。不会再使用缺少中文的 DejaVu Sans Mono 单独绘制中文。

演示中的检查与修复步骤分别运行 `check --format text` 和 `fix --dry-run --format text`，展示中文摘要、毫米值、试算状态与原因；每次最多展示六条，剩余数量明确标出。完整检查 JSON 仍保存为各样例目录中的 `check.json`，供板图渲染使用；中文摘要保存在 `check.txt`、`fix.txt`。CLI 默认仍输出完整 JSON。`stats`、`check`、`fix` 的毫米浮点数仅在输出层四舍五入到四位小数，JSON 保持数值类型（省略末尾零），文本格式固定四位小数，内部计算精度不变。

命令运行时清除 API 密钥和模型端点相关环境变量，避免素材生成意外访问模型服务。每次运行会重建 `demo/out/`。所有生成物都在该目录，已加入 `.gitignore`，包括 `demo_draft.mp4`、分步 CLI 输出、HTML、SVG、PNG 帧和桌面/手机截图。脚本默认读取 `/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2`；其他机器可传入本地工程路径或设置 `DFM_DEMO_QUICKSTART`：

```bash
python scripts/demo/make_demo.py --quickstart '/path/to/示例工程_快速入门.eprj2'
# 或：export DFM_DEMO_QUICKSTART='/path/to/示例工程_快速入门.eprj2'
```

`bad_board` 使用仓库内的 `tests/fixtures/bad_board.json`。

```bash
ffprobe -v error -show_entries format=duration,size \
  -of default=noprint_wrappers=1 demo/out/demo_draft.mp4
```

## 时间线与待录桌面镜头

| 时间 | 内容 | 画面来源 |
| --- | --- | --- |
| 00:00–00:04 | 片头与比赛标签 | 生成帧 |
| 00:04–00:34.5 | quickstart：统计、检查、修复试算、板图预览、报告命令、桌面/窄屏报告 | 真实 CLI 输出与 Playwright 截图 |
| 00:34.5–01:05 | bad_board：同一组五条命令与报告截图 | 真实 CLI 输出与 Playwright 截图 |
| 01:05–01:12 | 嘉立创 EDA 专业版桌面实录：修复前 DRC | **需用户在 Windows 桌面端录制并替换占位卡** |
| 01:12–01:19 | 修复、保存后原生 DRC 复验 | **需用户在 Windows 桌面端录制并替换占位卡** |
| 01:19–01:25 | Gerber 导出过程与文件落盘 | **需用户在 Windows 桌面端录制并替换占位卡** |
| 01:25–01:30 | 片尾与补录提示 | 生成帧 |

桌面段落请录实际工程的原生 DRC 修复前后结果、实际修改/保存操作，以及 Gerber 导出对话框和输出文件。计数、工程状态和导出成功与否均按实录展示。当前仓库提供的是待替换占位卡；离线规则报告不代表原生 DRC，报告截图也不代表 Windows 客户端验证。草稿无音轨，配音时将录好的三段桌面素材替换到同时间位置，并按下方台词录制旁白。

## 配音稿（约 90 秒）

按自然语速朗读，时间码用于剪辑定位；可根据实际录屏稍作停顿或裁切。

| 时间 | 旁白 |
| --- | --- |
| 00:00–00:04 | 这是一个离线运行的 PCB 可制造性检查与修复试算演示。 |
| 00:04–00:19 | 先看 quickstart 工程统计，再运行规则检查。每条结果都保留对象、测量值和规则来源，方便回到板上核对。这里检查完成只代表规则执行成功，不等于制造验收。 |
| 00:19–00:34 | 接着生成修复计划并在内存副本中试算，未通过安全闸门的动作会留给人工复核。随后生成 SVG 预览和中文 HTML 报告，并在桌面和窄屏视口查看布局。 |
| 00:34–00:49 | 第二个样例是故意包含问题的 bad_board 夹具。统计和检查结果可以帮助定位细线、间距及板边问题；修复命令仍然是 dry-run，不会写回工程。 |
| 00:49–01:05 | 继续查看试算验证、板图和单文件报告。报告适合离线评审，手机宽度截图只展示响应式排版，不代表真实手机测试，也不替代嘉立创 EDA 的原生检查。 |
| 01:05–01:25 | 下面切到 Windows 桌面端：先展示原生 DRC 修复前结果，再完成实际修复、保存并复验，最后导出 Gerber 并检查文件落盘。画面只记录本次真实操作和实际结果。 |
| 01:25–01:30 | 离线演示素材已生成，桌面实录与配音补齐后即可完成成片。#嘉立创EDA AI生态热身赛。 |
