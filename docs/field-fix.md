# 真实工程离线修复报告

本次 8 个工程违规总数：修前 1402 → 修后 473。
成功写回并经副本复检确认消除目标违规的动作共 915 项。
原文件 SHA-256 不变：8/8，原文件全部不变。
主要剩余人工类别：`min_clearance`（266 条）、`pad_track_clearance`（70 条）、`min_pth_annular_ring`（34 条）。

codex258 于 2026-12-06 在 HEAD `60a77db` 重跑首轮完整默认及 `--accept-moves` 真实写回：默认 **1402→473、新增/升级 0**，确认模式 **1402→470、新增/升级 0**。最多 2 并发、每条命令 timeout 600 秒。两种模式全部生成独立输出副本，并另起 check 复检；原件 SHA-256 全部不变。完整命令、耗时、退出码和 SHA 记录见外部 c258 证据目录的 runs.json、各工程 run.json、measurements.json 与 summary.md。

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录，`${FIELDTEST_LOG_DIR}` 为本轮输出目录。原始 JSON、stderr、命令、耗时与输出副本保留在外部证据目录，未随仓库发布。工程编号与来源见[首轮来源记录](field-test.md)。

## 工程汇总

以下为 codex258 在 HEAD `60a77db` 实跑的默认模式；成功写回项是动作数，一个动作可能消除多条违规，不从违规差值推算。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 | 原文件 SHA-256 是否不变 | fix 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 406 | 48；副本已复检 | 357 项 | 拒绝 2 项，其余剩余项转人工 | 是 | 125.32s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164 | 57；副本已复检 | 107 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 123.86s |
| `03-AFE-30P.epro` | `.epro` | 145 | 4；副本已复检 | 141 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 32.79s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 340 | 61；副本已复检 | 279 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 85.21s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7 | 5；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 3.68s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253 | 225；副本已复检 | 15 项 | 拒绝 13 项，其余剩余项转人工 | 是 | 89.03s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4 | 2；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 6.18s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83 | 71；副本已复检 | 12 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 110.59s |

## 逐工程实测

应用数逐条统计最终 `verification.actions` 中 `status=applied` 的动作；写回数排除 `writeback.manual_actions` 且要求确有输出。拒绝数统计可执行动作未写回，以及确认模式中实际尝试但未通过的 computed 铜位移建议；包含验证回滚与写回拒绝，同一动作不重复计数，未尝试的纯人工项不计入。动作数、拒绝数均直接读取实测 JSON。

修前、修后累加工程内全部 PCB。落盘剩余核对副本独立 check 与 writer 重解析后的复检数；新增比较规则/对象身份及档位升级。04 的 `clearance_jog` 拆分原生 LINE，身份比较采用 writer 的 `logical_written_board` 核对拆段坐标、端点连续性并恢复逻辑索引后的复检结果；独立原生副本检查总数也须一致。fix 秒包含规划、应用、写回和写回复检；流程秒另含修前 check 与副本独立 check。两列均来自 codex258 在 HEAD `60a77db` 的真实写回；共享 CPU 的耗时不用于性能横向比较。

| 工程 | 模式 | 修前 | 修后 | 新增 | 应用动作 | 写回动作 | 拒绝动作 | 被拒铜位移 | fix 秒 | 流程秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | default | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 125.32 | 134.64 |
| 01 | accept-moves | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 126.31 | 135.58 |
| 02 | default | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 123.86 | 128.41 |
| 02 | accept-moves | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 124.26 | 128.81 |
| 03 | default | 145 | 4 | 0 | 141 | 141 | 0 | 0 | 32.79 | 35.34 |
| 03 | accept-moves | 145 | 4 | 0 | 141 | 141 | 0 | 0 | 33.16 | 35.70 |
| 04 | default | 340 | 61 | 0 | 279 | 279 | 0 | 0 | 85.21 | 93.37 |
| 04 | accept-moves | 340 | 58 | 0 | 282 | 282 | 0 | 0 | 113.33 | 121.49 |
| 05 | default | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 3.68 | 4.82 |
| 05 | accept-moves | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 3.58 | 4.71 |
| 06 | default | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 89.03 | 92.98 |
| 06 | accept-moves | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 88.93 | 92.88 |
| 07 | default | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 6.18 | 6.51 |
| 07 | accept-moves | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 6.23 | 6.56 |
| 08 | default | 83 | 71 | 0 | 12 | 12 | 0 | 0 | 110.59 | 118.45 |
| 08 | accept-moves | 83 | 71 | 0 | 12 | 12 | 0 | 0 | 109.93 | 117.64 |

