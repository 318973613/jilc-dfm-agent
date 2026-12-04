# AI 辅助 DFM 检查与自动修复 Agent

#嘉立创EDA AI生态热身赛

面向嘉立创 EDA 专业版 PCB 工程的 Python 原型：读取工程或离线夹具，执行确定性 DFM 检查、BOM 可采购性检查，规划局部修复，再由规则引擎验证。AI Agent 负责自然语言交互、工具调用和中文解释，规则引擎负责判定。

当前可运行的是**离线检查与内存修复试算**，不写回真实工程。已提供 SVG 预览、单文件 HTML 报告及 Windows 一键桌面验证脚本；桌面自动修复、原生 DRC 复验和 Gerber 落盘仍待用户桌面实测。项目不是厂家生产审核工具；规则阈值、几何近似和未验证项见[规则说明](docs/rules.md)。

## 架构与双路径

```mermaid
flowchart TD
    U[用户：工程与自然语言需求] --> C[Python CLI / Agent]
    C --> A[路径 A：离线解析]
    A --> A1[Board JSON / eprj2 SQLite]
    A1 --> B[统一毫米 Board 模型]
    B --> R[确定性 DFM 规则引擎]
    R --> F[修复规划与内存副本验证]
    F --> O[JSON / SVG / HTML与Markdown报告 / 人工复核项]
    C --> M[OpenAI 兼容模型或离线模板]
    M --> R
    C --> Q[BOM 提取与本地库存快照检查]
    Q --> O
    C -.-> D[路径 B：Windows 一键桌面验证]
    D -.-> E[待验证：工程写回 / DRC / Gerber]
```

- **路径 A（可运行）**：无需 EDA 桌面或模型密钥，读取 Board JSON 和 `.eprj2` SQLite PCB 数据，归一到毫米，输出统计、违规及修复试算结果。解析覆盖及原生几何局限见[解析文档](docs/parser.md)。`.eprj3` 目前只有目录 JSON 遍历原型，尚无真实样本验证，不能当作已支持格式。
- **路径 B（待桌面验证）**：`desktop --dry-run` 生成计划；`scripts/desktop/run_windows.ps1` 提供工程副本、备份、修改与复验的入口。本机曾出现会话失效和 DRC `UNSUPPORTED`，真实改板、保存和导出尚未闭环。操作步骤与 API 核验记录见[桌面验证](docs/desktop-verify.md)。

实现与目标设计需区分阅读：[方案设计](docs/design.md)包含后续目标，[环境记录](docs/env-setup.md)记录本机验证，[调研](docs/research.md)登记来源。`network_unchanged` 只比较现有模型中的网络名与走线/过孔坐标，不等于原生网表或电气连通性证明。

## 安装

要求 Python 3.10+；CI 已配置 3.10、3.11、3.12 矩阵，远端结果待核验。运行时仅使用 Python 标准库，无第三方运行依赖；构建后端为 setuptools，开发依赖为 pytest。

