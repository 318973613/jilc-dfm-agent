# 嘉立创 DFM 检查与修复 Agent

#嘉立创EDA AI生态热身赛

读取 EasyEDA Pro `.eprj2` PCB 或离线 Board JSON，执行规则检查并生成可审阅的修复建议。工程解析与规则能力仍在开发中，阈值需按实际板厂工艺确认。

## 快速开始

```bash
python3 -m pip install -e .
python3 -m dfm_agent stats tests/fixtures/bad_board.json
python3 -m dfm_agent check tests/fixtures/bad_board.json
python3 -m dfm_agent fix tests/fixtures/bad_board.json --dry-run
```

命令输出 JSON。`stats` 给出对象数量及最小线宽/孔径；`check` 返回违规数组；`fix` 输出计划和逐项验证结果，安全动作状态为 `applied`，其他项目为 `manual_review` 或回滚。`fix` 当前只在内存副本上验证，不写回工程文件。Board JSON 可由 `Board.to_json()` 导出，或按 `tracks/vias/pads/texts/board_outline/layers` 字段读取。

## 目标验收

| 目标 | 状态 |
| --- | --- |
| 离线 stats/check JSON fixture | ✅ |
| 线宽和焊环安全修复规划、闸门验证 | ✅ |
| 丝印及不确定动作转人工复核 | ✅ |
| EasyEDA 工程写回、完整 DRC 与制造验证 | 🚧 |

规则文件位于 `dfm_agent/rules/jlc_default.json`，目前为保守检查基线，不替代具体订单的工艺确认。方案和调研见 `docs/design.md`、`docs/research.md`。
