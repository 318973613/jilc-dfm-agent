# 第三轮公开工程实测

实测日期：2026-12-06（UTC）。本页整理自仓库外的原始报告（本地实测记录，未随仓库发布）与来源清单 SOURCES.md（本地实测记录，未随仓库发布）；报告记录的代码 HEAD 为 `b7f9b5afb2b96461eef45bcb46d72ef110621dd5`。8 个工程来自不同的公开 GitHub 仓库，与前两轮来源不重复。本次仅同步文档，未重跑检查、试算、测试、try 或 CI。

下载工程、许可证原文、日志与中间结果均留在 本地实测目录，不复制到本仓库。公开可下载不等于具有开源、商用或再分发许可；下表按来源清单保留许可差异及冲突。

## 固定来源与许可证

工程链接均固定到原始报告采用的 commit，许可证及 README 链接使用同一 commit。

| ID | 工程与输入来源 | 许可证与声明依据 |
| --- | --- | --- |
| 01 | [bartei/drdro-powercom：四层 Raspberry Pi 电源 HAT / RS-485](https://github.com/bartei/drdro-powercom/blob/a626332f47c26c204540ea5e357034641d7a4439/power-hat-project.epro2) | [GPL-3.0](https://github.com/bartei/drdro-powercom/blob/a626332f47c26c204540ea5e357034641d7a4439/LICENSE)，GitHub 元数据与 LICENSE 一致。 |
| 02 | [gridinwork/Power-Module-PDB-Current-Sensor：无人机电源分配与电流检测](https://github.com/gridinwork/Power-Module-PDB-Current-Sensor/blob/9663f2dfca30d00f807c8939e32a82a29913f054/hardware/EasyEDA/Quad_03_PWR.epro2) | [CERN-OHL-P-2.0](https://github.com/gridinwork/Power-Module-PDB-Current-Sensor/blob/9663f2dfca30d00f807c8939e32a82a29913f054/LICENSE)；工程 README 声明 2 oz 铜厚，补充实测见下文。 |
| 03 | [TexhFexLabs/HydroNodeStation：四层 LoRaWAN 环境监测节点](https://github.com/TexhFexLabs/HydroNodeStation/blob/d3f9589cd2255474df4e16c7768e386ee143537b/hardware/pcb-1.1/HydroNodeStation.epro2) | [CERN-OHL-S-2.0](https://github.com/TexhFexLabs/HydroNodeStation/blob/d3f9589cd2255474df4e16c7768e386ee143537b/LICENSE)。 |
| 04 | [rosaliehhh666-del/OpenPowerLab：模块化电源与多路测量，多 PCB](https://github.com/rosaliehhh666-del/OpenPowerLab/blob/abb8b477d712daea76426db4386bbb1b591e2c2e/hardware/power-board/source/POWER.epro2) | [GPL-3.0](https://github.com/rosaliehhh666-del/OpenPowerLab/blob/abb8b477d712daea76426db4386bbb1b591e2c2e/LICENSE)，仓库 LICENSE 声明，工程公开于 source/。 |
| 05 | [GYD-418/esp32-p4c5-core-module：ESP32-P4 核心板](https://github.com/GYD-418/esp32-p4c5-core-module/blob/857156577673bb0a559a9d18d1443477339e1cf6/ESP32-P4C5-%E6%A0%B8%E5%BF%83%E6%9D%BF-%E6%B5%8B%E8%AF%95%E7%89%88%E6%9C%AC%EF%BC%88%E5%98%89%E7%AB%8B%E5%88%9BEDA%E4%B8%93%E4%B8%9A%E7%89%88%EF%BC%89.epro2) | **许可声明冲突**：GitHub 元数据为 Other/NOASSERTION；[LICENSE](https://github.com/GYD-418/esp32-p4c5-core-module/blob/857156577673bb0a559a9d18d1443477339e1cf6/LICENSE) 保留所有权、未授予许可，[README](https://github.com/GYD-418/esp32-p4c5-core-module/blob/857156577673bb0a559a9d18d1443477339e1cf6/README.md) 另称 MIT。仅作为公开工程列入，不能确认有可用开源许可。 |
| 06 | [AugetyYoYo/YoYo-Environmental-Monitor：75×75 mm 四层传感器板](https://github.com/AugetyYoYo/YoYo-Environmental-Monitor/blob/1b460711dd0a3b8afb7f738ddc162ce08abb9b60/hardware/YoYo_%E7%8E%AF%E5%A2%83%E7%AE%80%E8%A6%81%E7%B4%A0%E8%B4%A8%E7%9B%91%E6%B5%8B%E4%BB%AA.epro2) | GitHub 元数据为 NOASSERTION；[LICENSE](https://github.com/AugetyYoYo/YoYo-Environmental-Monitor/blob/1b460711dd0a3b8afb7f738ddc162ce08abb9b60/LICENSE) 区分硬件 CERN-OHL-S-2.0 与软件 MIT，本次 hardware/ 输入适用硬件声明。 |
| 07 | [nit5607/pcb-gifts：异形图像丝印书签](https://github.com/nit5607/pcb-gifts/blob/b910b65af4a0ad30a8de1bdac7444f52db5f37c8/designs/han-sooyoung/01_%E9%BB%91%E9%87%91%E6%B2%89%E9%87%91%E9%95%82%E7%A9%BA%E7%89%88_0.8mm/source/ORV_HanSooyoung_Bookmark_BlackENIG_0.8mm.epro2) | 无标准 LICENSE；[README 使用声明](https://github.com/nit5607/pcb-gifts/blob/b910b65af4a0ad30a8de1bdac7444f52db5f37c8/README.md) 限个人学习、非盈利同好交流，不属于标准开源许可。 |
| 08 | [MX-Liu/Bio-impedance-sensing-board：可穿戴生物阻抗感测板](https://github.com/MX-Liu/Bio-impedance-sensing-board/blob/071a21004f3a5a6a8ea20894e58359aaea0fe9eb/Bio-impedance-PCB-project.epro) | 无仓库开源许可证；[README](https://github.com/MX-Liu/Bio-impedance-sensing-board/blob/071a21004f3a5a6a8ea20894e58359aaea0fe9eb/README.md) 提供工程下载、编辑，未授予再分发或商用许可。 |

## 实测口径与逐工程结果

原始报告对每个工程执行以下只读检查和内存试算，默认 auto profile、cnc、standard、1oz，不启用可选 heuristics：

```sh
python -m dfm_agent check <工程文件> --format json
python -m dfm_agent fix <工程文件> --dry-run --format json
```

每条命令硬限时 300 秒，超时会杀掉整个进程组。耗时为 wall clock 秒，包含 CLI 启动、解析和 JSON 序列化；check 违规按工程累加全部 PCB。表中“试算前→剩余”为报告中的核验结果，不表示已写回副本或已通过桌面 DRC。

| ID | 工程 | 板数 / 层数 | check 违规 | 试算前→剩余 | check 秒 | fix --dry-run 秒 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | bartei/drdro-powercom | 1 / 4 | 5 | 5→0 | 0.522 | 1.239 |
| 02 | gridinwork/Power-Module-PDB-Current-Sensor | 1 / 2 | 4 | 4→3 | 0.574 | 2.477 |
| 03 | TexhFexLabs/HydroNodeStation | 1 / 4 | 47 | 47→4 | 0.976 | 13.658 |
| 04 | rosaliehhh666-del/OpenPowerLab | 2 / 2、4 | 151 | 151→148 | 0.975 | 5.352 |
| 05 | GYD-418/esp32-p4c5-core-module | 1 / 4 | 828 | 828→354 | 1.559 | 74.940 |
| 06 | AugetyYoYo/YoYo-Environmental-Monitor | 1 / 4 | 202 | 202→63 | 1.373 | 25.226 |
| 07 | nit5607/pcb-gifts | 1 / 2 | 0 | 0→0 | 0.429 | 0.467 |
| 08 | MX-Liu/Bio-impedance-sensing-board | 1 / 4 | 15 | 15→15 | 5.246 | 11.677 |

**本轮正式输入 0 崩溃、0 超时。** 所有 check 与 fix --dry-run 均返回 exit 0，未发生解析失败或异常栈。未支持图元的 stderr 警告不属于进程异常，但表示检查覆盖有遗漏；尤其 07 的 0 违规不能当作完整通过。原始命令、退出码、stdout/stderr 位于日志目录（本地实测记录，未随仓库发布），逐板几何盘点位于元信息目录（本地实测记录，未随仓库发布）。

02 的统一基线仍为 1oz。报告另按工程声明的 2 oz 铜厚补测：check **54 条**（`min_track_width` 50、`silk_pad_overlap` 4），耗时 **0.270 秒**；fix --dry-run **54→3**，耗时 **1.823 秒**。两组工艺口径分别保留，不混用。

逐工程的主要观察均来自原始报告：

- **01**：3 条 `silk_outside_board`、2 条 `silk_pad_overlap`；文字近似包络可能误报，试算降至 0 不代表字形边界已验证。
- **02**：默认基线为 4 条 `silk_pad_overlap`，试算后仍有 3 条；实际铜厚改变线宽检查结果，须按订单工艺选择参数。
- **03**：20 条 `min_silk_width`、12 条 `min_silk_height`、11 条 `silk_pad_overlap`、4 条 `silk_outside_board`；尺寸字段抽样疑似误报风险低，但未做编辑器 DRC 对照。
- **04**：主要为 78 条 `min_pth_annular_ring`、64 条 `pth_hole_spacing`；报告对孔间距保留圆孔近似和槽孔待核提示，不能直接认定为误报。
- **05**：主要为 219 条 `min_via_annular_ring`、137 条 `min_track_width`；抽样几何未提供足以判为误报的证据，仍属离线筛查。
- **06**：124 条 `min_silk_height`，另有焊盘到走线间距、线距、插件孔焊环和禁止区域等；试算仍剩 63 条。
- **07**：71 个 `V3_UNSUPPORTED_IMAGE` 未进入几何筛查，解析出的走线、焊盘、过孔、文字均为 0；图像丝印到板边及焊盘/开窗的关系未获检查。
- **08**：14 条 `min_pth_annular_ring`、1 条 `silk_pad_overlap`，试算仍剩 15 条；文字重叠抽样需用编辑器复核。

## 发现的问题及后续处理

以下区分报告当时的观察与后续实现状态。上表保留原始实测数值；本次未复跑，不提供改进后的实板计数或耗时。

### 覆盖完整性：字段与 --strict-coverage 已实现

报告发现 07 的图像丝印未建模，仅有 stderr 警告，JSON 当时仍返回空违规列表，消费方可能误读为完整通过。后续已新增结构化 `coverage: {complete, unsupported, affected_rules}`：按类型记录未覆盖数量及可能受影响的规则，多 PCB 同时提供逐板状态与顶层汇总。

`check --strict-coverage` 已实现：覆盖不完整时返回退出码 1，并保留结果输出；默认退出行为保持兼容。详见[检查覆盖完整性说明](report.md#检查覆盖完整性)。该处理使遗漏可见、可设门禁，并未实现 IMAGE 几何检查；`complete=true` 也不保证几何精度或可制造性。

### 槽孔：胶囊模型已实现

报告在 04 的孔间距抽样中发现 `circular drill model; slot geometry unavailable` 提示。原始解析结果未保留完整槽孔轮廓，无法据此确认实际槽形或断定误报。

后续已实现槽孔胶囊模型（线段加半径）：在槽宽、槽高与方向可用时计算槽孔与圆孔、槽孔与槽孔的孔壁间距，以及槽孔到板边距离，并输出槽孔几何证据，见[钻孔检查实现](../dfm_agent/rules/drill.py)。缺失或不支持的孔形仍回退圆孔模型，不能把这一实现理解为任意孔形均精确支持；本页未据此改写 04 的历史计数。

### 文字包络近似：仍为已知限制

报告在 01 的文字重叠抽样中记录 **0.1289 mm**（阈值 **0.15 mm**），并观察到试算规划文字移动。此类重叠、出板结论依赖近似外框，缺少完整字形、对齐与旋转信息，只能标为疑似误报、需编辑器复核，不能视为已确认的检查错误。

保留此限制的原因是：**精确文字包络需要客户端字体度量数据，该数据不纳入仓库**，现有笔画宽、字号和锚点不足以还原真实字形边界。依据见原始报告的文字问题记录（本地实测记录，未随仓库发布）、[解析字段说明](parser.md)与[渲染边界说明](render.md)；`Text.width` 是笔画宽，不是整串文字宽度。因此试算移动通过离线安全闸门也仅表示满足当前近似规则，仍须在编辑器中核对字形与原生 DRC。

本轮为公开工程离线检查与只读试算记录，不构成全板准确率、误报率、制造良率或桌面 DRC 验收证据。