在仓库根目录执行（以下使用 Bash）：

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
# 需要运行测试时安装开发依赖
python -m pip install -e '.[dev]'
dfm-agent --help
```

Windows 可用 `.venv\Scripts\Activate.ps1` 激活环境。安装后 `dfm-agent` 与 `python -m dfm_agent` 调用同一入口。BOM 的默认快照和 Agent 的报告目录相对当前工作目录，因此以下演示从仓库根目录运行；在其他目录调用 BOM 时显式指定 `--snapshot`。

## MCP 服务器与 skill/

安装后可用 `dfm-agent-mcp` 或 `python -m dfm_agent.mcp_server` 启动标准库 stdio 服务器，无需桌面客户端或模型密钥。提供五个工具：`dfm_stats`、`dfm_check`、`dfm_fix_plan`、`dfm_render_svg`、`dfm_report_html`；修复仅在内存中试算，报告只新增文件，拒绝覆盖工程或已有输出。协议固定兼容 MCP `2025-11-25`，客户端须支持该版本。

以下每个客户端各一行配置；将 `/absolute/...` 换成实际绝对路径，脚本须已安装在指定虚拟环境中：

- Codex：`codex mcp add jlc_dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results`
- Claude Code：`claude mcp add --transport stdio --scope user jlc-dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results`
- Cursor：在项目 `.cursor/mcp.json` 写入 `{"mcpServers":{"jlc-dfm":{"type":"stdio","command":"/absolute/dfm-agent/.venv/bin/dfm-agent-mcp","args":["--root","/absolute/board-inputs","--output-dir","/absolute/dfm-results"]}}}`。

独立技能 [`skill/SKILL.md`](skill/SKILL.md) 名为 `jlc-dfm-check`，包含 MCP 优先、CLI 备用、结果解释及桌面复核流程。将 `skill/` 内容复制到宿主支持的技能目录下的 `jlc-dfm-check/`（例如 Claude Code 的 `~/.claude/skills/jlc-dfm-check/`），保留仓库供桌面脚本使用；技能安装与 MCP 配置相互独立。Windows 脚本路径、权限边界、完整配置与排错见 [MCP 接入文档](docs/mcp.md)。子进程协议集成测试已通过，Codex / Claude Code / Cursor 的真实客户端接入仍待本机验证。

## 快速开始

```bash
dfm-agent stats tests/fixtures/bad_board.json
dfm-agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc
dfm-agent fix tests/fixtures/bad_board.json --dry-run
dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv
# 强制使用离线模板，不访问模型服务
OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'
dfm-agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc > /tmp/check.json
dfm-agent render tests/fixtures/bad_board.json --check /tmp/check.json -o /tmp/board.svg
dfm-agent report tests/fixtures/bad_board.json --profile 2layer --edge cnc -o /tmp/report.html
python -m pytest -q -rs
```

`stats/check/fix/bom` 默认输出 JSON，毫米数值展示保留至 4 位小数；`check/fix --format text` 可输出中文摘要；`agent` 输出报告路径，并写入 `reports/bad_board_agent_report.md`。当前即使发现违规，成功完成检查的命令也返回 **0**；不能将退出码 0 理解为“可生产”，应检查 `violations`。

需要可分享的单文件中文报告时运行 `dfm-agent report tests/fixtures/bad_board.json --profile 2layer --edge cnc -o report.html`；报告内嵌响应式样式和 SVG 板图，并列出检查结果与修复闸门。追加 `--agent` 可加入中文解读，无密钥时使用明确标记的离线模板。详见 [HTML 报告说明](docs/report.md)。

`check`、`agent`、`report` 支持 `--profile 2layer|4layer|6layer` 和 `--edge cnc|vcut`；未指定 profile 时依层数参数选择（默认 2layer），板边默认 cnc。Agent 的检查、规则解释和修复工具共用所选阈值。独立 `fix` 使用 `--layers`、`--copper`、`--rules`，目前没有 `--profile/--edge`。

`render` 生成解析几何的 SVG，`--check` 叠加已有检查结果；`--png` 需要可选 cairosvg 或系统 rsvg-convert。SVG 不是原生 PCB 或 Gerber。详见[预览说明](docs/render.md)。

Windows 在仓库根目录的 PowerShell 中执行（需 Python 3.10+ 和嘉立创 EDA 专业版）：

```powershell
# 先生成流程计划
.\scripts\desktop\run_windows.ps1 -ProjectPath 'C:\工程\主板.eprj2' -DryRun
# 在工程副本上运行桌面验证；可用 -CliPath 指定客户端可执行文件
.\scripts\desktop\run_windows.ps1 -ProjectPath 'C:\工程\主板.eprj2'
```

脚本已提供，但 **Windows GUI 实机闭环待用户桌面实测**。本地 mock 工作流通过不等于真实写回、保存、DRC 或 Gerber 已成功。操作与产物见 [Windows 指南](docs/user-guide-windows.md)和[桌面验证](docs/desktop-verify.md)。

`fix --dry-run` 输出 `plan` 和 `verification`：`applied` 表示在内存副本中通过现有规则闸门，`manual_review` 表示需人工复核，`rolled_back` 表示候选变更未通过验证。当前 `fix` 不带 `--dry-run` 也只在内存中运行；尚无工程写回功能。

BOM 快照 `data/jlc_parts_snapshot.csv` 是 10 行手工演示数据，`is_sample=true`，**不是实时库存或报价**。扩展件贴片费配置为 `null`、来源待核实；不会自动替换器件。支持 BOM JSON 或从 `.eprj2` 提取 PCB 元件属性。

## 至少 3 个可运行测试

在仓库根目录安装并运行（Python 3.10+，无需桌面或模型密钥）：

```bash
python -m pip install -e '.[dev]'
python -m pytest -q tests/test_cli_smoke.py
python -m pytest -q -rs
```

2026-12-04 在 Python 3.12.16 实际执行，安装成功行为 `Successfully installed dfm-agent-0.1.0`；两条测试命令的真实输出摘要分别为：

```text
31 passed in 4.46s
164 passed in 15.07s
```

本次没有跳过项；耗时会随环境变化。以下五例均由 [tests/test_cli_smoke.py](tests/test_cli_smoke.py) 使用 subprocess 实际运行，每例分别覆盖模块入口和安装后的 `dfm-agent`，对应 10 项测试；该文件还含中文摘要、vendor 离线降级、SVG 等测试，共 31 项。表内命令均预期退出码 0。

| 用例 | 命令 | 输入 | 预期输出与断言 |
| --- | --- | --- | --- |
| 对象统计 | `dfm-agent stats tests/fixtures/bad_board.json` | PCB JSON 夹具 | JSON：`units=mm`；3 条走线、1 个过孔、0 个焊盘、1 条文字、1 个板框；最小线宽 0.08 mm、孔径 0.3 mm |
| DFM 检查 | `dfm-agent check tests/fixtures/bad_board.json` | 同一 PCB 夹具，默认双层 1oz | `violations` 含 `min_track_width`、`min_clearance`、`min_via_annular_ring`；线宽违规定位 `track:0`，含实测值和来源 |
| 修复试算 | `dfm-agent fix tests/fixtures/bad_board.json --dry-run` | 同一 PCB 夹具 | `plan.actions` 非空；`verification` 含 `applied` 与 `manual_review`；违规数减少、`network_unchanged=true`；输入文件字节不变 |
| BOM 检查 | `dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv --output /tmp/dfm-bom.json` | BOM JSON + 手工库存 CSV | `is_sample=true`；R1 缺编号、C1 零库存、U1 封装不符；`--output` 文件保存导入 BOM，标准输出为检查报告 |
| Agent 离线降级 | `OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'` | PCB 夹具 + 中文请求，无密钥 | 输出“报告已写入”；Markdown 含原始需求、违规摘要、修复计划及 `dry-run` 说明 |

