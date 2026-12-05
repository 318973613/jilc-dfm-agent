# 原创 USB 控制板离线演示

由 `python -m dfm_agent try --format eprj3 -o /tmp/dfm-final-demo` 生成。
当前默认检查 4→2；两个标量自动动作：track:0 宽 0.0508→0.127 mm，
via:0 外径 0.3302→0.5 mm（孔径 0.3 mm）。
剩余 track:1 铜距板边 0.075 mm、via:1 孔壁距板边 −0.95 mm，需人工处理。
布局与唯一故意板外孔的原因见 [快速上手](../../docs/quickstart.md)。
原件/副本严格格式验证均为 0 errors；未运行桌面原生 DRC。

静态报告见 [report_preview.html](../../docs/report_preview.html)，两张文档 PNG
均由 Chromium 对同一次 try 的报告截图；board_preview 是报告内首个 SVG 的元素截图。
