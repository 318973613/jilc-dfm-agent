# AI 辅助 DFM 检查与自动修复 Agent

#嘉立创EDA AI生态热身赛

面向嘉立创 EDA 专业版 PCB 工程的 Python 原型：读取工程或离线夹具，执行确定性 DFM 检查、BOM 可采购性检查，规划局部修复，再由规则引擎验证。AI Agent 负责自然语言交互、工具调用和中文解释，规则引擎负责判定。

当前可运行的是**离线检查与内存修复试算**，不写回真实工程。桌面自动修复、原生 DRC 复验和 Gerber 落盘仍在开发验证中。项目不是厂家生产审核工具；规则阈值、几何近似和未验证项见[规则说明](docs/rules.md)。

## 架构与双路径

```mermaid
flowchart TD
    U[用户：工程与自然语言需求] --> C[Python CLI / Agent]
    C --> A[路径 A：离线解析]
    A --> A1[Board JSON / eprj2 SQLite]
    A1 --> B[统一毫米 Board 模型]
    B --> R[确定性 DFM 规则引擎]
    R --> F[修复规划与内存副本验证]
    F --> O[JSON 结果 / Markdown 报告 / 人工复核项]
    C --> M[OpenAI 兼容模型或离线模板]
    M --> R
    C --> Q[BOM 提取与本地库存快照检查]
    Q --> O
    C -.-> D[路径 B：桌面 CLI 流程草案]
    D -.-> E[待验证：工程写回 / DRC / Gerber]
```

- **路径 A（可运行）**：无需 EDA 桌面或模型密钥，读取 Board JSON 和 `.eprj2` SQLite PCB 数据，归一到毫米，输出统计、违规及修复试算结果。解析覆盖及原生几何局限见[解析文档](docs/parser.md)。`.eprj3` 目前只有目录 JSON 遍历原型，尚无真实样本验证，不能当作已支持格式。
- **路径 B（待桌面验证）**：`desktop --dry-run` 生成计划和脚本序列，`scripts/desktop/` 提供调用草案。本机曾出现会话失效和 DRC `UNSUPPORTED`，真实改板、保存和导出尚未闭环。操作步骤与 API 核验记录见[桌面验证](docs/desktop-verify.md)。

实现与目标设计需区分阅读：[方案设计](docs/design.md)包含后续目标，[环境记录](docs/env-setup.md)记录本机验证，[调研](docs/research.md)登记来源。`network_unchanged` 只比较现有模型中的网络名与走线/过孔坐标，不等于原生网表或电气连通性证明。

## 安装

要求 Python 3.10+；CI 覆盖 3.10、3.11、3.12。运行时仅使用 Python 标准库，无第三方运行依赖；构建后端为 setuptools，开发依赖为 pytest。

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

## 快速开始

```bash
dfm-agent stats tests/fixtures/bad_board.json
dfm-agent check tests/fixtures/bad_board.json
dfm-agent fix tests/fixtures/bad_board.json --dry-run
dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv
# 强制使用离线模板，不访问模型服务
OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'
python -m pytest -q -rs
```

`stats/check/fix/bom` 输出 JSON；`agent` 输出报告路径，并写入 `reports/bad_board_agent_report.md`。当前即使发现违规，成功完成检查的命令也返回 **0**；不能将退出码 0 理解为“可生产”，应检查 `violations`。

需要可分享的单文件中文报告时运行 `dfm-agent report tests/fixtures/bad_board.json --profile 2layer --edge cnc -o report.html`；报告内嵌响应式样式和 SVG 板图，并列出检查结果与修复闸门。追加 `--agent` 可加入中文解读，无密钥时使用明确标记的离线模板。详见 [HTML 报告说明](docs/report.md)。

`fix --dry-run` 输出 `plan` 和 `verification`：`applied` 表示在内存副本中通过现有规则闸门，`manual_review` 表示需人工复核，`rolled_back` 表示候选变更未通过验证。当前 `fix` 不带 `--dry-run` 也只在内存中运行；尚无工程写回功能。

BOM 快照 `data/jlc_parts_snapshot.csv` 是 10 行手工演示数据，`is_sample=true`，**不是实时库存或报价**。扩展件贴片费配置为 `null`、来源待核实；不会自动替换器件。支持 BOM JSON 或从 `.eprj2` 提取 PCB 元件属性。

## 可运行测试用例（比赛要求：≥3 例）

以下五例均由 [tests/test_cli_smoke.py](tests/test_cli_smoke.py) 使用 subprocess 实际运行，每例分别覆盖模块入口和安装后的 `dfm-agent`，共 10 项测试。表内命令在仓库根目录执行，均预期退出码 0；违规总数随规则库演进，不作为固定验收值。

| 用例 | 命令 | 输入 | 预期输出与断言 |
| --- | --- | --- | --- |
| 对象统计 | `dfm-agent stats tests/fixtures/bad_board.json` | PCB JSON 夹具 | JSON：`units=mm`；3 条走线、1 个过孔、0 个焊盘、1 条文字、1 个板框；最小线宽 0.08 mm、孔径 0.3 mm |
| DFM 检查 | `dfm-agent check tests/fixtures/bad_board.json` | 同一 PCB 夹具，默认双层 1oz | `violations` 含 `min_track_width`、`min_clearance`、`min_via_annular_ring`；线宽违规定位 `track:0`，含实测值和来源 |
| 修复试算 | `dfm-agent fix tests/fixtures/bad_board.json --dry-run` | 同一 PCB 夹具 | `plan.actions` 非空；`verification` 含 `applied` 与 `manual_review`；违规数减少、`network_unchanged=true`；输入文件字节不变 |
| BOM 检查 | `dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv --output /tmp/dfm-bom.json` | BOM JSON + 手工库存 CSV | `is_sample=true`；R1 缺编号、C1 零库存、U1 封装不符；`--output` 文件保存导入 BOM，标准输出为检查报告 |
| Agent 离线降级 | `OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'` | PCB 夹具 + 中文请求，无密钥 | 输出“报告已写入”；Markdown 含原始需求、违规摘要、修复计划及 `dry-run` 说明 |

