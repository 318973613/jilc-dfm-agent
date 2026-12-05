# 评审速览

核对日期：2026-12-05（UTC），本次按仓库文档同步最新能力，并保留截至 `60c96b0` 的历史提交证据。状态统一为“已验证 / 部分验证 / 待桌面验证 / 待外部key”；已验证只覆盖该行证据范围。文档、mock、格式校验与离线规则通过均不能替代桌面原生 DRC 或制造验收。

## 最新能力与证据边界

- [在线体验页](https://318973613.github.io/jilc-dfm-agent/)已上线，可免安装查看报告与修复对比；自己的工程使用本地 CLI。
- [准确度基准](accuracy.md)：12 条规则、900 个受控几何样本，TP=600、TN=300、FP=0、FN=0。原文限定：“这是受控样本的条件准确度，不代表生产板准确率或制造良率。”本次未观察到误判不证明真实工程没有误判。复现为 `python scripts/accuracy_bench.py`；默认写入该文档，可加 `--output /tmp/dfm-accuracy.md`，本次未重跑。
- [自动修复](fix.md)在原有线宽、过孔/插件孔焊环候选之外，新增 `min_silk_width`、`min_silk_height`、`silk_outside_board`：放大丝印尺寸，或将文字/丝印 LINE 按最短安全向量移入板框并留边距。规划和累计应用均检查新增违规，结束时整板审计；副本重解析要求目标消失、对象数一致且无新增违规。无法证明安全则转人工。三种支持写回的格式均有[丝印回归](../tests/test_fix_silk.py)；文字包络缺字体、对齐及旋转信息，gate 通过不替代编辑器复核。
- [系统性误报排查](field-test.md#系统性误报排查)覆盖 8 个原始工程、10 块 PCB，确认并消除两条 mil 坐标量化边界误报；仅走线对走线容差调整为 1e-5 mm，工艺阈值不变。间距告警 296→294、总告警 1395→1393；640 条过孔焊环告警相对仓库阈值命中并保留，不证明厂家必定拒板。顺序定向抽样不能推算总体误报率，实际订单工艺待桌面 DRC 对照。
- 项目按 [MIT 许可证](../LICENSE)开源，第三方参考资料遵循各自许可证。逐项状态和验证命令见 [README 目标验收表](../README.md#目标验收表)；本次未重跑基准或现场检查。

## 评审一分钟体验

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

## 要求与证据

[赛事页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)的要求来源于本仓库此前的联网核对，本次仅核对仓库代码与历史，不重新验证赛事规则或远端状态。当前规则以主办方发布为准；“至少两家模型实测兼容”是本项目的进一步目标，不据预设端点推算厂商数或得分。

| 要求或目标 | 状态 | 仓库证据及边界 |
| --- | --- | --- |
| 新立项、公开仓库与连续提交记录 | 部分验证 | [设计目标](design.md)、[README](../README.md)；本地历史有分步提交，公开可访问性与整个赛期连续性不能由本地测试证明 |
| 中文 README、功能列表与目标验收表 | 已验证 | [功能列表](../README.md#功能列表)、[目标验收表](../README.md#目标验收表)；逐项标明状态和证据，设计目标不算已完成 |
| 至少 3 个可运行测试案例，附安装、命令及预期 | 已验证 | [CLI subprocess 测试](../tests/test_cli_smoke.py)、[输入夹具](../tests/fixtures/bad_board.json)、[README 案例表](../README.md#至少-3-个可运行测试)；无需桌面或 key |
| 视频展示用户、场景、真实过程、结果及异常 | 部分验证 | [生成器](../scripts/demo/make_demo.py)、[解说 JSON](../demo/narration.json)、[分镜与混音说明](demo.md)；111.4 秒静音草稿，已实现 `--voiceover-dir` 本地混音；本次未生成配音成片，待桌面实录、解说内容核实、异常处理成片与外部发布，无已核验公开视频地址 |
| README 与发布简介统一标签 | 部分验证 | [README](../README.md)、[生成器](../scripts/demo/make_demo.py)已含 `#嘉立创EDA AI生态热身赛`；发布简介待核验 |
| 模型接入与可复现材料 | 部分验证 | [原 MCP 试算记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)为 6→5；新增 [Codex CLI 0.174.0 / gpt-6.1-sol 真实副本写回](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)，经 `dfm_fix_apply_copy` 写副本 4→2、复检 2，与离线 CLI 一致；[`agent --backend codex-cli` 实跑记录](../samples/agent_codex_cli/codex_gpt-6.1-sol.md)同为 4→2；限合成 EPRJ3，未固定后端快照，本次未重跑模型，原生 DRC 待桌面验证 |
| `dfm-agent rules` 规则目录与 `check --format sarif` | 已验证 | [规则 CLI 测试](../tests/test_cli_rules.py)、[SARIF 测试](../tests/test_sarif.py)、[SARIF 接入说明](ci-integration.md)；规则目录和 SARIF 2.1.0 输出有自动化测试 |
| 本仓库 DFM SARIF 上传 Code Scanning | 已验证 | [工作流](../.github/workflows/dfm-sarif.yml)、[提交 46137b7 成功运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)；运行名 `DFM SARIF demo`，结论 success |
| 覆盖率记录与 README 演示 GIF | 已验证 | [82.72% 本地覆盖率说明](testing.md)、[README](../README.md) 顶部 [EPRJ3 演示 GIF](../docs/img/try.gif)；覆盖率为本地全量样例结果 |
| `agent --backend codex-cli` 与贡献指南 | 部分验证 | [后端实现](../dfm_agent/agent/codex_backend.py)、[假 CLI 回归测试](../tests/test_agent_codex_backend.py)、[Agent 文档](agent.md)、[贡献指南](../CONTRIBUTING.md)；真实运行记录：待真实运行记录 |
| 同版本、同样例的多厂商真实兼容 | 待外部key | [客户端](../dfm_agent/agent/client.py)、[Agent 说明](agent.md)、[mock 测试](../tests/test_agent.py)；上述 Codex / gpt-6.1-sol 两份记录属同一模型厂商，不计多厂商兼容；四家预设均未带 key 实测 |
| 离线多格式解析、规则检查与有限副本写回 | 部分验证 | [SQLite 写回测试](../tests/test_writer_eprj2.py)、[V3 写回测试](../tests/test_writer_epro2.py)、[EPRJ3 测试](../tests/test_writer_eprj3.py)；写回支持 `.eprj2`、V3 `.epro2` 和现代 `.eprj3`，不支持独立 `.epru`；限可映射动作，EPRJ3 为生成夹具证据，无全面兼容结论 |
| 桌面修改、保存、重开与原生 DRC | 待桌面验证 | [Windows 入口](../scripts/desktop/run_windows.ps1)、[runner](../dfm_agent/desktop.py)、[桌面记录](desktop-verify.md)；mock / dry-run 不代表实机闭环 |
| Gerber 落盘与独立查看器复核 | 待桌面验证 | [runner](../dfm_agent/desktop.py)、[桌面说明](desktop-verify.md)；尚无真实导出内容复核证据 |
| 对照立项目标、代码、测试与视频验收 | 部分验证 | [目标表](../README.md#目标验收表)、[报告测试](../tests/test_report_html.py)、[变异基准](benchmark.md)；桌面、视频、厂商材料尚未齐全；未做实板制造验收 |

仓库已提供 [MIT 许可证](../LICENSE)，见 [README 许可证说明](../README.md#许可证)。报名账号、赛道选择、原创权属与材料持续可访问性不由本地测试证明。

## 历史 12 个提交的功能核对（截至 `60c96b0`）

| 提交与功能 | 状态 | 仓库证据及验收边界 |
| --- | --- | --- |
| `60c96b0`：`agent --backend codex-cli`、贡献指南与 Issue 模板 | 部分验证 | [后端测试](../tests/test_agent_codex_backend.py)使用假 Codex 覆盖工具循环、超时与失败回退；[实现](../dfm_agent/agent/codex_backend.py)、[Agent 文档](agent.md)、[贡献指南](../CONTRIBUTING.md)已补齐；真实运行记录：待真实运行记录 |
| `5fca81f`：覆盖率报告与 README EPRJ3 GIF | 已验证 | [覆盖率说明](testing.md)记录本地 82.72%；[GIF](../docs/img/try.gif)展示真实 `try --format eprj3` 终端输出；[CI 配置](../.github/workflows/ci.yml)收集覆盖率 artifact |
| `46137b7`：本仓库 DFM SARIF 上传 Code Scanning | 已验证 | [工作流](../.github/workflows/dfm-sarif.yml)；[Actions 运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)对应提交 `46137b7`，运行名 `DFM SARIF demo` 且已成功 |
| `1d38711`：`check --format sarif` 与 GitHub Actions 接入 | 已验证 | [SARIF 序列化测试](../tests/test_sarif.py)、[实现](../dfm_agent/sarif.py)、[硬件仓库集成说明](ci-integration.md)；输出 SARIF 2.1.0 |
| `d1ce84b`：`dfm-agent rules` 与性能优化 | 已验证 | [规则 CLI 测试](../tests/test_cli_rules.py)、[规则说明](rules.md)；规则目录输出阈值、来源、核实状态和修复能力 |
| `f460fed`：文档 CLI 命令防漂移测试 | 已验证 | [文档命令测试](../tests/test_docs_commands.py)通过 argparse 验证 README 与文档中的 `dfm-agent` 命令 |
| `1530336`：钻孔网格预筛及修复复检优化 | 已验证 | [规则性能测试](../tests/test_rules_perf.py)、[修复性能测试](../tests/test_fix_perf.py)、[基准记录](benchmark.md)；仅覆盖记载的稀疏合成工程 |
| `bdb6da9`：wheel / 全新 venv 打包验证与 EPRJ3 性能基准 | 已验证 | [打包测试](../tests/test_packaging.py)、[EPRJ3 基准](../benchmarks/perf_eprj3.py)、[基准说明](benchmark.md)；本地构建安装验证不代表其他平台矩阵 |
| `41f39c0`：MCP 相对路径回退与子工程目录提示 | 已验证 | [MCP 测试](../tests/test_mcp_server.py)、[MCP 文档](mcp.md)；覆盖路径回退和子工程输入提示 |
| `5dde051`：角度容差、重叠铜带过滤与真实 MCP 副本写回 | 已验证 | [锐角测试](../tests/test_rules_acute_angle.py)、[真实模型记录](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)；默认角容差 0.01°，过滤复核中的两条误报；8 工程 10 PCB 本机只读重跑合计 5 条，基线 211→5；MCP 写副本 4→2 与离线一致，同厂商，桌面原生 DRC 未执行 |
| `25c7581`：报告启发式小节与 SVG 顶点标记 | 已验证 | [报告测试](../tests/test_report_heuristics.py)；HTML 单列“启发式提示（非制造违规）”、角度与筛查阈值，SVG 标顶点，不计违规总数；[逐条复核](field-test.md#改进后锐角结果8-个原始工程包重跑)保留中间 7 条记录：5 条明确几何命中、2 条数值/重叠误报，非制造验收 |
| `677ec5e`：过滤 T 型汇合和极短端段 | 已验证 | [锐角实现](../dfm_agent/rules/acute_angle.py)、[锐角测试](../tests/test_rules_acute_angle.py)、[实测记录](field-test.md)；恰有两条同网同层线相接，端段默认至少为自身线宽两倍；中间结果 211→7 |

钻孔阈值来源与近似以 [rules.md](rules.md#钻孔孔壁检查2026-12-05) 为准：`via_hole_spacing` 使用已核实的嘉立创孔壁间距 0.254 mm，`pth_hole_spacing` 沿用含插件孔孔对的 0.45 mm；中心距减两个孔半径，同网也检查，每对只报一次。新增 `objects` 数组含对象索引、孔中心及孔径，不冒充原生 ID。

`drill_to_board_edge`（warning）按孔中心到闭合板框距离减孔半径，独立于铜盘边检查；**近似借用 `copper_to_board_edge`：CNC 0.3 mm / V割 0.4 mm，官方孔壁专用阈值待核实，非官方钻孔制造限值**。优先复用自定义铜边阈值，来源 `approximation:copper_to_board_edge`，附最近板边线段等证据。无闭合板框则跳过；槽孔按圆孔近似，未建模槽方向、孔壁镀铜及盲埋孔跨度，不代表完整制造检查。

配音解说 [demo/narration.json](../demo/narration.json) 共 11 项 `[开始秒, 时长上限, 中文解说]`。在 `demo/out/` 外准备 `s00.mp3`–`s10.mp3`，按[生成依赖说明](demo.md#生成)准备环境，从仓库根目录执行：

```bash
python scripts/demo/make_demo.py --voiceover-dir /path/to/voiceovers
```

保留 `demo/out/demo_draft.mp4`，另输出 `demo/out/demo_voiced.mp4`；按 JSON 时间混音、截断超长片段，缺段报错，不调用 TTS 服务。本次未运行混音；解说中的桌面 DRC、Gerber 等目标描述须在发布前核实，当前占位画面不能证明完成。

`40d162c` 提交说明记录官方格式校验前后 0 错误；[写回测试](../tests/test_writer_eprj3.py)只有找到客户端才调用该校验，断言为错误数不增加。无客户端时 pytest 通过不能证明执行过官方校验。单文件格式校验、工程结构验证、原生 DRC、网表和 Gerber 是不同的验收项。

实际工程可使用下列入口，输入路径须存在，输出须为全新目录/文件；参数均已核对 [dfm_agent/cli.py](../dfm_agent/cli.py)：

```bash
dfm-agent check "工程.eprj3" --profile 2layer --edge cnc
dfm-agent fix "工程.eprj3" --apply --profile 2layer --edge cnc -o "修复后.eprj3"
dfm-agent report "工程.eprj3" --fixed "修复后.eprj3" -o "修复对比.html"
```

MCP `dfm_fix_plan` 始终只做内存试算；写回副本可走 `dfm_fix_apply_copy` 或本地 `fix --apply`，真实 MCP 证据见[副本写回记录](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)。官方技能联用细节见 [skill/SKILL.md](../skill/SKILL.md)，桌面结果须另行保存证据。

## 三条可运行案例

在仓库根目录、Python 3.10+ 下先安装 `python -m pip install -e '.[dev]'`。以下命令与安装后的 `dfm-agent` 使用同一入口，无需桌面或模型 key；预期由 [CLI 测试](../tests/test_cli_smoke.py)断言。

| 用例 | 命令 | 预期 |
| --- | --- | --- |
| 对象统计 | `python -m dfm_agent stats tests/fixtures/bad_board.json` | 毫米单位，3 条走线、1 个过孔，最小线宽 0.08 mm |
| DFM 检查 | `python -m dfm_agent check tests/fixtures/bad_board.json --format text` | 自动双层档，6 条违规，含细线、间距、过孔焊环 |
| 安全修复试算 | `python -m dfm_agent fix tests/fixtures/bad_board.json --dry-run --format text` | 违规 6→5，试算通过 1、人工复核 5、回滚 0，输入不变 |

退出码 0 仅表示命令完成；`network_unchanged` 只比较模型中的网络名和走线/过孔坐标，不证明完整原生电气连通性。零违规也不代表可生产。

## 模型复现与证据边界

按 [MCP 接入](mcp.md)配置宿主后，使用有对应权限的模型，仅调用 `dfm_check` 与 `dfm_fix_plan` 读取仓库 bad_board 夹具，参数固定为 `profile=2layer, edge=cnc`，核对 [真实记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)中的 6→5 结果。存档时间 2026-12-05 02:08 CST 即 2026-12-04 18:08 UTC，本次未重跑模型。

四家国产厂商后续应固定同一提交、同一夹具，按 [Agent 说明](agent.md)带 key 运行，保存厂商、模型 ID/版本、真实工具回执与离线规则比对；mock、配置预设和离线模板不计真实厂商实测。

新增[真实副本写回存档](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)：Codex + gpt-6.1-sol 经 MCP `dfm_check` → `dfm_fix_apply_copy` → `dfm_check`，合成 EPRJ3 违规 4→2，线宽与过孔外径两项修改及离线复检一致；路径错误及重试已保留。两份存档属同一模型厂商，不能计为多厂商兼容；`desktop_verified=false`，桌面原生 DRC 仍待桌面验证，本次文档核对未重跑模型。

## 3 分钟体验路径

前提：Python 3.10+，从仓库根目录执行；首次安装耗时取决于网络，3 分钟是体验预算。

1. **0:00–0:30** 安装：`python -m pip install -e .`。
2. **0:30–1:30** 执行：`dfm-agent try --format eprj3 -o out/judging-demo/`。使用全新目录，无需外部工程、桌面或 key；默认不传 `--format` 则生成 EPRJ2。
3. **1:30–2:30** 打开 `out/judging-demo/report.html`，查看原创合成文件夹工程、违规定位、实际副本修复前后对比、独立复检和人工复核项。EPRJ3 预期 4→2，证据见 [体验测试](../tests/test_quickstart_eprj3.py)；默认 EPRJ2 同样为 4→2，见 [test_try_command](../tests/test_quickstart_cmd.py)。
4. **2:30–3:00** 对照本页状态、[模型存档](../samples/mcp_e2e/codex_gpt-6.1-sol.md)与[视频分镜](demo.md)，确认待桌面、待 key 和待发布项。

后续桌面路线按 [Windows 指南](user-guide-windows.md)在工程副本上执行，保存真实重开、原生 DRC、Gerber 落盘与查看器证据。

2026-12-05（UTC）本机实际运行等价模块命令（退出码 0）：

```bash
python -m dfm_agent try --format eprj3 -o /tmp/x
```

实际输出最后两行原样摘录：

```text
完成：违规 4 → 2 条；原工程未改动，剩余项需人工复核。
请打开 /tmp/x/report.html
```

## 历史本地检查

以下为仓库此前保存的 2026-12-05 运行记录，退出码均为 0，本次文档同步未重跑这些完整检查：

| 检查命令 | 实际结果 |
| --- | --- |
| `python -m ruff check .` | `All checks passed!` |
| `bash scripts/ci_local.sh` | `610 passed, 23 skipped, 1 warning in 39.47s` |

[本地脚本](../scripts/ci_local.sh)将外部工程目录指向不存在的临时路径；23 项因缺少外部样例跳过，跳过不计验证通过。1 条警告为未注册的 `slow` 标记。EPRJ3 生成夹具测试属于该次通过范围，但可选官方格式校验分支未单独确认执行，不能记为该次官方校验通过。远端 Python 版本矩阵不由本地结果证明；耗时随环境变化。
