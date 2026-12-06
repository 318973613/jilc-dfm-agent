# 编程智能体接入：MCP stdio 与 jlc-dfm-check 技能

路径约定：`${EPRJ3_SKILL_DIR}` 为本机 easyeda-eprj3 技能目录；`${CLI_SKILL_DIR}` 为本机 easyeda-cli 技能目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

核查日期：**2026-12-04**。服务器仅使用 Python 标准库，运行时无需 MCP SDK、Node、
桌面客户端或模型密钥。Codex、Claude Code、Cursor 通过本地子进程调用同一组工具。

## 安装与启动

Python 3.10+，在仓库根目录运行：

```bash
python -m pip install -e .
dfm-agent-mcp --help
# 模块方式等价；需要先安装包，或在仓库目录运行。
python -m dfm_agent.mcp_server --root /absolute/board-inputs --output-dir /absolute/dfm-results
```

`--root` 默认为启动进程的 cwd；`--output-dir` 默认 `reports/mcp`，相对路径基于 root。
配置客户端时始终填写绝对路径，避免不同工作目录造成误读。服务器 stdout 只发协议消息，
每条响应后 flush，诊断输出到 stderr；没有启动横幅。关闭 stdin 即退出。
命令启动后等待 stdin 是正常现象，不是卡住。

### 无客户端离线握手体验

安装后在可写临时目录执行，`mcp-demo` 须为全新目录：

```bash
python -m dfm_agent try --format eprj3 -o mcp-demo
python -m dfm_agent.mcp_server --root "$PWD/mcp-demo" --output-dir "$PWD/mcp-results"
```

将下文 JSONL 示例中的 `project` 改为 `demo.eprj3` 后逐行输入，即可完成握手、列出
8 个工具并检查生成的工程，无需模型或桌面客户端。按 EOF 结束服务器；也可将 JSONL
保存到文件后用 stdin 重定向输入。`dfm-agent-mcp` 可替代模块启动命令。

## 协议版本与边界

