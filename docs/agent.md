# Agent 配置与验证

Agent 通过兼容 OpenAI 的 Chat Completions 或 Responses 接口调用模型，用本地工具生成事实依据。模型只规划和解释，确定性规则引擎结论为准，不执行板文件修改。

```bash
export DFM_API_KEY_ENV=XINGCHI_API_KEY
export OPENAI_BASE_URL=https://api.xingchiapi.com/v1
export DFM_MODEL=gpt-6.1-sol
python -m dfm_agent agent tests/fixtures/bad_board.json '调用 stats、check、fix_dry_run，报告原始违规数' --api responses --profile 2layer --edge cnc
```

密钥由环境注入，不要写进命令行、报告或版本库。`DFM_API_KEY_ENV` 是密钥环境变量的**名称**，不设置时仍读取 `OPENAI_API_KEY`；显式传入客户端的 api_key 优先，空字符串强制离线。命名变量不存在时不回退读取其他密钥。`DFM_USER_AGENT` 可覆盖默认 `dfm-agent/0.1`。

check、explain_rule 和 fix_dry_run 共用所选 profile/edge 阈值。报告末尾记录请求模型、wire、UTC开始/结束时间、HTTP请求次数、实际执行的工具名称和次数、确定性违规数。`status=live` 表示收到模型正文，`status=offline` 表示离线模板；单纯生成报告文件不能证明模型调用成功。

## 2026-12-04 真实网络调用结果

目标 base 为 `https://api.xingchiapi.com/v1`，请求模型 **gpt-6.1-sol**，wire **Responses**（POST `/responses`），环境变量 `XINGCHI_API_KEY` 经 `DFM_API_KEY_ENV` 读取。该模型与历史使用的 gpt-6-astra 同属 OpenAI 系；这次不是不同厂商验证，也不是官方 OpenAI 直连接入验证。

**未获得真实模型报告。** 网关拒绝现有 Agent 的请求，返回 HTTP 403，错误码 `client_not_allowed`，说明仅接受列举的编程客户端，脚本/SDK直连不支持。默认UA和兼容性排查所用UA均遭拒。最终保留默认UA下、有结构化错误原因的两次运行结果；下表仅统计各自最终保存的一次运行，不累计早先失败尝试。没有打印密钥。

| 工程 | 最终运行 UTC 开始→结束 | HTTP请求 | 模型工具调用次数 | check违规数 | 报告违规数是否一致 |
|---|---|---:|---:|---:|---|
| tests/fixtures/bad_board.json | 16:55:33.273764→16:55:34.369019 | 1（403） | 0 | 6 | 离线模板为6，一致；模型一致性未验证 |
| quickstart 原始eprj2 | 16:55:34.370785→16:55:35.669716 | 1（403） | 0 | 6 | 离线模板为6，一致；模型一致性未验证 |

保存结果：[bad_board](../samples/bad_board/agent_report.md)、[quickstart](../samples/quickstart/agent_report.md)。两份文件均在开头写明调用失败，并在结尾标记 `status=offline`。它们不能当作真实模型工具调用成功证据；需要网关允许本项目客户端接入后，使用相同命令重新验证。历史 docs/env-setup.md、README.md 所记载 gpt-6-astra 在另一网关的成功记录属于旧运行，不代表本次星驰网关已成功；本次覆盖后的 bad_board 样例以本页和报告自身记录为准。

quickstart 输入为 `/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2`，六项违规都是插件孔焊环实测0.199390低于建议0.25，仍高于极限0.18；不是六项硬极限超标。bad_board 输入为仓库夹具，报告与各自同目录的 check.json 使用相同2layer+cnc基线。

## 回归测试

本次新增测试覆盖命名环境变量取密钥、显式密钥优先级、结构化HTTP错误与密钥脱敏、Responses工具回传、模型工具共用profile/edge、档位/板边精确阈值及孔距组合。Fake客户端测试只证明协议处理，不等于真实模型调用成功。

2026-12-04 最新全套 `python -m pytest -q`：**89 passed，1 failed**。唯一失败为另一并行任务范围的 `tests/test_desktop_workflow.py::test_mock_workflow_copies_and_backs_up_before_reporting_observed_results`；桌面运行报告中 apply_fix_1 原因为 `_set_step() got multiple values for argument 'status'`。本任务按约定未修改 desktop.py、scripts/desktop/ 或 tests/test_desktop*，故不能声称pytest全过。规则和Agent相关测试共34项，全部通过。
