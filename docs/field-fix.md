# 真实工程离线修复报告

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录；`${FIELDTEST_LOG_DIR}` 为本地实测日志输出目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

本版为当前 HEAD `66b4c2a5668644fd8de68e85a574201c40a42ef3` 的实跑。默认报告由 `python scripts/field_fix_report.py ${FIELDTEST_DIR} --jobs 4 -o docs/field-fix.md` 生成；末节来自单独的 `--accept-moves` 对照运行。两次默认统计已逐工程核对一致。运行期间其他批次共享 CPU，耗时包含并行竞争。

本轮以 `66b4c2a` 重跑：`9443434` 为丝印平移加入量化后边距验证及必要的向内余量；`66b4c2a` 在钻孔检查中去重完全相同的物理孔记录，保留真实近孔。试算变化还包含 `fd8d68d` 的 PTH 焊环扩径包络修正；离线降数不代表桌面 DRC 通过。

本次 8 个工程违规总数：修前 1402 → 修后 487。  
成功写回并经副本复检确认消除目标违规的动作共 901 项。  
原文件 SHA-256 不变：8/8，原文件全部不变。  
主要剩余人工类别：`min_clearance`（279 项）、`pad_track_clearance`（71 项）、`min_pth_annular_ring`（34 项）。

运行日期：2026-12-06。样本目录：`${FIELDTEST_DIR}`。

样本来源与许可证记录见 [docs/field-test.md](field-test.md)。样本工程仅原地读取，未再分发；生成的副本存放在仓库外临时目录，运行后已清理。

本报告记录离线解析器与规则引擎结果。离线结果不等同于桌面编辑器 DRC，也不构成制造验收。

## 工程汇总

修复前后以违规条数计，括号内为 below_limit / below_recommended；使用 CLI 默认 auto/standard/1oz/cnc，不限自动试算数量。一个工程内的全部 PCB 合并计数，成功项只计写入副本且复检消除目标违规的动作。
人工项为修复动作中的人工复核、回滚或写回被拒项；原因按原始文本聚合，每工程列前三。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 Top 原因 | 原文件 SHA-256 是否不变 | 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 406（143 / 262） | 48（26 / 21）；副本已复检 | 357 项：`min_silk_height` 114, `min_via_annular_ring` 234, `pad_track_clearance` 9 | 共 49 项；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×12；silk_pad_overlap：无法安全平移文字：板框缺失或包含多轮廓/挖孔，无法证明安全平移 ×8；via_board_edge：过孔到板边距离不足，需人工移动过孔并重新布线 ×4 | 是 | 1139.21s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164（14 / 150） | 57（14 / 43）；副本已复检 | 107 项：`min_via_hole` 107 | 共 57 项；via_board_edge：过孔到板边距离不足，需人工移动过孔并重新布线 ×17；drill_to_board_edge：孔到板边距离不足，需人工移动孔并复核连接与机械安装 ×12；copper_to_board_edge：铜到板边距离不足，需人工调整铜或板框并复核电气连接 ×9 | 是 | 1080.14s |
| `03-AFE-30P.epro` | `.epro` | 145（4 / 141） | 5（4 / 1）；副本已复检 | 140 项：`min_via_annular_ring` 140 | 共 5 项；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×4；silk_outside_board：需人工（旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；translate_silk 需在编辑器人工修改） ×1 | 是 | 356.12s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 340（11 / 329） | 61（0 / 61）；副本已复检 | 279 项：`min_silk_height` 11, `min_silk_width` 3, `min_via_annular_ring` 265 | 共 61 项；keepout_violation：禁布区内存在图元，需人工确认禁布用途并移动或重新布线 ×9；via_hole_spacing：钻孔间距修复需要移动过孔并重新布线 ×5；pad_track_clearance：track:546：同网铺铜连接无法独立证明，需人工复核 ×4 | 是 | 901.24s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7（5 / 2） | 5（5 / 0）；副本已复检 | 2 项：`pad_track_clearance` 2 | 共 5 项；pad_track_clearance：track:117：收窄后线宽 0.0579550333 mm 低于推荐 min_track_width 0.09 mm ×1；pad_track_clearance：track:111：收窄后线宽 0.0579558818 mm 低于推荐 min_track_width 0.09 mm ×1；pad_track_clearance：track:279：收窄后线宽 0.050883824 mm 低于推荐 min_track_width 0.09 mm ×1 | 是 | 40.29s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253（28 / 225） | 225（28 / 197）；副本已复检 | 15 项：`min_clearance` 15 | 共 238 项；min_clearance：收窄线宽必须为有限正数且小于当前线宽 ×13；min_clearance：track:3：收窄后线宽 0.0935093834 mm 低于推荐 min_track_width 0.127 mm；track:126：收窄后线宽 0.0935093834 mm 低于推荐 min_track_width 0.127 mm ×1；min_clearance：track:38：收窄后线宽 0.0934906219 mm 低于推荐 min_track_width 0.127 mm；track:100：收窄后线宽 0.0934906219 mm 低于推荐 min_track_width 0.127 mm ×1 | 是 | 761.44s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4（3 / 1） | 3（3 / 0）；副本已复检 | 1 项：`min_silk_width` 1 | 共 3 项；pad_track_clearance：track:16：收窄后线宽 0.0282196253 mm 低于推荐 min_track_width 0.127 mm ×1；pad_track_clearance：track:22：收窄后线宽 0.0282196253 mm 低于推荐 min_track_width 0.127 mm ×1；min_silk_height：整板复检新增违规，需人工复核：silk_outside_board (text:0) ×1 | 是 | 5.87s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83（10 / 73） | 83（10 / 73）；无安全可写动作，未生成副本 | 0 | 共 83 项；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×18；silk_on_board_edge：丝印靠近板边，需人工确认标识位置和可读性 ×9；silk_outside_board：需人工（旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；translate_silk 需在编辑器人工修改） ×7 | 是 | 284.13s |

