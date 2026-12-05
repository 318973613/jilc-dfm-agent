# 真实模型端到端：Codex CLI + MCP 修复 EPRJ3 副本

> 此处保留当时旧版稀疏演示板的真实模型调用记录，不改写历史输出。当前演示板已扩充为 80×60 mm，仍为 4→2；当前对象坐标与预期见 [quickstart](../../docs/quickstart.md) 及 [最新离线检查](../try_demo/check_before.json)。
- 日期：2026-12-05；Codex CLI 0.174.0；模型 gpt-6.1-sol。
- 使用正常加载的 Codex 配置，通过 -c 覆盖 mcp_servers.dfm.command=python 和 args=[-m, dfm_agent.mcp_server, --root, /tmp, --output-dir, /tmp/mcpdemo-mcp-results]；未记录或输出任何密钥。
- 演示工程由 python -m dfm_agent try --format eprj3 -o /tmp/mcpdemo 生成。MCP 要求目录名以 .eprj3 结尾，故把生成目录移至 /tmp/mcpdemo.eprj3；实际源工程为 mcpdemo.eprj3/demo.eprj3。
- 配置 profile=2layer、edge=cnc。MCP 初检 4 项；副本写入 2 个自动动作、2 个需人工处理动作；工具报告 4→2。输出为 /tmp/mcpdemo-mcp-results/mcpdemo-fixed.eprj3，最终 MCP 复检 2 项。
- 与离线 CLI 对比：源工程 CLI check=4；CLI fix --apply 报告 4→2，应用动作与 MCP 相同（track:0 线宽 0.0508→0.127 mm，via:0 外径 0.3302→0.5 mm）；CLI 复检离线副本=2，CLI 检查 MCP 写出的副本也=2。结果一致。
- 真实调用摘要：dfm_check（源工程，4 项）→ dfm_fix_apply_copy（4→2，写出上述副本）→ dfm_check（首次相对路径按 root=/tmp 解析，FileNotFoundError）→ dfm_check（使用 MCP 返回的真实输出路径，2 项，成功）。
- 重试记录：最初把无 .eprj3 后缀的生成目录直接传给 MCP，真实返回 input directory must be an .eprj3 project；补充后缀并改用其中实际工程目录后成功。首次副本复检路径错误也已如实保留。桌面原生 DRC 未执行。

## Codex 最终回复

已完成检查、修复副本和复检，均使用 `profile=2layer`、`edge=cnc`。**这是 MCP 工具的离线检查与复检，未完成原生桌面 DRC 验证**；修复工具返回 `desktop_verified=false`。

| 阶段 | 真实返回结果 |
|---|---|
| 原项目检查 | 共 **4 项违规**：线宽不足、走线超出板框、过孔焊环不足、钻孔到板边距离违规 |
| 修复副本 | 工具报告违规数 **4 → 2**，实际应用 **2 项修改**，另有 **2 项需人工处理** |
| 输出副本离线复检 | 共 **2 项违规**：1 项错误、1 项警告，与修复工具报告的剩余数量一致 |

实际写入副本的动作如下，单位均为 mm：

- `widen_track`：将 `track:0` 的线宽从 **0.0508** 增至 **0.127**，状态为 `applied`。
- `increase_via_diameter`：将 `via:0` 的过孔直径从 **0.3302** 增至 **0.5**，状态为 `applied`。

副本实际输出路径为 `/tmp/mcpdemo-mcp-results/mcpdemo-fixed.eprj3`。首次用相对文件名复检时，工具查找 `/tmp/mcpdemo-fixed.eprj3` 并返回文件不存在；随后使用上述实际路径复检成功。

复检剩余项为：

- `outside_board`：`track:0`，错误，测量值 **-2.4765 mm**，阈值 **0 mm**。
- `drill_to_board_edge`：`via:0`，警告，测量值 **-25.5524 mm**，阈值 **0.3 mm**。工具明确标注该阈值为借用铜到板边距离的近似值，**不是已核实的官方钻孔制造限值**。

实际调用的 MCP 工具名及顺序：`mcp__dfm__dfm_check` → `mcp__dfm__dfm_fix_apply_copy` → `mcp__dfm__dfm_check`（路径不存在）→ `mcp__dfm__dfm_check`（实际输出路径，成功）。
