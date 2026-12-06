# Agent 配置与验证

路径约定：`${LCEDA_USER_DIR}` 为本机 LCEDA-Pro 用户数据目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

Agent 通过兼容 OpenAI 的 Chat Completions 或 Responses 接口调用模型，用本地工具生成事实依据。模型只规划和解释，确定性规则引擎结论为准，不执行板文件修改。

Agent 检查结果按 `below_limit`（低于加工极限）与 `below_recommended`（低于推荐）分别计数。处理顺序先看 `below_limit`；`below_recommended` 表示可生产但非常规/可能加费，应说明并评估，不能表述为违规必改。

四家预设使用 `chat.completions`（内部 wire 名为 `chat`），不使用 Responses。厂商名为 `deepseek`、`dashscope`、`glm`、`kimi`。真实服务均待验证；预设与本地 mock 通过不代表账户权限或模型能力已验证。

以下逐项核对日期均为 **2026-12-04**。联网检索后直接读取官方页面正文与代码示例；这是文档核对，不是带密钥的服务实测。

| vendor | base_url | 默认模型 | 密钥变量 | 官方出处与核对结论 | 核对日期 |
| --- | --- | --- | --- | --- | --- |
| deepseek | `https://api.deepseek.com` | `deepseek-flash` | `DEEPSEEK_API_KEY` | [首次调用](https://api-docs.deepseek.com/) 的参数表与 Python/curl 示例明确列出该端点及 ID，保留 | 2026-12-04 |
| dashscope | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen4-max` | `DASHSCOPE_API_KEY` | [OpenAI Chat 兼容](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) 的调用示例明确使用该 ID，保留；同页说明公共旧域名仍可正常使用 | 2026-12-04 |
| glm | `https://open.bigmodel.cn/api/paas/v4` | `glm-5.3-flash` | `ZHIPU_API_KEY` | [OpenAI 兼容](https://docs.bigmodel.cn/cn/guide/develop/openai/introduction) 明确列出端点与该 ID；另见 [Flash 模型页](https://docs.bigmodel.cn/cn/guide/models/vlm/glm-5.3-flash)，保留 | 2026-12-04 |
| kimi | `https://api.moonshot.cn/v1` | `kimi-k3.1-pro` | `MOONSHOT_API_KEY` | [快速开始](https://platform.kimi.com/docs/get-api-key) 的 Python/curl 示例明确列出端点与该 ID；另见 [K3.1 Pro](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart)，保留 | 2026-12-04 |

四个原有模型名均找到官方明确出处，无需替换或标注待核实。Kimi 原文档地址已重定向到 `platform.kimi.com`，上表使用当前地址。智谱示例的密钥变量名为 `ZAI_API_KEY`；本项目保留 `ZHIPU_API_KEY` 约定，也可通过 `DFM_API_KEY_ENV=ZAI_API_KEY` 指定。

百炼默认使用北京公共端点，不要求 Workspace ID。官方推荐工作空间专属域名，并说明公共域名仍可正常使用：设置 `DASHSCOPE_WORKSPACE_ID` 后自动选择 `https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`；显式 `base_url` 优先。地域密钥必须与端点匹配，其他地域可通过 Python 客户端的 `base_url` 参数指定。模型可用性以账户控制台为准。

```bash
# 先在环境中设置对应密钥，以下命令不含实际密钥
python -m dfm_agent agent tests/fixtures/bad_board.json '调用 stats、check、fix_dry_run，报告原始违规数' --vendor deepseek --profile 2layer --edge cnc
# report --agent 同样支持 --vendor
python -m dfm_agent report tests/fixtures/bad_board.json --agent --vendor kimi -o /tmp/report.html
```

客户端 `OpenAIClient(vendor='glm', base_url=..., model=..., api_key=...)` 支持显式覆盖。优先级为：

- 厂商：显式构造参数 `vendor` > 命令行 `--vendor`（agent 与 report --agent）> `DFM_VENDOR`。可选 `openai/deepseek/dashscope/glm/kimi`；显式 `--vendor openai` 可覆盖环境中的其他厂商。
- 模型：显式 `model` > `DFM_MODEL` > 厂商默认模型。
- 密钥：显式 `api_key` > `DFM_API_KEY_ENV` 指定的变量 > 厂商约定变量；显式空字符串强制离线。命名变量不存在时不回退其他密钥。
- 端点：显式 `base_url` > 百炼工作空间端点（若配置）> 厂商预设。选择四家厂商后不继承通用 `OPENAI_BASE_URL/OPENAI_API_KEY`。

未选择厂商或显式选择 `openai` 时保留通用配置：`OPENAI_BASE_URL` 默认 `https://api.openai.com/v1`，`OPENAI_API_KEY`，默认模型 `gpt-4o-mini`，并可选择 `--api responses`。四家预设与 `--api responses` 同用时用中文提示拒绝；`openai` 支持 Responses。无密钥时报告明确标注离线模板，不发起 HTTP 请求。密钥由环境注入，不写进报告或版本库；`DFM_USER_AGENT` 可覆盖默认 `dfm-agent/0.1`，不用于绕过网关限制。

工具定义采用 OpenAI Chat Completions 嵌套 `{"type":"function","function":{...}}`，参数为 JSON Schema；模型返回 `tool_calls` 后保留完整 assistant 消息（含可能的 reasoning_content），逐个执行本地工具，按对应 ID 追加 `role=tool`、`tool_call_id` 与 JSON 字符串 `content`，再请求模型。支持单轮多工具、连续多轮，最多 5 次模型请求；异常或未得到正文时使用离线模板。Responses 的 function_call/function_call_output 循环保持独立。

check、explain_rule 和 fix_dry_run 共用所选 profile/edge 阈值。报告末尾记录请求模型、wire、UTC开始/结束时间、HTTP请求次数、实际执行的工具名称和次数、确定性违规数。`status=live` 表示收到模型正文，`status=offline` 表示离线模板；单纯生成报告文件不能证明模型调用成功。

## 2026-12-04 真实网络调用结果

目标 base 为 `https://api.xingchiapi.com/v1`，请求模型 **gpt-6.1-sol**，wire **Responses**（POST `/responses`），环境变量 `XINGCHI_API_KEY` 经 `DFM_API_KEY_ENV` 读取。该模型与历史使用的 gpt-6-astra 同属 OpenAI 系；这次不是不同厂商验证，也不是官方 OpenAI 直连接入验证。

**未获得真实模型报告。** 网关拒绝现有 Agent 的请求，返回 HTTP 403，错误码 `client_not_allowed`，说明仅接受列举的编程客户端，脚本/SDK直连不支持。默认UA和兼容性排查所用UA均遭拒。最终保留默认UA下、有结构化错误原因的两次运行结果；下表仅统计各自最终保存的一次运行，不累计早先失败尝试。没有打印密钥。

| 工程 | 最终运行 UTC 开始→结束 | HTTP请求 | 模型工具调用次数 | check违规数 | 报告违规数是否一致 |
|---|---|---:|---:|---:|---|
| tests/fixtures/bad_board.json | 16:55:33.273764→16:55:34.369019 | 1（403） | 0 | 6 | 离线模板为6，一致；模型一致性未验证 |
| quickstart 原始eprj2 | 16:55:34.370785→16:55:35.669716 | 1（403） | 0 | 6 | 离线模板为6，一致；模型一致性未验证 |

保存结果：[bad_board](../samples/bad_board/agent_report.md)、[quickstart](../samples/quickstart/agent_report.md)。两份文件均在开头写明调用失败，并在结尾标记 `status=offline`。它们不能当作真实模型工具调用成功证据；下一步应接入上述官方端点，记录真实模型与工具调用结果。历史 docs/env-setup.md 所记载 gpt-6-astra 在另一网关的成功记录属于旧运行，不代表本次星驰网关已成功；本次覆盖后的 bad_board 样例以本页和报告自身记录为准。

quickstart 输入为 `${LCEDA_USER_DIR}/example-projects/示例工程_快速入门.eprj2`，六项违规都是插件孔焊环实测0.199390低于建议0.25，仍高于极限0.18；不是六项硬极限超标。bad_board 输入为仓库夹具，报告与各自同目录的 check.json 使用相同2layer+cnc基线。

## Codex CLI 后端

`agent --backend {api,codex-cli}` 默认 `api`，沿用现有 API 行为。
选择 `codex-cli` 时，需将本机已安装、已登录的 `codex` 放入 PATH；认证和模型使用
Codex 自身配置，本后端不读取密钥，也不使用 `--api` / `--vendor` 选择模型。

```bash
python -m dfm_agent agent tests/fixtures/bad_board.json '检查工程并报告人工处理项' --backend codex-cli --profile 2layer --edge cnc
```

后端以 subprocess 执行 `codex exec --skip-git-repo-check --sandbox workspace-write`，
用 `-c` 临时覆盖 `mcp_servers.dfm.command` 为当前 Python、`args` 为
`-m dfm_agent.mcp_server --root <输入父目录绝对路径> --output-dir <报告目录>/codex-copies`，
并启用该服务器；不修改用户配置，不使用危险的审批或沙箱绕过参数。
启动参数依据本机 `codex exec --help` 核对；MCP 参数与边界参见 [MCP 文档](mcp.md)，
工具执行顺序参见 [真实副本修复示例](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)。

中文提示要求先 `dfm_check`，再对可修复项调用 `dfm_fix_apply_copy` 写全新副本，
最后按工具返回的绝对路径 `dfm_check` 复检。JSON Board 只支持检查，不能写修复副本；
`.eprj2/.epro2/.eprj3` 副本必须同后缀、不得覆盖，且输出不能位于输入工程目录内
（文件输入按所在目录计算）。请把工程放在独立输入目录，确保报告目录在其外部。
工具拒绝的动作应列为人工处理；钻孔位置和板框不得自动修改，离线复检不等于桌面 DRC。

最终回复须包含 JSON 代码块，字段为 `violations_before` / `violations_after`（非负整数）、
`applied` / `manual`（数组）、`summary_zh`（中文摘要）。后端只解析最后一个 JSON 代码块，
验证字段后写入 `reports/<工程名>_agent_report.md`，成功标记 `status=live`。
这些是模型返回的工具结果摘要，后端本身不独立验证工具调用记录。
未安装、启动失败、非零退出、超时（默认 300 秒）或 JSON 缺失/无效时，stderr 和报告
如实记录错误类别，报告标记 `status=fallback`，改用确定性离线检查；前后数均为原工程违规数、
`applied=[]`，不声称已修复。失败前可能已生成副本，需检查输出目录。
子进程原始诊断不回显，避免泄漏认证信息。测试使用 PATH 注入的假 Codex，无需真实网络或密钥。

## 回归测试

`python -m pytest tests/test_agent.py -q` 覆盖四家预设与变量隔离、显式覆盖、缺密钥、无效配置、HTTP 错误脱敏、Responses Fake 回传、工具共用 profile/edge。四家均通过标准库本地 HTTP 服务器执行两轮工具调用（三次请求）：首轮 stats/check，次轮 fix_dry_run，最后生成正文；断言请求路径、鉴权头、函数 Schema、消息关联 ID、规则结果及调用记录。测试只连接 127.0.0.1，不请求真实模型服务。

`tests/test_cli_smoke.py` 覆盖两个 CLI 入口、全部五种 `--vendor` 的 Agent 与 HTML 离线报告；客户端传参测试禁止网络请求，并核对 CLI 覆盖环境及作用域恢复。完整回归使用 `python -m pytest -q`。本地 mock/Fake、无密钥模板均不能证明真实厂商模型接入成功。Windows 桌面实机验证仍待用户完成。
