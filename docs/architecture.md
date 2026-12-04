# 当前代码架构

![DFM Agent 中文架构图](img/architecture.svg)

图按输入到结果的顺序纵向阅读，AI 层列在底部，表示它调用已有工具并解释结果。检查、修复试算、写回和桌面复验可以分别运行，并非每次检查都必须经过全部步骤。浅色背景与单列布局便于手机阅读；虚线框标识待验证能力。

## 模块与源码

| 模块 | 当前职责与对应源码 |
| --- | --- |
| 输入与分派 | [parser/__init__.py](../dfm_agent/parser/__init__.py) 的 `parse_all` 按文件头、容器与路径分派；[parser/eprj2.py](../dfm_agent/parser/eprj2.py) 读取 SQLite；[parser/archive.py](../dfm_agent/parser/archive.py) 处理旧版 `.epro` ZIP 和 V3 `.epro2`；[parser/epru.py](../dfm_agent/parser/epru.py) 处理 V3 记录。Board JSON 由 [models.py](../dfm_agent/models.py) 的 `Board.from_json` 加载。 |
| `.eprj3` 状态 | [parser/eprj3.py](../dfm_agent/parser/eprj3.py) 当前是保守目录读取器，仅部分支持旧数组 PCB 文档；现代布局未完整支持，真实工程兼容性待验证。此处不将扩展名存在视为完整支持；最新覆盖见[解析文档](parser.md)。 |
| 多 PCB 与统一模型 | `parse_all` 返回独立 Board 列表；[parser/common.py](../dfm_agent/parser/common.py) 负责选择与公共处理，[parser/regions.py](../dfm_agent/parser/regions.py) 处理区域几何；[models.py](../dfm_agent/models.py) 保存毫米模型。[cli.py](../dfm_agent/cli.py) 的 `_boards`、`_grouped_results` 支持主 CLI 逐板检查，`--pcb` 可按名称或从 1 开始的序号选择。兼容接口 `parse` 与部分上层入口仍按单板工作，不代表所有接口都有多板聚合。 |
| 规则引擎 | [rules/engine.py](../dfm_agent/rules/engine.py) 的 `resolve_profile`、`load_rules`、`check` 选择 JLC 工艺阈值并生成违规；[rules/jlc_default.json](../dfm_agent/rules/jlc_default.json) 保存规则和来源。[rules/manufacturing.py](../dfm_agent/rules/manufacturing.py) 实现制造附加规则，[rules/keepout.py](../dfm_agent/rules/keepout.py) 实现禁止区域检查。 |
| 修复规划与安全闸门 | [fix/planner.py](../dfm_agent/fix/planner.py) 生成走线加宽、过孔外径和插件焊盘增大等候选；[fix/apply.py](../dfm_agent/fix/apply.py) 在深拷贝上应用或回滚；[fix/incremental.py](../dfm_agent/fix/incremental.py) 复检受影响邻域，应用结束再做全板检查。 |
| 离线写回副本 | [writer/eprj2.py](../dfm_agent/writer/eprj2.py) 的 `write_applied_actions` 为统一入口：SQLite `.eprj2` 仅映射可写的原生 LINE、VIA、PAD；[writer/epro2.py](../dfm_agent/writer/epro2.py) 支持 V3 `.epro2` 的 LINE 线宽和 VIA 外径。副本重新解析并复检，封装内焊盘需人工处理，V3 写回仍待桌面验证。 |
| 桌面 CLI 路线 | [desktop.py](../dfm_agent/desktop.py) 驱动工程副本、备份、CLI 会话、原生 DRC 和 Gerber；Windows 一键入口为 [run_windows.bat](../scripts/desktop/run_windows.bat) 和 [run_windows.ps1](../scripts/desktop/run_windows.ps1)。默认 `offline` 模式离线写回后桌面复验，`cli` 模式在客户端修改；Windows 实机闭环待实测。 |
| 输出与体验入口 | [cli.py](../dfm_agent/cli.py) 输出 JSON 和 `--format text` 中文摘要；[render.py](../dfm_agent/render.py) 生成 SVG 板图；[report_html.py](../dfm_agent/report_html.py) 生成内嵌 SVG 的中文 HTML；[quickstart.py](../dfm_agent/quickstart.py) 串联原创演示的检查、试算、写回、复检和报告。 |
| MCP 服务器 | [mcp_server.py](../dfm_agent/mcp_server.py) 提供标准库 stdio MCP，由 Codex、Claude Code、Cursor 等宿主调用；五个工具是 `dfm_stats`、`dfm_check`、`dfm_fix_plan`、`dfm_render_svg`、`dfm_report_html`。修复工具仅内存试算，报告新增文件，宿主真实接入仍待验证；配置见 [mcp.md](mcp.md)。 |
| 独立 Agent 客户端 | [agent/client.py](../dfm_agent/agent/client.py) 封装 OpenAI 兼容接口与函数工具，预置 DeepSeek、通义（DashScope）、智谱（GLM）、Kimi（Moonshot）四家国产厂商；均待 key 和真实服务调用验证。[agent/runner.py](../dfm_agent/agent/runner.py) 编排统计、检查、BOM、修复试算及规则解释，生成中文 Markdown；无 key 或服务失败时明确标记离线模板。 |
| BOM 辅助支路 | [bom/__init__.py](../dfm_agent/bom/__init__.py) 提取或导入 BOM，按本地库存快照检查；[data/jlc_parts_snapshot.csv](../data/jlc_parts_snapshot.csv) 为手工演示数据，不是实时库存或报价。Agent 可调用此支路。 |

