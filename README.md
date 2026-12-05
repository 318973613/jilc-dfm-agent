<h1 align="center">AI 辅助 DFM 检查与自动修复 Agent</h1>

> **在线体验（已上线）：** [免安装在线体验页](https://318973613.github.io/jilc-dfm-agent/)

<p align="center">面向嘉立创 EDA 专业版的离线 DFM 检查与安全修复副本工具，由 AI Agent 协助交互与解释。</p>

<p align="center">
  <a href="https://github.com/318973613/jilc-dfm-agent/actions/workflows/ci.yml"><img src="https://github.com/318973613/jilc-dfm-agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="#安装"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green" alt="License: MIT"></a>
  <a href="docs/judging.md"><img src="https://img.shields.io/badge/tag-%23%E5%98%89%E7%AB%8B%E5%88%9BEDA%20AI%E7%94%9F%E6%80%81%E7%83%AD%E8%BA%AB%E8%B5%9B-7C3AED" alt="#嘉立创EDA AI生态热身赛"></a>
</p>

<p align="center">
  <a href="docs/judging.md">评审速览：要求、证据与 3 分钟体验</a> · <a href="#快速开始">快速开始</a> · <a href="#功能列表">功能与证据</a> · <a href="#目标验收表">目标验收表</a>
</p>

<p align="center">
  <a href="docs/img/board_preview.png"><img src="docs/img/board_preview.png" width="960" alt="原创 USB 控制板：离线解析与 DFM 检查预览"></a>
</p>

<table>
  <tr>
    <td width="50%" align="center"><a href="docs/img/report_preview.png"><img src="docs/img/report_preview.png" height="240" alt="DFM HTML 完整报告预览，点击查看原图"></a><br><b>检查报告与修复前后对比</b></td>
    <td width="50%" align="center"><a href="docs/img/demo_frame_1.png"><img src="docs/img/demo_frame_1.png" height="240" alt="演示视频画面，点击查看原图"></a><br><b>离线演示画面</b></td>
  </tr>
</table>

<p align="center">
  <img src="docs/img/try.gif" width="900" alt="EPRJ3 一键体验终端演示：生成工程、检查、修复副本并复检">
</p>

真实运行 `python -m dfm_agent try --format eprj3`：生成原创演示工程、检查、修复副本并复检，逐行展示命令输出。

## 特性一览

<table>
  <tr>
    <td><b>离线检查</b><br>无需 EDA 客户端或模型密钥；确定性规则检查已支持的 PCB 图元。<br><a href="docs/parser.md">解析范围</a> · <a href="docs/rules.md">规则与近似</a></td>
    <td><b>安全修复副本</b><br>通过规则安全闸门后写入独立副本，再解析复检；剩余项人工处理。<br><a href="docs/fix.md">写回边界与复核</a></td>
    <td><b>MCP + Agent</b><br>工具调用、自然语言交互与中文解释；模型失败时明确标注离线降级。<br><a href="docs/mcp.md">MCP 接入</a> · <a href="docs/agent.md">Agent 使用</a></td>
  </tr>
  <tr>
    <td><b>SARIF CI</b><br>输出 SARIF，接入 Code Scanning；离线规则结果不等于制造验收。<br><a href="docs/ci-integration.md">CI 接入与证据</a></td>
    <td colspan="2"><b>桌面验收 · 待桌面验证</b><br>提供 Windows 验证入口；保存、原生 DRC 与 Gerber 实机闭环尚未完成。<br><a href="docs/desktop-verify.md">桌面步骤与当前记录</a></td>
  </tr>
</table>

## 快速开始

在仓库根目录执行（Python 3.10+）：

1. 安装：`pip install -e .`
2. 运行 EPRJ3 离线演示：`dfm-agent try --format eprj3 -o out/`。
3. 用浏览器打开 `out/report.html`。

[打开离线 HTML 示例](docs/report_preview.html)（由 `dfm-agent try --format eprj3` 生成，修复前后 4 → 2 条违规）。

无需 EDA 客户端、API 密钥或外部示例；命令生成原创演示工程，完成检查、修复试算、写回副本、复检及报告。再次运行请换一个输出目录，已有结果不会被覆盖。详见[快速上手](docs/quickstart.md)。

## 项目定位与边界

面向嘉立创 EDA 专业版 PCB 工程的 Python 原型：读取 Board JSON、`.eprj2` SQLite、旧版 `.epro` ZIP、V3 `.epro2`/`.epru` 及现代 `.eprj3` 文件夹工程中已支持的 PCB 数据，执行确定性 DFM 检查、BOM 可采购性检查，规划局部修复，再由规则引擎验证。AI Agent 负责自然语言交互、工具调用和中文解释，规则引擎负责判定。

当前可运行离线检查、内存修复试算，以及对 `.eprj2`、V3 `.epro2`、现代 `.eprj3` 使用 `fix --apply -o` 写入独立副本。写回只改通过安全闸门且能映射的 PCB 图元；`.eprj3` 复制整目录，仅修改 `pcb/*.epcb2` 中可映射的 LINE 线宽、VIA 外径及丝印尺寸/坐标，详见[修复说明](docs/fix.md)。它不等于桌面原位保存、原生 DRC 或 Gerber 制造验证。项目不是厂家生产审核工具；规则阈值、几何近似和未验证项见[规则说明](docs/rules.md)。

## 功能列表

以下于 2026-12-05 核对仓库文档，并保留截至 `60c96b0` 的此前功能证据。已验证只覆盖所列证据范围；部分验证表示已有实现或局部证据，完整目标尚未验收。

| 功能 | 状态 | 仓库证据与边界 |
| --- | --- | --- |
| 在线体验页 | 已验证 | [已上线页面](https://318973613.github.io/jilc-dfm-agent/)、[页面生成脚本](scripts/build_site.py)；浏览报告与修复对比，运行自己的工程请使用本地 CLI |
| 独立合成几何准确度基准 | 已验证 | [准确度记录](docs/accuracy.md)、[脚本](scripts/accuracy_bench.py)；900 个受控样本，FP=0、FN=0；这是受控样本的条件准确度，不代表生产板准确率或制造良率 |
| 丝印尺寸与出板自动修复候选 | 已验证 | [修复说明](docs/fix.md)、[丝印回归](tests/test_fix_silk.py)；新增 `min_silk_width`、`min_silk_height`、`silk_outside_board`，通过 gate 后才可写入副本，桌面仍待复核 |
| 真实板系统性误报排查 | 已验证 | [定向核查记录](docs/field-test.md#系统性误报排查)；消除两条 mil 坐标量化边界误报，不据此推算总体误报率 |
| MIT 开源授权 | 已验证 | [LICENSE](LICENSE)；第三方参考资料遵循各自许可证 |
| 多格式离线解析、多 PCB、FPC 档位 | 已验证 | [解析测试](tests/test_parser.py)、[多板 CLI 测试](tests/test_cli_multi.py)、[FPC 测试](tests/test_rules_fpc.py)；仅覆盖支持的图元 |
| 现代 `.eprj3` 索引与命名字段记录解析（`f5290e9`） | 部分验证 | [解析器](dfm_agent/parser/eprj3.py)、[test_realistic_epcb2_container_is_decoded](tests/test_parser_eprj3.py)；读取 `profile.pcbs` 与 `pcb/*.epcb2`，生成夹具通过，非真实工程全面兼容 |
| `.eprj3` 文件夹副本离线写回（`40d162c`） | 部分验证 | [写回实现](dfm_agent/writer/eprj3.py)、[test_eprj3_writeback_copies_folder_and_changes_only_target_scalars](tests/test_writer_eprj3.py)；验证原件/非目标文件不变、仅两处标量修改和重新解析复检；桌面重开未验收 |
| 规则检查与局部修复安全闸门 | 已验证 | [规则测试](tests/test_rules.py)、[禁止区域测试](tests/test_rules_keepout.py)、[制造规则测试](tests/test_rules_manufacturing.py)、[增量复检测试](tests/test_fix_incremental.py)；新增阻焊桥按焊盘铜边距近似、板外丝印按包围盒近似 |
| 可选锐角启发式与报告小节（`677ec5e`、`25c7581`、`5dde051`） | 已验证 | [锐角测试](tests/test_rules_acute_angle.py)、[报告测试](tests/test_report_heuristics.py)、[逐条复核](docs/field-test.md#改进后锐角结果8-个原始工程包重跑)；过滤 T 型汇合、极短端段、角度残差与重叠铜带，本机只读重跑 8 工程 10 PCB 命中 211→5；HTML 单列启发式、SVG 标顶点，不计违规总数，非制造验收 |
| 钻孔孔壁间距与孔到板边（`28ebd84`） | 已验证 | [钻孔测试](tests/test_rules_drill.py)、[阈值与近似说明](docs/rules.md#钻孔孔壁检查2026-12-05)；孔对补充结构化证据，孔边 warning 借用铜边阈值，非官方钻孔制造限值 |
| `.eprj2` 与 V3 `.epro2` 副本写回 | 已验证 | [SQLite 写回测试](tests/test_writer_eprj2.py)、[V3 写回测试](tests/test_writer_epro2.py)；仅支持可映射动作，非桌面验证 |
| 一键体验与报告修复前后对比（`ef4eca7`、`ec0b4c9`） | 已验证 | [一键体验测试](tests/test_quickstart_cmd.py)、[test_report_fixed_compares_persisted_values_and_rechecks](tests/test_report_html.py)、[演示说明](docs/demo.md)；草稿 111.4 秒，含桌面占位卡 |
| EPRJ3 一键体验（`28ebd84`） | 已验证 | [体验测试](tests/test_quickstart_eprj3.py)；本机运行 `try --format eprj3` 为 4→2，限原创合成工程，非真实工程全面兼容 |
| 中文解说稿与本地配音混音（`2c7bf36`） | 部分验证 | [解说稿](demo/narration.json)、[生成器](scripts/demo/make_demo.py)支持 `--voiceover-dir`；本次未生成配音成片，桌面实录与发布仍待完成 |
| 十类变异基准与静态检查（`c315d12`、`b291406`） | 已验证 | [基准结果](benchmarks/results.json)、[基准测试](tests/test_benchmark.py)、[ruff 配置](pyproject.toml)；标注范围内指标不代表真实全板准确率 |
| MCP 六工具与官方格式 skill 联用说明（`21d6cdd`、`5dde051`） | 部分验证 | [MCP 测试](tests/test_mcp_server.py)、[真实 Codex + gpt-6.1-sol 写副本](samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)、[联用说明](docs/mcp.md)；`dfm_fix_apply_copy` 4→2 与离线一致，完整桌面链路未验证 |
| `dfm-agent rules` 规则目录与中文帮助（`d1ce84b`） | 已验证 | [规则 CLI 测试](tests/test_cli_rules.py)、[命令实现](dfm_agent/cli.py)、[规则说明](docs/rules.md)；列出阈值、来源、核实状态及修复能力 |
| `check --format sarif` 输出（`1d38711`） | 已验证 | [SARIF 测试](tests/test_sarif.py)、[序列化实现](dfm_agent/sarif.py)、[CI 接入说明](docs/ci-integration.md)；输出 SARIF 2.1.0 |
| 本仓库 DFM SARIF 上传 Code Scanning（`46137b7`） | 已验证 | [工作流](.github/workflows/dfm-sarif.yml)、[提交 46137b7 的成功运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)；运行名 `DFM SARIF demo`，结论 success |
| 本地覆盖率报告 82.72%（`5fca81f`） | 已验证 | [覆盖率实测与限制](docs/testing.md)；为本地全量样例结果，不代表 CI 环境覆盖率 |
| README EPRJ3 体验 GIF（`5fca81f`） | 已验证 | [README 演示图](docs/img/try.gif)、[生成脚本](scripts/demo/make_try_gif.py)；展示 `try --format eprj3` 真实终端输出 |
| `agent --backend codex-cli`（`60c96b0`） | 部分验证 | [后端测试](tests/test_agent_codex_backend.py)、[实现](dfm_agent/agent/codex_backend.py)、[使用说明](docs/agent.md)；真实运行记录：待真实运行记录 |
| 贡献指南与 Issue 模板（`60c96b0`） | 已验证 | [贡献指南](CONTRIBUTING.md)、[缺陷模板](.github/ISSUE_TEMPLATE/bug_report.md)、[规则需求模板](.github/ISSUE_TEMPLATE/rule_request.md) |
| Windows 保存、原生 DRC、Gerber | 待桌面验证 | [桌面入口](scripts/desktop/run_windows.ps1)、[验证记录](docs/desktop-verify.md)；mock 不代表实机成功 |
| 多厂商模型真实兼容 | 待外部key | [客户端](dfm_agent/agent/client.py)、[模型说明](docs/agent.md)；Codex / gpt-6.1-sol 记录属同一模型厂商，不算多厂商兼容；四家预设与 mock 不计真实兼容厂商 |

## 体验说明与证据

环境自检：`dfm-agent doctor`（默认表格），或 `dfm-agent doctor --format json`；有 fail 退出 1，否则 0；可选项缺失为 warn，密钥仅显示 set/unset。

原创演示板包含 80×60 mm 圆角板框、LQFP-48 MCU、0603 阻容、USB、4 个安装孔和顶底层 45° 走线。两种格式均为 4→2；[当前检查样例](samples/try_demo/README.md)与[具体坐标及故意板外孔说明](docs/quickstart.md)。

默认不传 `--format` 时生成 EPRJ2；EPRJ3 生成最小文件夹工程。2026-12-05（UTC）本机实际执行以下等价模块命令：

```bash
python -m dfm_agent try --format eprj3 -o /tmp/x
```

实际输出最后两行原样摘录（退出码 0）：

```text
完成：违规 4 → 2 条；原工程未改动，剩余项需人工复核。
请打开 /tmp/x/report.html
```

演示配音解说见 [demo/narration.json](demo/narration.json)：11 项 `[开始秒, 时长上限, 中文解说]`。按顺序准备 `s00.mp3`–`s10.mp3`，放在 `demo/out/` 外的自有目录，再从仓库根目录运行：

```bash
python scripts/demo/make_demo.py --voiceover-dir /path/to/voiceovers
```

生成器依赖与示例工程准备见[演示说明](docs/demo.md)。脚本保留 `demo/out/demo_draft.mp4`，另生成 `demo/out/demo_voiced.mp4`；按 JSON 时间延迟混音，超长片段截断，缺段报错，不调用 TTS 服务。本次未运行混音或验收配音成片；稿中桌面 DRC、Gerber 等目标描述须在发布前用真实证据核实，当前仍有桌面占位卡。

### 评审一分钟体验

准备好 Python 3.10+ 后，在仓库根目录运行（无需安装依赖、API key、EDA 客户端或联网）：

```bash
bash scripts/judge_demo.sh
# 可选：指定仓库外的全新输出目录（支持空格）
bash scripts/judge_demo.sh /tmp/my-dfm-review
```

Windows PowerShell：

```powershell
powershell -File scripts/judge_demo.ps1
# 可选：指定仓库外的全新目录
powershell -File scripts/judge_demo.ps1 -OutputDir "$env:TEMP/dfm-review"
```

默认在 `$TMPDIR` 下创建唯一目录；未设置时使用系统临时目录（Windows 通常为 `%TEMP%`）。
可用 `PYTHON` 环境变量选择 Python 可执行文件。已有输出目录或仓库内路径会被拒绝，所有生成文件均在输出目录内。
脚本依次运行环境自检（失败仅提示）、`try --format eprj3` 合成演示、检查（文本 / JSON / SARIF）、
修复试算、写入副本、独立复检和 HTML 报告；`try` 自身也会执行一次完整演示，保存在 `try/` 子目录。
最后的汇总表给出修复前后违规数和各输出路径，打开其中的 `report.html` 即可评审。
合成 EPRJ3 预期 **4 → 2**，剩余项需人工复核；此结果不代表原生 DRC 或制造验收。
PowerShell 脚本仅做静态测试，Windows 实机执行尚未验证。

## 架构与双路径
![当前代码中文架构图](docs/img/architecture.svg)

```mermaid
flowchart TD
    U[用户：工程与自然语言需求] --> C[Python CLI / Agent]
    C --> A[路径 A：离线解析]
    A --> A1[Board JSON / eprj2 / epro / V3 epro2-epru / eprj3 目录]
    A1 --> B[统一毫米 Board 模型]
    B --> R[确定性 DFM 规则引擎]
    R --> F[修复规划与内存副本验证]
    F --> O[JSON / SVG / HTML与Markdown报告 / 人工复核项]
    F --> W[eprj2 / V3 / eprj3：--apply 写入新副本]
    C --> M[OpenAI 兼容模型或离线模板]
    M --> R
    C --> Q[BOM 提取与本地库存快照检查]
    Q --> O
    C -.-> D[路径 B：Windows 一键桌面验证]
    D -.-> E[待验证：工程写回 / DRC / Gerber]
```

- **路径 A（可运行）**：无需 EDA 桌面或模型密钥，可读取上述格式中已支持的 PCB 数据，归一到毫米并输出统计、违规及修复试算结果。现代 EPRJ3 已支持索引和命名字段记录读取、有限副本写回；证据为生成夹具，尚无真实工程全面兼容或桌面重开结论。解析覆盖及图元局限见[解析文档](docs/parser.md)与[实地测试记录](docs/field-test.md)。
- **路径 B（待桌面验证）**：`desktop --dry-run` 生成计划；`scripts/desktop/run_windows.ps1` 提供工程副本、备份、修改与复验的入口。本机曾出现会话失效和 DRC `UNSUPPORTED`，真实改板、保存和导出尚未闭环。操作步骤与 API 核验记录见[桌面验证](docs/desktop-verify.md)。

实现与目标设计需区分阅读：[方案设计](docs/design.md)包含后续目标，[环境记录](docs/env-setup.md)记录本机验证，[调研](docs/research.md)登记来源。`network_unchanged` 只比较现有模型中的网络名与走线/过孔坐标，不等于原生网表或电气连通性证明。

## 安装

要求 Python 3.10+；CI 已配置 3.10、3.11、3.12 矩阵，远端结果待核验。运行时仅使用 Python 标准库，无第三方运行依赖；构建后端为 setuptools，开发依赖为 pytest 和 ruff。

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

## 更多命令

```bash
dfm-agent stats tests/fixtures/bad_board.json
dfm-agent rules
dfm-agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc
dfm-agent check tests/fixtures/bad_board.json --format sarif > /tmp/dfm.sarif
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

`check`、`fix`、`agent`、`report` 支持 `--profile auto|2layer|4layer|6layer`（默认 `auto`）和 `--edge cnc|vcut`（默认 cnc）。自动模式合并工程层设置与实际铜对象使用的铜层，逐板选档：≤2 层用 `2layer`，3–4 层用 `4layer`，≥5 层用 `6layer`；超过 6 层需按实际叠层复核，无法识别层数时使用双层档。显式指定档位优先于自动检测；旧 `--layers` 默认值不会强制自动模式使用双层档。检查与 CLI 修复试算共用所选阈值，JSON 记录 `profile`、`profile_source` 和 `detected_copper_layer_count`。详见[规则说明](docs/rules.md)。

默认规则文件 [jlc_default.json](dfm_agent/rules/jlc_default.json) 共 20 条配置：19 条参与默认检查，另 1 条 `acute_trace_angle` 默认关闭，通过 `dfm-agent check <工程路径> --heuristics` 启用。运行时板框几何错误 `outside_board` 不在这 20 条配置中。旧引擎把 45° 折线误报为锐角的判定已移除；可选锐角筛查结果单列在 `heuristics`，不计入 `violations` 或违规总数。8 个工程、10 块 PCB 实测命中 **211→7→5**；[逐条复核](docs/field-test.md#改进后锐角结果8-个原始工程包重跑)保留中间 7 条记录，后续默认 0.01° 容差与重叠铜带过滤排除其中 2 条误报，本机只读重跑合计 5 条。HTML 报告单列“启发式提示（非制造违规）”及角度/筛查阈值，SVG 标顶点；几何命中须人工复核，不能视为已确认的制造缺陷。

`keepout_violation` 默认启用，在所有工艺档位均为 error：按 REGION 明确的禁止类型，检查同层或多层对象是否侵入禁止区域，边界接触也报错。覆盖走线、过孔、铜填充、实际覆铜缓存等；未填充的 POUR 边框不视为铜，禁止覆铜也不等于禁止走线。输出含 `object_id`、`region_id`、`object_type`、`source`；元件仅按放置原点近似判断，封装外形仍需编辑器复核。详见[禁止区域规则与局限](docs/rules.md#keepout_violation禁止区域)。

钻孔规则以 [docs/rules.md](docs/rules.md#钻孔孔壁检查2026-12-05) 的阈值来源与近似说明为准：`via_hole_spacing` 使用已核实的嘉立创孔壁间距 0.254 mm，`pth_hole_spacing` 沿用含插件孔孔对的 0.45 mm。两者按中心距减两个孔半径，同网也检查，每对仅报一次；新增 `objects` 证据含对象索引、孔中心及孔径。

`drill_to_board_edge` 为 warning，按孔中心到闭合板框的最近距离减孔半径，与铜盘边规则独立；**近似借用 `copper_to_board_edge` 的 CNC 0.3 mm / V割 0.4 mm，官方孔壁专用阈值待核实，非官方钻孔制造限值**。来源为 `approximation:copper_to_board_edge`，优先复用自定义铜边阈值；证据含最近板边线段。无闭合板框则跳过；槽孔按圆孔近似，未建模槽方向、孔壁镀铜及盲埋孔跨度，不能替代原生 DRC 或制造审核。

主 CLI 对多 PCB 工程默认逐板检查，可用 `--pcb` 按板名或从 1 开始的序号选择一块；`--process fpc` 按柔性板工艺阈值检查，铜厚可用 `--copper` 指定：

```bash
dfm-agent check "工程.eprj2" --pcb 2
dfm-agent check "软板.epro2" --process fpc --copper 0.5oz
```

2026-12-04 实测的 06 号 FPC 工程按 0.5 oz 的 0.0889 mm 间距限值检查为 0 条低于阈值的违规；工程本身未确认铜厚，不能将此结果当作该板制造参数结论。

`render` 生成解析几何的 SVG，`--check` 叠加已有检查结果；`--png` 需要可选 cairosvg 或系统 rsvg-convert。SVG 不是原生 PCB 或 Gerber。详见[预览说明](docs/render.md)。

Windows 在仓库根目录的 PowerShell 中执行（需 Python 3.10+ 和嘉立创 EDA 专业版）：

```powershell
# 先生成流程计划
.\scripts\desktop\run_windows.ps1 -ProjectPath 'C:\工程\主板.eprj2' -DryRun
# 在工程副本上运行桌面验证；可用 -CliPath 指定客户端可执行文件
.\scripts\desktop\run_windows.ps1 -ProjectPath 'C:\工程\主板.eprj2'
```

脚本已提供，但 **Windows GUI 实机闭环待用户桌面实测**。本地 mock 工作流通过不等于真实写回、保存、DRC 或 Gerber 已成功。操作与产物见 [Windows 指南](docs/user-guide-windows.md)和[桌面验证](docs/desktop-verify.md)。

`fix --dry-run` 输出 `plan` 和 `verification`：`applied` 表示在内存副本中通过现有规则闸门，`manual_review` 表示需人工复核，`rolled_back` 表示候选变更未通过验证。默认仍只试算；支持的工程可显式 `--apply -o` 写出新副本（路径须替换为实际输入与全新输出）：

```bash
dfm-agent fix "工程.eprj2" --apply -o "修复后.eprj2"
dfm-agent check "工程.eprj3" --profile 2layer --edge cnc
dfm-agent fix "工程.eprj3" --apply --profile 2layer --edge cnc -o "修复后.eprj3"
dfm-agent report "工程.eprj3" --fixed "修复后.eprj3" -o "修复对比.html"
```

SQLite `.eprj2` 写回支持可映射的原生 LINE、VIA、PAD 及丝印，封装内焊盘列为人工处理；V3 `.epro2` 与现代 `.eprj3` 支持 LINE 线宽、VIA 外径和丝印尺寸/坐标。EPRJ3 输出是完整文件夹副本，保留索引、原理图与其他文件，输入可为目录或其中的 `.eprj3` 索引。输入工程不覆盖，输出副本会重新解析并复检；默认拒绝已有输出。旧版 `.epro`、独立 `.epru` 和 Board JSON 不支持写回。细节见[修复说明](docs/fix.md)。

`40d162c` 提交记录了官方格式校验前后 0 错误；[对应测试](tests/test_writer_eprj3.py)仅在找到客户端时运行该校验分支，无客户端时不能据 pytest 通过宣称完成官方校验。格式校验不等于原生 DRC；官方技能联用的分步检查与边界见 [skill/SKILL.md](skill/SKILL.md)。

BOM 快照 `data/jlc_parts_snapshot.csv` 是 10 行手工演示数据，`is_sample=true`，**不是实时库存或报价**。扩展件贴片费配置为 `null`、来源待核实；不会自动替换器件。支持 BOM JSON 或从 `.eprj2` 提取 PCB 元件属性。

## 至少 3 个可运行测试

在仓库根目录安装并运行（Python 3.10+，无需桌面或模型密钥）：

```bash
python -m pip install -e '.[dev]'
python -m pytest -q -rs
```

历史记录（2026-12-05，UTC）：本机执行 `bash scripts/ci_local.sh`，输出为 **610 passed, 23 skipped, 1 warning in 39.47s**，退出码 0。23 项因脚本隐藏外部样例而跳过，不计通过；1 条警告为未注册的 `slow` 标记，耗时随环境变化。

[脚本](scripts/ci_local.sh)将 `DFM_EXAMPLE_PROJECTS`、`DFM_FIELDTEST` 指向不存在的临时路径，再执行 `python -m pytest -q -rs`；依赖外部工程的用例会跳过，跳过数量以实际输出为准。可追加 pytest 参数，例如 `bash scripts/ci_local.sh tests/test_cli_smoke.py`。

以下五例均由 [tests/test_cli_smoke.py](tests/test_cli_smoke.py) 使用 subprocess 实际运行，每例分别覆盖模块入口和安装后的 `dfm-agent`；该文件还覆盖中文摘要、vendor 离线降级、SVG 等行为。表内命令均预期退出码 0。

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
DFM 检查摘要（auto(检测到2层) → 2layer）
规则配置：2layer / cnc；单位：mm
发现违规：6 条（离线规则结果）
- track:0：min_track_width
  测量 0.0800 mm；阈值 0.1270 mm
```

```bash
dfm-agent fix tests/fixtures/bad_board.json --dry-run --format text
```

```text
修复试算摘要（dry-run，未写回工程）（auto(检测到2层) → 2layer）
违规：6 → 5 条
试算通过：1；人工复核：5；已回滚：0
网络连接保持不变：是
```

冒烟测试在临时目录运行，显式清空密钥；BOM 路径为绝对路径，不依赖桌面或外部网络。GitHub Actions 已配置 Python 3.10/3.11/3.12 的完整 pytest 矩阵，本次未核验远端运行结果。真实 EDA 示例工程不随仓库提供；相关测试发现本机路径不存在时 `skip`，不会把缺样本视为通过验证。用 `-rs` 查看跳过原因。

2026-12-04 重新核对本机五个官方示例：三块含 PCB 的工程实际检查所得 `violations` 与 `samples/*/check.json` 一致，基线为 `2layer + cnc`；FPC 存档另含工艺范围说明。另两块工程解析报错，未执行 PCB 检查：

| 样例 | 当前结果 | 边界 |
| --- | --- | --- |
| [quickstart](samples/quickstart/check.json) | 20 条：6 条 `min_pth_annular_ring`、14 条 `silk_outside_board` | 焊环为建议值 warning；新增板外丝印来自教程注释文字，按包围盒近似，需编辑器复核 |
| [FPC 补强](samples/fpc-reinforcement/check.json) | 0 条 | 只表示当前规则未检出问题 |
| [彩色丝印](samples/color-silkscreen/check.json) | 0 条 | 同上 |
| [3D 外壳](samples/3d-shell/check.json)、[面板打印](samples/panel-print/check.json) | 保存的 violations 均为 0 条 | 两者均无 PCB 文档，解析报错；未执行 PCB 检查，不能算通过 |

插件孔焊环规则只检查有孔且有尺寸的焊盘，尚未区分孔镀铜和槽孔。更多统计见[解析文档](docs/parser.md)。零违规不等于制造验收；`bad_board` 是故意违规的测试夹具，不属于上述官方示例。

历史本地检查记录（2026-12-05，UTC，非本次文档同步重跑）：`python -m pytest -q` 为 **596 passed, 19 warnings in 66.28s (0:01:06)**；`python -m ruff check .` 输出 `All checks passed!`；`bash scripts/ci_local.sh` 为 **573 passed, 23 skipped in 33.73s**，三者退出码均为 0。完整 pytest 使用本机可用样例；本地 CI 脚本刻意隐藏外部工程，23 项因此跳过，不算验证通过；这不是远端 CI 矩阵验收。

## 真实工程实测与近期修复

[实地测试记录](docs/field-test.md)列出 8 个公开工程包（2 个旧版 `.epro`、6 个 V3 `.epro2`）及其中 6 个 `.epru` 的来源、散列和逐样本结果。按记录中的命令逐项运行未发生进程崩溃；不支持的 V3 工程会给出格式错误提示，尚未支持的图元会被警告并排除于检查之外，这些都不能记作完整兼容或零违规。

实测发现并修复了 V3 `ATTR` 字号与笔画宽字段对调：真实板的丝印焊盘重叠近似告警由 65 条降至 7 条；剩余结果仍需字体轮廓或编辑器 DRC 核验。真实 C08B 板完整检查从 36.152 秒降至 3.309 秒，优化前后均为 389 条违规且内容逐项相同。修复安全闸门使用增量邻域复检后，01 号双板报告耗时从 36.5 秒降至 19.9 秒；候选复检仍与全板检查逐项对照，应用结束另做全板审计。详情、适用边界与复核命令见[现场记录](docs/field-test.md)和[修复说明](docs/fix.md)。

[系统性误报排查](docs/field-test.md#系统性误报排查)对 8 个原始工程、10 块 PCB 逐板核查：走线间距的 mil 坐标量化造成两条边界误报，仅走线对走线比较容差调整为 1e-5 mm，工艺阈值不变；`min_clearance` 296→294，总告警 1395→1393。640 条过孔焊环告警均相对仓库工艺阈值命中并保留，不证明厂家必定拒板。抽样按工程及输出顺序定向选取，不能推算总体误报率；实际订单工艺仍待桌面 DRC 对照。

## 受控几何准确度基准

[准确度记录](docs/accuracy.md)使用独立合成板和独立于检查器生成的几何标签：12 条规则、900 个受控样本（TP=600、TN=300、FP=0、FN=0），本次记录未观察到误判。**这是受控样本的条件准确度，不代表生产板准确率或制造良率；本次未观察到误判不证明真实工程没有误判。** 丝印标签基于估算文字包围盒，插件孔与钻孔到板边沿用现有几何近似。

复现入口为 `python scripts/accuracy_bench.py`，默认写入 `docs/accuracy.md`；可用 `python scripts/accuracy_bench.py --seed 20261205 --n 25 --output /tmp/dfm-accuracy.md` 将报告写到仓库外。本次文档同步未重跑基准。

## 丝印自动修复与安全边界

自动候选现包含 `min_track_width`、`min_via_annular_ring`、`min_pth_annular_ring`，以及新增的 `min_silk_width`、`min_silk_height`、`silk_outside_board`。丝印尺寸增至当前工艺阈值，出板文字或丝印 LINE 按最短安全平移移入板框并保留板边距；凹板框、挖孔/多轮廓、尺寸缺失或无法证明安全时转人工。

规划与应用阶段均检查候选；新增任何违规都会拒绝并保留原几何，不能只比较违规总数。应用以累计接受的几何为基线，结束后独立整板审计；写回副本重解析后要求目标消失、对象数一致且无新增违规，否则取消输出。三种支持写回的格式均有丝印尺寸与平移回归；文字包络缺少真实字体、对齐和旋转信息，通过 gate 只表示通过当前规则，生产前仍需编辑器复核。完整名单、格式与限制见[修复说明](docs/fix.md)。

## 变异基准：准确性、修复率与性能

以下数字引用 [docs/benchmark.md](docs/benchmark.md)与 [benchmarks/results.json](benchmarks/results.json)，属于存档实测而非本次重跑。固定种子 `20261204`，三块官方示例基底、十类规则，每板每类注入 3 个缺陷与 3 个合格对照；新增禁止区域、阻焊桥、板外丝印三类。

| 变异基准指标 | 已记录结果 |
| --- | --- |
| 标注范围内检测准确性 | 十类规则各 TP=9、FP=0、FN=0、TN=9；各类 Precision / Recall / F1 均为 100.0% |
| 线宽、过孔焊环自动修复复检通过率 | 各 9/9（100.0%） |
| 插件孔焊环自动修复复检通过率 | 3/9（33.3%）；其余由保守邻铜闸门转人工复核 |
| 三块变异板检查中位数（各 5 次） | quickstart 0.066232 s；彩色丝印 0.157322 s；FPC 0.018422 s |
| 稀疏合成 2000 / 10000 条走线检查中位数 | 0.054433 / 0.282096 s |
| 密集合成 2000 / 10000 条走线检查中位数 | 0.440490 / 2.801530 s |

这是**变异基准**，不是全板准确率、真实工程缺陷分布或制造验收。上述十类是存档基准覆盖范围，不是当前默认规则配置总数。未标注交互告警单列，不计入上述 P/R/F1；修复率分母含全部可修复注入缺陷，分子要求通过内存安全闸门、目标告警消失且全板无新增或恶化告警，不代表全板零告警或原生 DRC 通过。该存档基准运行时其余七类规则不支持自动修复；当前新增丝印候选见[修复说明](docs/fix.md)，存档指标未因此重算。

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

另可通过 `agent --backend codex-cli` 使用本机已安装并登录的 Codex CLI，经 MCP 检查并写入独立修复副本后复检：

```bash
dfm-agent agent tests/fixtures/bad_board.json '检查工程并报告人工处理项' --backend codex-cli --profile 2layer --edge cnc
```

后端回归测试使用假 Codex；该后端的真实运行记录：待真实运行记录。参数、写回边界和失败回退见 [Agent 文档](docs/agent.md)。

## 目标验收表

状态统一为：**已验证**（限定证据范围）、**部分验证**（已有实现或局部证据，完整指标未验收）、**待桌面验证**、**待外部key**。测试文件是可复现入口；历史实测不冒充本次执行，跳过用例不算通过验证。设计目标不等于实测结论。

| 目标 | 状态 | 验证命令、证据或边界 |
| --- | --- | --- |
| 在线体验页上线 | 已验证 | `curl -I https://318973613.github.io/jilc-dfm-agent/`；[页面](https://318973613.github.io/jilc-dfm-agent/)、[生成脚本](scripts/build_site.py)，已上线；本次未重跑远端探测 |
| 受控几何准确度：900 个样本、0 误判 | 已验证 | `python scripts/accuracy_bench.py --seed 20261205 --n 25 --output /tmp/dfm-accuracy.md`；[存档](docs/accuracy.md) FP=0、FN=0，条件准确度，不代表生产板准确率或制造良率；本次未重跑 |
| 丝印尺寸与出板修复、安全 gate 及副本写回 | 已验证 | `python -m pytest -q tests/test_fix_silk.py`；[名单与机制](docs/fix.md)，`min_silk_width` / `min_silk_height` / `silk_outside_board`；拒绝新增违规、结束整板审计，三种格式重解析复检；本次未重跑此专项 |
| 真实板系统性误报排查与量化回归 | 已验证 | `python -m pytest -q tests/test_rules_field_geometry.py`；现场复核用 `python -m dfm_agent check <工程> --pcb N --format json`（N 为逐板编号，需外部工程）；[记录](docs/field-test.md#系统性误报排查)为定向核查，1395→1393，不是总体误报率；本次未重跑 |
| 丝印修复后编辑器复核、真实订单工艺 DRC 对照 | 待桌面验证 | `python -m dfm_agent desktop --help` 查看桌面入口；按[桌面步骤](docs/desktop-verify.md)保存重开及原生 DRC 证据，离线 gate 不替代此验收 |
| MIT 许可证 | 已验证 | `head -n 3 LICENSE`；[许可证原文](LICENSE)，保留版权及许可声明 |
| pip 可编辑安装、CLI 双入口、无第三方运行依赖 | 已验证 | [安装配置](pyproject.toml)、[CLI 冒烟测试](tests/test_cli_smoke.py)；运行依赖 `dependencies=[]` |
| ≥3 个可运行用例与一键体验 | 已验证 | [CLI 测试](tests/test_cli_smoke.py)、[test_try_command](tests/test_quickstart_cmd.py)；夹具无需桌面/key |
| Board JSON / `.eprj2` 离线统计与规则检查 | 已验证 | [解析测试](tests/test_parser.py)、[几何测试](tests/test_eprj2_geometry.py)、[工艺档位测试](tests/test_rules_profiles.py)；限支持图元 |
| 旧版 `.epro` 与 V3 `.epro2`/`.epru` 解析 | 已验证 | [归档测试](tests/test_parser_archive.py)、[V3 测试](tests/test_parser_epru.py)；部分输入仍拒绝或警告，见 [现场记录](docs/field-test.md) |
| 现代 `.eprj3` 解析与完整兼容目标（`f5290e9`） | 部分验证 | [test_realistic_epcb2_container_is_decoded](tests/test_parser_eprj3.py) 与 `test_generated_eprj3_fixture_contains_the_expected_dfm_findings`；索引、命名字段记录、细线/间距/过孔告警有生成夹具证据，真实工程全覆盖未验收 |
| 多 PCB 逐板检查、`--pcb` 与 FPC 阈值 | 已验证 | [多板 CLI 测试](tests/test_cli_multi.py)、[FPC 测试](tests/test_rules_fpc.py)；铜厚须按实际工艺提供 |
| 禁止区域、阻焊桥、板外丝印 | 已验证 | [keepout 测试](tests/test_rules_keepout.py)、[制造规则测试](tests/test_rules_manufacturing.py)；阻焊桥未计实际开窗扩展，丝印为包围盒近似 |
| 锐角启发式改进与报告启发式小节 | 已验证 | [锐角测试](tests/test_rules_acute_angle.py)、[报告测试](tests/test_report_heuristics.py)、[实测复核](docs/field-test.md#改进后锐角结果8-个原始工程包重跑)；本机重跑 211→5，报告单列角度/阈值并标顶点，不计违规总数，非制造限值 |
| 钻孔孔对证据与孔壁到板边筛查（`28ebd84`） | 已验证 | [钻孔测试](tests/test_rules_drill.py)、[规则说明](docs/rules.md#钻孔孔壁检查2026-12-05)；孔边阈值借用铜边，warning，官方专用限值待核实 |
| EPRJ3 一键体验（`28ebd84`） | 已验证 | [体验测试](tests/test_quickstart_eprj3.py)、本页快速开始实跑 4→2；仅合成文件夹工程 |
| 配音解说稿与 `--voiceover-dir`（`2c7bf36`） | 部分验证 | [解说稿](demo/narration.json)、[生成器](scripts/demo/make_demo.py)；本次未运行混音，桌面实录、内容核实与发布待完成 |
| 局部线宽/过孔及插件孔焊环修复规划 | 已验证 | [修复测试](tests/test_fix.py)；内存试算、安全闸门、人工复核 |
| `.eprj2` 离线写回新副本 | 已验证 | [写回测试](tests/test_writer_eprj2.py)；仅可映射的原生图元，封装内焊盘需人工处理 |
| V3 `.epro2` 离线写回 | 已验证 | [test_v3_apply_changes_only_target_tokens_and_preserves_zip](tests/test_writer_epro2.py)；LINE/VIA 标量、归档保留、失败不发布 |
| `.eprj3` 整目录副本写回（`40d162c`） | 部分验证 | [写回测试](tests/test_writer_eprj3.py)：`test_eprj3_writeback_copies_folder_and_changes_only_target_scalars`、`test_fix_cli_dispatches_folder_project_writeback`；原件和其他文件不变，历史测试覆盖线宽/过孔外径；现另有[丝印尺寸/坐标回归](tests/test_fix_silk.py)，重解析复检；官方格式校验为客户端存在时的条件分支，桌面重开未完成 |
| 增量安全闸门与结束时全板审计 | 已验证 | [增量测试](tests/test_fix_incremental.py)；外部样例缺失时对应测试会跳过 |
| 8 个公开工程包实地解析流程 | 部分验证 | [实地记录](docs/field-test.md)、[稳健性测试](tests/test_parser_robustness.py)；历史无崩溃包含明确拒绝的输入，不等于全部兼容 |
| BOM 提取与本地快照检查 | 已验证 | [BOM 测试](tests/test_bom.py)、[演示快照](data/jlc_parts_snapshot.csv)；非实时库存或报价 |
| 中文 Agent、离线模板和模型工具循环 | 已验证 | [Agent 测试](tests/test_agent.py)；本地 HTTP mock / Fake，不代表真实厂商兼容 |
| SVG、HTML 与修复前后对比（`ef4eca7`） | 已验证 | [预览测试](tests/test_render.py)、[test_report_fixed_compares_persisted_values_and_rechecks](tests/test_report_html.py)；独立复检、前后值、并排板图，非手机实机验证 |
| MCP stdio 六工具与路径约束 | 已验证 | [MCP 子进程测试](tests/test_mcp_server.py)；含 `dfm_fix_apply_copy`，握手、调用、拒绝覆盖 |
| Codex CLI + gpt-6.1-sol 经 MCP 真实调用 | 已验证 | [历史试算 6→5](samples/mcp_e2e/codex_gpt-6.1-sol.md)、[真实写副本 4→2](samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)、[`agent --backend codex-cli` 实跑 4→2](samples/agent_codex_cli/codex_gpt-6.1-sol.md)；`dfm_fix_apply_copy` 实际修改线宽/过孔外径，MCP 复检与离线 CLI 一致；限合成 EPRJ3，同一模型厂商，未固定后端快照，本次未重跑模型，桌面原生 DRC 待桌面验证 |
| skill 官方格式对齐与两个官方技能联用（`21d6cdd`） | 部分验证 | [skill/SKILL.md](skill/SKILL.md)、[MCP 文档](docs/mcp.md)；文档已列联用流程，未证明完整桌面执行成功 |
| Claude Code / Cursor 接入与 skill 桌面联动 | 待桌面验证 | [接入配置](docs/mcp.md)、[技能文件](skill/SKILL.md)；真实宿主未验证 |
| Windows 一键桌面验证、保存与原生 DRC | 待桌面验证 | [Windows 入口](scripts/desktop/run_windows.ps1)、[mock 测试](tests/test_desktop_workflow.py)、[桌面记录](docs/desktop-verify.md)；实机闭环未完成 |
| Gerber 落盘与独立查看器复核 | 待桌面验证 | [桌面 runner](dfm_agent/desktop.py)、[验证说明](docs/desktop-verify.md)；尚无实际文件内容复核证据 |
| Python CI 远端矩阵与本地质量检查 | 部分验证 | [CI 配置](.github/workflows/ci.yml)、[本地脚本](scripts/ci_local.sh)、[ruff 配置](pyproject.toml)；本地通过不等于远端矩阵验收 |
| 至少两家模型实测兼容 | 待外部key | [客户端](dfm_agent/agent/client.py)、[Agent 说明](docs/agent.md)；Codex / gpt-6.1-sol 两份记录属同一模型厂商，不算多厂商兼容；四家官方端点预设与 mock 均不计实测厂商 |
| 十类变异基准 P/R/F1 与修复复检通过率（`c315d12`） | 已验证 | [存档结果](benchmarks/results.json)、[基准测试](tests/test_benchmark.py)；标注范围内各 100%，插件孔修复 33.3%，不代表全板准确率 |
| 真实工程准确率/召回率、自动修复≥90%与原生 DRC 零新增 | 部分验证 | [设计目标](docs/design.md)、[变异基准](docs/benchmark.md)；尚无真实缺陷盲审，完整指标未验收 |
| BOM 分类≥95%、报告修复可追溯率100% | 部分验证 | [BOM 测试](tests/test_bom.py)、[报告测试](tests/test_report_html.py)；功能已有，完整标注和字段审计未开展 |
| Agent 成功率≥90%、故障自动恢复率≥90% | 部分验证 | [协议及错误分支测试](tests/test_agent.py)、[目标](docs/design.md)；固定任务集和故障成功率未统计 |
| ≤500 元件检查+导出≤5分钟 | 部分验证 | [纯检查计时](docs/benchmark.md)、[目标](docs/design.md)；含导出的完整链路未验收 |
| 真实制造验收 | 部分验证 | [规则边界](docs/rules.md)、[设计目标](docs/design.md)；仅有软件侧证据，未做实板制造验证 |

## 路线图

1. 扩充真实工程与规则正反例，完善几何模型，逐项记录阈值来源、近似和适用工艺。
2. 在有 GUI 的客户端验证 Source API 修改、持久化、原生 DRC 和工程重开，完善副本隔离及回滚。
3. 实测 Gerber 落盘与文件清单校验，使用独立查看器复核，核对原生网表和连接性，补齐修复前后审计证据。
4. 接入至少两家官方模型的真实兼容测试，改进报告，在现有变异基准之外补充真实工程标注，验证设计文档中的准确性、安全性和检查+导出性能目标。

文档总入口见[文档导航](docs/index.md)，111.4 秒演示草稿、配音、分镜及命令见[演示脚本](docs/demo.md)。

## 许可证

本项目以 [MIT 许可证](LICENSE) 开源。第三方参考资料（如嘉立创官方 skill）遵循其各自许可证，未随仓库再分发。

#嘉立创EDA AI生态热身赛
