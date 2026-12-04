# 三行命令上手

```sh
python -m pip install .
dfm-agent try -o out/
python -m webbrowser "out/report.html"
```

全程离线，无需嘉立创客户端、API 密钥或本地示例。演示工程由随包原创几何数据合成，
依次完成统计、自动工艺检查、修复试算、写回副本、复检、SVG 预览和 HTML 报告。
输出包含 `demo.eprj2`、`demo_fixed.eprj2`、`demo_fixed.svg`、`report.html`，
以及各阶段 JSON 和记录前后违规数、原工程 SHA-256 的 `summary.json`。
细线和过孔焊环可安全自动修复，近距、小丝印、铜近板边仍需人工复核。
原工程保持不变；再次体验请换一个输出目录，已有结果不会被覆盖。
