# 真实工程离线修复报告

本次 8 个工程违规总数：修前 1393 → 修后 462。
成功写回并经副本复检确认消除目标违规的动作共 917 项。
原文件 SHA-256 不变：8/8，原文件全部不变。
主要剩余人工类别：`min_clearance`（266 条）、`pad_track_clearance`（70 条）、`min_pth_annular_ring`（34 条）。

2026-12-07，监督方 c306 在提交 `a4291e9` 上从全部原始工程执行默认 `check → fix --apply -o 副本 → 独立 check`，三轮全部重跑。默认 auto profile、standard / 1oz / cnc，不开启 accept-moves 或其它可选规则。25 工程 / 31 PCB 的 75 条命令全部 exit 0、无超时，原件 SHA-256 25/25 不变。原始 before.stdout、fix.stdout、after.stdout 与耗时 runs.json 保存在外部 c306 证据目录，未随仓库发布。

`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。首轮 f1-04 本次为 **331→51**，成功写回 280 项；历史默认 340→61、279 项，不能把尺度修正的降数计为写回动作。

本轮未重跑首轮 `--accept-moves`；历史 codex264 在 `0952bea` 的 **1402→469、新增 0** 仅供对照，不代表当前 HEAD。

既有性能优化包括空间网格、keepout 无禁止区跳过、丝印板边剪枝、丝印候选几何缓存、顶点索引、铺铜预筛、accept_moves 分桶及包围盒剪枝；新增 `31fd911` 丝印移动板框法向量/凸性证明缓存，`7003ac7` 最短平移提前退出与板框包含/最近边索引，以及 `ffc03c0` 最近线段查询的缓存 AABB 线段树。`3ef6254` 新增几何坐标感知的深拷贝 memo、过孔到板边 AABB 树、走线到铜多边形复用精确几何索引、矩形包围盒丝印约束角点选取。`a4291e9` 新增板框准备结果与文字包围盒出板/边界距离的有界 LRU 缓存，以及单次提案事务内焊盘包围盒索引。c306 为监督方复跑；全部 JSON 与写回副本相对 c303 基线逐字节一致（c303 在 `3ef6254` 上 fix 合计 432.1 秒）。监督方 c306 在提交 `a4291e9` 上重跑 25 工程默认真实写回，fix 合计 **377.8 秒**（逐工程读取 runs.json 中 fix 步骤的 seconds，以 math.fsum 对未舍入值求和后保留一位小数，不含前后 check）。f1-01 / f1-02 / f1-04 / f1-08 分别为 **38.1 / 36.1 / 34.9 / 37.6 秒**。首轮 **1393→462**、第二轮 **744→319**、第三轮 **1248→616**，违规计数不变，新增/升级均为 **0**；单次耗时不作为普遍加速比例。

`c3fb1ff` 修正 V3 R 路径的圆角半径：此前将半径误当作布尔方向标志，导致圆角板框丢失圆角。codex295 对 25 工程 / 31 PCB 的默认 check 审计确认，各规则计数不变；唯一完整告警记录差异是 fieldtest3 04 第 2 板的 4 条 `drill_to_board_edge`（`pad:166`、`pad:167`、`pad:200`、`pad:201`）的 `edge_segment_mm` 证据线段端点变化，`measured_mm`、阈值、分级及告警对象均不变。该结论限定原始工程的 check；圆角板框也参与修复候选约束，例如 c300 的 f2-10 两份 PCB 写回内容与 c294 不同。因此性能优化的输出等价性应在相同圆角解析基线上比较。详见[圆角半径与验证边界](rules.md#v3-r-路径圆角半径codex295)。

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录，`${FIELDTEST_LOG_DIR}` 为本轮输出目录。工程编号与来源见[首轮来源记录](field-test.md)。

## 工程汇总

以下为监督方 c306 在提交 `a4291e9` 上实跑的默认模式，动作数与 c289/c292 一致；fix 耗时取本轮 runs.json，保留一位小数。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 | 原文件 SHA-256 是否不变 | fix 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 406 | 48；副本已复检 | 357 项 | 拒绝 2 项，其余剩余项转人工 | 是 | 38.1s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164 | 57；副本已复检 | 107 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 36.1s |
| `03-AFE-30P.epro` | `.epro` | 145 | 4；副本已复检 | 141 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 10.9s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 331 | 51；副本已复检 | 280 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 34.9s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7 | 5；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 2.7s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253 | 225；副本已复检 | 15 项 | 拒绝 13 项，其余剩余项转人工 | 是 | 18.3s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4 | 2；副本已复检 | 2 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 6.6s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83 | 70；副本已复检 | 13 项 | 拒绝 0 项，其余剩余项转人工 | 是 | 37.6s |

## 逐工程实测

修前、修后与动作数全部从 c306 fix.stdout 逐板累加（与 c289/c292 口径一致）：修前取 `verification.violations_before`，修后取 `verification.violations_after` 并核对 `remaining_violations` 长度、before.stdout 与副本 after.stdout 独立 check。应用数统计最终 `verification.actions` 的 `status=applied`；写回数排除 `writeback.manual_actions` 且要求有输出。拒绝数统计非 applied 的可执行动作（`action != manual_review`）及 writer 拒绝的 applied 动作，同一动作不重复计数，纯人工建议不计。新增/升级按规则、对象身份和档位比较，全部为 0。动作数不从违规差值推算；fix 秒与流程秒（含前后 check）均取 c306 runs.json，保留一位小数。

04 的 `clearance_jog` 拆分原生 LINE，逻辑身份核对使用 writer 的 `logical_written_board`，副本独立 check 总数也一致。accept-moves 本轮未重跑，逐工程表仅列 default。

| 工程 | 模式 | 修前 | 修后 | 新增 | 应用动作 | 写回动作 | 拒绝动作 | 被拒铜位移 | fix 秒 | 流程秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | default | 406 | 48 | 0 | 357 | 357 | 2 | 0 | 38.1 | 43.6 |
| 02 | default | 164 | 57 | 0 | 107 | 107 | 0 | 0 | 36.1 | 46.7 |
| 03 | default | 145 | 4 | 0 | 141 | 141 | 0 | 0 | 10.9 | 13.2 |
| 04 | default | 331 | 51 | 0 | 280 | 280 | 0 | 0 | 34.9 | 39.8 |
| 05 | default | 7 | 5 | 0 | 2 | 2 | 0 | 0 | 2.7 | 3.5 |
| 06 | default | 253 | 225 | 0 | 15 | 15 | 13 | 0 | 18.3 | 20.7 |
| 07 | default | 4 | 2 | 0 | 2 | 2 | 0 | 0 | 6.6 | 7.1 |
| 08 | default | 83 | 70 | 0 | 13 | 13 | 0 | 0 | 37.6 | 42.3 |

## 第二、三轮 fix 耗时

以下逐工程读取 c306 runs.json 的 fix 步骤 seconds，保留一位小数；违规计数与 c289/c292 不变。首轮 8 工程见上表，三轮共 25 工程 fix 合计 **377.8 秒**，总计由 math.fsum 对未舍入值求和后取一位小数。

| 工程 | fix 秒 |
| --- | ---: |
| f2-02 | 2.2 |
| f2-03 | 33.9 |
| f2-04 | 4.8 |
| f2-05 | 12.6 |
| f2-06 | 4.0 |
| f2-07 | 2.9 |
| f2-08 | 11.6 |
| f2-09 | 0.5 |
| f2-10 | 33.5 |
| f3-01 | 2.2 |
| f3-02 | 1.0 |
| f3-03 | 7.9 |
| f3-04 | 7.8 |
| f3-05 | 29.9 |
| f3-06 | 33.4 |
| f3-07 | 1.0 |
| f3-08 | 3.4 |

## 拒绝原因实测

| 模式 | 原因 | 动作数 |
| --- | --- | ---: |
| default | pad_track_clearance：收窄线宽必须为有限正数且小于当前线宽 | 1 |
| default | silk_outside_board：验证闸门失败：目标未消除或间距/连通性安全无法证明 | 1 |
| default | min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |

## 原件 SHA-256 前后

c306 默认模式核对修前、修后原件散列，全部一致。完整运行记录及副本散列见外部证据。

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
