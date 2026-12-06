# 工程版本对比

`dfm-agent diff` 分别检查旧、新工程，并按违规对象归类，便于审查设计迭代，也可用于 CI 门禁。

```bash
dfm-agent diff old.epro2 new.epro2
dfm-agent diff old.epro2 new.epro2 --pcb 1 --format json -o artifacts/dfm-diff.json
dfm-agent diff old.epro2 new.epro2 --format html -o artifacts/dfm-diff.html
```

参数说明：

- `旧工程`、`新工程`：要比较的两个工程路径。
- `--pcb N`：只比较指定板名或从 1 开始的序号。省略时检查工程中的所有 PCB。
- `--format md|json|html`：选择 Markdown（默认）、JSON 或独立 HTML 报告。
- `-o/--output`：将报告写入指定文件；省略时打印到标准输出。

两版都使用相同的离线规则和自动工艺档位分别检查。违规优先按“规则 + 原生对象 ID”匹配；没有原生 ID 时，使用规则、层、对象类型及定位点（坐标四舍五入到 0.01 mm）组成几何指纹。报告列出新增、已解决和仍存在的违规，并按规则统计数量。仍存在项包含旧、新实测值及其差值。

退出码为 `1` 表示新增了至少一条 `error` 级违规；没有新增 `error` 级违规时为 `0`。解析或运行错误使用 CLI 错误退出码 `2`。