本批工程并行数：4；整批墙钟耗时：1191.26s（逐工程耗时包含并行竞争）。

## 分规则档位计数

| 工程 | 规则 ID | 修前 below_limit | 修前 below_recommended | 修后 below_limit | 修后 below_recommended | 自动修复 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_pth_annular_ring` | 8 | 4 | 8 | 4 | 0 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_silk_height` | 116 | 0 | 2 | 0 | 114 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_via_annular_ring` | 0 | 234 | 0 | 0 | 234 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `pad_track_clearance` | 11 | 16 | 8 | 9 | 9 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `silk_on_board_edge` | 0 | 3 | 0 | 3 | 0 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `silk_outside_board` | 0 | 1 | 0 | 1 | 0 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `silk_pad_overlap` | 8 | 0 | 8 | 0 | 0 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `via_board_edge` | 0 | 4 | 0 | 4 | 0 |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `copper_to_board_edge` | 2 | 7 | 2 | 7 | 0 |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `drill_to_board_edge` | 0 | 12 | 0 | 12 | 0 |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `min_via_hole` | 0 | 126 | 0 | 19 | 107 |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `via_board_edge` | 12 | 5 | 12 | 5 | 0 |
| `03-AFE-30P.epro` | `min_pth_annular_ring` | 4 | 0 | 4 | 0 | 0 |
| `03-AFE-30P.epro` | `min_via_annular_ring` | 0 | 140 | 0 | 0 | 140 |
| `03-AFE-30P.epro` | `silk_outside_board` | 0 | 1 | 0 | 1 | 0 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `keepout_violation` | 0 | 9 | 0 | 9 | 0 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `min_silk_height` | 11 | 0 | 0 | 0 | 11 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `min_silk_width` | 0 | 3 | 0 | 0 | 3 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `min_via_annular_ring` | 0 | 266 | 0 | 1 | 265 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `pad_track_clearance` | 0 | 46 | 0 | 46 | 0 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `via_hole_spacing` | 0 | 5 | 0 | 5 | 0 |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `pad_track_clearance` | 5 | 2 | 5 | 0 | 2 |
| `06-F04-八通道软板-原理图+PCB.epro2` | `min_clearance` | 28 | 224 | 28 | 196 | 15 |
| `06-F04-八通道软板-原理图+PCB.epro2` | `silk_on_board_edge` | 0 | 1 | 0 | 1 | 0 |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `min_silk_height` | 1 | 0 | 1 | 0 | 0 |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `min_silk_width` | 0 | 1 | 0 | 0 | 1 |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `pad_track_clearance` | 2 | 0 | 2 | 0 | 0 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `min_clearance` | 0 | 42 | 0 | 42 | 0 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `min_pth_annular_ring` | 4 | 14 | 4 | 14 | 0 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `silk_on_board_edge` | 0 | 9 | 0 | 9 | 0 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `silk_outside_board` | 0 | 8 | 0 | 8 | 0 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `silk_pad_overlap` | 6 | 0 | 6 | 0 | 0 |

## 转人工原因 Top 5

| 原因 | 数量 |
| --- | ---: |
| min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 | 34 |
| via_board_edge：过孔到板边距离不足，需人工移动过孔并重新布线 | 21 |
| silk_on_board_edge：丝印靠近板边，需人工确认标识位置和可读性 | 13 |
| min_clearance：收窄线宽必须为有限正数且小于当前线宽 | 13 |
| drill_to_board_edge：孔到板边距离不足，需人工移动孔并复核连接与机械安装 | 12 |

## 原工程完整性与运行错误

- `01-OpenEMG_v0.01_DualBoard.epro2`：运行前 SHA-256 `70f534e358555f26b07110be8ac9ac76e65fea0904045cffd4dec6faadcf8a24`，运行后 `70f534e358555f26b07110be8ac9ac76e65fea0904045cffd4dec6faadcf8a24`；前后一致：一致。
- `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2`：运行前 SHA-256 `263231f13544537e6e905ff05356fb50ab27f1f460b7ac878cc129a284f1949b`，运行后 `263231f13544537e6e905ff05356fb50ab27f1f460b7ac878cc129a284f1949b`；前后一致：一致。
- `03-AFE-30P.epro`：运行前 SHA-256 `fe9ce78ed84804eb232eaaad5aeb9e3dd8800b829f2ffd17be5834a20a98b511`，运行后 `fe9ce78ed84804eb232eaaad5aeb9e3dd8800b829f2ffd17be5834a20a98b511`；前后一致：一致。
- `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2`：运行前 SHA-256 `ca77e9b10cf20279d4cbccbcb3f2ee01815658824d5fd05911b1e22e2b6a96ae`，运行后 `ca77e9b10cf20279d4cbccbcb3f2ee01815658824d5fd05911b1e22e2b6a96ae`；前后一致：一致。
- `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2`：运行前 SHA-256 `3e48386ecb02029596fda05c1f45cfa3aff2c7150460e341b45544b9bf217270`，运行后 `3e48386ecb02029596fda05c1f45cfa3aff2c7150460e341b45544b9bf217270`；前后一致：一致。
- `06-F04-八通道软板-原理图+PCB.epro2`：运行前 SHA-256 `d21954abd93716e58a021cf4dbc8a70cf866213a11883faa312abbb1e7570b8d`，运行后 `d21954abd93716e58a021cf4dbc8a70cf866213a11883faa312abbb1e7570b8d`；前后一致：一致。
- `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2`：运行前 SHA-256 `3fc3054577ad2c3d74b8e2365c636ea7f6f6418e59b74fee5ed0158df1625c80`，运行后 `3fc3054577ad2c3d74b8e2365c636ea7f6f6418e59b74fee5ed0158df1625c80`；前后一致：一致。
- `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro`：运行前 SHA-256 `97d5605edb12055476a354a4312c329a89f9bb1115aa0b1863e5a22f37ca4565`，运行后 `97d5605edb12055476a354a4312c329a89f9bb1115aa0b1863e5a22f37ca4565`；前后一致：一致。

`.eprj2`、`.epro2` 与旧版 `.epro` 均执行真实副本写回与离线复检；无安全可写动作且写回器未生成副本时，修后计数沿用原工程检查结果，不代表副本复检。

复现本批实地运行：

```bash
python scripts/field_fix_report.py ${FIELDTEST_DIR} --jobs 4 --output docs/field-fix.md
```

## 人工确认位移（非默认）

确认位移后违规总数：484；被闸门拒绝的位移数：0。
两种模式分别从原工程执行 fix --apply；本节额外启用 --accept-moves，仍执行连通性、板框、新增违规与写回闸门，并以副本复检计数。未生成副本且写回器确认无可写动作时沿用修前计数。
拒绝数按 CLI 实际尝试的已计算板边位移建议逐动作统计（同一目标不同规则分别计数），包含验证回滚与写回拒绝；无法计算或 CLI 不支持执行的建议不计入拒绝数。

| 工程 | 默认后违规 | 确认位移后违规 | 被拒位移数 | 拒绝原因分布（全部） | 状态 |
| --- | ---: | ---: | ---: | --- | --- |
| `01-OpenEMG_v0.01_DualBoard.epro2` | 48 | 48 | 0 | 无 | 完成；副本已复检 |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | 57 | 57 | 0 | 无 | 完成；副本已复检 |
| `03-AFE-30P.epro` | 5 | 5 | 0 | 无 | 完成；副本已复检 |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | 61 | 58 | 0 | 无 | 完成；副本已复检 |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | 5 | 5 | 0 | 无 | 完成；副本已复检 |
| `06-F04-八通道软板-原理图+PCB.epro2` | 225 | 225 | 0 | 无 | 完成；副本已复检 |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | 3 | 3 | 0 | 无 | 完成；副本已复检 |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | 83 | 83 | 0 | 无 | 完成；无安全可写动作，未生成副本 |

### 位移拒绝原因总分布

| 原因 | 数量 |
| --- | ---: |
| 无 | 0 |


复现命令：

```bash
python scripts/field_fix_report.py ${FIELDTEST_DIR} --jobs 4 --accept-moves -o ${FIELDTEST_LOG_DIR}/field-fix-moves.md
```
