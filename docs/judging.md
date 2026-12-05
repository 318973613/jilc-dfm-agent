# 评审速览

核对日期：2026-12-05（UTC），最近 10 个提交截至 `40d162c`。状态统一为“已验证 / 部分验证 / 待桌面验证 / 待外部key”；已验证只覆盖该行证据范围。文档、mock、格式校验与离线规则通过均不能替代桌面原生 DRC 或制造验收。

## 要求与证据

[赛事页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)的要求来源于本仓库此前的联网核对，本次仅核对仓库代码与历史，不重新验证赛事规则或远端状态。当前规则以主办方发布为准；“至少两家模型实测兼容”是本项目的进一步目标，不据预设端点推算厂商数或得分。

| 要求或目标 | 状态 | 仓库证据及边界 |
| --- | --- | --- |
| 新立项、公开仓库与连续提交记录 | 部分验证 | [设计目标](design.md)、[README](../README.md)；本地历史有分步提交，公开可访问性与整个赛期连续性不能由本地测试证明 |
| 中文 README、功能列表与目标验收表 | 已验证 | [功能列表](../README.md#功能列表)、[目标验收表](../README.md#目标验收表)；逐项标明状态和证据，设计目标不算已完成 |
| 至少 3 个可运行测试案例，附安装、命令及预期 | 已验证 | [CLI subprocess 测试](../tests/test_cli_smoke.py)、[输入夹具](../tests/fixtures/bad_board.json)、[README 案例表](../README.md#至少-3-个可运行测试)；无需桌面或 key |
| 视频展示用户、场景、真实过程、结果及异常 | 部分验证 | [生成器](../scripts/demo/make_demo.py)、[分镜与配音稿](demo.md)；111.4 秒静音草稿，含真实终端和报告截图；待桌面实录、配音、异常处理成片与外部发布，无已核验公开视频地址 |
| README 与发布简介统一标签 | 部分验证 | [README](../README.md)、[生成器](../scripts/demo/make_demo.py)已含 `#嘉立创EDA AI生态热身赛`；发布简介待核验 |
| 模型接入与可复现材料 | 部分验证 | [Codex CLI 0.174.0 / gpt-6.1-sol 真实记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)；MCP 检查 6 条、试算 5 条；本次未重跑，未固定后端快照、厂商直连与计数证明 |
| 同版本、同样例的多厂商真实兼容 | 待外部key | [客户端](../dfm_agent/agent/client.py)、[Agent 说明](agent.md)、[mock 测试](../tests/test_agent.py)；四家预设均未带 key 实测，不计兼容厂商 |
| 离线多格式解析、规则检查与有限副本写回 | 部分验证 | [SQLite 写回测试](../tests/test_writer_eprj2.py)、[V3 写回测试](../tests/test_writer_epro2.py)、[EPRJ3 测试](../tests/test_writer_eprj3.py)；写回支持 `.eprj2`、V3 `.epro2` 和现代 `.eprj3`，不支持独立 `.epru`；限可映射动作，EPRJ3 为生成夹具证据，无全面兼容结论 |
| 桌面修改、保存、重开与原生 DRC | 待桌面验证 | [Windows 入口](../scripts/desktop/run_windows.ps1)、[runner](../dfm_agent/desktop.py)、[桌面记录](desktop-verify.md)；mock / dry-run 不代表实机闭环 |
| Gerber 落盘与独立查看器复核 | 待桌面验证 | [runner](../dfm_agent/desktop.py)、[桌面说明](desktop-verify.md)；尚无真实导出内容复核证据 |
| 对照立项目标、代码、测试与视频验收 | 部分验证 | [目标表](../README.md#目标验收表)、[报告测试](../tests/test_report_html.py)、[变异基准](benchmark.md)；桌面、视频、厂商材料尚未齐全；未做实板制造验收 |

仓库目前没有 LICENSE，公开可读不等于明确开源授权，见 [README 许可证说明](../README.md#许可证)。报名账号、赛道选择、原创权属与材料持续可访问性不由本地测试证明。

## 最近 10 个提交的功能核对

| 提交与功能 | 状态 | 仓库证据及验收边界 |
| --- | --- | --- |
| `40d162c`：EPRJ3 文件夹离线写回 | 部分验证 | [writer](../dfm_agent/writer/eprj3.py)、[test_eprj3_writeback_copies_folder_and_changes_only_target_scalars](../tests/test_writer_eprj3.py)、`test_fix_cli_dispatches_folder_project_writeback`；复制整目录，仅改 `pcb/*.epcb2` LINE `width` / VIA `viaDiameter`，原件和其余文件哈希不变，输出重解析复检；桌面重开未完成 |
| `21d6cdd`：官方格式 skill 与两个官方技能联用 | 部分验证 | [skill/SKILL.md](../skill/SKILL.md)、[MCP 文档](mcp.md)；列明 easyeda-eprj3 / easyeda-cli 联用、失败处理；文档不等于实机成功 |
| `f5290e9`：现代 EPRJ3 解析 | 部分验证 | [parser](../dfm_agent/parser/eprj3.py)、[test_realistic_epcb2_container_is_decoded](../tests/test_parser_eprj3.py)、`test_generated_eprj3_fixture_contains_the_expected_dfm_findings`；覆盖 `profile.pcbs`、命名字段记录及目录/索引/epcb2 输入；生成夹具非真实工程全面兼容 |
| `4d05763`：中文架构图与模块索引 | 已验证 | [架构 SVG](img/architecture.svg)、[文档导航](index.md)；图文存在，不证明桌面功能 |
| `ec0b4c9`：评委一键体验开场 | 部分验证 | [生成器](../scripts/demo/make_demo.py)、[演示说明](demo.md)；111.4 秒草稿含真实报告截图，桌面占位与发布仍未完成 |
| `c315d12`：新增三类变异注入与对照 | 已验证 | [存档结果](../benchmarks/results.json)、[test_new_mutations_geometry_controls_and_native_cache](../tests/test_benchmark.py)；现为十类标注规则，新增 keepout / 阻焊桥 / 板外丝印，不是全板准确率 |
| `b291406`：ruff 与 CI lint | 已验证 | [ruff 配置](../pyproject.toml)、[CI](../.github/workflows/ci.yml)；本地检查与远端矩阵分别验收 |
| `991f5d1`：阻焊桥与板外丝印规则 | 已验证 | [制造规则测试](../tests/test_rules_manufacturing.py)、[quickstart 存档](../samples/quickstart/check.json)；20 条含 6 条焊环与 14 条板外教程文字；阻焊桥按铜边距近似，丝印按包围盒近似 |
| `8fcdee0`：评审要求与证据映射 | 已验证 | 本页与 [README 目标表](../README.md#目标验收表)；远端及赛事核对为历史材料 |
| `ef4eca7`：报告修复前后对比 | 已验证 | [test_report_fixed_compares_persisted_values_and_rechecks](../tests/test_report_html.py)、`test_try_report_comparison_matches_two_checks_and_writeback`；按规则分组、前后值、独立复检与并排板图 |

`40d162c` 提交说明记录官方格式校验前后 0 错误；[写回测试](../tests/test_writer_eprj3.py)只有找到客户端才调用该校验，断言为错误数不增加。无客户端时 pytest 通过不能证明执行过官方校验。单文件格式校验、工程结构验证、原生 DRC、网表和 Gerber 是不同的验收项。

实际工程可使用下列入口，输入路径须存在，输出须为全新目录/文件；参数均已核对 [dfm_agent/cli.py](../dfm_agent/cli.py)：

```bash
dfm-agent check "工程.eprj3" --profile 2layer --edge cnc
dfm-agent fix "工程.eprj3" --apply --profile 2layer --edge cnc -o "修复后.eprj3"
dfm-agent report "工程.eprj3" --fixed "修复后.eprj3" -o "修复对比.html"
```

MCP `dfm_fix_plan` 始终只做内存试算；写回副本须走本地 `fix --apply`。官方技能联用细节见 [skill/SKILL.md](../skill/SKILL.md)，桌面结果须另行保存证据。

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

## 3 分钟体验路径

前提：Python 3.10+，从仓库根目录执行；首次安装耗时取决于网络，3 分钟是体验预算。

1. **0:00–0:30** 安装：`python -m pip install -e .`。
2. **0:30–1:30** 执行：`python -m dfm_agent try -o out/judging-demo/`。使用全新目录，无需外部工程、桌面或 key。
3. **1:30–2:30** 打开 `out/judging-demo/report.html`，查看原创合成工程、违规定位、实际副本修复前后对比、独立复检和人工复核项。预期 6→4，证据见 [test_try_command](../tests/test_quickstart_cmd.py)与 [报告对比测试](../tests/test_report_html.py)。
4. **2:30–3:00** 对照本页状态、[模型存档](../samples/mcp_e2e/codex_gpt-6.1-sol.md)与[视频分镜](demo.md)，确认待桌面、待 key 和待发布项。

后续桌面路线按 [Windows 指南](user-guide-windows.md)在工程副本上执行，保存真实重开、原生 DRC、Gerber 落盘与查看器证据。

## 本次本地检查

2026-12-05 实际执行，退出码均为 0：

| 检查命令 | 实际结果 |
| --- | --- |
| `python -m ruff check .` | `All checks passed!` |
| `bash scripts/ci_local.sh` | `369 passed, 23 skipped in 23.26s` |

[本地脚本](../scripts/ci_local.sh)将外部工程目录指向不存在的临时路径；23 项因缺少外部样例跳过，跳过不计验证通过。EPRJ3 生成夹具测试属于本次通过范围，但可选官方格式校验分支未单独确认执行，不能记为本次官方校验通过。远端 Python 版本矩阵不由本地结果证明。
