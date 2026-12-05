# 112 秒比赛演示草稿

`scripts/demo/make_demo.py` 生成静音、中文字幕、1920×1080 / 30 fps 的 MP4，时间线为 **111.4 秒**。开场从评委视角直接运行 `dfm-agent try --format eprj3 -o out/`，展示真实终端输出及实际违规 **4 → 2**，随后使用同一次运行生成的 `report.html` **修复前后对比**节截图：桌面 1920 px 与手机宽度 390 px。脚本同时验证 `summary.json` 的格式、前后违规数、原件未改动，以及该 HTML 对比表的实际计数；不会把手写示意图当作报告截图。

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

真实 quickstart 工程默认读取 `~/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2`；也可指定 `--quickstart ./示例工程_快速入门.eprj2` 或设置 `DFM_DEMO_QUICKSTART`。开场的 `try --format eprj3` 不依赖该工程，会自行生成原创双层 EPRJ3 文件夹工程，依次展示细线和过孔焊环不足的统计、检查、试算、修复副本、复检、渲染及报告。每次生成重建已忽略的 `demo/out/`。

没有系统 FFmpeg 时可安装 `python -m pip install imageio-ffmpeg`。中文字体可用 `DEMO_FONT` 指向系统字体；不将字体文件复制进仓库。终端使用 Noto Sans Mono CJK SC（读取正确的字体集合索引），或回退到中文正文字体。Pillow 在绘制每个字符前检查缺字，结果写入 `glyph_audit.json`；文本帧发现沙箱绝对路径会停止。

开场在 `demo/out/work/one_command/` 执行 `dfm-agent try --format eprj3 -o out/`，制帧时仅将环境绝对路径替换为相对路径，保留真实输出内容。证据保存在 `try.txt` 和 `out/` 中，包括 EPRJ3 原始工程、修复副本、前后检查 JSON、修复记录、报告和摘要。`try_comparison_report_desktop.png` 与 `try_comparison_report_mobile.png` 来自这次运行的 `out/report.html`，是 Chromium 滚动至 `#fix-comparison` 后的实际视口截图。手机宽度代表响应式预览，不是手机实机验证。

后续保留真实 quickstart 的统计、检查、修复试算、板图及报告，合成 EPRJ2 的 `fix --apply -o` 副本写回与复检，实地测试、MCP、可信度镜头，以及三张 Windows 桌面占位卡。实地测试数字读取 `docs/field-test.md`；MCP 摘录 `samples/mcp_e2e/codex_gpt-6.1-sol.md`；可信度镜头只读取 `benchmarks/results.json` 中选取的七类规则数据，并标注“变异基准，非真实缺陷分布”。

## 时间线与配音

| 时间（秒） | 画面 | 旁白建议 |
| --- | --- | --- |
| 0–10 | `dfm-agent try --format eprj3 -o out/` 真实输出，违规 4 → 2 | 评委只需一条命令，就能体验 EPRJ3 离线检查、修复副本、复检和报告。 |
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

### 解说词与用户自有 TTS

正式解说词保存于 `demo/narration.json`，逐字复制自 `/tmp/segs.json`，共 11 段。每项为 `[开始秒, 时长上限, 中文解说]`；配音按数组顺序命名为 `s00.mp3` 至 `s10.mp3`，不按画面帧编号命名。开场旁白按 EPRJ3 实际运行结果说明违规 4 → 2；上表是画面与旁白建议，混音以 JSON 的时间和文字为准。桌面段解说描述的是目标演示，发布前仍须替换占位画面并核实实际结果。

配音由用户使用自有 TTS 账号自行生成；仓库脚本只读取本地 MP3，不调用任何 TTS API，也不保存密钥。以下仅为用户在**仓库目录外**运行的 Fish Audio 示例；本次开发不执行这些请求。按 Fish Audio 官方开发者文档，免费开发模型可使用 `s2.1-pro-free`，实际可用性、额度和使用条款以用户账号及官方说明为准：
https://fish.audio/developers/

先在仓库根目录复制解说词到仓库外的临时目录，然后在该目录中生成配音。密钥仅通过环境变量传递，交互输入不会写入命令历史或文件：

```bash
export VOICEOVER_DIR="$(mktemp -d /tmp/dfm-voiceover.XXXXXX)"
cp demo/narration.json "$VOICEOVER_DIR/narration.json"
(
  cd "$VOICEOVER_DIR"
  read -rsp 'Fish Audio API key: ' FISH_API_KEY
  printf '\n'
  export FISH_API_KEY
  python - <<'PY'
import json
import os
import urllib.request
from pathlib import Path

segments = json.loads(Path("narration.json").read_text(encoding="utf-8"))
for index, (_, limit, text) in enumerate(segments):
    payload = json.dumps({"text": text, "format": "mp3"}).encode("utf-8")
    request = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=payload,
        headers={
            "Authorization": "Bearer " + os.environ["FISH_API_KEY"],
            "Content-Type": "application/json",
            "model": "s2.1-pro-free",
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        Path(f"s{index:02d}.mp3").write_bytes(response.read())
    print(f"s{index:02d}.mp3: 请试听并确认不超过 {limit:g} 秒")
PY
)
```

逐段试听，调整 TTS 语速或自行录音，使每段完整解说不超过时长上限；混音会截去超限部分，不会自动加速。不得将真实密钥或用户音频提交到仓库。

### 本地配音混音命令

在仓库根目录执行（`VOICEOVER_DIR` 为上述目录或用户已有 MP3 目录）：

```bash
python scripts/demo/make_demo.py --voiceover-dir "$VOICEOVER_DIR"
# 也可同时指定 --quickstart /path/to/示例工程_快速入门.eprj2
```

此命令保留静音版 `demo/out/demo_draft.mp4`，另输出 `demo/out/demo_voiced.mp4`。脚本读取 JSON 的开始秒，换算为毫秒后使用 FFmpeg `adelay` 延迟各段，以 `amix` 混合；每段先按时长上限 `atrim`，末尾补静音至视频全长，AAC 编码音轨，视频用 `-c:v copy` 直接复用。缺失任意一段会报错；配音目录必须位于 `demo/out/` 外，因为生成时该输出目录会被重建。

如果静音版已经生成，可只运行本地混音，无需重建画面（调用同一 FFmpeg `adelay` + `amix` 实现）：

```bash
python - "$VOICEOVER_DIR" <<'PY'
import json
import runpy
import sys
from pathlib import Path

demo = runpy.run_path("scripts/demo/make_demo.py")
out = demo["OUT"]
duration = sum(item["duration"] for item in json.loads((out / "timeline.json").read_text()))
recordings = demo["load_voiceovers"](Path(sys.argv[1]))
print(demo["mix_voiceovers"](out / "demo_draft.mp4", recordings, duration))
PY
```

不传 `--voiceover-dir` 时，保持原有静音草稿生成行为，不读取解说词或配音文件。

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
