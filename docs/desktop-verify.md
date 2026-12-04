# 桌面路径 B 验证步骤

当前实现提供流程草案与 dry-run；本仓库环境曾出现桌面 CLI 会话失效、DRC 返回 UNSUPPORTED，故修改对象 API 尚未确认，不能安全执行自动修复。脚本里的 DRC/Gerber 方法来自本机 `doc api` 查询记录；修改线宽/过孔外径及保存步骤仍待桌面验证。

1. 在 Windows 安装嘉立创EDA专业版（需内置 CLI 的版本），启动客户端并打开待测工程，确认 PCB 文档已打开且激活。
2. 在项目 Python 环境运行 `python -m dfm_agent desktop "工程路径.eprj2" --dry-run`。预期输出 JSON 修复计划及 invoke 序列；dry-run 不会修改工程。
3. CLI 查询本机 API：`lceda-pro doc api --search "PrimitiveLine width"`、`--search "PrimitiveVia diameter"`、`--search "save"`，并核对文档签名后再运行桌面脚本。请勿将当前草案脚本视作已验证的自动修复器。
4. 运行 CLI invoke 时指定当前 session 和 `scripts/desktop/*.js`，保存前后 DRC JSON 与 Gerber 导出结果。
5. 将 dry-run JSON、前后 DRC JSON、invoke 原始输出和 Gerber 文件清单发回，以便补齐验证和实现对象级改动。

预期：打开步骤返回 PCB UUID/tab；DRC 返回明细；保存后再次 DRC；Gerber 返回文件结果。未能得到这些结果时请保留原始错误输出。所有真实桌面修改步骤目前标记为“待桌面验证”。
