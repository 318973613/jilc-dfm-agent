# 工程版本对比

`dfm-agent diff` 分别检查旧、新工程，并按违规对象归类，便于审查设计迭代，也可用于 CI 门禁。

安装后在可写临时目录执行；`diff-demo` 须为全新目录。以下使用 `try` 生成的源工程与修复副本：

```bash
python -m dfm_agent try -o diff-demo
dfm-agent diff diff-demo/demo.eprj2 diff-demo/demo_fixed.eprj2
dfm-agent diff diff-demo/demo.eprj2 diff-demo/demo_fixed.eprj2 --pcb 1 --format json -o artifacts/dfm-diff.json
dfm-agent diff diff-demo/demo.eprj2 diff-demo/demo_fixed.eprj2 --format html -o artifacts/dfm-diff.html
```

预期**已解决 2、新增 0、仍存在 2**，退出码为 **0**；输出目录会自动创建。
也可将两个输入替换为自己的 `.epro2`、`.eprj2` 或 `.eprj3` 工程。

参数说明：

- `旧工程`、`新工程`：要比较的两个工程路径。
- `--pcb N`：只比较指定板名或从 1 开始的序号。省略时检查工程中的所有 PCB。
- `--format md|json|html`：选择 Markdown（默认）、JSON 或独立 HTML 报告。
- `-o/--output`：将报告写入指定文件；省略时打印到标准输出。

两版都使用相同的离线规则和自动工艺档位分别检查。违规优先按“规则 + 原生对象 ID”匹配；没有原生 ID 时，使用规则、层、对象类型及定位点（坐标四舍五入到 0.01 mm）组成几何指纹。报告列出新增、已解决和仍存在的违规，并按规则统计数量。仍存在项包含旧、新实测值及其差值。

退出码为 `1` 表示新增了至少一条 `error` 级违规；没有新增 `error` 级违规时为 `0`。解析或运行错误使用 CLI 错误退出码 `2`。

## CI 门禁用法

仓库提供手动触发的 [DFM diff 示例工作流](../.github/workflows/dfm-diff-example.yml)。在 Actions 中选择
`DFM diff example` 并运行，填写 PR 编号和工程在仓库中的相对路径（`.eprj2` / `.epro2` 文件，或
`.eprj3` 工程目录）。工作流读取该 PR 的 base 与 head 版本，运行 `dfm-agent diff` 并把 Markdown 报告写到
任务日志；新版本新增 `error` 级违规时步骤失败，其他差异仍会展示在报告中。该工作流只有
`workflow_dispatch` 触发器，不会随 push 或 PR 自动运行；确认示例效果后，可按项目需要复制门禁步骤并配置自动触发。