本实现**固定兼容 MCP `2025-11-25`**，实现 `initialize`、
`notifications/initialized`、`ping`、`tools/list`、`tools/call`。
使用 UTF-8、逐行 JSON-RPC 2.0；不是 LSP 的 Content-Length 帧，也不接受批量数组。
依据官方 [Lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)、
[stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
与 [Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)。

核查时官方 [latest](https://modelcontextprotocol.io/specification/latest) 指向
[2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28)，已采用无状态、
逐请求能力协商。本项目按本任务要求保留 initialize 生命周期，**不宣称支持此新版**。
按旧版规范的版本协商规则，客户端请求其他版本时，返回服务器实际支持的 `2025-11-25`；
客户端若不支持该版本，应断开。需使用仍支持此兼容版本的客户端。

不宣告 resources/prompts/logging/subscriptions/tasks 能力，不主动发请求。
必须先握手并发送 initialized 通知；ping 可在握手前调用。通知不回包，
带工具调用内容的通知也不会执行工具。请求错误使用 JSON-RPC error；路径/解析/生成失败
返回 `result.isError=true` 的文本。违规本身不是工具错误。
单条输入消息上限为 1 MiB，过长消息返回 parse error 后仍能处理后续消息。

## 工具与参数

共 8 个工具，新增 `dfm_diff` 为只读版本对比。除 `dfm_diff` 使用 `old_project`、`new_project` 外，其余工具要求 `project`：root 内 `.json` Board 文件、只读 `.eprj2` SQLite / `.epro2` 文件，
或 `.eprj3` 目录。后者为 best-effort 解析，无法识别时返回错误。
`dfm_check` 另接受可选 `tier`：`all`（默认）返回全部检查项，`limit` 返回 `below_limit`，并保留半孔专用复核及 CNC 工艺冲突项；`tier_counts` 始终统计筛选前两档数量。智能体应先处理 `below_limit`；`below_recommended` 表示达到已知极限但低于推荐值，或无独立极限依据；需人工复核，不能据此承诺可生产或断言必须修改。
`profile` 可选 `auto`/`2layer`/`4layer`/`6layer`；`dfm_check` 与 CLI check 一致默认 `auto`，按检测铜层选择；修复和输出工具仍默认 `2layer`。
`edge` 为 `cnc`（默认）/`vcut`；`process` 为 `standard`（默认）/`fpc`。
除 `dfm_stats`、`dfm_diff`、`dfm_manual_guide` 外均接受这三个参数；
`dfm_manual_guide` 沿用自动层数 `auto` 与 standard 工艺，另接受 `edge` 覆盖。
除 `dfm_stats` 外均接受可选 `process_option="castellated"`；省略时不启用专用替代。
`dfm_diff` 与 CLI diff 相同，固定自动层数/CNC/standard，不接受 `edge` 覆盖。
除 `dfm_stats` 外，所有工具均接受 `net_canonicalize`；除 `dfm_stats`、`dfm_diff` 外接受 `recommend_source`，默认值见下表。

| 工具 | 额外参数 | 返回 |
| --- | --- | --- |
| `dfm_stats` | 无 | 对象数、最小尺寸、铜层、mm 单位 |
| `dfm_check` | `profile`、`edge`、`process`、`process_option`、`tier`、`strict_coverage`、`profile_compare`；两项策略参数 | `profile_hint`（适用时）、分档计数、筛选后的检查项、测量值、阈值、来源、严重度、`coverage`（逐板及汇总） |
| `dfm_diff` | 必填 `old_project`、`new_project`；可选 `pcb`、`format`（json/md，默认 json）、`net_canonicalize`、`process_option` | 两个版本间新增、已解决和仍存在的违规；只读，不写文件 |
| `dfm_fix_plan` | `profile`、`edge`、`process`、`process_option`；两项策略参数 | `dry_run: true`、plan、内存 verification、`manual_suggestions` |
| `dfm_fix_apply_copy` | 必填 `output`；profile/edge/process、process_option；两项策略参数；可选 `accept_moves`（布尔或对象 ID 列表） | 新工程副本路径、已应用/人工动作、磁盘复检前后违规数 |
| `dfm_manual_guide` | 可选 `pcb`、`edge`、`process_option`；`accept_moves` 布尔，默认 false；`format` 为 md/json，默认 json；`as_is`、`writer_audit`、`profile_compare`；`net_canonicalize`、`recommend_source` | 试算或当前输入的清单、孔卡/铜卡及计数、适用的 `profile_hint`；只读 |
| `dfm_render_svg` | 必填 `output`；profile/edge/process、process_option；两项策略参数 | 新 SVG 的绝对路径、字节数、source |
| `dfm_report_html` | 必填 `output`；profile/edge/process、process_option、profile_compare；两项策略参数 | 新 HTML 的绝对路径、字节数、source |

成功结果同时提供 JSON `structuredContent` 与序列化该对象的 `content[0].text`；
`dfm_manual_guide` 的 `format=md` 将文本改为 Markdown，仍保留 JSON `structuredContent`。
`dfm_diff` 也保留 JSON `structuredContent`；`format=md` 时只将正文改为 Markdown。用户改板后
想知道哪些问题已解决、是否引入新问题时，用它比较修改前后的工程；两个输入都只读，且不创建报告文件。
例如：`{"old_project":"before.eprj2","new_project":"after.eprj2","format":"json"}`。
`dfm_fix_plan` 不写回、不导出修改后的工程；`applied` 仅代表内存试算通过。
`dfm_fix_apply_copy` 仅支持 `.eprj2` / `.epro2` 文件与 `.eprj3` 工程目录，输出须与输入
同后缀。它调用现有 writer，将安全动作写入全新副本并重新解析、离线复检所有 PCB。
返回 `applied_actions`（实际写入）、`manual_actions`（含安全闸门拒绝、无法映射的动作），
动作以 `pcb_index` 区分 PCB；`violations_before` / `violations_after` 是输入/磁盘副本的
违规总数，包含指定 profile/edge/process。若所有候选动作均无法映射，`output=null`，应用列表为空，
前后数量相同，不生成副本。`desktop_verified=false`：**写副本≠桌面验证**，仍需客户端打开、
原生 DRC 与 Gerber 检查，不能把内存试算数量当作写入结果。
SVG 含对应配置的违规标注。HTML 使用受控临时 Board 快照生成，不自动查找邻近 BOM，
也不调用模型；页面标注快照来源名，工具返回的 `source` 才是原始工程绝对路径。
原生 DRC、BOM 与实时库存不在 MCP 工具范围内。

### CLI 新增策略与 MCP 参数边界

`dfm_check` 与 `dfm_manual_guide` 已复用 CLI 的 `profile_hint` 适配器：auto + standard 且保留 FPC 迹象时自动返回提示，不自动切换工艺。`profile_compare="fpc"` 显式对同一输入 PCB 只读复检 FPC 1oz/0.5oz，返回新增、消失、保留、分级变化计数与完整 `rows`。`dfm_report_html` 同样接受此参数，报告内显示对照；其默认 profile 仍为 2layer。`process=fpc` 是单次指定工艺检查。对照始终基于输入几何，不能与 guide 默认修复试算后的剩余数混用，也不能按最少告警选择订单铜厚。

`dfm_manual_guide` 默认仍生成内存修复试算清单；`as_is=true` 直接检查当前输入，不做修复试算，返回 `state="input_check"`。此时禁止 `accept_moves=true`；false 或省略均表示不接受位移。`writer_audit="fix.json"` 必须配合 `as_is=true`，路径限定在 root/output-dir，复用 CLI 校验审计输出路径与 PCB 序号，仅附 writer 拒绝原因；告警始终来自当前输入的 fresh check。非法类型、枚举、互斥组合、审计格式或路径/PCB 不匹配返回 JSON-RPC `-32602`。

JSON 每个 PCB 包含 `hole_cards` / `copper_cards`、`hole_card_count` / `copper_card_count` 及对应 `hole_coverage_count` / `copper_coverage_count`，保留完整 items 和分档；md 同样展示任务卡及适用的 FPC 提示。卡片组织不代表减少违规。详见[清单数据与落盘模式](guide.md)。

codex272 真实 JSONL stdio（initialize → initialized → tools/list → tools/call）实测：首轮 06（F04）默认出现 `profile_hint`，基线 253 条；显式 FPC 对照 1oz/0.5oz 为 101/1 条，消失 152/252、保留 101/1、新增均 0、分级变化 28/0，与 CLI 一致。fieldtest3 05 的 `as_is=true` 为 828 条，80 张半孔卡覆盖 160 条，88 张铜卡覆盖 229 条；完整 guide JSON 与 CLI 一致。F04 guide 的 as-is + FPC 对照也与 CLI 一致。CLI check 展示值舍入到四位小数，MCP 保留检查原精度；此差异不影响计数。离线结果不代表桌面 DRC 或制造放行。

MCP 参数使用下划线命名，策略在每次调用内生效，覆盖初检、修复验证、磁盘复检与报告；调用结束或失败后恢复，不影响后续请求。

| MCP 参数 | 对应 CLI 选项 | 适用工具与默认值 | 行为 |
| --- | --- | --- | --- |
| `profile_compare` | `--profile-compare` | check/manual_guide/report_html；可选 fpc | 对输入 PCB 完整逐项比较 FPC 1oz/0.5oz；不切换基线工艺 |
| `as_is` | `--as-is` | 仅 manual_guide；布尔，默认 false | true 直接检查输入；与 accept_moves=true 互斥 |
| `writer_audit` | `--writer-audit` | 仅 manual_guide；可选 JSON 路径 | 必须 as_is=true；核对工程路径和 PCB，只附拒绝归因 |
| `strict_coverage` | `--strict-coverage` | 仅 `dfm_check`；布尔，默认 false | true 时逐板及汇总结果增加 `gate_failed = !coverage.complete`；覆盖不完整仍返回 `isError=false`，不使用进程退出码表达。省略或 false 保持原结果结构 |
| `net_canonicalize` | `--net-canonicalize` | 除 `dfm_stats` 外全部工具；布尔，默认 false | 仅在检查模型内按本板 NET 表唯一大小写匹配归一化，不写回网络名 |
| `recommend_source` | `--recommend-source` | 除 `dfm_stats`、`dfm_diff` 外全部工具；serviceguide（默认）/capability | 所有嵌套检查使用同一推荐来源 |
| `profile` | `--profile` | 除 stats/diff/manual_guide；check 默认 auto，其余默认 2layer | auto/2layer/4layer/6layer；diff 保持自身自动层数配置 |
| `edge` | `--edge` | 除 stats/diff；默认 cnc | cnc/vcut |
| `process_option` | `--process-option` | 除 `dfm_stats` 外全部工具；可选 castellated，省略时关闭 | 复用半孔规则与引擎 post_processors，贯穿修复安全验证和磁盘复检 |
| `process` | `--process` | 除 stats/diff/manual_guide；默认 standard | standard/fpc |

示例：`{"project":"demo.eprj3","profile":"4layer","recommend_source":"capability","strict_coverage":true}`。

网络身份诊断使用本板 NET 表唯一 casefold 声明证据，默认电气间距项可含 `net_identity: suspected_same_net` 与 `net_identity_evidence`，CLI 逐板结果还含 `net_name_conflicts`。缺表、缺匹配或声明歧义不推断；显式归一化只影响检查副本、不写回网络名，详见[网络身份说明](rules.md#网络名大小写身份诊断)。

capability 仅替换有明确数据的 standard 4/6 层 PTH 焊环推荐值 0.25→0.20 mm，独立加工极限不变；双层、FPC、无明确数据的自定义规则不变。初检、候选安全验证、复检与报告使用同一选择，详见[推荐来源说明](rules.md#插件孔焊环推荐来源)。既有 summary 实测：fieldtest3 06 默认修复后的同一原生内存板标注 46 条、归一化后 63→17、新增 0；六块四层板切换 capability 仅减少推荐级 16 条、极限 error 不变。上述是既有 CLI/离线模型实测，不是物理修复记录，详见[验收表](judging.md#要求与证据)。

槽孔胶囊模型由共同规则引擎执行，不需要额外 MCP 参数；完整 SLOT 的孔壁间距/孔到板边证据含长宽、角度、中心线、半径与 `geometry_model`。缺失信息及未支持孔形仍保留圆模型回退提示，孔到板边阈值仍为近似 warning，详见[实现](../dfm_agent/rules/drill.py)与[第三轮记录](field-test-3.md#槽孔胶囊模型已实现)。

### 半孔工艺：已验证

`process_option="castellated"` 显式开启半孔专用复核；默认 CNC 仅为已识别的候选加提示，
不豁免普通孔边/焊环检查。开启后仅满足条件的 CNC 候选替代相应普通项，返回 warning 级
`castellated_hole_review`，不代表制造通过。`edge="vcut"` 无需开启该选项就会对候选返回
`castellated_requires_cnc` error；`tier="limit"` 仍保留专用复核和冲突项。
全板 edge 无法表达逐边工艺，应确认半孔边 CNC，其他边的 V割拼板另行复核。

codex251 已验证：fieldtest3 的 05 原生四层工程经真实 JSONL stdio
`initialize → notifications/initialized → tools/list → tools/call`，省略 profile
（默认 auto）时，默认工艺、`process_option="castellated"`、`edge="vcut"` 分别为 **828/788/908** 项，
均与 CLI 默认自动层数一致；随后默认请求恢复 828 项。显式 `profile="2layer"`
时三组为 846/806/926，也与 CLI 显式 `--profile 2layer` 一致。
原生半孔 fixture 的检查、修复计划、副本磁盘复检、guide、diff、SVG/HTML 策略透传和请求隔离
由 MCP 测试覆盖；离线结果不等于桌面 DRC。

### 自动修复后的人工清单

自动修复后仍有剩余违规时，调用 `dfm_manual_guide` 生成给用户的人工清单。
已有修复副本时，`project` 使用副本路径；只做 dry-run 时可使用源工程，并说明清单基于内存试算。
例如：`{"project":"fixed-001.eprj3","pcb":"1","format":"json"}`。
`pcb` 接受名称或从 1 开始的序号（字符串），省略时逐板生成；Board JSON 同样支持选择。
工具复用 CLI `dfm-agent guide` 的 `run_cli` / `build_guide` / `render_markdown`，采用相同的自动层数
profile 与 standard 工艺；支持 edge=cnc/vcut，不接受 profile/process 覆盖。JSON 返回 `source`、`pcbs` 和剩余总数
`total`，各 PCB 含 `summary.categories`、`summary.workload_order`、对象定位、不能自动修复
的原因与 `manual_steps`。`format=md` 可直接向用户展示中文分类表与逐条操作步骤。

`accept_moves=false` 默认不接受建议位移；仅在用户已明确确认全部建议位移后传 true，
清单会列出确认位移试算后的剩余项。`as_is=true` 时直接检查输入且不能接受位移。此工具不写回任何文件、不创建输出目录，
无需 `output` 参数。人工处理完成后应重新检查，并在编辑器中复核网络连接及原生 DRC。

### 路径安全

- 读取范围固定在管理员/用户通过启动参数设置的 root，按路径组件验证，拒绝 `..`、
  越界绝对路径、符号链接、可检测的 Windows junction、特殊文件。
  `.eprj3` 子树也检查链接及特殊文件；`.eprj2` 由现有解析器以 SQLite `mode=ro` 打开。
- 相对 output 基于固定 output-dir，绝对 output 必须位于其中；可新增 `.svg` / `.html`
  或由副本修复工具新增同格式工程副本。
  拒绝覆盖任何已有文件，包括指向原文件的硬链接、符号链接和悬空链接。
  文件使用排他创建，不能 truncate 原文件。
- 输出不得进入原始 `.eprj3` 目录；启动参数也不能指定其内部为输出目录。
  副本修复还拒绝输出等于输入、任何已存在的输出，以及输出位于输入目录内
  （文件型输入按所在目录计算，目录型输入按工程目录计算），包括其子目录。
  目录在需要生成结果时才创建；stats/check/fix_plan/manual_guide 不创建输出目录。
- 不提供任意 shell、SQL、原地写工程或自定义 Python 调用；参数白名单与枚举在服务端验证。
- 这是本机路径约束，不是对恶意本机进程的操作系统沙箱。受信任的工作区应由同一用户管理；
  不应让其他进程在请求执行中替换目录。临时快照在系统临时目录创建并自动清理；
  发布的结果文件仅写入 output-dir。工具同步执行，不提供运行中取消。

## Codex

官方文档核对了配置位置、`[mcp_servers.<name>]`、`command` 和 `args`：
[Codex MCP](https://developers.openai.com/codex/mcp/)
（核查时跳转到 [ChatGPT Learn](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)）。

在 `~/.codex/config.toml` 添加，替换下面所有示意绝对路径：

```toml
[mcp_servers.jlc_dfm]
command = "/absolute/dfm-agent/.venv/bin/dfm-agent-mcp"
args = ["--root", "/absolute/board-inputs", "--output-dir", "/absolute/dfm-results"]
```

若使用已有 Python 环境，command 填该环境实际安装的脚本路径；Windows 通常是
`C:/absolute/dfm-agent/.venv/Scripts/dfm-agent-mcp.exe`。
运行 `codex mcp list` 或在 TUI 中 `/mcp` 检查。也可通过 CLI 添加：

```bash
codex mcp add jlc_dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results
```

## Claude Code

官方 [Add a local stdio server](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server)
确认 `claude mcp add [options] <name> -- <command> [args...]`；`--` 后全部传给服务器。

```bash
claude mcp add --transport stdio --scope user jlc-dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results
claude mcp get jlc-dfm
claude mcp list
```

`--scope user` 跨项目使用；若要项目配置，改成 `--scope project`，客户端写入项目
`.mcp.json`。在 Claude Code 内用 `/mcp` 确认连接及项目服务器审批状态。
不要将此命令写成远程 HTTP URL，此服务器只支持本地 stdio。

## Cursor

官方 [Cursor MCP 入口](https://cursor.com/docs/context/mcp) 在核查时重定向到
[Agents Window MCP 文档](https://docs.grok.com/build/agents-window/mcp)。该页面仍明确列出
项目 `.cursor/mcp.json`、全局 `~/.cursor/mcp.json`，以及 `mcpServers`、`command`、
`args` 的兼容格式；以下面向读取这些配置的 Cursor/兼容桌面环境，不推断云端支持。

项目根目录 `.cursor/mcp.json`（或全局 `~/.cursor/mcp.json`）：

```json
{
  "mcpServers": {
    "jlc-dfm": {
      "type": "stdio",
      "command": "/absolute/dfm-agent/.venv/bin/dfm-agent-mcp",
      "args": [
        "--root", "/absolute/board-inputs",
        "--output-dir", "/absolute/dfm-results"
      ]
    }
  }
}
```

保存后在客户端 MCP 设置中确认已启用，重新加载连接并查看 8 个工具。
Windows JSON 可用 `C:/...` 路径；若用反斜杠须写成 `C:\\...`。

## 调用示例与技能安装

提示智能体：“用 dfm_check 检查 board.eprj2，profile=4layer、edge=vcut；再给出
仅 dry-run 的修复计划，在指定输出目录生成全新 report-001.html。”

需要落盘修复时调用 `dfm_fix_apply_copy`，例如参数：
`{"project":"board.eprj2","output":"fixed-001.eprj2","profile":"4layer","edge":"vcut"}`。
输出目录须在输入文件所在目录之外，目标必须尚不存在；此操作不启动桌面客户端。

底层调用示例（下列四个 JSON 对象各占一行，不能整体包成数组）：

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"manual-test","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"dfm_check","arguments":{"project":"board.eprj2","profile":"4layer","edge":"vcut"}}}
```

仓库的 [`skill/SKILL.md`](../skill/SKILL.md) 是独立 `jlc-dfm-check` 技能，参考
[官方 easyeda-cli-skill 仓库](https://github.com/easyeda/easyeda-cli-skill) 的结构：
根目录 SKILL.md、YAML name/description、环境发现、命令、结果解释、桌面联动。
已先检查本地副本根目录的 README.md/SKILL.md 和 scripts/ 下的 .sh/.ps1/.cmd 检测器，
没有复制这些检测脚本或修改它们。
将本仓库 `skill/` 的内容复制到宿主支持的技能目录并命名为 `jlc-dfm-check`，
确保 SKILL.md 位于该文件夹根部；例如 Claude Code 使用 `~/.claude/skills/jlc-dfm-check/`。
技能和 MCP 安装相互独立；应保留 dfm-agent 仓库供桌面联动使用。

现有 `scripts/desktop/` runner 用于 `.eprj2` 的副本修复→手工保存→原生 DRC→Gerber 联动，
MCP 不执行该交互流程。不能把离线零违规或 dry-run applied 解读为已经保存、
已经通过客户端 DRC 或已经获得制造验收。

## 与官方技能联用（`.eprj3` 副本工作流）

MCP 用于读取、离线检查与新副本修复；`dfm_fix_plan` 只在内存试算。生成修复副本可调用
`dfm_fix_apply_copy`，或使用 [`skill/SKILL.md`](../skill/SKILL.md) 中的本地
`dfm-agent fix --apply -o <copy.eprj3>` 流程。写副本≠桌面验证，后续仍按以下流程复核。

1. 用官方 `easyeda-eprj3` 技能检查现有工程，再通过其格式校验：

   ```bash
   node <easyeda-eprj3-skill>/scripts/eda.js netlist --dir <source-project-dir> --out <review/netlist.json>
   node <easyeda-eprj3-skill>/scripts/validate.js --dir <source-project-dir>
   ```

   网表命令预期 JSON envelope `ok: true` 并生成 netlist JSON；格式校验预期
   `OK (0 errors, N warnings)`。`FAILED` 或非零退出时按报告处理或停止；该验证器检查
   `.eprj3` 工程目录和记录引用。需写 PCB 时，在工作副本使用技能已有客户端脚本入口：

   ```bash
   node <easyeda-eprj3-skill>/scripts/eda.js run --dir <working-copy-dir> --file <reviewed-edit.js> --pcb --save
   ```

   预期 JSON envelope `ok: true` 且保存完成；失败时查看 `error`，停止并重验副本。工程其他
   读取/写入依该技能记录的工作流，不手工猜测记录格式。来源：
   `${EPRJ3_SKILL_DIR}/SKILL.md`、
   `${EPRJ3_SKILL_DIR}/docs/workflow.md`、
   `${EPRJ3_SKILL_DIR}/docs/cli.md`。
2. 检查源工程，然后将安全闸门通过的更改写入新副本：

   ```bash
   dfm-agent check <source.eprj3> --profile <2layer|4layer|6layer> --edge <cnc|vcut>
   dfm-agent fix <source.eprj3> --apply --profile <2layer|4layer|6layer> --edge <cnc|vcut> -o <copy.eprj3>
   ```

   `check` 返回规则结果 JSON；发现违规不代表工具调用失败。`fix --apply` 应报告副本路径、
   动作验证和剩余违规。命令失败、目标副本不存在或动作被安全闸门拒绝时，查看错误与结果，
   不打开不完整副本；不要覆盖输入或现有文件。MCP 若返回 `isError=true`，先解决路径或
   解析错误，不继续写副本。
3. 用官方 EasyEDA CLI 校验副本中的完整 PCB `.epcb2` 源文件：

   ```bash
   <lceda-pro-or-easyeda-pro> format validate --file <copy.eprj3内的完整PCB.epcb2路径>
   ```

   预期顶层 `ok: true` 且 `value.ok: true`，同时查看 `value.summary`、`value.problems`。
   内层 `value.ok: false` 是校验失败，即便顶层 `ok` 为 true；按报告修复副本后重验。
   `.eprj3` 是文件夹工程，不能把目录或 manifest 传给 `format validate`。来源：
   `${CLI_SKILL_DIR}/SKILL.md`“Discover the editor API and file format”。
4. 依据 `easyeda-cli` 技能探测本机版本与会话，再打开副本：

   ```bash
   bash <easyeda-cli-skill>/scripts/detect-easyeda-cli.sh
   <cli> doctor
   <cli> open --path <copy.eprj3>
   ```

   预期 detector 的 `ok: true`、`doctor` 的 `connected: true` / `versionMatch: true`，以及
   `open` 返回 `ok: true` 和 `value.sessionId`。未连接时先打开桌面客户端再查；版本不匹配时
   重启客户端；若两个发行版都已安装，选择其一并全程使用同一 CLI。来源：
   `${CLI_SKILL_DIR}/SKILL.md` detector、doctor 与 open 章节。
5. 原生 DRC 和 Gerber 导出按当前客户端发现的 API 执行。先查询方法及签名，再按返回文档
   编写调用脚本，通过 `invoke` 执行；不得臆造命令名或方法参数：

   ```bash
   <cli> doc api --search Drc
   <cli> invoke --session <session-id> --code-file <verified-native-drc-script.js>
   <cli> doc api --search Gerber
   <cli> invoke --session <session-id> --code-file <verified-gerber-export-script.js>
   ```

   预期 `invoke` 顶层 `ok: true`，并检查 `value` 中的 DRC 明细或导出结果；确认 Gerber 文件
   确实存在且非空。API 未暴露相应功能、结果失败/为空、目标 PCB 未激活或必须进行 GUI 操作时，
   停止并报告具体未完成项，由用户按客户端提示处理。CLI 技能要求检查响应 `ok`，`invoke`
   还要检查 `value`，并核实导出文件在磁盘存在。

以上命令依据：`${EPRJ3_SKILL_DIR}/SKILL.md` 与
`${CLI_SKILL_DIR}/SKILL.md`。这些路径用于说明命令来源；其他安装位置
应以本机技能目录为准。`.eprj3` 结构校验、`.epcb2` 记录流校验、离线 DFM 和客户端原生
DRC 是不同检查，各自报告结果；不能把一个步骤的通过解释成其他步骤也通过。

## 验证与排错

```bash
python -m pytest -q tests/test_mcp*.py
python -m pytest -q
```

集成测试实际启动子进程，逐条交互验证 initialize→initialized→tools/list→
坏板 fixture 的 dfm_check，另覆盖规则配置、修复不落盘、SVG/HTML、协议错误恢复、
越界路径、符号/硬链接、拒绝覆盖及 stdin EOF 退出。

找不到命令时先确认客户端使用的 Python 环境；优先配置脚本绝对路径。
握手失败时检查双方是否支持 `2025-11-25`、是否误用 Content-Length、stdout 是否被启动脚本污染。
`isError=true` 时读取文本原因；报告重跑应使用新文件名。该项目没有在此次测试中实际启动
Codex/Claude/Cursor 或桌面客户端；文档配置经过官方格式核查，实际接入仍需本机连通验证。

## 真实端到端记录：Codex 使用 MCP 修复 EPRJ3 副本

[版本对比与人工清单真实记录](../samples/mcp_e2e/codex_gpt-6.1-sol_diff_guide.md)：2026-12-06，Codex CLI 0.174.0 + gpt-6.1-sol 真实调用 `dfm_check` → `dfm_fix_apply_copy` → `dfm_diff` → `dfm_manual_guide`，初检 4 项、副本 4→2、已解决 2 / 新增 0 / 仍存在 2，桌面 DRC 未执行。

2026-12-05 使用 Codex CLI 0.174.0、gpt-6.1-sol 实际运行嵌套 codex exec；复用 Codex 正常配置，仅通过 -c 覆盖 mcp_servers.dfm.command=python 与 mcp_servers.dfm.args，启动 python -m dfm_agent.mcp_server --root /tmp --output-dir /tmp/mcpdemo-mcp-results。运行未读取、记录或输出密钥。完整模型回复与调用摘要见样例 [codex_gpt-6.1-sol_fix_copy.md](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)。

演示工程由 python -m dfm_agent try --format eprj3 -o /tmp/mcpdemo 生成。该命令的输出目录内，实际可读写的工程为 demo.eprj3；MCP 应直接使用 /tmp/mcpdemo/demo.eprj3 作为输入；外层生成目录无需改名（历史运行曾改名为 mcpdemo.eprj3）。profile=2layer、edge=cnc 下，Codex 先调用 dfm_check 得到 4 项违规，再调用 dfm_fix_apply_copy 写出 /tmp/mcpdemo-mcp-results/mcpdemo-fixed.eprj3，工具报告 4→2；实际应用 track:0 线宽 0.0508→0.127 mm、via:0 外径 0.3302→0.5 mm 两项，另有 2 项需人工处理。随后 dfm_check 对输出副本复检为 2 项。

离线 CLI 对照一致：源工程 check 为 4 项，fix --apply 报告 4→2 且应用相同两项动作；其副本 check 为 2 项，MCP 输出副本经 CLI check 也为 2 项。剩余为走线铜到板边间距不足与钻孔孔壁到板边警告；后者限值是近似值，不是已核实的官方钻孔限值。MCP 返回 desktop_verified=false；本次未执行桌面原生 DRC。

排错也记录在样例中：直接将没有 .eprj3 后缀的外层目录交给 MCP 时，工具如实返回 input directory must be an .eprj3 project；首次复检用短文件名时，工具按 root=/tmp 查找并报 FileNotFoundError。改用实际 .eprj3 工程目录及工具返回的输出路径后，三个预期阶段均获得成功结果。副本输出路径需计入配置的 output-dir；相对路径按 root 解析。

## 人工移动建议

`dfm_fix_plan` 顶层及 `plan.manual_suggestions` 返回人工项的只读几何建议；
`dfm_fix_apply_copy.manual_suggestions` 返回相同结构，并用 `pcb_index` 标明来源 PCB。
每项包含 `rule_id`、`object`、`status` 和 `reason`；`computed` 项另含 `move` 与
`fixed_reference`。`move` 提供 `delta_mm` / `delta_mil`、`target_mm` / `target_mil`，
位移和目标坐标按六位小数向满足约束的方向安全取整，负零归一为零；JSON 数字不保证尾随零。
`unavailable` 项说明无法可靠计算的原因。

Agent 工作流：**先展示建议 → 等待用户明确确认 → 再调用副本修复工具**。

1. 调用 `dfm_fix_plan`，向用户展示 `manual_suggestions` 中每项的 `object`、`rule_id`、
   `status`、`reason`，以及 `move.delta_mm` 的 Δx/Δy、目标坐标、固定参照和复核提示。
   `unavailable` 项只说明原因，不承诺可执行。
2. 等待用户明确确认全部或指定对象的建议位移。一般的检查/修复授权不代表接受位移；
   未确认时省略 `accept_moves`（默认 false），不得自行推断确认。
3. 需用户明确确认后才可传入 `accept_moves` 调用 `dfm_fix_apply_copy`：`true` 接受全部建议，
   `["track:1", "via:1"]` 这样的对象 ID 列表仅接受指定对象。
   ID 从 0 开始，按每个 PCB 分别匹配；多 PCB 工程应展示 `pcb_index` 并明确同名 ID 的影响。
   `false`、空列表或省略均不接受位移。计划和执行使用同一源工程、profile/edge/process、process_option 及两项策略参数；
   若工程或建议变化，重新展示并确认。
4. 读取 `applied_actions`、`manual_actions` 和磁盘复检数量。接受位移复用 CLI
   `--accept-moves` 的 `apply_plan` 逻辑，仍须通过连通性、板框、新增违规及 writer 写回闸门；
   确认不保证执行成功。建议本身不属于已应用动作，不能绕过闸门直接改坐标。

例如，仅在用户确认 `track:1` 后调用：

```json
{"project":"board.eprj2","output":"confirmed-001.eprj2","accept_moves":["track:1"]}
```

输出必须为全新副本；原工程只读。后续仍需复核网络连接、元件关联、其他间距与原生 DRC，
`desktop_verified=false` 不表示桌面验证完成。

### 人工确认位移的 stdio 实测

2026-12-05 使用独立 MCP stdio 子进程完成 initialize → initialized → tools/list，
对生成的 demo.eprj3 调用 `dfm_fix_plan` 获取两项 computed 建议，然后分别写入全新副本：

| 参数 | 违规（源工程 → 磁盘副本复检） |
| --- | --- |
| `accept_moves: true` | 4 → 0 |
| 省略 `accept_moves` | 4 → 2 |

两份副本均再经 MCP `dfm_check` 核对；原工程 SHA-256 始终不变。
`tests/test_mcp_accept_moves.py` 另覆盖 EPRJ2/EPRJ3、false、空列表、按 ID 接受和非法参数。

### dfm_check 覆盖状态

`dfm_check` 在结构化结果及文本 JSON 中透传 `coverage: {complete, unsupported, affected_rules}`。多 PCB 返回 `pcbs[].check.coverage` 及顶层汇总，不对不同板的合并几何运行检查；原有单板结构保持不变。`tier=limit` 仅筛选违规，不筛选覆盖状态。覆盖不完整属于检查结果，工具调用仍成功；消费方应主动检查 `coverage.complete`，不能将 `violations: []` 解释为完整通过。字段语义及 SARIF/HTML 表示见[报告说明](report.md#检查覆盖完整性)。
