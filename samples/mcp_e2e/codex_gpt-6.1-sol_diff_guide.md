# 真实模型端到端：Codex CLI + MCP 完整闭环（检查 → 修复副本 → 版本对比 → 人工清单）

- 日期：2026-12-06；codex-cli 0.174.0；模型 gpt-6.1-sol；由监督方在沙箱运行，未记录任何密钥。
- 工程：`python -m dfm_agent try --format eprj3 -o /tmp/e2e2` 生成的演示工程，复制到 /tmp/e2e2/proj.eprj3/demo.eprj3；MCP 以 `python -m dfm_agent.mcp_server --root /tmp/e2e2 --output-dir /tmp/e2e2-out` 启动（commit dccd678）。
- 提示词要求模型只用 dfm MCP 工具、不确认任何位移。实际调用顺序：dfm_check → dfm_fix_apply_copy → dfm_diff → dfm_manual_guide，四次均成功，无重试。
- 关键数字：初检 4 项；副本 4→2；diff 已解决 2 / 新增 0 / 仍存在 2；清单剩余 1 error + 1 warning。与离线 CLI `dfm-agent diff`（已解决 2、仍存在 2、新增 0）一致。桌面原生 DRC 未执行。

## Codex 最终回复（原文）

已完成，未确认或应用任何位移。四次工具调用均成功，无需重试。

1. `dfm_check` 初检：2 层、CNC，共 **4 项**——3 项低于加工极限，另有 1 项钻孔到板边问题需人工复核。
2. `dfm_fix_apply_copy` 生成副本：自动加宽 `track:0`（0.0508 → 0.127 mm），并增大 `via:0` 焊环；**2 项仍需人工处理**。副本路径：`/tmp/e2e2-out/demo_dfm_fixed_20261206.eprj3`。建议位移均未接受。
3. `dfm_diff` 对比：**解决 2 项、新增 0 项、仍存在 2 项**。
4. `dfm_manual_guide` 清单：剩余 **1 项错误、1 项警告**；清单中的位移只是人工参考，未应用。

在嘉立创EDA打开修复副本，按对象、网络和坐标定位后手动修改：

- `track:1`（原生 ID `edge-track-0`，网络 `EDGE_TEST`，层 1）：铜到板边实测 0.075 mm，低于 CNC 目标 0.3 mm。将走线向板内移并重连，测量确认铜边到板框至少 0.3 mm。指南建议的参考位移为 `dy=+0.225 mm`，仍需人工判断。
- `via:1`（原生 ID `edge-drill-via`，网络 `EDGE_DRILL`，坐标约 `(80.8, 30)` mm）：孔壁到板边测得 −0.95 mm。向板内移动并检查连接及机械安装；指南给出的参考位置为 `(79.348999, 30)` mm。该检查采用近似阈值，钻孔到板边的专用官方限值尚未核实。

完成手工修改后重新运行 DFM 检查，并核对网络连接。以上为离线检查结果，尚未经过嘉立创EDA桌面端验证。

**实际工具顺序：** `dfm_check` → `dfm_fix_apply_copy` → `dfm_diff` → `dfm_manual_guide`。
