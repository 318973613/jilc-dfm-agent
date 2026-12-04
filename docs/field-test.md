# 真实工程实地测试

测试日期：2026-12-04。样本位于 `/workspace/work/fieldtest/`，8 个公开工程包（2 个 `.epro`、6 个 `.epro2`）及从后者取出的 6 个 `.epru`。本轮只读测试，没有写回工程或提交 git commit。

## 来源与样本身份

来源依据同目录已有 `manifest.json`、`discovery.json` 和 LICENSE 文件；本轮重新计算 SHA-256，与 manifest 的 8 项全部一致。来源链接固定到下载时的提交，不声称核实了上游最新状态。工程和日志未复制入仓库。

01–07：makoshan/OpenEMG，提交 `ac3a4a088102b794021170175038ea88257a282c`，许可证记录为 MIT。08：physicsexpert/Master-chapter-EasyEDA-Professional-Edition-course-open-source-materials，提交 `87f2af3462463ad44c9216ba6538cccf250b5ece`，许可证记录为 GPL-3.0。

| 编号 | 样本（链接为原始来源） | 字节 | SHA-256 |
|---|---|---:|---|
| 01 | [01-OpenEMG_v0.01_DualBoard.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/16ch-afe-hirose-1mm-1nf/OpenEMG_v0.01_DualBoard.epro2) | 2426921 | `70f534e358555f26b07110be8ac9ac76e65fea0904045cffd4dec6faadcf8a24` |
| 02 | [02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/16ch-afe-hirose-1mm-1nf/strap-fpc-a5b1/OpenEMG_v0.01_Strap_FPC_A5B1.epro2) | 765563 | `263231f13544537e6e905ff05356fb50ab27f1f460b7ac878cc129a284f1949b` |
| 03 | [03-AFE-30P.epro](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/16ch-afe-xunpu-2mm-1nf/AFE-30P.epro) | 353347 | `fe9ce78ed84804eb232eaaad5aeb9e3dd8800b829f2ffd17be5834a20a98b511` |
| 04 | [04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/16ch-c08b-round/jlc-eda/C08B-AFE%E9%87%87%E9%9B%86%E6%9D%BF-D20-%E5%8E%9F%E7%90%86%E5%9B%BE%2BPCB%2B3D.epro2) | 1109318 | `ca77e9b10cf20279d4cbccbcb3f2ee01815658824d5fd05911b1e22e2b6a96ae` |
| 05 | [05-ADS1292-2ch-R9-原理图+PCB+3D.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/2ch-ads1292/jlc-eda/ADS1292-2ch-R9-%E5%8E%9F%E7%90%86%E5%9B%BE%2BPCB%2B3D.epro2) | 388744 | `3e48386ecb02029596fda05c1f45cfa3aff2c7150460e341b45544b9bf217270` |
| 06 | [06-F04-八通道软板-原理图+PCB.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/8ch-ads1298/jlc-eda/F04-%E5%85%AB%E9%80%9A%E9%81%93%E8%BD%AF%E6%9D%BF-%E5%8E%9F%E7%90%86%E5%9B%BE%2BPCB.epro2) | 57488 | `d21954abd93716e58a021cf4dbc8a70cf866213a11883faa312abbb1e7570b8d` |
| 07 | [07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2](https://github.com/makoshan/OpenEMG/blob/ac3a4a088102b794021170175038ea88257a282c/hardware/common-mainboard/adapter-p44e-xiao/jlc-eda/P44e-XIAO%E8%BD%AC%E6%8E%A5%E6%9D%BF-0.8mm-PCB%2B3D.epro2) | 51348 | `3fc3054577ad2c3d74b8e2365c636ea7f6f6418e59b74fee5ed0158df1625c80` |
| 08 | [08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro](https://github.com/physicsexpert/Master-chapter-EasyEDA-Professional-Edition-course-open-source-materials/blob/87f2af3462463ad44c9216ba6538cccf250b5ece/%E5%98%89%E7%AB%8B%E5%88%9B%E5%B7%A5%E7%A8%8B/ProPrj_stm32%E7%94%B5%E8%B5%9B%E5%8D%95%E7%89%87%E6%9C%BA%E5%BC%80%E5%8F%91%E6%9D%BF_2025-02-17.epro) | 811448 | `97d5605edb12055476a354a4312c329a89f9bb1115aa0b1863e5a22f37ca4565` |

## 内部结构实查

已实际运行 `unzip -l`：

- 01 `.epro2`：退出 0，7 项，包含 `project2.json`、`OpenEMG-Review.epru`、`IMAGE/*.webp`；共 20,318,683 解压字节。其余 5 个 `.epro2` 同样采用 project2.json + epru。
- 03 `.epro`：退出 0，包含 `project.json`、`PCB/*.epcb`、`FOOTPRINT/*.efoo`、`SYMBOL/*.esym`、BLOB 等。PCB 文件先内嵌多个 DOCTYPE FOOTPRINT，再接 DOCTYPE PCB；08 的封装主要来自独立 FOOTPRINT 目录。它们均为逐行 JSON 数组，可复用 EPRJ2 几何解码。
- `1.epru`：退出 9，提示无 ZIP 中央目录。读取文件头确认是 `{"type":"DOCHEAD",...}||{...}` 文本日志；不能按 ZIP、SQLite 或旧版数组解析。

完整 unzip 输出保存在样本目录的 `structure-epro2.txt`、`structure-epro.txt`、`structure-epru.txt`。V3 指日志协议类型，样本 project2.json 的 editorVersion 包括 3.2.91 和 4.1.93，并非只限编辑器 3.x。

## stats / check 结果

下表保留初次现场跑数；本轮对 04/06 以当前 V3 解析器和规则引擎直接复测并覆盖其结论。退出 0 表示命令执行成功，不能解释为无违规；退出 2 表示格式不支持。04/06 标准规则复测未推断铜厚，FPC 限值对照见下文。

| 编号 | 格式 | stats/check 退出码 | tracks/vias/pads/texts/outline | check 结果 |
|---|---|---|---|---|
| 01 | V3 日志 ZIP | 2/2 | — | 暂不支持 V3，中文转换提示 |
| 02 | V3 日志 ZIP | 2/2 | — | 暂不支持 V3，中文转换提示 |
| 03 | 旧版数组 ZIP | 0/0 | 1371/140/497/8/1 | 356 条 warning |
| 04 | V3 日志 ZIP | 0/0 | 1052/266/535/13/1 | 389 条；含未支持图元警告 |
| 05 | V3 日志 ZIP | 2/2 | — | 暂不支持 V3，中文转换提示 |
| 06 | V3 日志 ZIP | 0/0 | 799/0/85/26/1 | 252 条 `min_clearance`（标准板阈值） |
| 07 | V3 日志 ZIP | 2/2 | — | 暂不支持 V3，中文转换提示 |
| 08 | 旧版数组 ZIP | 0/0 | 1701/504/512/216/1 | 66 条 warning |

03 AFE-30P（PCB1_1）：最小线宽 0.127 mm，最小过孔孔径/直径 0.3/0.4 mm。356 条 warning：`min_clearance=72`、`min_via_hole=140`、`min_via_annular_ring=140`、`min_pth_annular_ring=4`。

08 STM32（PCB1）：最小线宽 0.2032 mm，最小过孔孔径/直径 0.3048/0.6096 mm。66 条 warning：`min_clearance=42`、`min_pth_annular_ring=18`、`silk_pad_overlap=6`。

| 独立日志 | 对应工程 | ZIP 内成员（字节 SHA-256 完全相同） | stats/check |
|---|---|---|---|
| 1.epru | 01 | `OpenEMG-Review.epru` | 2/2，暂不支持 V3，中文转换提示 |
| 2.epru | 02 | `OpenEMG v0.01 - Strap FPC.epru` | 2/2，暂不支持 V3，中文转换提示 |
| 4.epru | 04 | `C08B-AFE-R3.23.epru` | 0/0，389 条；未支持图元见下文 |
| 5.epru | 05 | `ADS1292-2ch-R9.epru` | 2/2，暂不支持 V3，中文转换提示 |
| 6.epru | 06 | `F04-八通道软板.epru` | 0/0，252 条 `min_clearance`（标准板阈值） |
| 7.epru | 07 | `P44e-XIAO转接板.epru` | 2/2，暂不支持 V3，中文转换提示 |

### 04 与 06 专项复测

通过 `parse_all()` 直接解析工程并调用 `check()`：04 的 C08B 板有 1052 条走线、681 个铜多边形、535 个焊盘；默认检查 389 条。06 的 F04 板有 799 条走线、85 个焊盘；默认检查 252 条 `min_clearance`。06 的 252 对违规线全部位于铜层 ID 1（Top Layer），两侧网络均非空且不同，也没有大小写归一后相同的网络对；根因是普通板 0.127 mm 限值套用到 FPC 的真实细间距，不是 3D Shell/非铜层混入或同网识别失败。

前三对示例（坐标、线宽和净距均为 mm）：`track:3/track:126`，Top Layer，E1P/E2P，线宽 0.15/0.15，端点 `(92.7,-97.984512)→(92.4,-97.9391)` 与 `(92.7,-98.236448)→(92.4,-98.196712)`，净距 0.099755；`track:555/track:639`，Top Layer，E6N/E7N，线宽 0.15/0.15，净距 0.107612；`track:498/track:565`，Top Layer，E6P/E7P，线宽 0.15/0.15，净距 0.107128。

[嘉立创柔性板工艺页](https://jlcpcb.com/pcb-fabrication/flexible-pcb)列出的最小线宽/线距为 1/3 oz 的 3/3 mil（页面另列绝对极限 2/2 mil）、0.5 oz 的 3.5/3.5 mil、1 oz 的 4/4 mil，换算分别为 0.0762、0.0889、0.1016 mm。引擎新增 FPC 工艺阈值，需按实际铜厚选择，例如 `python -m dfm_agent check <工程> --process fpc --copper 0.5oz`；工程数据未确认该样本铜厚。FPC 1 oz 检查仍有 100 条低于 0.1016 mm；0.5 oz 的 0.0889 mm 限值下为 0 条。规则来源随违规写入报告。

04 的 cProfile 基线热点是 `_segment_distance`（约 7.59M 次调用）及其 `_point_segment`；板框线段全扫描占主要开销。加入边缘空间候选索引和包围盒剪枝后，直接检查从 36.152 s 降至 3.309 s（10.93×）。优化前后均为 389 条，断言比较了违规规则、对象、测量值、阈值和坐标组成的集合，完全一致。优化后 cProfile 约 8.28 s（含分析器开销）；热点转为 `_inside` 和多边形线段距离。

可复核命令：

```bash
for f in /workspace/work/fieldtest/*.epro*; do
  python -m dfm_agent.cli stats "$f"
  python -m dfm_agent.cli check "$f"
done
for f in /workspace/work/fieldtest/*.epru; do
  python -m dfm_agent.cli stats "$f"
  python -m dfm_agent.cli check "$f"
done
```

本轮 28 条命令的退出码、耗时、计数/违规汇总、错误、文件散列保存在样本目录 `final-results.json`，原始 stdout/stderr 为 `final-<样本stem>-<stats或check>.stdout/.stderr`。旧 `before-results.json` 记录最初 8 个工程全部被误当 SQLite 拒绝；旧 after 文件来自前次中断，本报告采用本轮 final 文件。

## 修复、回归与限制

1. 首先运行归档测试，复现 8 failed / 14 passed：均访问不存在的 `Pad.at`。模型约定位置字段为 `xy`，修正断言后 22 passed，仍严格检查真实毫米坐标、网络、封装隔离和板框。
2. 完成 ZIP 分派与 archive.py，复用 `eprj2.decode_documents`，读取 project.json、独立及内嵌封装、Device→Footprint、PCB 和 POURED 缓存；忽略旧封装中的空数组占位，将 HEAD 归入元数据。保留多板隔离、中文错误与缺失封装拒绝。ZIP 只在内存读取，检查重名成员、解压单成员 128 MiB / 累计 512 MiB 上限。
3. 当前解析器可读取 V3 ZIP 中的 DOCHEAD/|| 日志并提取已支持的 PCB 几何；未支持图元仍以警告列出，不纳入检查，必须结合编辑器 DRC 复核。04 的 `REGION:16` 和 `ELE_PLACEHOLDER:31` 未纳入几何检查。
4. 合成回归覆盖旧版 ZIP 的 4 种后缀与内嵌/独立封装、SQLite magic 优先、Device 回退、POURED 单位、坏 ZIP/编码/元数据、解压上限、缺失封装、V3 已支持记录和多 PCB 分组检查。V3 未支持图元通过警告提示，不当作空板成功。
5. 03 仍有未支持图元 `DIMENSION:3`、`REGION:1`；08 有 `FONT:30`、`REGION:3`，均明确警告未纳入检查。03 有 14 个 POUR、08 有 4 个 POUR；08 有 803 个已解析铜多边形。规则结果只覆盖当前解析几何，未取得编辑器原生 DRC 或图元计数交叉验证。
6. 本轮真实样本重跑未出现需新增修复的崩溃。测试没有把格式拒绝当作空板成功，也没有因 warning 将 check 退出码改为非零。

## 最终验证

本轮 `pytest -q tests/test_rules* tests/test_parser*.py`：**118 passed**。`git diff --check` 通过；未提交 git commit。