## 拒绝原因实测

| 模式 | 原因 | 动作数 |
| --- | --- | ---: |
| default | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| default | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |
| default | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |
| accept-moves | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| accept-moves | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |
| accept-moves | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |

## 原件 SHA-256 前后

两种模式分别核对修前、修后与当前原件，全部一致。完整运行记录及副本散列见外部证据。

| 工程 | 修前 SHA-256 | 修后 SHA-256 |
| --- | --- | --- |
| 01 | `70f534e358555f26b07110be8ac9ac76e65fea0904045cffd4dec6faadcf8a24` | `70f534e358555f26b07110be8ac9ac76e65fea0904045cffd4dec6faadcf8a24` |
| 02 | `263231f13544537e6e905ff05356fb50ab27f1f460b7ac878cc129a284f1949b` | `263231f13544537e6e905ff05356fb50ab27f1f460b7ac878cc129a284f1949b` |
| 03 | `fe9ce78ed84804eb232eaaad5aeb9e3dd8800b829f2ffd17be5834a20a98b511` | `fe9ce78ed84804eb232eaaad5aeb9e3dd8800b829f2ffd17be5834a20a98b511` |
| 04 | `ca77e9b10cf20279d4cbccbcb3f2ee01815658824d5fd05911b1e22e2b6a96ae` | `ca77e9b10cf20279d4cbccbcb3f2ee01815658824d5fd05911b1e22e2b6a96ae` |
| 05 | `3e48386ecb02029596fda05c1f45cfa3aff2c7150460e341b45544b9bf217270` | `3e48386ecb02029596fda05c1f45cfa3aff2c7150460e341b45544b9bf217270` |
| 06 | `d21954abd93716e58a021cf4dbc8a70cf866213a11883faa312abbb1e7570b8d` | `d21954abd93716e58a021cf4dbc8a70cf866213a11883faa312abbb1e7570b8d` |
| 07 | `3fc3054577ad2c3d74b8e2365c636ea7f6f6418e59b74fee5ed0158df1625c80` | `3fc3054577ad2c3d74b8e2365c636ea7f6f6418e59b74fee5ed0158df1625c80` |
| 08 | `97d5605edb12055476a354a4312c329a89f9bb1115aa0b1863e5a22f37ca4565` | `97d5605edb12055476a354a4312c329a89f9bb1115aa0b1863e5a22f37ca4565` |

## 图片障碍、靠边平移与旧 EPRO 写回

codex258 的 08 默认真实副本 **83→71、新增 0**；codex253 历史动作调查记录：5 个图片避让移动和 7 个原有出板文字平移全部落盘，后 7 个收益来自补齐旧 EPRO 的 `translate_silk` 写回；codex253 仅执行图片避让动作的独立副本 **83→78、新增 0**。03 默认 **145→4**，也已真实写回。不能沿用此前 08 无副本、03 剩余 5 的旧结论。

已知 IMAGE 的保守包络作为同层文字移动障碍，未知图片仍全板拒绝；保留 V3 图片 coverage 缺口。`silk_on_board_edge` 接入文字短距平移，复核目标消失，封装线条仍转人工。详细规则见[规则说明](rules.md#图片障碍靠边文字平移与旧-epro-写回)。

## 默认文字修复与人工确认位移

`increase_silk_height_move` 默认原子增高并短距平移；普通文字移动及靠边修复同样使用 8 方向、1 mil 网格、欧氏位移不超过 2 mm。增高后刷新 bbox，量化后经过几何和整板新增违规闸门；写回后重解析核对。`--accept-moves` 用于人工确认已有铜图元建议位移，仍须通过安全门。

复现单个工程（两种模式最多 2 并发，每条 timeout 600 秒，两种模式使用不同输出文件）：

```bash
timeout 600s python -m dfm_agent check ${FIELDTEST_PROJECT} --format json
timeout 600s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/default.epro2 --format json
timeout 600s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/accepted.epro2 --format json --accept-moves
```

`60a77db` 已修复缓存重规划入口遗漏 `rule_id` 的 bug。输出扩展名须与输入一致；每个副本再独立 check。文字 bbox 仍是近似字体包络，未知几何保守拒绝。离线新增 0 不等于原生 DRC 零新增；桌面保存重开、原生 DRC 与制造验收仍待验证。
