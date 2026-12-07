# 真实工程离线修复报告

本次 8 个工程违规总数：修前 1393 → 修后 462。
成功写回并经副本复检确认消除目标违规的动作共 917 项。
原文件 SHA-256 不变：8/8，原文件全部不变。
主要剩余人工类别：`min_clearance`（266 条）、`pad_track_clearance`（70 条）、`min_pth_annular_ring`（34 条）。

2026-12-07，codex289 在 HEAD `859c1c9` 从全部原始工程执行默认 `check → fix --apply -o 副本 → 独立 check`，三轮全部重跑。默认 auto profile、standard / 1oz / cnc，不开启 accept-moves 或其它可选规则。25 工程 / 31 PCB 的 75 条命令全部 exit 0、无超时，原件 SHA-256 25/25 不变。原始 before.stdout、fix.stdout、after.stdout 与耗时 run.json 保存在外部 c289 证据目录，未随仓库发布。

`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。首轮 f1-04 本次为 **331→51**，成功写回 280 项；历史默认 340→61、279 项，不能把尺度修正的降数计为写回动作。

本轮未重跑首轮 `--accept-moves`；历史 codex264 在 `0952bea` 的 **1402→469、新增 0** 仅供对照，不代表当前 HEAD。

性能优化包括 accept_moves 分桶、包围盒剪枝、铺铜预筛与顶点索引，优化前后输出逐字节一致。已有性能对照中 f1-01 fix 约 125→94 秒，f1-04 约 84→83 秒；f1-02 因真实尺寸铺铜参与闸门，由约 123 秒回退到约 435 秒，再优化到约 162 秒，仍慢于旧尺度基线。当前 c289 run.json 对应值为 93.504 / 82.556 / 162.258 秒；这些单次耗时不作为普遍加速比例。

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录，`${FIELDTEST_LOG_DIR}` 为本轮输出目录。工程编号与来源见[首轮来源记录](field-test.md)。

## 工程汇总

以下为 codex289 在 HEAD `859c1c9` 实跑的默认模式，动作数直接统计 fix.stdout。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 | 原文件 SHA-256 是否不变 | fix 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 406 | 48；副本已复检 | 357 项 | 拒绝 2 项，其余剩余项转人工 | 是 | 93.504s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164 | 57；副本已复检 | 107 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 162.258s |
| `03-AFE-30P.epro` | `.epro` | 145 | 4；副本已复检 | 141 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 22.422s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 331 | 51；副本已复检 | 280 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 82.556s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7 | 5；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 4.228s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253 | 225；副本已复检 | 15 项 | 拒绝 13 项，其余剩余项转人工 | 是 | 88.882s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4 | 2；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 7.789s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83 | 70；副本已复检 | 13 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 46.090s |

## 逐工程实测

修前、修后与动作数全部从 c289 fix.stdout 逐板累加：修前取 `verification.violations_before`，修后取 `verification.violations_after` 并核对 `remaining_violations` 长度、before.stdout 与副本 after.stdout 独立 check。应用数统计最终 `verification.actions` 的 `status=applied`；写回数排除 `writeback.manual_actions` 且要求有输出。拒绝数统计非 applied 的可执行动作（`action != manual_review`）及 writer 拒绝的 applied 动作，同一动作不重复计数，纯人工建议不计。新增/升级按规则、对象身份和档位比较，全部为 0。动作数不从违规差值推算；fix 秒与流程秒（含前后 check）均取 run.json。

04 的 `clearance_jog` 拆分原生 LINE，逻辑身份核对使用 writer 的 `logical_written_board`，副本独立 check 总数也一致。accept-moves 本轮未重跑，逐工程表仅列 default。

| 工程 | 模式 | 修前 | 修后 | 新增 | 应用动作 | 写回动作 | 拒绝动作 | 被拒铜位移 | fix 秒 | 流程秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | default | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 93.504 | 102.507 |
| 02 | default | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 162.258 | 181.052 |
| 03 | default | 145 | 4 | 0 | 141 | 141 | 0 | 0 | 22.422 | 24.815 |
| 04 | default | 331 | 51 | 0 | 280 | 280 | 0 | 0 | 82.556 | 91.306 |
| 05 | default | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 4.228 | 5.617 |
| 06 | default | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 88.882 | 100.256 |
| 07 | default | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 7.789 | 8.274 |
| 08 | default | 83 | 70 | 0 | 13 | 13 | 0 | 0 | 46.090 | 50.937 |

## 拒绝原因实测

| 模式 | 原因 | 动作数 |
| --- | --- | ---: |
| default | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| default | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |
| default | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |

## 原件 SHA-256 前后

c289 默认模式核对修前、修后原件散列，全部一致。完整运行记录及副本散列见外部证据。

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

codex264 的 08 默认真实副本 **83→70、新增 0**；codex253 历史动作调查记录：5 个图片避让移动和 7 个原有出板文字平移全部落盘，后 7 个收益来自补齐旧 EPRO 的 `translate_silk` 写回；codex253 仅执行图片避让动作的独立副本 **83→78、新增 0**。03 默认 **145→4**，也已真实写回。不能沿用此前 08 无副本、03 剩余 5 的旧结论。

已知 IMAGE 的保守包络作为同层文字移动障碍，未知图片仍全板拒绝；保留 V3 图片 coverage 缺口。`silk_on_board_edge` 接入文字短距平移，复核目标消失，封装线条仍转人工。详细规则见[规则说明](rules.md#图片障碍靠边文字平移与旧-epro-写回)。

## 默认文字修复与人工确认位移

`increase_silk_height_move` 默认原子增高并短距平移；普通文字移动及靠边修复同样使用 8 方向、1 mil 网格、欧氏位移不超过 2 mm。增高后刷新 bbox，量化后经过几何和整板新增违规闸门；写回后重解析核对。`--accept-moves` 用于人工确认已有铜图元建议位移，仍须通过安全门。

复现单个工程（每条 timeout 600 秒；accept-moves 为可选命令，本轮未重跑）：

```bash
timeout 600s python -m dfm_agent check ${FIELDTEST_PROJECT} --format json
timeout 600s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/default.epro2 --format json
timeout 600s python -m dfm_agent fix ${FIELDTEST_PROJECT} --apply -o ${FIELDTEST_LOG_DIR}/accepted.epro2 --format json --accept-moves
```

`60a77db` 已修复缓存重规划入口遗漏 `rule_id` 的 bug。输出扩展名须与输入一致；每个副本再独立 check。文字 bbox 仍是近似字体包络，未知几何保守拒绝。离线新增 0 不等于原生 DRC 零新增；桌面保存重开、原生 DRC 与制造验收仍待验证。