前三例也已单独运行；下列为真实输出摘录，复现时预期得到这些关键字段或行（违规数仅对应当前夹具与规则版本）：

```bash
dfm-agent stats tests/fixtures/bad_board.json
```

```text
  "counts": {
    "tracks": 3,
    "vias": 1,
    "pads": 0,
    "texts": 1,
    "board_outline": 1
  },
  "min_track_width_mm": 0.08,
  "min_via_hole_mm": 0.3,
```

```bash
dfm-agent check tests/fixtures/bad_board.json --format text
```

```text
DFM 检查摘要
规则配置：2layer / cnc；单位：mm
发现违规：6 条（离线规则结果）
- track:0：min_track_width
  测量 0.0800 mm；阈值 0.1270 mm
```

```bash
dfm-agent fix tests/fixtures/bad_board.json --dry-run --format text
```

```text
修复试算摘要（dry-run，未写回工程）
违规：6 → 5 条
试算通过：1；人工复核：5；已回滚：0
网络连接保持不变：是
```

冒烟测试在临时目录运行，显式清空密钥；BOM 路径为绝对路径，不依赖桌面或外部网络。GitHub Actions 已配置 Python 3.10/3.11/3.12 的完整 pytest 矩阵，本次未核验远端运行结果。真实 EDA 示例工程不随仓库提供；相关测试发现本机路径不存在时 `skip`，不会把缺样本视为通过验证。用 `-rs` 查看跳过原因。

2026-12-04 重新核对本机五个官方示例：三块含 PCB 的工程实际检查所得 `violations` 与 `samples/*/check.json` 一致，基线为 `2layer + cnc`；FPC 存档另含工艺范围说明。另两块工程解析报错，未执行 PCB 检查：

