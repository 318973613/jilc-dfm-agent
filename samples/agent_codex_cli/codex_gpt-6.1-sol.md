# 真实运行：dfm-agent agent --backend codex-cli

> 此处保留当时旧版稀疏演示板的真实模型调用记录，不改写历史输出。当前演示板已扩充为 80×60 mm，仍为 4→2；当前对象坐标与预期见 [quickstart](../../docs/quickstart.md) 及 [最新离线检查](../try_demo/check_before.json)。
- 日期：2026-12-05 11:45 CST；Codex CLI 0.174.0；模型 gpt-6.1-sol（用户自己的 Codex 配置，后端不读取密钥）。
- 输入：`python -m dfm_agent try --format eprj3 -o agentreal` 生成的 EPRJ3 演示工程。
- 命令：`python -m dfm_agent agent agentreal/demo.eprj3 '检查工程，自动修复可修复项写副本并复检，报告人工处理项' --backend codex-cli --profile 2layer --edge cnc`，退出码 0。
- 结果与离线 CLI（try 的 4 → 2）一致。仍为同一模型厂商，不计入多厂商兼容；未做桌面原生 DRC。

## 生成的报告（原样）

# DFM Codex CLI 报告

backend=codex-cli；status=live

```json
{
  "violations_before": 4,
  "violations_after": 2,
  "output": "reports/codex-copies/demo-fixed-23b6f0f16b944de288ce778ead13761f.eprj3",
  "applied": [
    {
      "target": "track:0",
      "action": "widen_track",
      "before_mm": 0.0508,
      "after_mm": 0.127
    },
    {
      "target": "via:0",
      "action": "increase_via_diameter",
      "before_mm": 0.3302,
      "after_mm": 0.5
    }
  ],
  "manual": [
    {
      "target": "track:0",
      "rule_id": "outside_board",
      "action": "人工核查走线超出板框问题并调整走线"
    },
    {
      "target": "via:0",
      "rule_id": "drill_to_board_edge",
      "action": "人工核查孔壁到板边距离；工具采用近似阈值，需确认制造要求"
    }
  ],
  "summary_zh": "已将两项修复实际写入唯一命名的全新同后缀副本，并使用返回的副本绝对路径复检，违规由4项降至2项。原工程未修改，未移动孔位或修改板框，未覆盖已有文件。剩余问题需人工处理；离线复检不代表桌面DRC验证。"
}
```

工具结果为离线检查；未完成桌面原生 DRC 验证。
