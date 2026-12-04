# 桌面路径 B 验证步骤

当前实现提供流程草案与 dry-run；本仓库环境曾出现桌面 CLI 会话失效、DRC 返回 UNSUPPORTED，故修改对象 API 尚未确认，不能安全执行自动修复。脚本里的 DRC/Gerber 方法来自本机 `doc api` 查询记录；修改线宽/过孔外径及保存步骤仍待桌面验证。

1. 在 Windows 安装嘉立创EDA专业版（需内置 CLI 的版本），启动客户端并打开待测工程，确认 PCB 文档已打开且激活。
2. 在项目 Python 环境运行 `python -m dfm_agent desktop "工程路径.eprj2" --dry-run`。预期输出 JSON 修复计划及 invoke 序列；dry-run 不会修改工程。
3. CLI 查询本机 API：`lceda-pro doc api --search "PrimitiveLine width"`、`--search "PrimitiveVia diameter"`、`--search "save"`，并核对文档签名后再运行桌面脚本。请勿将当前草案脚本视作已验证的自动修复器。
4. 运行 CLI invoke 时指定当前 session 和 `scripts/desktop/*.js`，保存前后 DRC JSON 与 Gerber 导出结果。
5. 将 dry-run JSON、前后 DRC JSON、invoke 原始输出和 Gerber 文件清单发回，以便补齐验证和实现对象级改动。

预期：打开步骤返回 PCB UUID/tab；DRC 返回明细；保存后再次 DRC；Gerber 返回文件结果。未能得到这些结果时请保留原始错误输出。所有真实桌面修改步骤目前标记为“待桌面验证”。

## 附录：本机 API 文档核验（JLCEDA Pro 4.1.126.e878aa07）

在 2026-12-04 使用 `/workspace/work/eda/client/lceda-pro/lceda-pro doc api` 核验。所有命令通过 `xvfb-run -a dbus-run-session --` 执行；方法详情均用 `doc api --class-name <类> --method-name <方法>`，类方法表用 `doc api --class-name <类>`。`doc api --search` 对复合词返回 0 项，不能作为存在性证据。返回类型“未核”表示方法表只列方法名，未把它当成签名。

| 调用/目标 | 存在 | 签名与返回类型（文档原值） | 来源命令 |
|---|---|---|---|
| `DMT_Project.waitForReady` | 是 | `(projectUuid?: string, timeoutMs?: number): boolean` | `doc api --class-name DMT_Project --method-name waitForReady` |
| `DMT_Pcb.getAllPcbsInfo` | 是 | `(): Array<IDMT_PcbItem>` | `doc api --class-name DMT_Pcb --method-name getAllPcbsInfo` |
| `DMT_EditorControl.openDocument` | 是 | `(documentUuid: string, splitScreenId?: string): string \| undefined` | `doc api --class-name DMT_EditorControl --method-name openDocument` |
| `DMT_EditorControl.activateDocument` | 是 | `(tabId: string): boolean` | `doc api --class-name DMT_EditorControl --method-name activateDocument` |
| `PCB_PrimitiveLine.modify` | 是（beta） | `(primitiveId: string \| IPCB_PrimitiveLine, property: IPCB_PrimitiveLineModifyOptions): IPCB_PrimitiveLine`；宽度字段为 `lineWidth` | `doc api --class-name PCB_PrimitiveLine --method-name modify` |
| `PCB_PrimitiveVia.modify` | 是（beta） | `(primitiveId: string \| IPCB_PrimitiveVia, property: IPCB_PrimitiveViaModifyOptions): IPCB_PrimitiveVia`；外径字段为 `diameter` | `doc api --class-name PCB_PrimitiveVia --method-name modify` |
| `PCB_Drc.checkDetailed` | 是（beta） | `(options?: IPCB_DrcCheckDetailedOptions): IPCB_DrcResult`；异步 | `doc api --class-name PCB_Drc --method-name checkDetailed` |
| `PCB_ManufactureData.getGerberFile` | 是（beta） | 返回 `File \| undefined`；完整可选参数见该命令结果（含文件名、单位、格式、导出选项、层和对象） | `doc api --class-name PCB_ManufactureData --method-name getGerberFile` |
| `SYS_FileSystem.saveFile` | 是 | `(fileData: File \| Blob, fileName?: string): 文档未给 returns`；备注明确会弹保存对话框，CLI 不推荐 | `doc api --class-name SYS_FileSystem --method-name saveFile` |
| `DMT_Project` 导出/另存为 `.eprj3` | 否 | 类方法表无导出/另存方法 | `doc api --class-name DMT_Project` |
| `SYS_FileSystem` 导出工程格式 | 否 | 类方法表无工程导出方法；`saveFile` 仅保存传入文件流 | `doc api --class-name SYS_FileSystem` |

已将误用的 `increase_track_width` 对应改为 planner 实际输出的 `widen_track`。`saveFile` 是导出文件流的下载接口，不是工程保存 API；CLI 文档又标记其会弹窗，因此当前不能声称脚本可无人值守保存或 Gerber 落盘。`getGerberFile` 返回文件对象，旧脚本只调用它而未保存文件。

## `.eprj3` 导出探测

按要求检查 `DMT_Project` 与 `SYS_FileSystem` 的完整本机方法表：未发现工程导出或另存为 `.eprj3` 的方法；客户端 `doc api` 也没有可调用的“另存格式” API。因此没有伪造导出调用，也没有生成或声称生成真实 `.eprj3`。现有 `eprj3.py` 只遍历目录下 JSON 文件，与本机未发现的导出途径及实际 `.eprj3` 格式均未建立验证关系。解析器对比测试需待真实样本可得后补做。
