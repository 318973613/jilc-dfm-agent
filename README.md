<h1 align="center">AI 辅助 DFM 检查与自动修复 Agent</h1>

当前版本：**v0.4.0**。变更见 [CHANGELOG](CHANGELOG.md#v0402026-12-07)；运行 `dfm-agent --version` 查看安装版本。

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

> **在线体验（已上线）：** [免安装在线体验页](https://318973613.github.io/jilc-dfm-agent/)

面向嘉立创 EDA 专业版 PCB 的离线 DFM 检查与安全修复副本工具；AI Agent 协助交互与解释，确定性规则负责判定。

**一条命令试用**（仓库根目录，Python 3.10+，无需安装、EDA 客户端或 API key）：

```bash
bash scripts/judge_demo.sh
```

脚本在仓库外生成演示工程、修复副本和报告，打开输出路径中的 `report.html` 即可查看。[Windows 与详细步骤](docs/quickstart.md)

- **真实板端到端**：8 个公开开源工程默认落盘违规 1393→462，新增为 0；accept-moves 本轮未重跑（历史 codex264：1402→469），原文件 SHA-256 8/8 不变；剩余主要为需重新布线的 `min_clearance` / `pad_track_clearance` 等；离线已验证，桌面DRC待验证。[逐工程证据](docs/field-fix.md) · [修复边界](docs/fix.md)
- `c3fb1ff` 修正 V3 R 路径的圆角半径：此前将半径误当作布尔方向标志，导致圆角板框丢失圆角。codex295 对 25 工程 / 31 PCB 的默认 check 审计确认，各规则计数不变；唯一完整告警记录差异是 fieldtest3 04 第 2 板的 4 条 `drill_to_board_edge`（`pad:166`、`pad:167`、`pad:200`、`pad:201`）的 `edge_segment_mm` 证据线段端点变化，`measured_mm`、阈值、分级及告警对象均不变。详见[圆角修正说明](docs/rules.md#v3-r-路径圆角半径codex295)。
- 解析器文字包络变换已修正，V3 defaultPad 焊盘尺寸支持有限写回；`text_box` 改用解析器包络两次评估均因尺寸近似偏大导致误报等原因被拒，当前未采用。见[规则限制](docs/rules.md#已知限制文字尺寸为近似包络)。
- 第二轮公开工程实测：codex289 全轮重跑，9 个有效工程 / 12 PCB，默认落盘口径 **744→319**，逐工程值见[逐工程报告](docs/field-test-2.md)。01 空工程排除。
- 第三轮公开工程实测：codex289 全轮重跑，8 工程 / 9 PCB，默认落盘口径 **1248→616**，共享封装拒绝与覆盖限制见[第三轮报告](docs/field-test-3.md)。
- `60a77db` 已修复缓存重规划入口遗漏 `rule_id` 的 bug；codex264 在 `0952bea` 完成三轮真实写回，codex265 补齐旧版 PAD 写回并独立复检，第二轮剩余降至 319；第三轮共享封装拒绝保留。
- 历史 `66b4c2a` 批次记录：`9443434` 为丝印平移加入量化后边距验证及必要的向内余量；`66b4c2a` 在钻孔检查中去重完全相同的物理孔记录，保留真实近孔。试算变化还包含 `fd8d68d` 的 PTH 焊环扩径包络修正；离线降数不代表桌面 DRC 通过。
- **演示板默认 4→2，人工确认位移后 4→0**：原创合成工程完成检查、修复副本及复检；剩余两项默认只建议位移，用户确认后可用 `--accept-moves` 接受；[演示证据](docs/judging.md#3-分钟体验路径)。
- **两级阈值**：推荐值与加工极限分开；实板 10 块 PCB 共 1393 条，低于极限 217 条、仅低于推荐或无独立极限依据 1176 条；[分级记录](docs/field-test.md#两级阈值实板复跑2026-12-05)。
- **受控基准**：12 条规则、900 个样本，FP=0、FN=0；这是受控样本的条件准确度，不代表生产板准确率或制造良率；[基准存档](docs/accuracy.md)。

离线结果不替代制造验收；桌面保存、原生 DRC 与 Gerber 闭环仍待验证。[评审证据](docs/judging.md) · [目标验收表](#目标验收表)

<p align="center">
  <a href="https://github.com/318973613/jilc-dfm-agent/actions/workflows/ci.yml"><img src="https://github.com/318973613/jilc-dfm-agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="#安装"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green" alt="License: MIT"></a>
  <a href="docs/judging.md"><img src="https://img.shields.io/badge/tag-%23%E5%98%89%E7%AB%8B%E5%88%9BEDA%20AI%E7%94%9F%E6%80%81%E7%83%AD%E8%BA%AB%E8%B5%9B-7C3AED" alt="#嘉立创EDA AI生态热身赛"></a>
</p>

<p align="center">
  <a href="docs/judging.md">评审速览：要求、证据与 3 分钟体验</a> · <a href="#快速开始">快速开始</a> · <a href="#功能列表">功能与证据</a> · <a href="#目标验收表">目标验收表</a>
</p>

<details>
<summary>板图、报告预览与真实终端演示</summary>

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

</details>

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

**人工确认位移**：`python -m dfm_agent try` 默认 **4→2**；剩余两项为走线离板边仅 **0.075 mm**、过孔出板框，需挪动带网络的铜，工具给出建议位移但默认不改。用户确认后运行 `python -m dfm_agent try --accept-moves`，演示结果为 **4→0**。

位移须通过同网重合端点跟随、拓扑不变、板框与板边阈值、原生 mil 量化、整板及副本重解析复检等闸门；仅写修复副本，原文件 **SHA-256 不变**。详见[人工确认建议位移](docs/fix.md#人工确认建议位移---accept-moves)。

### 评审体验：可复制的命令链

安装后可在任意可写临时目录依次执行（目录名须尚未使用）：

<!-- docs-commands:start -->
```bash
python -m dfm_agent try -o review-default
python -m dfm_agent try --accept-moves -o review-moves
python -m dfm_agent check review-default/demo.eprj2
python -m dfm_agent guide review-default/demo.eprj2
python -m dfm_agent diff review-default/demo.eprj2 review-default/demo_fixed.eprj2
python -m dfm_agent rules
```
<!-- docs-commands:end -->

预期：两次 `try` 分别为 **4→2**、**4→0**；源工程 `check` 有 **4** 条，
`guide` 试算后剩余 **2** 条，`diff` 显示**已解决 2 / 新增 0 / 仍存在 2**；
`rules` 展示规则目录。以上命令由 [文档命令回归](tests/test_docs_commands.py)直接读取并执行。

## 项目定位与边界

面向嘉立创 EDA 专业版 PCB 工程的 Python 原型：读取 Board JSON、`.eprj2` SQLite、旧版 `.epro` ZIP、V3 `.epro2`/`.epru` 及现代 `.eprj3` 文件夹工程中已支持的 PCB 数据，执行确定性 DFM 检查、BOM 可采购性检查，规划局部修复，再由规则引擎验证。AI Agent 负责自然语言交互、工具调用和中文解释，规则引擎负责判定。

当前可运行离线检查、内存修复试算，以及对 `.eprj2`、V3 `.epro2`、现代 `.eprj3` 使用 `fix --apply -o` 写入独立副本。写回只改通过安全闸门且能映射的 PCB 图元；`.eprj3` 复制整目录，仅修改 `pcb/*.epcb2` 中可映射的 LINE 线宽、VIA 外径及丝印尺寸/坐标，详见[修复说明](docs/fix.md)。它不等于桌面原位保存、原生 DRC 或 Gerber 制造验证。项目不是厂家生产审核工具；规则阈值、几何近似和未验证项见[规则说明](docs/rules.md)。

## 功能列表

| 能力 | 状态与边界 |
| --- | --- |
| 多格式离线检查 | 支持已解析图元；[格式范围](docs/parser.md)、[两级阈值与近似](docs/rules.md#推荐值与加工极限分级2026-12-05) |
| 检查覆盖完整性 `coverage` / `--strict-coverage` | 离线已验证；JSON、SARIF、HTML 与 MCP 提示未覆盖图元，CLI 可在覆盖不完整时退出 1；完整不等于可制造；[覆盖语义](docs/report.md#检查覆盖完整性) |
| 槽孔胶囊模型 | 离线已验证；完整 SLOT 尺寸与方向用于孔壁间距、孔到板边检查，缺失信息或不支持孔形仍回退圆模型；[实现](dfm_agent/rules/drill.py)、[验收口径](docs/judging.md#要求与证据) |
| 网络名大小写身份诊断 / `--net-canonicalize` | 部分验证； 默认大小写敏感，显式开启仅按本板 NET 表唯一 casefold 匹配在检查副本中归一化，不写回网络名。旧版修后 63 条的归一化对照不是当前物理修复结果；codex248 历史副本为 **202→62**、新增 **0**；codex257 修复后默认试算为 **202→62**，HEAD 写回与开启归一化后的计数未重验；见[规则说明](docs/rules.md#网络名大小写身份诊断) |
| 推荐来源 `--recommend-source capability` | 离线已验证；默认 `serviceguide`，capability 仅替换有明确数据的 standard 4/6 层 PTH 焊环推荐值，加工极限不变；[来源与边界](docs/rules.md#插件孔焊环推荐来源) |
| 半孔识别与 V割工艺错误 | CLI `check/fix/guide/diff/report/try` 支持 `--process-option castellated`；CNC 有条件替代，人工复核为 warning；V割候选保留普通检查并报 `castellated_requires_cnc` error；[四种实测](docs/field-test-3.md#05-半孔四种情况codex246247) |
| 文字增高＋短距平移原子事务 | 默认执行，量化后全闸门、整板检查及副本重解析；`--accept-moves` 用于铜图元建议位移；[06 实测与限制](docs/field-test-3.md#06-文字增高平移事务codex248) |
| 安全修复副本 | 线宽、焊环、丝印候选经安全闸门与副本复检；[写回边界](docs/fix.md) |
| 人工修复清单 `dfm-agent guide` / MCP `dfm_manual_guide` | 离线已验证；对自动修不了的剩余违规生成按类别汇总及逐条定位、原因、嘉立创EDA操作步骤、加工后果的清单（md/html/json，支持 `--accept-moves`）；[清单测试](tests/test_manual_guide.py)、[MCP 测试](tests/test_mcp_server.py)，实板例子见[目标验收表](#目标验收表) |
| FPC `profile_hint` / `--profile-compare fpc` | CLI check/report/guide 对同一输入只读复检 1oz/0.5oz，含反向新增项，不自动切换工艺；25 工程默认结果不变，仅首轮 02、06 出提示；[规则与证据](docs/rules.md#fpc-工艺只读对照codex267)。对照选项仅 CLI |
| 孔/焊环联合处置卡 | 186 张卡覆盖 391 条原告警；f3-05 的 80 张半孔卡覆盖 160 条，先确认半孔订单与 CNC 工艺；`guide --as-is / --writer-audit` 仅 CLI；[使用与边界](docs/guide.md#孔焊环联合处置卡) |
| 铜冲突处置任务卡 | 746 条铜告警组织为 101 张卡；排除 FPC 与大小写候选后 468 条对应 73 张卡。原始告警、分级和计数保留，集合数不等于修复数；[清单与报告](docs/guide.md#铜冲突处置任务卡) |
| 版本对比 `dfm-agent diff` | 离线已验证；比较两个工程版本，输出新增 / 已解决 / 仍存在三组违规及按规则汇总；有新增 `error` 级违规时退出码为 `1`，可用于 CI 门禁；实板例子：公开工程 04 原工程对比其自动修复写回副本，已解决 **279**、仍存在 **61**、新增 **0**；demo 工程修复前后：已解决 **2**、仍存在 **2**、新增 **0**；[版本对比测试](tests/test_diff.py)；本次未重跑 diff 命令；codex258 已重跑 04 写回及独立 check，demo 沿用 codex248 证据 |
| Agent / MCP / SARIF | 中文解释、工具调用与 CI 输出；[逐项证据](docs/judging.md#功能列表) |
| 桌面保存、原生 DRC、Gerber | 待桌面验证；[当前记录](docs/desktop-verify.md) |

完整功能状态、历史提交与测试入口见[评审证据](docs/judging.md#功能列表)，目标逐项验收见[下表](#目标验收表)。

## 体验说明与证据

[评审一分钟脚本及 Windows 命令](docs/judging.md#评审一分钟体验)会将产物写到仓库外全新目录；[演示几何与人工复核项](docs/quickstart.md)说明两种格式的 4→2 结果。
环境自检：`dfm-agent doctor` 或 `dfm-agent doctor --format json`；可选项缺失仅 warn，密钥只显示 set/unset。历史终端输出、配音步骤见[存档](docs/judging.md#体验说明与证据)。

<details>
<summary>架构与双路径：离线检查及待验证桌面路线</summary>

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

</details>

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

安装后以 `dfm-agent-mcp` 或 `python -m dfm_agent.mcp_server` 启动 stdio 服务器。共 8 个工具，包括检查、规划、渲染、报告、`dfm_fix_apply_copy`、`dfm_manual_guide` 及新增的只读 `dfm_diff`；默认试算，写回须显式调用副本工具。

[接入文档](docs/mcp.md)提供 Codex / Claude Code / Cursor 配置、路径权限和排错；[独立技能](skill/SKILL.md)提供交互流程。历史配置与验证边界保存在[评审存档](docs/judging.md#mcp-服务器与-skill)。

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

`stats/check/fix/bom` 默认输出 JSON，毫米数值展示保留至 4 位小数；`check/fix --format text` 可输出中文摘要；`agent` 输出报告路径，并写入 `reports/bad_board_agent_report.md`。默认即使发现违规，成功完成检查的命令也返回 **0**；`check --strict-coverage` 的例外见下文。不能将退出码 0 理解为“可生产”，应检查 `violations` 和 `coverage`。

需要可分享的单文件中文报告时运行 `dfm-agent report tests/fixtures/bad_board.json --profile 2layer --edge cnc -o report.html`；报告内嵌响应式样式和 SVG 板图，并列出检查结果与修复闸门。追加 `--agent` 可加入中文解读，无密钥时使用明确标记的离线模板。详见 [HTML 报告说明](docs/report.md)。

`check` JSON 新增 `coverage: {complete, unsupported, affected_rules}`；多 PCB 的每个 `pcbs[].check` 与顶层汇总均提供该字段。`unsupported` 按类型计数；未知几何保守标记本次启用的规则可能受影响（不受 `--tier` 筛选影响）。`complete=true` 仅表示未记录遗漏图元，不保证几何精度或可生产；零违规也须结合覆盖状态判断。`check --strict-coverage` 在覆盖不完整时返回 **1**，默认退出码保持兼容。SARIF 的 properties 与 warning notification、HTML 的“覆盖不完整”提示、MCP `dfm_check` 均携带相应信息。详见[报告说明](docs/report.md)。

`--net-canonicalize` 支持 `check/fix/guide/diff/report`，默认关闭。默认大小写敏感，电气间距违规可带 `net_identity: suspected_same_net` 与 `net_identity_evidence`，逐板 `net_name_conflicts` 汇总拼写差异。开启后仅对本板 NET 表唯一 casefold 匹配在检查副本中归一化；缺表、缺匹配或声明歧义不推断，不写回网络名。详见[网络身份说明](docs/rules.md#网络名大小写身份诊断)。

`--recommend-source {serviceguide,capability}` 支持 `rules/check/fix/guide/report/agent`，默认 `serviceguide`。`capability` 仅将 standard 4/6 层 `min_pth_annular_ring` 推荐值由 0.25 改为 0.20 mm，双层、FPC、无明确数据的自定义规则及独立加工极限不变。同一次调用的初检、候选安全验证、复检和报告沿用同一选择；减少推荐级告警不等于物理修复。详见[推荐来源说明](docs/rules.md#插件孔焊环推荐来源)。

`check`、`fix`、`agent`、`report` 支持 `--profile auto|2layer|4layer|6layer`（默认 `auto`）和 `--edge cnc|vcut`（默认 cnc）。自动模式合并工程层设置与实际铜对象使用的铜层，逐板选档：≤2 层用 `2layer`，3–4 层用 `4layer`，≥5 层用 `6layer`；超过 6 层需按实际叠层复核，无法识别层数时使用双层档。显式指定档位优先于自动检测；旧 `--layers` 默认值不会强制自动模式使用双层档。检查与 CLI 修复试算共用所选阈值，JSON 记录 `profile`、`profile_source` 和 `detected_copper_layer_count`。详见[规则说明](docs/rules.md)。

默认规则文件 [jlc_default.json](dfm_agent/rules/jlc_default.json) 共 20 条配置：19 条参与默认检查，另 1 条 `acute_trace_angle` 默认关闭，通过 `dfm-agent check <工程路径> --heuristics` 启用。运行时板框几何错误 `outside_board` 不在这 20 条配置中。旧引擎把 45° 折线误报为锐角的判定已移除；可选锐角筛查结果单列在 `heuristics`，不计入 `violations` 或违规总数。8 个工程、10 块 PCB 实测命中 **211→7→5**；[逐条复核](docs/field-test.md#改进后锐角结果8-个原始工程包重跑)保留中间 7 条记录，后续默认 0.01° 容差与重叠铜带过滤排除其中 2 条误报，本机只读重跑合计 5 条。HTML 报告单列“启发式提示（非制造违规）”及角度/筛查阈值，SVG 标顶点；几何命中须人工复核，不能视为已确认的制造缺陷。

`keepout_violation` 默认启用，在所有工艺档位均为 error：按 REGION 明确的禁止类型，检查同层或多层对象是否侵入禁止区域，边界接触也报错。覆盖走线、过孔、铜填充、实际覆铜缓存等；未填充的 POUR 边框不视为铜，禁止覆铜也不等于禁止走线。输出含 `object_id`、`region_id`、`object_type`、`source`；元件仅按放置原点近似判断，封装外形仍需编辑器复核。详见[禁止区域规则与局限](docs/rules.md#keepout_violation禁止区域)。

钻孔规则以 [docs/rules.md](docs/rules.md#钻孔孔壁检查2026-12-05) 的阈值来源与近似说明为准：`via_hole_spacing` 使用已核实的嘉立创孔壁间距 0.254 mm，`pth_hole_spacing` 沿用含插件孔孔对的 0.45 mm。圆孔按中心距减两个孔半径；完整 SLOT 使用胶囊模型（旋转中心线段加半径），按线段最短距离减半径计算圆/槽、槽/槽孔壁间距。同网也检查，每对仅报一次；`objects` 证据含对象索引、孔中心及孔径，槽孔另含长宽、角度、中心线、半径与 `geometry_model`。

`drill_to_board_edge` 为 warning，圆孔按孔中心到闭合板框的最近距离减孔半径，完整 SLOT 按中心线到板边距离减半径，与铜盘边规则独立；**近似借用 `copper_to_board_edge` 的 CNC 0.3 mm / V割 0.4 mm，官方孔壁专用阈值待核实，非官方钻孔制造限值**。来源为 `approximation:copper_to_board_edge`，优先复用自定义铜边阈值；证据含最近板边线段。无闭合板框则跳过；仅尺寸、角度完整的 SLOT 使用胶囊模型，缺失信息及 RECT/ROUND_RECT 等未支持孔形仍用圆模型并提示 `slot geometry unavailable`。孔壁镀铜、盲埋孔跨度及环宽/最小孔径规则不在此次几何替换范围，不能替代原生 DRC 或制造审核。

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

Python 3.10+，在仓库根目录安装 `python -m pip install -e '.[dev]'` 后运行。以下案例由 [CLI 冒烟测试](tests/test_cli_smoke.py)覆盖，无需桌面或模型密钥：

| 用例 | 命令 | 输入 | 预期输出与断言 |
| --- | --- | --- | --- |
| 对象统计 | `dfm-agent stats tests/fixtures/bad_board.json` | PCB JSON 夹具 | JSON：`units=mm`；3 条走线、1 个过孔、0 个焊盘、1 条文字、1 个板框；最小线宽 0.08 mm、孔径 0.3 mm |
| DFM 检查 | `dfm-agent check tests/fixtures/bad_board.json` | 同一 PCB 夹具，默认双层 1oz | `violations` 含 `min_track_width`、`min_clearance`、`min_via_annular_ring`；线宽违规定位 `track:0`，含实测值和来源 |
| 修复试算 | `dfm-agent fix tests/fixtures/bad_board.json --dry-run` | 同一 PCB 夹具 | `plan.actions` 非空；`verification` 含 `applied` 与 `manual_review`；违规数减少、`network_unchanged=true`；输入文件字节不变 |
| BOM 检查 | `dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv --output /tmp/dfm-bom.json` | BOM JSON + 手工库存 CSV | `is_sample=true`；R1 缺编号、C1 零库存、U1 封装不符；`--output` 文件保存导入 BOM，标准输出为检查报告 |
| Agent 离线降级 | `OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'` | PCB 夹具 + 中文请求，无密钥 | 输出“报告已写入”；Markdown 含原始需求、违规摘要、修复计划及 `dry-run` 说明 |

输出摘录、官方样例逐项结果及历史测试数量见[评审存档](docs/judging.md#至少-3-个可运行测试)。缺少外部样例的跳过项不计通过。

## 两级阈值与实板结果

推荐值来自[嘉立创制造工艺要求](https://www.jlc.com/portal/1/serviceGuide)，加工极限来自[嘉立创工艺能力页](https://www.jlc.com/portal/vtechnology.html)。命中仍按推荐值收录，修复目标及总数口径不变：

| 分级 | 严重性 | 含义 |
| --- | --- | --- |
| `below_limit` | `error` | 测量值低于有依据的加工极限（沿用比较容差），无法常规生产 |
| `below_recommended` | `warning` | 达到极限但低于推荐值，或没有独立极限依据；需复核，不能据此断言无法制造 |

等于极限不计入低于极限；无独立极限时 `limit_mm=null`。[规则说明](docs/rules.md#推荐值与加工极限分级2026-12-05)列出适用层数、铜厚、FPC 及几何近似。

[实板分级复跑](docs/field-test.md#两级阈值实板复跑2026-12-05)：8 个工程、10 块 PCB，按 auto / standard / 1oz / cnc 共 **1393 条 = 217 条低于极限 + 1176 条低于推荐或无独立极限依据**。其中 640 条过孔焊环告警归为 `below_recommended`（warning），未当作无法常规生产。历史误报排查和性能数据见[逐项证据](docs/judging.md#真实工程实测与近期修复)；定向抽样不能推算总体误报率，实际订单工艺仍待桌面 DRC 对照。

## 受控几何准确度基准

[准确度记录](docs/accuracy.md)使用独立合成板和独立于检查器生成的几何标签：12 条规则、900 个受控样本（TP=600、TN=300、FP=0、FN=0），本次记录未观察到误判。**这是受控样本的条件准确度，不代表生产板准确率或制造良率；本次未观察到误判不证明真实工程没有误判。** 丝印标签基于估算文字包围盒，插件孔与钻孔到板边沿用现有几何近似。

复现入口为 `python scripts/accuracy_bench.py`，默认写入 `docs/accuracy.md`；可用 `python scripts/accuracy_bench.py --seed 20261205 --n 25 --output /tmp/dfm-accuracy.md` 将报告写到仓库外。本次文档同步未重跑基准。

## 丝印自动修复与安全边界

自动候选现包含 `min_track_width`、`min_via_annular_ring`、`min_pth_annular_ring`、`min_via_hole`（孔径放大），以及新增的 `min_silk_width`、`min_silk_height`、`silk_outside_board`；另支持针对 `min_clearance` / `pad_track_clearance` 的走线局部收窄（`neck_track`）。丝印尺寸增至当前工艺阈值，出板文字或丝印 LINE 按最短安全平移移入板框并保留板边距；凹板框、挖孔/多轮廓、尺寸缺失或无法证明安全时转人工。

规划与应用阶段均检查候选；新增任何违规都会拒绝并保留原几何，不能只比较违规总数。应用以累计接受的几何为基线，结束后独立整板审计；写回副本重解析后要求目标消失、对象数一致且无新增违规，否则取消输出。三种支持写回的格式均有丝印尺寸与平移回归；文字包络缺少真实字体、对齐和旋转信息，通过 gate 只表示通过当前规则，生产前仍需编辑器复核。完整名单、格式与限制见[修复说明](docs/fix.md)。

## 变异基准：准确性、修复率与性能

[十类变异基准](docs/benchmark.md)及[结果数据](benchmarks/results.json)记录标注范围内 P/R/F1、修复复检通过率与性能；逐项数字、运行环境及复现命令见[评审存档](docs/judging.md#变异基准准确性修复率与性能)。这些指标不代表全板准确率或制造验收。

## 模型兼容

已存档 Codex CLI + gpt-6.1-sol 的 MCP 试算与合成 EPRJ3 副本写回结果，见[模型证据](docs/judging.md#模型复现与证据边界)。同一模型厂商不计多厂商兼容；四家官方端点预设与 mock 不计带密钥实测。

[版本对比与人工清单真实记录](samples/mcp_e2e/codex_gpt-6.1-sol_diff_guide.md)：2026-12-06，Codex CLI 0.174.0 + gpt-6.1-sol 真实调用 `dfm_check` → `dfm_fix_apply_copy` → `dfm_diff` → `dfm_manual_guide`，初检 4 项、副本 4→2、已解决 2 / 新增 0 / 仍存在 2，桌面 DRC 未执行。

`agent --backend codex-cli`、vendor 配置、离线降级与历史链路限制见[Agent 文档](docs/agent.md)及[历史说明](docs/judging.md#模型兼容)。至少两家模型实测仍待外部 key，桌面原生 DRC 仍待验证。

## 目标验收表

状态统一为：**已验证**（限定证据范围）、**离线已验证**（仅软件侧核验）、**部分验证**（已有实现或局部证据，完整指标未验收）、**待桌面验证**、**待外部key**。测试文件是可复现入口；历史实测不冒充本次执行，跳过用例不算通过验证。设计目标不等于实测结论。实测采用监督方 c324 在提交 `ead166f` 上的复跑：25 工程 / 31 PCB 全部从原始工程真实写回并独立 check，三轮分别 **1393→462 / 744→319 / 1248→616**，新增/升级均为 **0**，默认修后合计 **1397** 条，原件 SHA-256 25/25 不变。`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。首轮 accept-moves 本轮未重跑，历史 codex264 的 1402→469 仅作对照。f3-05 仍保留 4 项共享封装写回拒绝。外部 c324 原始 JSON 与 runs.json 未随仓库发布；本次文档同步仅运行指定文档测试与 ruff。

| 目标 | 状态 | 验证命令、证据或边界 |
| --- | --- | --- |
| 半孔识别与 `--process-option castellated` | 离线已验证；制造工艺部分验证 | codex246/247：05 CNC 默认 **828**、开启后 **788**；80 个候选仅 60 个可替代普通孔边/焊环项，20 个板外中心候选保留普通项；复核为 warning / `process_review`，不等于制造通过。[四种情况](docs/field-test-3.md#05-半孔四种情况codex246247) |
| V割半孔 `castellated_requires_cnc` | 离线已验证 | 识别到候选即逐孔 error / `process_incompatible`，无论是否开启半孔替代均保留普通检查，`--tier limit` 仍补报；05 V割默认 **908**、开启 **988**，均有 **80** 条 error。全板 edge 无法表达逐边加工；仅禁止半孔边 V割。[规则](docs/rules.md#金属化半孔--邮票孔边缘焊盘) |
| 文字增高＋平移原子事务 | 离线已验证；桌面待验证 | codex248：默认 `increase_silk_height_move`，8 方向、1 mil 网格、欧氏位移≤2 mm，量化后全闸门和整板复检、四种格式原子写回及重解析一致性；fieldtest3 06 **202→62**、新增 **0**，相对旧修后 **63→62**，未达 61 的保守拒绝原因见[实测](docs/field-test-3.md#06-文字增高平移事务codex248)。字体仍为近似包络；[测试](tests/test_text_height_move.py) |
| 半孔后处理与安全复检 | 离线已验证 | codex247：显式 `PostProcessor` 钩子，无函数别名替换；候选相关修复整板复检，缓存隔离上下文。四种 05 check 完整输出与 codex246 全等；25 工程 / 31 PCB 默认剥除 hint 后全部原违规逐项一致；[测试](tests/test_post_hooks.py) |
| 检查覆盖完整性与严格覆盖门禁（`45ba805`） | 离线已验证 | `coverage: {complete, unsupported, affected_rules}`，逐板及顶层汇总；codex236 summary：fieldtest3 07 违规 **0**，仍为 `complete=false`（含 **71** 个未建模 IMAGE），默认/严格退出码 **0/1**；demo 原板/修复副本 `complete=true`、退出码均 **0/0**；[覆盖语义](docs/report.md#检查覆盖完整性)、[回归入口](tests/test_coverage_status.py) |
| 槽孔胶囊模型（`cfb73d5`） | 离线已验证 | codex237 summary：旧 **17** 工程钻孔告警集合与测量值不变；fieldtest3 04 总数 **151→151**、孔间距 **64→64**，这 **64** 条均为 ROUND/ROUND；槽孔到板边测量有修正，无新增告警；缺失/未支持孔形保留圆模型提示；[实现](dfm_agent/rules/drill.py)、[回归入口](tests/test_rules_drill_slot.py) |
| 网络名大小写身份诊断 / `--net-canonicalize` | 部分验证 | 默认大小写敏感，显式开启仅按本板 NET 表唯一 casefold 匹配在检查副本中归一化，不写回网络名。旧版修后 63 条的归一化对照不是当前物理修复结果；codex248 历史副本为 **202→62**、新增 **0**；codex257 修复后默认试算为 **202→62**，HEAD 写回与开启归一化后的计数未重验；见[规则说明](docs/rules.md#网络名大小写身份诊断) |
| `--recommend-source capability`（`1cffd36`） | 离线已验证 | codex242 summary：fieldtest3 六块四层板原板 **1184→1168**、极限 error **831→831**；同一修复后模型 **520→504**、极限 error **381→381**，均仅减少推荐级 **16** 条、新增 **0**，不是物理修复；默认 `serviceguide` 不变；[来源说明](docs/rules.md#插件孔焊环推荐来源)、[回归入口](tests/test_recommend_source.py) |
| 在线体验页上线 | 已验证 | `curl -I https://318973613.github.io/jilc-dfm-agent/`；[页面](https://318973613.github.io/jilc-dfm-agent/)、[生成脚本](scripts/build_site.py)，已上线；本次未重跑远端探测 |
| 受控几何准确度：900 个样本、0 误判 | 已验证 | `python scripts/accuracy_bench.py --seed 20261205 --n 25 --output /tmp/dfm-accuracy.md`；[存档](docs/accuracy.md) FP=0、FN=0，条件准确度，不代表生产板准确率或制造良率；本次未重跑 |
| 丝印尺寸与出板修复、安全 gate 及副本写回 | 离线已验证，桌面DRC待验证 | `python -m pytest -q tests/test_fix_silk.py`；[名单与机制](docs/fix.md)，`min_silk_width` / `min_silk_height` / `silk_outside_board`；拒绝新增违规、结束整板审计，三种格式重解析复检；本次未重跑此专项 |
| 人工修复清单 `dfm-agent guide` / MCP `dfm_manual_guide` | 离线已验证 | 对自动修不了的剩余违规生成按类别汇总及逐条定位、原因、嘉立创EDA操作步骤、加工后果的清单（md/html/json，支持 `--accept-moves`）；证据：[tests/test_manual_guide.py](tests/test_manual_guide.py)、[MCP 测试](tests/test_mcp_server.py)；codex248 公开工程 04 默认修后 **61**、accept-moves 后 **58**，新增 **0**；当前逐类别清单计数部分验证，未从旧记录外推 |
| FPC `profile_hint` / `--profile-compare fpc` | 离线已验证 | CLI check/report/guide 对同一输入只读复检 1oz/0.5oz，含反向新增项，不自动切换工艺；25 工程默认结果不变，仅首轮 02、06 出提示；[规则与证据](docs/rules.md#fpc-工艺只读对照codex267)。对照选项仅 CLI |
| 孔/焊环联合处置卡 | 离线已验证 | 186 张卡覆盖 391 条原告警；f3-05 的 80 张半孔卡覆盖 160 条，先确认半孔订单与 CNC 工艺；`guide --as-is / --writer-audit` 仅 CLI；[使用与边界](docs/guide.md#孔焊环联合处置卡) |
| 铜冲突处置任务卡 | 离线已验证 | 746 条铜告警组织为 101 张卡；排除 FPC 与大小写候选后 468 条对应 73 张卡。原始告警、分级和计数保留，集合数不等于修复数；[清单与报告](docs/guide.md#铜冲突处置任务卡) |
| 版本对比 `dfm-agent diff` | 离线已验证 | 比较两个工程版本，输出新增 / 已解决 / 仍存在三组违规及按规则汇总；有新增 `error` 级违规时退出码为 `1`，可用于 CI 门禁；实板例子：公开工程 04 原工程对比其自动修复写回副本，已解决 **279**、仍存在 **61**、新增 **0**；demo 工程修复前后：已解决 **2**、仍存在 **2**、新增 **0**；[版本对比测试](tests/test_diff.py)；本次未重跑 diff 命令；codex258 已重跑 04 写回及独立 check，demo 沿用 codex248 证据 |
| 人工确认位移 `--accept-moves` | 离线已验证，桌面DRC待验证 | codex248 历史 demo 默认 **4→2**，accept-moves **4→0**；codex289 首轮 8 个工程默认 **1393→462**，新增违规 **0**；`--accept-moves` 本轮未重跑（历史 codex264：1402→469），所有原件 SHA-256 不变；历史 codex264 的 04 默认 **61**、确认后 **58**，当前默认为 **51**。文字增高与短距平移默认执行，此选项用于铜图元建议位移；[逐工程证据](docs/field-fix.md) |
| 解析器畸形输入健壮性 | 已验证 | `python -m pytest -q tests/test_parser_robustness.py`；[健壮性回归](tests/test_parser_robustness.py)：12 个崩溃场景、6 类异常转为中文 `ProjectError`，CLI 退出码 **2**；限所列畸形输入，不代表任意输入均兼容；本次未重跑 |
| HTML 报告展示建议位移 | 已验证 | `python -m pytest -q tests/test_report_html_suggestions.py`；[报告回归](tests/test_report_html_suggestions.py)、[展示与状态说明](docs/report.md)：展示建议 Δx / Δy、不可计算原因及确认/拒绝状态，缺少写回与复检证据不标为已应用；本次未重跑 |
| 丝印文字平移 `silk_move`（保守闸门） | 离线已验证，桌面DRC待验证 | `python -m pytest -q tests/test_fix_silk_move.py`；[平移回归](tests/test_fix_silk_move.py)、[闸门与指定实板记录](docs/fix.md#丝印焊盘重叠的保守文字平移2026-12-05)；实板复现：`python scripts/field_fix_report.py ${FIELDTEST_DIR} --boards 01 --output /tmp/dfm-field-silk-01.md`（需外部工程）；01 号工程的 **8 项 `silk_pad_overlap` 全部仍转人工**，板框缺失或包含多轮廓/挖孔，无法证明安全平移；本次未重跑 |
| fix 实板 08 号工程性能 | 部分验证 | `time python -m dfm_agent fix ${FIELDTEST_DIR}/08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro --apply -o /tmp/dfm-perf-08.epro --format json`（需外部工程及全新输出路径）；监督方 c324 在提交 `ead166f` 上的 fix **16.7 秒**，该工程写回副本与 c321 基线逐字节一致；历史提交 3735c92 为 **63s**（回退前 **13 分 17 秒**，当次输出逐字节一致）。仅该工程 fix 耗时，不代表检查+导出完整链路达标 |
| fix 性能优化与真实尺寸铺铜 | 部分验证 | 既有空间网格、keepout/丝印板边剪枝等优化基础上，新增丝印移动板框凸性缓存，以及 `7003ac7` 最短平移提前退出与板框索引、`ffc03c0` 最近线段查询的缓存 AABB 线段树。`3ef6254` 新增几何坐标感知的深拷贝 memo、过孔到板边 AABB 树、走线到铜多边形复用精确几何索引、矩形包围盒丝印约束角点选取。`a4291e9` 新增板框准备结果与文字包围盒出板/边界距离的有界 LRU 缓存，以及单次提案事务内焊盘包围盒索引。`0271d94` 新增过孔间距按坐标与线宽快照缓存走线空间索引、复用板框距离树，并用铺铜空间索引减少走线/铺铜、铺铜/铺铜、焊盘/铺铜无关配对。`b47f639` 扩展深拷贝 memo，覆盖铺铜轮廓/填充中嵌套的数值坐标叶列表。此前 c312 在 `b47f639` 上复跑的全部 JSON 与写回副本相对 c309 基线逐字节一致（c309 在 `0271d94` 上 fix 合计 328.0 秒）。`dc45187` 优化手工建议的重复间距计算、过孔扩孔判定的铺铜空间筛选、走线缩颈的线段距离缓存与包围盒剪枝，以及丝印移动的板框缓存与约束惰性计算。监督方 c315 的全部 JSON（输出目录归一化后）与写回副本相对 c312 基线一致，写回副本逐字节一致；c312 fix 合计为 313.6 秒。`52ae19e` 在修复事务内复用 keepout 报告，并按板框与孔脊线坐标缓存钻孔最近边、距离及板内判断。监督方 c318 的全部 JSON 与写回副本相对 c315 基线逐字节一致；c315 在 `dc45187` 上 fix 合计为 293.9 秒。`493e2da` 新增连通性比较跳过共享记录、丝印候选浅复制文字、焊盘间距用包围盒证明远处对象安全，并按不可变板框坐标缓存 prepared outline。监督方 c321 的全部 JSON 与写回副本相对 c318 基线逐字节一致；c318 在 `52ae19e` 上 fix 合计为 272.4 秒。`ead166f` 新增规则引擎、keepout 与焊盘放大检查在修复事务内复用 prepared 填充几何与精确距离结果。监督方 c324 的全部 JSON 与写回副本相对 c321 基线逐字节一致；c321 在 `493e2da` 上 fix 合计为 254.1 秒。监督方 c324 在提交 `ead166f` 上默认 fix：f1-01 **23.8 秒**、f1-02 **22.0 秒**、f1-04 **21.3 秒**，25 工程合计 **239.1 秒**（runs.json 的 fix 步骤原始 seconds 以 math.fsum 未舍入求和后取一位小数，不含前后 check）；三轮违规计数不变：1393→462、744→319、1248→616，新增/升级 0；单次耗时不代表普遍加速比例；[逐工程耗时与圆角修正边界](docs/field-fix.md) |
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
| EPRJ3 一键体验（`28ebd84`） | 已验证 | [体验测试](tests/test_quickstart_eprj3.py)、[历史实跑 4→2](docs/judging.md#3-分钟体验路径)；仅合成文件夹工程 |
| 配音解说稿与 `--voiceover-dir`（`2c7bf36`） | 部分验证 | [解说稿](demo/narration.json)、[生成器](scripts/demo/make_demo.py)；本次未运行混音，桌面实录、内容核实与发布待完成 |
| 局部线宽/过孔及插件孔焊环修复规划 | 已验证 | [修复测试](tests/test_fix.py)；内存试算、安全闸门、人工复核 |
| `.eprj2` 离线写回新副本 | 离线已验证，桌面DRC待验证 | [写回测试](tests/test_writer_eprj2.py)；仅可映射的原生图元，封装内焊盘需人工处理 |
| V3 `.epro2` 离线写回 | 离线已验证，桌面DRC待验证 | [实板逐工程结果](docs/field-fix.md)、[写回与回退机制](docs/fix.md)；副本重解析复检，原件保持不变，限安全且可映射动作 |
| 旧版 `.epro` 有限离线副本写回 | 离线已验证，桌面DRC待验证 | [旧版写回机制与实板结果](docs/fix.md#任务-b旧版-epro-离线写回2026-12-05)、[本轮汇总](docs/field-fix.md)；支持 VIA 外径、STRING / 可见 ATTR 丝印尺寸与安全文字平移，以及可映射 ELLIPSE/RECT/OVAL 的旧版 PAD 宽高标量写回；codex265 f2-02 落盘 **11→1**，无安全可写动作时不生成副本 |
| `.eprj3` 整目录副本写回（`40d162c`） | 部分验证 | [写回测试](tests/test_writer_eprj3.py)：`test_eprj3_writeback_copies_folder_and_changes_only_target_scalars`、`test_fix_cli_dispatches_folder_project_writeback`；原件和其他文件不变，历史测试覆盖线宽/过孔外径；现另有[丝印尺寸/坐标回归](tests/test_fix_silk.py)，重解析复检；官方格式校验为客户端存在时的条件分支，桌面重开未完成 |
| 增量安全闸门与结束时全板审计 | 已验证 | [增量测试](tests/test_fix_incremental.py)；外部样例缺失时对应测试会跳过 |
| 8 个公开开源工程端到端检查、写回副本与复检 | 离线已验证，桌面DRC待验证 | [逐工程报告](docs/field-fix.md)、[安全闸门](docs/fix.md)：1393→462、默认新增 0；accept-moves 本轮未重跑（历史 codex264：1402→469），原文件 SHA-256 8/8 不变；剩余主要为需重新布线的 `min_clearance` / `pad_track_clearance` 等；本轮默认全部生成副本并独立复检；默认 917 项真实写回 |
| BOM 提取与本地快照检查 | 已验证 | [BOM 测试](tests/test_bom.py)、[演示快照](data/jlc_parts_snapshot.csv)；非实时库存或报价 |
| 中文 Agent、离线模板和模型工具循环 | 已验证 | [Agent 测试](tests/test_agent.py)；本地 HTTP mock / Fake，不代表真实厂商兼容 |
| SVG、HTML 与修复前后对比（`ef4eca7`） | 已验证 | [预览测试](tests/test_render.py)、[test_report_fixed_compares_persisted_values_and_rechecks](tests/test_report_html.py)；独立复检、前后值、并排板图，非手机实机验证 |
| MCP stdio 8 个工具与路径约束 | 已验证 | [MCP 子进程测试](tests/test_mcp_server.py)；含 `dfm_fix_apply_copy` 与只读 `dfm_diff`，握手、调用、拒绝覆盖 |
| Codex CLI + gpt-6.1-sol 经 MCP 真实调用 | 已验证 | [历史试算 6→5](samples/mcp_e2e/codex_gpt-6.1-sol.md)、[真实写副本 4→2](samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)、[`agent --backend codex-cli` 实跑 4→2](samples/agent_codex_cli/codex_gpt-6.1-sol.md)；`dfm_fix_apply_copy` 实际修改线宽/过孔外径，MCP 复检与离线 CLI 一致；限合成 EPRJ3，同一模型厂商，未固定后端快照，本次未重跑模型，桌面原生 DRC 待桌面验证 |
| skill 官方格式对齐与两个官方技能联用（`21d6cdd`） | 部分验证 | [skill/SKILL.md](skill/SKILL.md)、[MCP 文档](docs/mcp.md)；文档已列联用流程，未证明完整桌面执行成功 |
| Claude Code / Cursor 接入与 skill 桌面联动 | 待桌面验证 | [接入配置](docs/mcp.md)、[技能文件](skill/SKILL.md)；真实宿主未验证 |
| Windows 一键桌面验证、保存与原生 DRC | 待桌面验证 | [Windows 入口](scripts/desktop/run_windows.ps1)、[mock 测试](tests/test_desktop_workflow.py)、[桌面记录](docs/desktop-verify.md)；实机闭环未完成 |
| Gerber 落盘与独立查看器复核 | 待桌面验证 | [桌面 runner](dfm_agent/desktop.py)、[验证说明](docs/desktop-verify.md)；尚无实际文件内容复核证据 |
| Python CI 远端矩阵与本地质量检查 | 部分验证 | [CI 配置](.github/workflows/ci.yml)、[本地脚本](scripts/ci_local.sh)、[ruff 配置](pyproject.toml)；本地通过不等于远端矩阵验收 |
| 至少两家模型实测兼容 | 待外部key | [客户端](dfm_agent/agent/client.py)、[Agent 说明](docs/agent.md)；Codex / gpt-6.1-sol 两份记录属同一模型厂商，不算多厂商兼容；四家官方端点预设与 mock 均不计实测厂商 |
| 十类变异基准 P/R/F1 与修复复检通过率（`c315d12`） | 已验证 | [存档结果](benchmarks/results.json)、[基准测试](tests/test_benchmark.py)；标注范围内各 100%，插件孔修复 33.3%，不代表全板准确率 |
| 真实工程准确率/召回率、自动修复≥90%与原生 DRC 零新增 | 部分验证；离线已验证，桌面DRC待验证 | [本轮实板证据](docs/field-fix.md)、[修复边界](docs/fix.md)：1393→462、默认新增 0；accept-moves 本轮未重跑（历史 codex264：1402→469）；不代表达到自动修复≥90%或原生 DRC 零新增，尚无真实缺陷盲审，完整指标未验收 |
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