| 样例 | 当前结果 | 边界 |
| --- | --- | --- |
| [quickstart](samples/quickstart/check.json) | 6 条 `min_pth_annular_ring` warning | 插件孔焊环约 0.19939 mm，低于建议 0.25 mm、高于极限 0.18 mm；不是硬极限超标 |
| [FPC 补强](samples/fpc-reinforcement/check.json) | 0 条 | 只表示当前规则未检出问题 |
| [彩色丝印](samples/color-silkscreen/check.json) | 0 条 | 同上 |
| [3D 外壳](samples/3d-shell/check.json)、[面板打印](samples/panel-print/check.json) | 保存的 violations 均为 0 条 | 两者均无 PCB 文档，解析报错；未执行 PCB 检查，不能算通过 |

插件孔焊环规则只检查有孔且有尺寸的焊盘，尚未区分孔镀铜和槽孔。更多统计见[解析文档](docs/parser.md)。零违规不等于制造验收；`bad_board` 是故意违规的测试夹具，不属于上述官方示例。

本次本地执行 `python -m pytest -q -rs`：**164 passed，0 skipped**（2026-12-04，Python 3.12.16），包括 MCP 子进程集成与变异基准测试；其他机器缺少官方示例时可能跳过相关测试。

## 变异基准：准确性、修复率与性能

以下数字引用 [docs/benchmark.md](docs/benchmark.md)，并逐项核对 [benchmarks/results.json](benchmarks/results.json)；其中登记的规则、修复与解析代码 SHA-256 与当前文件一致。固定种子 `20261204`，三块官方示例基底、七类规则，每板每类注入 3 个缺陷与 3 个合格对照。

| 变异基准指标 | 已记录结果 |
| --- | --- |
| 标注范围内检测准确性 | 七类规则各 TP=9、FP=0、FN=0、TN=9；各类 Precision / Recall / F1 均为 100.0% |
| 线宽、过孔焊环自动修复复检通过率 | 各 9/9（100.0%） |
| 插件孔焊环自动修复复检通过率 | 3/9（33.3%）；其余由保守邻铜闸门转人工复核 |
| 三块变异板检查中位数（各 5 次） | quickstart 0.037454 s；彩色丝印 0.091299 s；FPC 0.008277 s |
| 稀疏合成 2000 / 10000 条走线检查中位数 | 0.075792 / 0.399477 s |
| 密集合成 2000 / 10000 条走线检查中位数 | 0.467171 / 2.966806 s |

这是**变异基准**，不是全板准确率、真实工程缺陷分布或制造验收。未标注交互告警单列，不计入上述 P/R/F1；修复率分母含全部可修复注入缺陷，分子要求通过内存安全闸门、目标告警消失且全板无新增或恶化告警，不代表全板零告警或原生 DRC 通过。其他四类规则不支持自动修复。

性能记录环境为 Linux aarch64 / Python 3.12.16，预热后取 5 次中位数，仅计完整 `check`，不含解析、修复和导出。合成板无焊盘、过孔或铺铜，不能据此宣称复杂板“检查+导出≤5分钟”已验收。方法、逐板结果、闸门原因与局限见 [变异基准文档](docs/benchmark.md)。复现需本机官方示例；以下把结果写到临时目录，避免覆盖仓库基准记录：

```bash
python -m benchmarks.run --seed 20261204 --n 3 --repeats 5 --output /tmp/dfm-benchmark-results.json --doc /tmp/dfm-benchmark.md
```

缺样本可加 `--examples-root /absolute/example-projects`；基准命令缺文件会报错，相应 pytest 用例则跳过。

## 模型兼容

当前开发中转仅允许指定编程客户端，独立 Agent 请求返回 HTTP 403 `client_not_allowed`。最新 `samples/bad_board/agent_report.md` 和 `samples/quickstart/agent_report.md` 均为 **offline**，HTTP 请求各 1 次、工具调用 0 次，不能作为模型成功证据。旧中转成功记录不代表当前链路可用，不通过伪装客户端绕过限制。

