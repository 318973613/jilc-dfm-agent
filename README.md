# 嘉立创 DFM 检查与修复 Agent

#嘉立创EDA AI生态热身赛

读取 EasyEDA Pro `.eprj2` PCB 或离线 Board JSON，执行规则检查并生成可审阅的修复建议。工程解析与规则能力仍在开发中，阈值需按实际板厂工艺确认。

## 快速开始

```bash
python3 -m pip install -e .
python3 -m dfm_agent stats tests/fixtures/bad_board.json
python3 -m dfm_agent check tests/fixtures/bad_board.json
python3 -m dfm_agent fix tests/fixtures/bad_board.json --dry-run
python3 -m dfm_agent bom /home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2 --snapshot data/jlc_parts_snapshot.csv --output samples/quickstart/bom.json > samples/quickstart/bom_check.json
```

命令输出 JSON。`stats` 给出对象数量及最小线宽/孔径；`check` 返回违规数组；`fix` 输出计划和逐项验证结果，安全动作状态为 `applied`，其他项目为 `manual_review` 或回滚。`fix` 当前只在内存副本上验证，不写回工程文件。Board JSON 可由 `Board.to_json()` 导出，或按 `tracks/vias/pads/texts/board_outline/layers` 字段读取。

`bom` 支持 `.eprj2` SQLite 工程或 BOM JSON。示例工程从 PCB 文档的 `COMPONENT`/`ATTR` 记录读取位号和值，并通过 `Device` UUID 关联 `attributes` 表的器件属性；提取结果保存在 `samples/quickstart/bom.json`，检查结果在 `samples/quickstart/bom_check.json`。检查报告含 `bom_` 前缀违规。库存 CSV 是 10 行手工样本（`is_sample=true`），仅用于功能演示，**非实时库存/价格**；扩展件贴片费金额配置为 `null`，来源状态为“待核实”，不用于报价。该示例工程在上述本机路径；其它环境可将命令中的工程路径替换为自己的 `.eprj2` 文件。

## 目标验收

| 目标 | 状态 |
| --- | --- |
| 离线 stats/check JSON fixture | ✅ |
| BOM SQLite/JSON 可采购性检查（缺编号、库存、扩展件、封装） | ✅（本地样本快照；非实时） |
| 线宽和焊环安全修复规划、闸门验证 | ✅ |
| 丝印及不确定动作转人工复核 | ✅ |
| 自然语言 Agent、离线模板与工具循环 | ✅（14 项 pytest 全过） |
| 本机真模型（网关 `https://apikey.casa/v1`，`gpt-6-astra`） | ❌ HTTP 403，已保存离线降级报告 |
| EasyEDA 工程写回、完整 DRC 与制造验证 | 🚧 |

规则文件位于 `dfm_agent/rules/jlc_default.json`，目前为保守检查基线，不替代具体订单的工艺确认。方案和调研见 `docs/design.md`、`docs/research.md`。

## 自然语言 Agent

```bash
export OPENAI_BASE_URL=https://api.deepseek.com/v1
export OPENAI_API_KEY=...
export DFM_MODEL=deepseek-chat
python -m dfm_agent agent tests/fixtures/bad_board.json "总结违规并提出修复顺序"
```

兼容 OpenAI Chat Completions 的服务可通过 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`DFM_MODEL` 切换（例如通义、智谱、Kimi 的兼容端点及模型）。默认使用 `/chat/completions`；仅支持 Responses 的模型可加 `--api responses`。无 key 时自动生成确定性中文模板；模型不能覆盖规则引擎结论，报告写入 `reports/`。
