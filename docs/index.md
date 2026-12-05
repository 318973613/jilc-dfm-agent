# 文档导航

先打开[已上线的在线体验页](https://318973613.github.io/jilc-dfm-agent/)查看报告与修复对比，或从 [README](../README.md) 安装并运行离线示例，再按需要阅读以下文档。实现状态见 [README 目标验收表](../README.md#目标验收表)，逐项证据和历史测试记录见[评审速览](judging.md)；历史调查记录不等于当前验证结论。

环境自检：`dfm-agent doctor`（默认表格）或 `dfm-agent doctor --format json`；有 fail 退出 1，否则 0，未配置密钥、桌面客户端等可选项仅 warn。

| 文档 | 内容 |
| --- | --- |
| [评审速览](judging.md) | 一条命令体验、两级阈值、逐项证据与 README 迁入的历史记录 |
| [准确度基准](accuracy.md) | `python scripts/accuracy_bench.py`；900 个受控几何样本、FP=0 / FN=0；这是受控样本的条件准确度，不代表生产板准确率或制造良率 |
| [快速上手](quickstart.md) | 离线原创演示工程，检查、修复副本、复检及 HTML 报告 |
| [90 秒演示素材](demo.md) | 素材生成、分镜、可复现命令与 HTML 手机视口展示 |
| [Windows 使用指南](user-guide-windows.md) | 一键桌面验证入口与环境准备，待用户桌面实测 |
| [MCP 与技能接入](mcp.md) | 标准库 stdio 五工具、Codex / Claude Code / Cursor 配置及 skill/，客户端接入待实测 |
| [变异基准](benchmark.md) | 七类注入缺陷 P/R/F1、内存修复复检通过率、检查性能与适用边界 |
| [Agent 配置与验证](agent.md) | 四家官方预设、环境变量、工具循环、Codex CLI 后端与真实调用边界 |
| [单文件 HTML 报告](report.md) | report、窄屏浏览、板图与违规定位 |
| [SVG 几何预览](render.md) | render、可选 PNG、图元及历史解析问题记录 |
| [解析与样例](parser.md) | Board JSON、EPRJ2、旧版 EPRO、V3 日志覆盖范围、PCB 选择与统计 |
| [真实工程实地测试](field-test.md) | 8 个公开工程包及 6 个 EPRU 日志的来源、逐样本结果、真实解析问题和修复核验；[系统性误报排查](field-test.md#系统性误报排查)消除两条坐标量化边界误报，定向抽样不代表总体误报率；[末节分级](field-test.md#两级阈值实板复跑2026-12-05)为 10 块 PCB 共 1393 条：低于极限 217 条、低于推荐或无独立极限依据 1176 条，实际工艺待桌面 DRC 对照 |
| [规则说明](rules.md) | profile/edge、几何近似及[两级阈值](rules.md#推荐值与加工极限分级2026-12-05)：推荐值来自[服务指引](https://www.jlc.com/portal/1/serviceGuide)，加工极限来自[工艺能力页](https://www.jlc.com/portal/vtechnology.html) |
| [测试与覆盖率](testing.md) | CI 本地复现、覆盖率配置与 82.72% 本地实测记录 |
| [SARIF CI 接入](ci-integration.md) | `check --format sarif` 与 GitHub Actions Code Scanning 示例 |
| [修复规划](fix.md) | 新增 `min_silk_width` / `min_silk_height` / `silk_outside_board` 自动候选；规划/应用 gate、结束整板审计及副本重解析，无法证明安全则人工复核 |
| [桌面验证](desktop-verify.md) | 路径 B、API 核验与待实机闭环项 |
| [方案设计](design.md) | 目标架构；尚未验收的设计不能当作实现 |
| [环境记录](env-setup.md) | 历史环境与调用记录，当前模型状态见 Agent 文档 |
| [调研来源](research.md) | 规则与接口调研参考 |
| [MIT 许可证](../LICENSE) | 项目开源授权；第三方参考资料遵循各自许可证 |
| [贡献指南](../CONTRIBUTING.md) | 开发环境、测试、规则贡献与提交说明 |

官方示例当前检查结果见 [samples](../samples/) 下各自的 check.json；3D 外壳与面板打印没有 PCB 文档，其空 violations 不代表检查通过。测试使用 `python -m pytest -q -rs`，缺少外部工程时按实际输出记录跳过项。
