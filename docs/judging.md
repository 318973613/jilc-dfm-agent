# 评审速览

核对日期：2026-12-04（UTC）。本页将比赛要求对应到可复核证据；✅ 只表示该行限定范围已实测，🚧 表示尚需桌面、外部 key 或外部材料补齐，不代表已完赛或通过制造验收。

## 要求来源

已联网读取[比赛页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)的“作品提交要求”“评审机制”“模型接入与兼容性”和“参赛项目要求”。网页读取工具报错后，用 `curl -L` 成功读取 HTML 正文，无需采用 README 回退。可复核：

```bash
curl -L https://oshwhub.com/activities/ai-hardware-tool-ecosystem -o /tmp/contest.html
```

以下为要求的概括，不是完整规则转载。当前页面要求使用模型的作品至少验证一家厂商；多家厂商实测属于兼容性加分。README 中“至少两家模型实测兼容”是本项目的进一步目标。赛事具体评分权重、难度分段及专项加分规则尚待主办方公布，不能推算得分。

## 要求 → 实现 → 证据 → 状态

| 要求 | 我们的实现 | 证据链接、命令或提交 | 状态与边界 |
| --- | --- | --- | --- |
| 赛事期间新立项、新建 GitHub 公开仓库，保留从启动起真实连续的 Commit / PR | 公开仓库包含立项、探针、解析、规则、修复、测试、文档等分步提交；本次统计 54 次提交，跨度 7小时53分53秒 | [公开仓库](https://github.com/318973613/jilc-dfm-agent)、[仓库 API](https://api.github.com/repos/318973613/jilc-dfm-agent)、[提交历史](https://github.com/318973613/jilc-dfm-agent/commits/main/)；统计方法见下节 | ✅ 已实测公开访问与历史；只覆盖当前一天的开发记录，后续仍须持续保留，不承诺整个赛期的连续性 |
| 中文 README 和目标验收表 | 中文说明安装、架构、输入格式、功能边界，逐项目标标明已测和待测 | [README](../README.md)、[目标验收表](../README.md#目标验收表)、[设计目标](design.md) | ✅ 已核对文档存在；表内待验收项不算已完成 |
| 至少 3 个可运行测试案例；README 写明安装、命令和预期结果 | 仓库夹具即可运行 stats / check / fix，无桌面、无 key；双 CLI 入口另有 subprocess 回归测试 | [README 案例表](../README.md#至少-3-个可运行测试)、[测试实现](../tests/test_cli_smoke.py)、[输入夹具](../tests/fixtures/bad_board.json)；本页附三条实跑摘要 | ✅ 三条均退出 0；CLI + MCP 回归本次 53 passed |
| 视频可在评审期间查看，说明用户、场景、问题，展示真实输入、过程、结果和异常处理，对照立项目标说明完成情况 | 已提供约 120 秒静音中文字幕草稿生成器、配音稿和分镜；CLI/报告、合成工程写回、MCP 记录可生成镜头 | [生成器](../scripts/demo/make_demo.py)、[演示说明与配音稿](demo.md)、提交 [62e3c7d](https://github.com/318973613/jilc-dfm-agent/commit/62e3c7d) | 🚧 待桌面实录、配音和外部发布；目前没有本页已核验的公开视频地址。占位卡不是桌面成功证据，生成器不等于提交视频完成；条件变化/异常处理仍需在成片中明确展示 |
| README 和视频发布话题或简介完整保留统一标签 | README 已含 `#嘉立创EDA AI生态热身赛`；生成器片头片尾及配音稿含同一标签 | [README](../README.md)、[生成器 TAG](../scripts/demo/make_demo.py)、[视频脚本](demo.md) | ✅ README/脚本已核对；🚧 视频发布后的话题或简介待核验，片内标签不能替代发布简介 |
| AI Agent 赛道接入模型；提供可复现记录，注明厂商、模型及版本、样例、预期和命令 | 已存 Codex CLI 0.174.0 + 请求模型 `gpt-6.1-sol` 经 MCP 调用 `dfm_check` → `dfm_fix_plan` 的真实记录；同一 bad_board 样例检查 6 条，试算后 5 条 | [真实模型记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)、[MCP 接入](mcp.md)、[服务实现](../dfm_agent/mcp_server.py)、提交 [b270ac6](https://github.com/318973613/jilc-dfm-agent/commit/b270ac6)；复现见下文 | ✅ 已有真实宿主/模型调用记录，本次未重跑模型；它与独立 Python Agent 的中转 403 / offline 记录分属不同链路。记录未固定后端模型快照或证明供应商直连，厂商计数/版本材料仍待补齐 |
| 多厂商加分须在同一作品版本、同一组样例实测；一家只计一次 | DeepSeek、通义千问（dashscope）、智谱（glm）、Kimi 四家官方兼容端点预设；本地 mock / Fake 覆盖协议 | [厂商配置与验证边界](agent.md)、[客户端](../dfm_agent/agent/client.py)、[Agent 测试](../tests/test_agent.py) | 🚧 待外部 key；四家均未带 key 实测，预设和 mock 不计兼容厂商，不宣称已达两家 |
| 基于嘉立创 EDA CLI / 工程生态提供实际、可复核功能 | 离线路线可检查与报告，`.eprj2` 可写出独立副本；桌面路线提供 CLI 发现、工程副本、修改、保存、DRC 和 Gerber 流程入口 | [桌面 runner](../dfm_agent/desktop.py)、[Windows 脚本](../scripts/desktop/run_windows.ps1)、[核验记录](desktop-verify.md)、[离线写回说明](fix.md)、[解析边界](parser.md) | ✅ 离线一键流程本次已跑通；🚧 待 Windows 桌面实测，原位保存、原生 DRC 和 Gerber 未闭环；现代 `.eprj3` 未完整支持 |
| 评审对照立项目标、代码、测试及视频核验；实际功能与材料必须真实准确、可体验 | 规则引擎提供确定性结论，报告区分自动试算与人工复核；目标表逐项登记限制 | [目标表](../README.md#目标验收表)、[报告说明](report.md)、[实地记录](field-test.md)、[变异基准](benchmark.md)、[三分钟体验](#3-分钟体验路径) | ✅ 离线证据可复现；🚧 视频/桌面/厂商材料尚未齐全，基准结果不能替代真实缺陷盲审或制造验收 |

公开仓库目前未提供 LICENSE，公开可读不等于已明确开源授权，见 [README 许可证说明](../README.md#许可证)。报名账号、单一赛道选择、原创权属和提交材料持续可访问等事项不由本地测试证明；本页不据此声称报名或提交已完成。

## 连续提交的实际统计

统计基准为 `ef4eca7d2862655c4127357314dfd2c1b5a5bb6f`。GitHub API 本次返回 `private=false`、`visibility=public`、创建时间 `2026-12-04T14:27:00Z`，远端 `main` SHA 与该基准一致。比赛页面报名/提交窗口为 2026-12-03 至 2027-02-12，创建时间在此期间。本地非浅克隆；以下统计仅含该基准可达历史，不含未提交文件。

```bash
git rev-parse --is-shallow-repository
git rev-list --count ef4eca7d2862655c4127357314dfd2c1b5a5bb6f
git log --reverse --format='%h %aI %s' ef4eca7d2862655c4127357314dfd2c1b5a5bb6f
git log --format='%h %cI %s' ef4eca7d2862655c4127357314dfd2c1b5a5bb6f
```

实际结果：`false`、`54`。对全部提交分别取作者时间、提交者时间的最小/最大值，两者均为：

```text
起点：2026-12-04T14:33:05Z  dd312ac  docs: 项目立项，调研与方案设计
终点：2026-12-04T22:26:58Z  ef4eca7  feat(report): 修复前后对比…
时间跨度：7:53:53（同一 UTC 日期）
```

可抽查中间节点：[解析 e00b2e6](https://github.com/318973613/jilc-dfm-agent/commit/e00b2e6)、[模型层 7978f25](https://github.com/318973613/jilc-dfm-agent/commit/7978f25)、[MCP 实测 b270ac6](https://github.com/318973613/jilc-dfm-agent/commit/b270ac6)、[演示 62e3c7d](https://github.com/318973613/jilc-dfm-agent/commit/62e3c7d)。提交数量与时间戳是可核验记录，不能单独证明原创性或整个开发过程真实；本页不新增提交。

## 三条可运行案例：命令、预期与实跑摘要

在仓库根目录、Python 3.10+ 下先执行 `python -m pip install -e '.[dev]'`。以下三条在本次 Python 3.12.16 环境逐条执行，退出码均为 **0**；摘要逐字摘录 stdout。均无需桌面客户端或模型 key；命令中的 `python -m dfm_agent` 与安装后的 `dfm-agent` 为同一入口。

### 1. 对象统计

```bash
python -m dfm_agent stats tests/fixtures/bad_board.json
```

预期：毫米单位，3 条走线、1 个过孔，最小线宽 0.08 mm。实跑 JSON 摘录：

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

### 2. DFM 检查

```bash
python -m dfm_agent check tests/fixtures/bad_board.json --format text
```

预期：自动选双层档，6 条违规，包含细线、间距和焊环问题。实跑摘录：

```text
DFM 检查摘要（auto(检测到2层) → 2layer）
规则配置：2layer / cnc；单位：mm
发现违规：6 条（离线规则结果）
- track:0：min_track_width
  测量 0.0800 mm；阈值 0.1270 mm
```

### 3. 安全修复试算

```bash
python -m dfm_agent fix tests/fixtures/bad_board.json --dry-run --format text
```

预期：只试算，过孔直径可增加；线宽因新增间距风险转人工，违规 6→5。实跑摘录：

```text
修复试算摘要（dry-run，未写回工程）（auto(检测到2层) → 2layer）
违规：6 → 5 条
试算通过：1；人工复核：5；已回滚：0
网络连接保持不变：是
```

这里退出 0 只表示命令执行成功；`network_unchanged` 只比较现有模型的网络名和走线/过孔坐标，不是原生网表或电气连通性证明。数值对应当前夹具和规则快照，后续规则变更应重跑更新。

另实际执行已有回归测试（不依赖桌面或外部 key）：

```bash
python -m pytest -q tests/test_cli_smoke.py tests/test_mcp_server.py
```

```text
53 passed in 5.94s
```

覆盖双 CLI 入口、夹具结果断言、输入不变检查以及 MCP 子进程调用。本次没有重新运行全套 pytest，README 中全套数字属于原有记录。

## 模型复现入口

按 [MCP 文档](mcp.md)配置宿主，使工具能读取本仓库夹具后，在有对应模型权限的环境使用 Codex，选择 `gpt-6.1-sol`，提交以下原始请求：

```text
只使用 dfm MCP 服务器的工具（不要运行shell）。对 tests/fixtures/bad_board.json 调用 dfm_check（profile 2layer, edge cnc），再调用 dfm_fix_plan。用中文给出：违规条数、每条问题一句话、哪些可自动修复。最后列出你调用过的工具名。
```

运行入口为 `codex exec --model gpt-6.1-sol '<上面的原始请求>'`（将占位内容替换为全文）；MCP 子进程入口为 `python -m dfm_agent.mcp_server`，根目录和输出目录配置见链接。预期与[存档](../samples/mcp_e2e/codex_gpt-6.1-sol.md)一致：两工具调用成功、检查 6 条、试算 5 条，未保存工程。存档时间 `2026-12-05 02:08 CST` 等于 `2026-12-04 18:08 UTC`。这条命令是复现入口，不冒充本次新执行日志；宿主可用性、授权和服务商模型版本需复现者记录。

四家国产厂商后续应固定同一提交与上述夹具，按 [Agent 命令](agent.md)逐家带 key 运行，保存模型 ID/版本、实际工具回执和离线规则比对；未获得这些材料前继续标为待验证。

## 3 分钟体验路径

前提：已安装 Python 3.10+，从仓库根目录操作；首次下载/安装耗时取决于网络，3 分钟是体验步骤预算。

1. **0:00–0:30** 安装：`python -m pip install -e .`。
2. **0:30–1:30** 执行：`python -m dfm_agent try -o out/judging-demo/`。使用全新目录，已有结果不会覆盖；重复体验请换目录。无需下载外部工程、EDA 桌面或模型 key。
3. **1:30–2:30** 浏览器打开 `out/judging-demo/report.html`，查看原创合成工程、违规定位、修复前后与人工复核项。`try` 会写出修复副本再重新解析检查；它与上面 bad_board 夹具是不同输入，数值无需相同。
4. **2:30–3:00** 查看本页矩阵，再打开 [MCP 实测](../samples/mcp_e2e/codex_gpt-6.1-sol.md)和[视频分镜](demo.md)，核对哪些已经实测、哪些仍待桌面或 key。

本次用临时新目录实际跑通 `try`，退出 0，终端最后四行摘录如下；本次路径不要求其他机器存在：

```text
[7/7] report：生成中文 HTML 报告
HTML 报告已写入 /tmp/dfm-judging-qckhx4l6/experience/report.html
完成：违规 6 → 4 条；原工程未改动，剩余项需人工复核。
请打开 /tmp/dfm-judging-qckhx4l6/experience/report.html
```

要继续桌面路线，请按 [Windows 使用指南](user-guide-windows.md)在工程副本上操作，并保存实际 DRC、重开和 Gerber 落盘证据；离线演示完成不表示桌面路线已验收。