Agent 真实模型调用待接入 DeepSeek、通义千问、智谱或 Kimi 的官方 OpenAI 兼容端点。客户端 vendor 预设和 `DFM_VENDOR` 已可用；`agent` 与 `report --agent` 均支持 `--vendor {openai,deepseek,dashscope,glm,kimi}`，优先于 `DFM_VENDOR`。四家预设均使用 POST `/chat/completions`（`--api chat`），发送嵌套 `function` 工具定义，按 `tool_calls[].id` 回传 `role=tool`、`tool_call_id` 和 JSON 字符串结果。已验证：离线模板、Chat Completions 多轮/多工具本地 HTTP mock、Responses 协议 Fake 测试；**四家均未做带密钥的真实服务验证，也未完成两家模型实测兼容验收**。

| vendor（`DFM_VENDOR`） | 官方 base_url | 默认模型 | 密钥环境变量 | 来源 |
| --- | --- | --- | --- | --- |
| `deepseek` | `https://api.deepseek.com` | `deepseek-flash` | `DEEPSEEK_API_KEY` | [DeepSeek 官方文档](https://api-docs.deepseek.com/) |
| `dashscope` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen4-max` | `DASHSCOPE_API_KEY` | [百炼官方文档](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) |
| `glm` | `https://open.bigmodel.cn/api/paas/v4` | `glm-5.3-flash` | `ZHIPU_API_KEY` | [智谱 OpenAI 兼容文档](https://docs.bigmodel.cn/cn/guide/develop/openai/introduction) |
| `kimi` | `https://api.moonshot.cn/v1` | `kimi-k3.1-pro` | `MOONSHOT_API_KEY` | [Moonshot 官方文档](https://platform.kimi.com/docs/get-api-key) |

```bash
# 密钥在环境中注入；示例不包含实际密钥
export DEEPSEEK_API_KEY='替换为自己的密钥'
dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序' --vendor deepseek --profile 2layer --edge cnc
# HTML 的可选 Agent 解读同样支持 --vendor
dfm-agent report tests/fixtures/bad_board.json --agent --vendor deepseek -o /tmp/report.html
```

2026-12-04 联网逐项读取官方文档，四个模型 ID 均有明确示例，予以保留。百炼官方说明公共域名仍可使用，默认无需 Workspace ID；设置 `DASHSCOPE_WORKSPACE_ID` 可切换北京工作空间域名，并须使用同地域密钥。逐项出处与核对记录见 [Agent 文档](docs/agent.md)。

`DFM_MODEL` 可覆盖默认模型，`DFM_API_KEY_ENV` 指定密钥变量名；选择四家厂商后不继承通用 `OPENAI_BASE_URL/OPENAI_API_KEY`，避免误发到旧中转。不选 vendor 或指定 `--vendor openai` 时支持原有通用配置和 `--api responses`。默认模型只是配置预设，可用性、地域与工具能力以控制台为准。缺密钥或调用失败会标注离线降级。完整优先级、地域配置和验证记录见 [Agent 文档](docs/agent.md)。

## 目标验收表

✅ 已实测仅指该行明确限定的范围，每行附本次测试覆盖的验证命令；🚧 待桌面或待外部 key 表示已有入口但真实闭环未验证；⬜ 未开始表示该项验收尚无实测证据。设计目标不等于实测结论。

| 目标 | 状态 | 验证命令、证据或边界 |
| --- | --- | --- |
| pip 可编辑安装、CLI 双入口、无第三方运行依赖 | ✅ 已实测 | `python -m pip install -e '.[dev]'`；`python -m pytest -q tests/test_cli_smoke.py`；运行依赖见 `pyproject.toml` 的 `dependencies=[]` |
| ≥3 个可运行用例 | ✅ 已实测 | `python -m pytest -q tests/test_cli_smoke.py`（31 passed）；上节前三例另有命令与实际输出 |
| Board JSON / `.eprj2` 离线统计与规则检查 | ✅ 已实测 | `python -m pytest -q -rs tests/test_parser.py tests/test_eprj2_geometry.py tests/test_eprj2_examples.py tests/test_rules.py tests/test_rules_ext.py tests/test_rules_profiles.py`；含本机官方示例，解析局限见 [parser](docs/parser.md) |
| 局部线宽/过孔及插件孔焊环修复规划与验证 | ✅ 已实测 | `python -m pytest -q tests/test_fix.py`；仅内存试算、安全闸门及人工复核，非工程写回 |
| BOM 提取与本地快照检查 | ✅ 已实测 | `python -m pytest -q -rs tests/test_bom.py`；JSON/SQLite 与手工演示快照，非实时库存或报价 |
| 中文 Agent、离线模板和模型工具循环 | ✅ 已实测 | `python -m pytest -q tests/test_agent.py`；本地 HTTP mock / Fake 协议测试，不代表真实厂商兼容 |
| SVG 预览、响应式单文件 HTML 报告 | ✅ 已实测 | `python -m pytest -q tests/test_render.py tests/test_report_html.py`；生成与结构测试，手机实机未验证 |
| MCP stdio 五工具与路径约束 | ✅ 已实测 | `python -m pytest -q tests/test_mcp_server.py`；真实子进程握手、调用、输出与拒绝覆盖测试 |
| Codex CLI 经 MCP 调用（真实模型 gpt-6.1-sol） | ✅ 已实测 | Codex 只用 MCP 工具完成 dfm_check→dfm_fix_plan，结果与离线检查一致，见 [记录](samples/mcp_e2e/codex_gpt-6.1-sol.md) |
| Claude Code / Cursor 接入与 skill 桌面联动 | 🚧 待实测 | 配置与 `skill/` 已提供，见 [mcp](docs/mcp.md) |
| Windows 一键桌面验证入口 | 🚧 待桌面 | `scripts/desktop/run_windows.ps1` 已提供；本地 mock / dry-run 通过，待 Windows GUI 实测 |
| Python 3.10/3.11/3.12 CI 远端矩阵验收 | ⬜ 未开始 | 已配置 `.github/workflows/ci.yml`；本次仅本地 Python 3.12.16，未核验远端 Actions 结果 |
| 至少两家模型实测兼容 | 🚧 待外部 key | 四家官方端点预设和本地 mock 已完成；四家均未带 key 调用真实服务 |
| `.eprj3` 真实工程兼容 | 🚧 待桌面 | 目录遍历原型与合成记录测试；缺少真实桌面工程样本 |
| 桌面写回、保存、原生 DRC 复验 | 🚧 待桌面 | 副本/备份与验证流程已实现；真实修改、保存和重开尚未闭环 |
| Gerber 实际落盘及独立查看器复核 | 🚧 待桌面 | 已有交互导出入口与文件观测流程；尚无真实 Gerber 落盘及内容复核证据 |
| 变异基准 P/R/F1、检查性能与自动修复复检通过率 | ✅ 已实测 | `python -m pytest -q -rs tests/test_benchmark.py`；完整基准复现命令见上节；七类标注检测各 100.0%，插件孔修复仅 33.3% |
| 真实工程准确率/召回率、自动修复≥90%及原生 DRC 零新增 | ⬜ 未开始 | 变异基准不能替代真实缺陷盲审；插件孔变异修复也未达到 90%，网络比较不等于原生连通性证明 |
| BOM 分类准确率≥95%、报告修复可追溯率100% | ⬜ 未开始 | 功能测试已有；设计指标所需完整标注与字段审计尚未开展 |
| Agent 端到端成功率≥90%、故障自动恢复率≥90% | ⬜ 未开始 | 协议和错误分支测试已有；固定任务集及故障注入成功率尚未统计 |
| ≤500 元件检查+导出≤5分钟 | ⬜ 未开始 | 已有纯检查计时；未验证含导出的完整目标 |
| 真实制造验收 | ⬜ 未开始 | 未做实板制造验证 |

## 路线图

1. 扩充真实工程与规则正反例，完善几何模型，逐项记录阈值来源、近似和适用工艺。
2. 在有 GUI 的客户端验证 Source API 修改、持久化、原生 DRC 和工程重开，完善副本隔离及回滚。
3. 实测 Gerber 落盘与文件清单校验，使用独立查看器复核，核对原生网表和连接性，补齐修复前后审计证据。
4. 接入至少两家官方模型的真实兼容测试，改进报告，在现有变异基准之外补充真实工程标注，验证设计文档中的准确性、安全性和检查+导出性能目标。

文档总入口见[文档导航](docs/index.md)，90 秒演示素材、分镜及命令见[演示脚本](docs/demo.md)。

## 许可证

仓库当前未提供 `LICENSE` 文件，也未声明开源许可证；授权条款待维护者确定。本说明不授予额外使用或分发权利。

#嘉立创EDA AI生态热身赛
