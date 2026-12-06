# 真实工程离线修复报告

本次 8 个工程违规总数：修前 1402 → 修后 486。
成功写回并经副本复检确认消除目标违规的动作共 902 项。
原文件 SHA-256 不变：8/8，原文件全部不变。
主要剩余人工类别：`min_clearance`（266 项）、`pad_track_clearance`（70 项）、`min_pth_annular_ring`（34 项）。

codex250 于 2026-12-06 在 HEAD `4abb37c4ccc5448a67f4a8610de8849e5c87c078` 重跑首轮 01–08。以上汇总为默认模式；`--accept-moves` 修后合计 483 条。两种模式分别读取原工程，将修复副本写入独立外部目录；并发上限 3，每条 CLI 命令 timeout 300 秒。原始 JSON、stderr、命令耗时与输出副本保留在外部证据目录，未随仓库发布。

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录，`${FIELDTEST_LOG_DIR}` 为本轮输出目录。工程编号与来源见[首轮来源记录](field-test.md)。

## 工程汇总

默认模式汇总（与下方逐工程实测同一轮）。成功写回项为写入副本并经复检的动作数；一个动作可能消除多条违规。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 | 原文件 SHA-256 是否不变 | fix 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 406 | 48；副本已复检 | 357 项 | 拒绝 2 项，其余剩余项转人工 | 是 | 231.16s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164 | 57；副本已复检 | 107 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 231.74s |
| `03-AFE-30P.epro` | `.epro` | 145 | 5；副本已复检 | 140 项 | 拒绝 1 项，其余剩余项转人工 | 是 | 49.57s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 340 | 61；副本已复检 | 279 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 125.84s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7 | 5；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 5.28s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253 | 225；副本已复检 | 15 项 | 拒绝 13 项，其余剩余项转人工 | 是 | 136.06s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4 | 2；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 8.9s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83 | 83；无安全可写动作，未生成副本 | 0 项 | 拒绝 7 项，其余剩余项转人工 | 是 | 82.29s |

## 逐工程实测

应用数逐条统计最终 `verification.actions` 中 `status=applied` 的动作；写回数为其中排除 `writeback.manual_actions` 且确有输出的动作。拒绝数统计可执行动作未写回以及确认模式中实际尝试但未通过的 computed 铜位移建议，包含验证回滚与写回拒绝，同一动作不重复计数；未尝试的纯人工项不计入拒绝数。一个动作可能消除多条违规，动作数不从违规差值推算。

修前、修后按工程内全部 PCB 合计。修后同时核对原生副本独立 `check` 的总数与写回器重解析的复检总数；新增按复检的规则/对象身份及档位升级比较。08 两种模式均确认无安全可写动作，未生成副本，修后沿用原工程检查结果；其应用、写回和拒绝动作仍按 CLI 记录统计。耗时使用单调时钟，fix 耗时包含规划、应用、写回与写回复检；流程耗时另含修前检查及副本独立检查。

| 工程 | 模式 | 修前 | 修后 | 新增 | 应用动作 | 写回动作 | 拒绝动作 | 被拒铜位移 | fix 秒 | 流程秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | default | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 231.16 | 245.43 |
| 01 | accept-moves | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 230.25 | 244.37 |
| 02 | default | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 231.74 | 239.88 |
| 02 | accept-moves | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 192.35 | 198.85 |
| 03 | default | 145 | 5 | 0 | 140 | 140 | 1 | 0 | 49.57 | 53.10 |
| 03 | accept-moves | 145 | 5 | 0 | 140 | 140 | 1 | 0 | 47.40 | 51.43 |
| 04 | default | 340 | 61 | 0 | 279 | 279 | 0 | 0 | 125.84 | 138.24 |
| 04 | accept-moves | 340 | 58 | 0 | 282 | 282 | 0 | 0 | 171.32 | 183.98 |
| 05 | default | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 5.28 | 7.10 |
| 05 | accept-moves | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 5.00 | 7.01 |
| 06 | default | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 136.06 | 142.29 |
| 06 | accept-moves | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 137.02 | 143.09 |
| 07 | default | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 8.90 | 9.66 |
| 07 | accept-moves | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 9.16 | 9.72 |
| 08 | default | 83 | 83 | 0 | 0 | 0 | 7 | 0 | 82.29 | 87.99 |
| 08 | accept-moves | 83 | 83 | 0 | 0 | 0 | 7 | 0 | 56.40 | 60.94 |

## 拒绝原因实测

| 模式 | 原因 | 动作数 |
| --- | --- | ---: |
| default | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |
| default | silk_outside_board：需人工（旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；translate_silk 需在编辑器人工修改） | 8 |
| default | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| default | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |
| accept-moves | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |
| accept-moves | silk_outside_board：需人工（旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；translate_silk 需在编辑器人工修改） | 8 |
| accept-moves | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| accept-moves | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |

## 原件 SHA-256 前后

下表每行覆盖该工程的两种独立模式；两次运行均分别记录修前和修后完整散列，且与下表一致。输出副本的散列另存外部 `measurements.json`。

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

## 默认文字修复与人工确认位移

`increase_silk_height_move` 把文字增高和短距平移作为原子动作，默认执行；与既有 `move_silk_text` 一样采用 8 方向、1 mil 网格、欧氏位移不超过 2 mm。高度和坐标量化后通过几何与整板新增违规闸门，再写入副本并重解析核对。

`--accept-moves` 用于人工确认已有铜图元建议位移，仍需通过安全闸门。04 的 `clearance_jog` 拆分原生 LINE，新增身份比较采用写回器 `logical_written_board` 核对拆段坐标、端点连续性并恢复逻辑索引后的复检结果；原生副本独立检查总数亦一致。

复现单个工程（对 01–08 各工程依次执行，最多 3 并发；两种模式使用不同输出文件）：

```bash
timeout 300s python -m dfm_agent check ${FIELDTEST_PROJECT} --format json
timeout 300s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/default.epro2 --format json
timeout 300s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/accepted.epro2 --format json --accept-moves
```

输出扩展名应与输入工程一致；对每个已生成副本再执行 `check --format json`。文字 bbox 仍是解析器近似字体包络，未知几何保守拒绝。离线新增 0 不等于原生 DRC 零新增；桌面保存重开、原生 DRC 与制造验收均待验证。