冒烟测试在临时目录运行，显式清空密钥；BOM 路径为绝对路径，不依赖桌面或外部网络。CI 通过 GitHub Actions 在 Python 3.10/3.11/3.12 执行完整 pytest。真实 EDA 示例工程不随仓库提供；相关测试发现本机路径不存在时 `skip`，不会把缺样本视为通过验证。用 `-rs` 查看跳过原因。

本机真实样例的历史统计见[解析文档](docs/parser.md)与 `samples/`；这些结果不能证明所有工程或规则的准确率，也不能代替原生 DRC。

## 多模型厂商配置

客户端使用 OpenAI 兼容 HTTP 接口，通过 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`DFM_MODEL` 切换。默认 Chat Completions（`--api chat`），Responses 模式用 `--api responses`。服务需要支持所选接口及工具调用；下表是配置示例，不代表已完成兼容性测试。具体端点、地域和可用模型请以各厂商控制台为准。

| 厂商/服务 | `OPENAI_BASE_URL` 示例 | `DFM_MODEL` 示例 | 本项目验证状态 |
| --- | --- | --- | --- |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | 待验证 |
| 通义千问（中国内地） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | 待验证 |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | 待验证 |
| Kimi（中国内地） | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | 待验证 |
| OpenAI 官方直连 | `https://api.openai.com/v1` | `gpt-4o-mini` | 待验证 |
| OpenAI 兼容中转 | `https://apikey.casa/v1` | `gpt-6-astra` | **已验证**，`--api responses`，仅此链路 |

```bash
# 示例：选择 DeepSeek；其他服务按上表替换 URL 和模型
export OPENAI_BASE_URL='https://api.deepseek.com/v1'
export OPENAI_API_KEY='替换为自己的密钥'
export DFM_MODEL='deepseek-chat'
dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序' --api chat

# 已有成功记录的中转配置（需要自己的密钥）
export OPENAI_BASE_URL='https://apikey.casa/v1'
export DFM_MODEL='gpt-6-astra'
dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序' --api responses
```

当前只验证过 `gpt-6-astra` 经上述中转的真实工具调用，不等于 OpenAI 官方直连或其他厂商已验证。[环境记录](docs/env-setup.md)记载：默认 urllib User-Agent 曾导致 HTTP 403，设置 `dfm-agent/0.1` 后成功返回 HTTP 200；客户端现默认发送该 UA，可用 `DFM_USER_AGENT` 覆盖。密钥缺失或模型调用异常时生成离线模板；异常降级报告会注明失败原因。历史模型报告见 `samples/bad_board/agent_report.md`，其违规数属于当时规则版本。

## 目标验收表

✅ 表示已有实现或记录，🚧 表示部分完成/待验证，⬜ 表示尚未完成；不将设计目标视为实测结论。

| 目标 | 状态 | 证据或边界 |
| --- | --- | --- |
| pip 可编辑安装、CLI 双入口、无第三方运行依赖 | ✅ | `pyproject.toml`；双入口 subprocess 测试 |
| ≥3 个可运行用例 | ✅ | 上述五例，10 项 CLI 冒烟测试 |
| Board JSON / `.eprj2` 离线统计与规则检查 | ✅ | 夹具、解析测试及本机样例记录；覆盖范围见解析文档 |
| 局部线宽/过孔焊环修复规划与验证 | ✅ | 内存试算、闸门及人工复核；非工程写回 |
| BOM 提取与本地快照检查 | ✅ | JSON/SQLite；非实时库存、非报价 |
| 中文 Agent、离线模板和模型工具循环 | ✅ | 单元测试与中转真实调用记录 |
| Python 3.10/3.11/3.12 CI | 🚧 | 已配置矩阵；远端执行结果以 Actions 为准 |
| 至少两家模型实测兼容 | 🚧 | 仅 `gpt-6-astra` 经中转已验证 |
| `.eprj3` 真实工程兼容 | 🚧 | 目录遍历原型；缺少真实样本验证 |
| 桌面写回、保存、原生 DRC 复验 | 🚧 | API 核验与流程草案；尚未闭环 |
| Gerber 实际落盘及独立查看器复核 | ⬜ | 尚无完整导出验证 |
| 准确率/召回率、性能与自动修复成功率目标 | ⬜ | 设计文档中的量化指标尚未系统实测 |
| 真实制造验收 | ⬜ | 未做实板制造验证 |

## 路线图

1. 扩充真实工程与规则正反例，完善几何模型，逐项记录阈值来源、近似和适用工艺。
2. 在有 GUI 的客户端验证 Source API 修改、持久化、原生 DRC 和工程重开，完善副本隔离及回滚。
3. 实现 Gerber 落盘与文件清单校验，核对原生网表和连接性，补齐修复前后审计证据。
4. 增加第二家模型的真实兼容测试，改进报告，并对设计文档中的准确性、安全性和性能目标做基准实测。

三分钟不露脸演示分镜及命令见 [docs/demo.md](docs/demo.md)。

## 许可证

仓库当前未提供 `LICENSE` 文件，也未声明开源许可证；授权条款待维护者确定。本说明不授予额外使用或分发权利。

#嘉立创EDA AI生态热身赛
