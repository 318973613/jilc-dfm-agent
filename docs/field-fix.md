# 真实工程离线修复报告

本次 8 个工程违规总数：修前 1398 → 修后 521。  
成功写回并经副本复检确认消除目标违规的动作共 877 项。  
原文件 SHA-256 不变：8/8，原文件全部不变。  
主要剩余人工类别：`min_clearance`（294 项）、`pad_track_clearance`（82 项）、`min_pth_annular_ring`（34 项）。

运行日期：2026-12-05。样本目录：`/workspace/work/fieldtest`。

样本来源与许可证记录见 [docs/field-test.md](field-test.md)。样本工程仅原地读取，未再分发；生成的副本存放在仓库外临时目录，运行后已清理。

本报告记录离线解析器与规则引擎结果。离线结果不等同于桌面编辑器 DRC，也不构成制造验收。

## 工程汇总

修复前后以违规条数计，括号内为 below_limit / below_recommended；使用 CLI 默认 auto/standard/1oz/cnc，不限自动试算数量。一个工程内的全部 PCB 合并计数，成功项只计写入副本且复检消除目标违规的动作。
人工项为修复动作中的人工复核、回滚或写回被拒项；原因按原始文本聚合，每工程列前三。

| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 Top 原因 | 原文件 SHA-256 是否不变 | 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `.epro2` | 402（143 / 259） | 52（27 / 25）；副本已复检 | 350 项：`min_silk_height` 116, `min_via_annular_ring` 234 | 共 52 项；pad_track_clearance：焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络 ×27；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×12；silk_pad_overlap：丝印与焊盘重叠，需人工移动标识并确认可读性 ×8 | 是 | 427.12s |
| `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2` | `.epro2` | 164（14 / 150） | 57（14 / 43）；副本已复检 | 107 项：`min_via_hole` 107 | 共 57 项；via_board_edge：过孔到板边距离不足，需人工移动过孔并重新布线 ×17；drill_to_board_edge：孔到板边距离不足，需人工移动孔并复核连接与机械安装 ×12；copper_to_board_edge：铜到板边距离不足，需人工调整铜或板框并复核电气连接 ×9 | 是 | 319.30s |
| `03-AFE-30P.epro` | `.epro` | 145（4 / 141） | 5（4 / 1）；副本已复检 | 140 项：`min_via_annular_ring` 140 | 共 5 项；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×4；silk_outside_board：需人工（旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；translate_silk 需在编辑器人工修改） ×1 | 是 | 133.88s |
| `04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2` | `.epro2` | 340（11 / 329） | 61（0 / 61）；副本已复检 | 279 项：`min_silk_height` 11, `min_silk_width` 3, `min_via_annular_ring` 265 | 共 61 项；pad_track_clearance：焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络 ×46；keepout_violation：禁布区内存在图元，需人工确认禁布用途并移动或重新布线 ×9；via_hole_spacing：钻孔间距修复需要移动过孔并重新布线 ×5 | 是 | 422.17s |
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `.epro2` | 7（5 / 2） | 7（5 / 2）；副本已复检 | 0 | 共 7 项；pad_track_clearance：焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络 ×7 | 是 | 5.65s |
| `06-F04-八通道软板-原理图+PCB.epro2` | `.epro2` | 253（28 / 225） | 253（28 / 225）；副本已复检 | 0 | 共 253 项；min_clearance：走线间距修复需要重新布线，不做自动修改 ×252；silk_on_board_edge：丝印靠近板边，需人工确认标识位置和可读性 ×1 | 是 | 34.46s |
| `07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` | `.epro2` | 4（3 / 1） | 3（3 / 0）；副本已复检 | 1 项：`min_silk_width` 1 | 共 3 项；pad_track_clearance：焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络 ×2；min_silk_height：整板复检新增违规，需人工复核：silk_outside_board (text:0) ×1 | 是 | 2.09s |
| `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro` | `.epro` | 83（10 / 73） | 83（10 / 73）；无安全可写动作，未生成副本 | 0 | 共 83 项；min_clearance：走线间距修复需要重新布线，不做自动修改 ×42；min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 ×18；silk_on_board_edge：丝印靠近板边，需人工确认标识位置和可读性 ×9 | 是 | 161.04s |

本批工程并行数：4；整批墙钟耗时：427.12s（逐工程耗时包含并行竞争）。

## 分规则档位计数

| 工程 | 规则 ID | 修前 below_limit | 修前 below_recommended | 修后 below_limit | 修后 below_recommended | 自动修复 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_pth_annular_ring` | 8 | 4 | 8 | 4 | 0 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_silk_height` | 116 | 0 | 0 | 0 | 116 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `min_via_annular_ring` | 0 | 234 | 0 | 0 | 234 |
| `01-OpenEMG_v0.01_DualBoard.epro2` | `pad_track_clearance` | 11 | 16 | 11 | 16 | 0 |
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
| `05-ADS1292-2ch-R9-原理图+PCB+3D.epro2` | `pad_track_clearance` | 5 | 2 | 5 | 2 | 0 |
| `06-F04-八通道软板-原理图+PCB.epro2` | `min_clearance` | 28 | 224 | 28 | 224 | 0 |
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
| min_clearance：走线间距修复需要重新布线，不做自动修改 | 294 |
| pad_track_clearance：焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络 | 82 |
| min_pth_annular_ring：建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核 | 34 |
| via_board_edge：过孔到板边距离不足，需人工移动过孔并重新布线 | 21 |
| silk_pad_overlap：丝印与焊盘重叠，需人工移动标识并确认可读性 | 14 |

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
python scripts/field_fix_report.py /workspace/work/fieldtest --jobs 4 --output docs/field-fix.md
```