## 工艺档与规则范围

主 CLI 支持 `--profile auto|2layer|4layer|6layer`：自动模式结合工程层配置与实际铜层逐板选档，≤2 层选双层、3–4 层选四层、≥5 层选六层；超过六层需按实际叠层复核。`--edge cnc|vcut` 选择板边工艺，`--process fpc` 为线宽和间距应用铜厚相关柔性板阈值；不表示完整 FPC 工艺审查。各入口暴露的参数不同，例如 MCP 当前只暴露显式层档及板边选项。

当前配置的 19 个规则 ID 如下；引擎另生成 `outside_board` 板外铜告警。几何近似与阈值来源见 [rules.md](rules.md)。

| 范围 | 规则 ID |
| --- | --- |
| 走线与铜间距 | `min_track_width`、`min_clearance`、`pad_track_clearance` |
| 孔与焊环 | `min_via_hole`、`min_via_annular_ring`、`min_pth_annular_ring`、`via_hole_spacing`、`pth_hole_spacing` |
| 板边 | `copper_to_board_edge`、`via_board_edge` |
| 阻焊与丝印 | `solder_mask_bridge`、`min_silk_width`、`min_silk_height`、`silk_outside_board`、`silk_on_board_edge`、`silk_pad_overlap` |
| 拓扑近似与区域 | `acute_trace_angle`、`isolated_short_trace`、`keepout_violation` |

## 修复与验证边界

安全闸门检查目标违规是否消除、违规数量是否不增、是否新增或恶化铜间距违规、网络名及走线/过孔坐标快照是否一致；插件焊盘另有保守邻铜检查。候选通过后标记 `applied`，失败标记 `rolled_back`，无法自动处理的项标记 `manual_review`。增量复检用于候选评估，最终仍执行全板规则审计。`network_unchanged` 是模型快照比较，不是原生网表或电气连通性证明；具体实现和局限见 [fix.md](fix.md)。

离线写回通过 `fix --apply -o` 显式生成独立副本；默认只做内存试算。桌面路线计划运行原生 DRC 与 Gerber 导出，但已有本机探测存在工程未就绪及接口不支持等阻塞；mock 测试、dry-run、离线零违规均不能代替真实桌面验证。Gerber 保存可能需要用户操作对话框，详见 [desktop-verify.md](desktop-verify.md)。AI 层读取确定性结果并编排工具，模型解读不改写规则结论。
