# 配音驱动的 DFM 发布演示

运行：`python scripts/demo/make_demo.py --timeline /tmp/vo_segs.json`
可传 `--quickstart PATH` 指定真实快速入门 EPRJ2，`--voiceover-dir DIR` 合成
`s00.mp3`、`s01.mp3` 等本地录音；有声版本另存为 `demo_voiced.mp4`。

## 视觉参考与取舍

本次联网读取以下官方页面与设计原则：

- https://raw.githubusercontent.com/anthropics/skills/main/skills/frontend-design/SKILL.md
- https://vercel.com
- https://linear.app
- https://www.raycast.com

遵循 frontend-design 的内容先行、明确排版层级、克制运动和真实内容原则；
按用户指定的产品发布方向使用深色光场、大字号、玻璃卡片与终端窗口。
以真实 PCB 几何作为品牌主视觉，避免用装饰代替工程证据。

## 设计令牌

- 底色 `#050a16`，主蓝 `#168cff`，青 `#4ce5ed`。
- 警告橙 `#ffae57`，成功绿 `#49e2a0`，正文 `#f1f6ff`。
- 字体首选 Noto Sans CJK SC；沿用系统中文字体回退及逐字形审计。
- 基础网格 8 px，主边距 80 px，卡片圆角 24 px，半透明描边与模糊投影。
- 标题 64 px，片头主标题 104 px，正文 24–40 px，字幕 28 px。
- 标题与副标题统一在 300 ms 内上移 24 px、淡入，使用 cubic ease-out；跨场景 12 帧交叉淡化。
- 板图 43.2–48.7 s 保持旁白边界，四处违规依次从整板推进、脉冲定位，再切换同位置修复副本。
  规则测量与阈值来自 check_before.json；线宽、过孔直径变化来自 fix_apply.json 的已执行动作。
  两处板边问题明确标为人工复核；孔壁板边阈值保留近似说明。
- 桌面验收用三个手绘图标与逐步点亮的流程动画，持续标注“待桌面实录”。
- 片尾仅保留仓库地址与 tag，不使用二维码。
- ease-in-out 使用 smoothstep：`t*t*(3-2*t)`，端点速度为零。

## 时间轴与真实性

现有 `/tmp/vo_segs.json` 实际格式为 `[开始秒, 时长秒, 旁白]`，
第二列不是结束时间。逐行保留原文本与时间；26.2 s 附近原表有 0.1 s 重叠，
字幕按较晚开始的段优先显示。视频固定 112 s、1920×1080、30 fps。
`demo/out/timeline.json` 保存场景与配音映射；静音 draft 可直接用于现有配音合成。

采集实际 try/check/fix/stats/render 输出，完整记录在 `demo/out/work/`。
只有真实 summary 验证为 4→2 且原工程未改动才渲染计数镜头。
报告与板图由 Playwright/Chromium 截图；浏览器不可用则明确展示报告文件入口，
板图可尝试 CairoSVG 回退。板图高亮取检查 JSON 的实际坐标与 SVG 原生变换。
基准数字读取 benchmarks/results.json，公开样本数字读取 docs/field-test.md。
桌面 DRC/Gerber 镜头明确标为流程示意，不冒充桌面实录。

复用渐变、阴影、截图、字幕等静态层，静态区间复用原始 RGB 帧，
以 ffmpeg libx264 ultrafast 编码，实测渲染耗时见 render_stats.json。
关键帧在 3 s、14 s、47 s 导出，分别是片头、修复前后计数、违规定位。

验证：`python -m pytest scripts/demo -q` 与 `python -m ruff check .`。
执行 `bash scripts/ci_local.sh`，不修改报告 UI。
