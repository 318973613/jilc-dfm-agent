# 桌面路径 B 验证

路径约定：`${EDA_CLIENT_DIR}` 为客户端解压目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

2026-12-04 本机 headless 实跑补充：已生成 `~/LCEDA-Pro/projects/wb_test.eprj2` 与 `wb_v3.epro2`，执行三轮打开/就绪等待探测。CLI 会话成功，但工程数据始终 `notLoaded`，`openDocument` 无 tab，LINE/VIA getAll 报 null.map，故图元计数及写回尺寸**未验证**。V3 路径被 open 接受仍不足以证明格式可读。完整命令、输出摘录、尺寸期望及限制见 [fix.md 的客户端打开验证](fix.md#客户端打开验证)，原始证据在 `scripts/headless/evidence/`。本次实跑不构成 Windows 原生 DRC/Gerber 流程通过的证据。

探针入口：`PYTHONPATH=. xvfb-run -a dbus-run-session -- python scripts/headless/run.py`；先按上述文档生成两个副本。`verify_open.js` 是 CLI invoke 的异步函数体，不能直接用 Node 执行。探针只读取图元，但客户端可能迁移 SQLite 数据库，因此始终打开专用副本。runner 退出 0 仅代表执行完，须检查每个响应及 `value.status`。

Windows 启动器 `scripts/desktop/run_windows.bat` / `run_windows.ps1` 支持 `-Mode offline|cli`，默认 `offline`（离线写回+桌面复验）。参数通过 PowerShell 数组传递，兼容 Windows PowerShell 5.1；脚本保留 UTF-8 BOM，中文和空格路径使用双引号。

## 默认离线写回+桌面复验

1. 将原工程复制到本次运行目录的 `working-copy`，记录原工程与副本 SHA-256。
2. 在未修改副本上执行 `python -m dfm_agent check "副本.eprj2" --format json`，保存 `check-before.json`。
3. 执行 `python -m dfm_agent fix "副本.eprj2" --apply -o "fixed.eprj2" --format json`，保存 `fix-result.json`，确认修复文件存在。
4. 用桌面 CLI 分别打开未修改副本和 `fixed.eprj2`，激活 PCB 并等待就绪后运行 `PCB_Drc.checkDetailed`，从 fixed.eprj2 导出 Gerber。沿用已核实的保存对话框，需要用户选择本次运行的 `gerber` 目录。
5. `desktop_verify_report.json` 记录 `mode`、每步结果、`drc_before_violation_count` / `drc_after_violation_count`（均为原生 DRC）、Gerber 路径和大小，以及 `project` 内 `source_sha256_before` / `source_sha256`、`working_copy_sha256_before` / `working_copy_sha256`、`fixed_sha256_before_desktop` / `fixed_sha256`。结束时关闭本流程创建的会话（`session close --destroy`），失败时也保留报告和哈希。

离线 check 明细与原生 DRC 分开记录；无法识别的原生计数为 `null` 并中止流程，不代表零违规。离线写回失败或没有生成 fixed.eprj2 时不会打开桌面。报告 `success` 表示流程完成，不表示 DRC 零违规或 Gerber 已获生产认证。桌面会话关闭失败记为 `partial`。

```powershell
.\scripts\desktop\run_windows.ps1 -ProjectPath "D:\中文 工程\主板.eprj2" -Mode offline
```

`-Mode cli` 保留原流程：打开并激活 PCB、原生 DRC、客户端应用安全修复计划、等待用户保存、再次 DRC、打开 Gerber 保存对话框。下面的图元修改与 Ctrl+S 限制仅适用于该路线。两种路线均生成 `desktop_verify_report.json`。Linux mock 测试与 dry-run 不会声称真实桌面验证通过。

## API 签名核验

下表来自 2026-12-04 对 JLCEDA Pro 4.1.126.e878aa07 执行的 `doc api --class-name <类> --method-name <方法>` 记录。表中写“未核”的内容不作为 API 签名使用。客户端最低版本设为 4.1.118；运行时仍要求 `lceda-pro --help` 能提供可解析版本号。

| 调用 | 已核实签名 / 返回类型 | 运行方式及限制 |
|---|---|---|
| `DMT_Project.waitForReady` | `(projectUuid?: string, timeoutMs?: number): boolean` | 等待工程就绪；假值时停止。 |
| `DMT_Pcb.getAllPcbsInfo` | `(): Array<IDMT_PcbItem>` | 只选返回的第一块 PCB；工程无 PCB 时停止。 |
| `DMT_EditorControl.openDocument` | `(documentUuid: string, splitScreenId?: string): string \| undefined` | 需拿到 tab ID。 |
| `DMT_EditorControl.activateDocument` | `(tabId: string): boolean` | 必须返回 `true`。 |
| `DMT_EditorControl.waitForDocumentReady` | `(documentUuidOrTabId: string, timeoutMs?: number): boolean` | 打开并激活后等待 PCB 数据就绪；必须返回 `true`。 |
| `PCB_PrimitiveLine.modify`（beta） | `(primitiveId: string \| IPCB_PrimitiveLine, property: IPCB_PrimitiveLineModifyOptions): IPCB_PrimitiveLine`；`lineWidth` 字段已核实 | 只对计划目标为 `LINE` 且有记录 ID 的对象调用。示例线宽用 `24`，工程记录按 0.0254 换算成 mm，因此脚本把计划 mm 值除以 0.0254 后传入。目标 ID 的 `.eprj2` 字段位置来自现有记录解析约定，尚未由 `doc format` 独立核实；缺 ID、ARC 或调用失败时跳过并写入原因。 |
| `PCB_PrimitiveVia.modify`（beta） | `(primitiveId: string \| IPCB_PrimitiveVia, property: IPCB_PrimitiveViaModifyOptions): IPCB_PrimitiveVia`；`diameter` 字段已核实 | 示例尺寸以工程单位传入；脚本把计划 mm 值除以 0.0254 后传入。只对有 ID 的计划目标调用；调用错误时停止流程。 |
| `PCB_Drc.checkDetailed`（beta） | `(options?: IPCB_DrcCheckDetailedOptions): IPCB_DrcResult`；异步 | 方法说明其返回展平明细，但具体违规列表字段**未核**。报告只在返回值本身是数组，或实际观察到 `violations` 字段为数组时计数；其他形状写 `null` 并停止修改。方法备注要求遇到 `INCOMPLETE_RESULT` 不得视为检查通过；此前有客户端返回 `UNSUPPORTED` 的实测记录。 |
| `PCB_ManufactureData.getGerberFile`（beta） | `(fileName?: string, colorSilkscreen?: boolean, unit?: "mm" \| "inch", digitalFormat?: IPCB_ManufactureDataGerberDigitalFormat, other?: IPCB_ManufactureDataGerberOtherOptions, layers?: Array<IPCB_ManufactureDataGerberLayerConfig>, objects?: Array<...>): File \| undefined`；异步 | 只传可选文件名前缀；返回空值时不声称导出成功。参数类型、默认一键导出行为和文档示例见核验来源。 |
| `SYS_FileSystem.saveFile` | `(fileData: File \| Blob, fileName?: string)`；文档未给返回类型 | 文档注明会打开保存对话框，不适合无人值守 CLI。启动器等待用户把文件保存到提示的 `gerber` 子目录，再从磁盘核对路径与大小。 |

`DMT_Project` 没有已核实的工程保存/另存接口。`cli` 路线的工程保存步骤由用户在已打开的副本中按 Ctrl+S 完成；启动器比较副本与修改前备份的 SHA-256，未观察到变化时不继续修复后 DRC。`offline` 路线直接通过离线 writer 生成 fixed.eprj2，无需桌面另存。启动器不会用未核实的保存 API，也不会直接写入原工程。

### 未核实项与降级行为

- `.eprj2` 中用 `LINE` / `VIA` 记录的第二项作为 primitive ID，是当前工程记录读取的约定，尚未由目标版本 `doc format` 验证。ID 缺失、目标对应弧线或 `modify` 报错时，不猜别的 ID；该动作标记为跳过/失败，报告保留原因。需要在客户端 API 文档核实记录格式后才能扩大自动覆盖面。
- `IPCB_DrcResult` 的具体字段结构没有签名记录。计数器不递归猜字段、不使用“总数”之类未核字段；无法从列表实测计数就写 `null`。修复前 DRC 不能计数时，自动修复不会运行。
- 桌面工程另存、CLI 自动选择保存对话框路径、Gerber 内容格式与校验均未核实。Gerber 保存操作需要用户选择路径；报告列出的 Gerber 仅说明输出目录中实际观察到的文件路径和字节数，不代表文件可生产。
- CLI `open --path`、`invoke --session --code-file --timeout` 来自本仓库 CLI 运行记录，不是 EDA API 签名。脚本若因目标版本参数差异失败，会保留失败原因；请以本机 `lceda-pro --help` 为准，不要手动改成未经确认的参数。

## 本地 API 文档核验记录

核验环境：2026-12-04，`${EDA_CLIENT_DIR}/lceda-pro/lceda-pro`，JLCEDA Pro 4.1.126.e878aa07；本轮调用使用 `xvfb-run -a dbus-run-session --`。方法详情由 `doc api --class-name <类> --method-name <方法>` 获取，类方法表用于确认缺失方法。`PCB_ManufactureData.getGerberFile` 文档示例明确展示文件名前缀字符串及 `File | undefined` 返回；`SYS_FileSystem.saveFile` 文档示例和备注明确写明保存对话框会在 CLI 中阻塞交互。`doc api --search` 对复合词曾返回 0 项，不能单独作为存在性证据。曾观察到 `DMT_Project.waitForReady` 返回 false、DRC 报 `UNSUPPORTED`、`getGerberFile` 返回 undefined；因此本文不把旧探针输出当作当前用户工程结果。

`SYS_FileSystem.saveFile` 仅保存传入的 File/Blob 并弹出系统保存对话框，不是工程另存 API。没有核实的工程导出接口，也不会伪造工程导出调用。
