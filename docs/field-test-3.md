# 第三轮公开工程实测

历史实测日期：2026-12-06（UTC）。引用 codex257 修复后实测（实现已提交为 `60a77db`）：对 8 个原始公开工程重跑默认 check 与 fix --dry-run。来源沿用本地 SOURCES.md 与 manifest.json，8 个工程来自不同的公开 GitHub 仓库，与前两轮来源不重复。历史报告代码为 `b7f9b5a`，后文分别标注历史与当前结果。

下载工程、许可证原文、日志与中间结果均留在本地实测目录，不复制到本仓库。公开可下载不等于具有开源、商用或再分发许可；下表按来源清单保留许可差异及冲突。

## HEAD 默认真实写回（codex289 全轮重跑）

2026-12-07，codex289 在 HEAD `859c1c9` 从全部原始工程执行默认 `check → fix --apply -o 副本 → 独立 check`，三轮全部重跑。默认 auto profile、standard / 1oz / cnc，不开启 accept-moves 或其它可选规则。25 工程 / 31 PCB 的 75 条命令全部 exit 0、无超时，原件 SHA-256 25/25 不变。原始 before.stdout、fix.stdout、after.stdout 与耗时 run.json 保存在外部 c289 证据目录，未随仓库发布。

修前、修后与动作数全部从 c289 fix.stdout 逐板累加：修前取 `verification.violations_before`，修后取 `verification.violations_after` 并核对 `remaining_violations` 长度、before.stdout 与副本 after.stdout 独立 check。应用数统计最终 `verification.actions` 的 `status=applied`；写回数排除 `writeback.manual_actions` 且要求有输出。拒绝数统计非 applied 的可执行动作（`action != manual_review`）及 writer 拒绝的 applied 动作，同一动作不重复计数，纯人工建议不计。新增/升级按规则、对象身份和档位比较，全部为 0。动作数不从违规差值推算；fix 秒与流程秒（含前后 check）均取 run.json。

`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。

| ID | PCB 数 | 修前 | 修后（落盘口径） | 新增/升级 | 应用 | 写回 | 拒绝 | dry-run 剩余 | 写回/复检状态 | fix 秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 01 | 1 | 5 | 0 | 0 | 5 | 5 | 0 | — | 副本已复检 | 1.972 |
| 02 | 1 | 4 | 3 | 0 | 1 | 1 | 0 | — | 副本已复检 | 2.070 |
| 03 | 1 | 47 | 4 | 0 | 43 | 43 | 3 | — | 副本已复检 | 11.438 |
| 04 | 2 | 151 | 147 | 0 | 4 | 4 | 0 | — | 副本已复检 | 5.476 |
| 05 | 1 | 828 | 390 | 0 | 442 | 438 | 56 | — | 副本已复检 | 159.844 |
| 06 | 1 | 198 | 58 | 0 | 139 | 139 | 2 | — | 副本已复检 | 69.736 |
| 07 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | — | 副本已复检 | 1.019 |
| 08 | 1 | 15 | 14 | 0 | 1 | 1 | 0 | — | 副本已复检 | 18.464 |

合计 **8 工程 / 9 PCB，1248→616**，新增/升级 **0**；应用 **635 项**，真实写回 **631 项**。相对历史落盘 1252→620，减少的 4 条来自 f3-06 的 POURED 尺度误报修正；与历史 dry-run 的 616 数字相同，但本次为真实落盘独立 check，不能解释为共享封装写回解锁。

### f3-05：共享封装焊盘保留拒绝

本轮仍为 **828→390**，应用 442 项、写回 438 项、拒绝 56 项，其中 `writeback.manual_actions` 保留 `pad:332/333/360/363` 四项共享封装 PAD 拒绝。其余为扩径铜间距拒绝 8、丝印无安全位置 44；planner 的 applied 不代表实际写入。codex265 已确认每个源 PAD 被 4 个组件实例共享，而尺寸计划仅涉及其中 1 个实例，仍未证明联动修改安全。

codex268 对历史副本的 390 条，以 **80 张半孔卡覆盖 160 条**（80 焊环 + 80 孔边）；本次未重跑处置卡，卡数不是消除违规。`guide <副本> --as-is --writer-audit <fix.json>` 可保留写回拒绝归因，详见[联合处置卡](guide.md#孔焊环联合处置卡)。

### 原件 SHA-256 前后

| ID | 修前 SHA-256 | 修后 SHA-256 |
| --- | --- | --- |
| 01 | `7908c7609ad93ae7b1f9a018f1aa356246867174b2e9100c33e9b0329e9ad386` | `7908c7609ad93ae7b1f9a018f1aa356246867174b2e9100c33e9b0329e9ad386` |
| 02 | `a18cda30f6492da372b5425c8aa5b73134f9818305be92655f412191e26c7045` | `a18cda30f6492da372b5425c8aa5b73134f9818305be92655f412191e26c7045` |
| 03 | `90a251665f759754761d04bb81513102cdeb3e1d0f99fd0b62b005576cfeb9a2` | `90a251665f759754761d04bb81513102cdeb3e1d0f99fd0b62b005576cfeb9a2` |
| 04 | `7262a765a11c28cb0ee1b1cc50957f73c4ee90343396721d97a847e6a1f1fa23` | `7262a765a11c28cb0ee1b1cc50957f73c4ee90343396721d97a847e6a1f1fa23` |
| 05 | `712b749e342aaf5bf60197a6723826be4a12e14421e8f10fca2303dee2eaac23` | `712b749e342aaf5bf60197a6723826be4a12e14421e8f10fca2303dee2eaac23` |
| 06 | `a70d3ff505a4ec3b6f48ed9b6f0f0340f9a03c419c27239acc6ca165763e92c6` | `a70d3ff505a4ec3b6f48ed9b6f0f0340f9a03c419c27239acc6ca165763e92c6` |
| 07 | `30523a3779d16647d7fcc7beb50b267fee223905a4384434b564dbd8cc214445` | `30523a3779d16647d7fcc7beb50b267fee223905a4384434b564dbd8cc214445` |
| 08 | `d44885ccfc81274e169ec67646eaf15408798593d33ed0fc40516c2c7d842c23` | `d44885ccfc81274e169ec67646eaf15408798593d33ed0fc40516c2c7d842c23` |

所有源文件/目录散列前后一致；目录散列按排序后的相对文件名、零分隔与内容聚合。输出散列与命令逐条退出码见外部证据。文字尺寸为近似包络，离线新增为零不代表原生 DRC 通过。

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

## 历史默认试算（codex257 修复后实测）

采用默认 auto profile、standard / 1oz / cnc，不开启 accept-moves、网络归一化或半孔选项。每条命令 timeout 600 秒，第二、三轮共用最多 3 并发。多 PCB 全部累加；剩余取 `verification.remaining_violations`，核对 `violations_after`。本节为内存试算，未写回工程；所有输入运行前后 SHA-256 一致。原始命令、stdout/stderr、退出码和耗时保存在外部 c257 证据目录。

| ID | PCB 数 | check 总数 | 试算剩余 | 新增/升级 | check 秒 | fix 秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 1 | 5 | 0 | 0 | 0.636 | 1.527 |
| 02 | 1 | 4 | 3 | 0 | 0.583 | 2.645 |
| 03 | 1 | 47 | 4 | 0 | 1.033 | 16.277 |
| 04 | 2 | 151 | 147 | 0 | 1.092 | 6.238 |
| 05 | 1 | 828 | 386 | 0 | 1.646 | 156.455 |
| 06 | 1 | 202 | 62 | 0 | 1.276 | 27.962 |
| 07 | 1 | 0 | 0 | 0 | 0.584 | 0.732 |
| 08 | 1 | 15 | 14 | 0 | 3.794 | 16.392 |

合计 **8 工程 / 9 PCB，1252→616**，新增/升级 **0**。16 条命令全部 exit 0，0 崩溃、0 超时。07 仍有 71 个 IMAGE 覆盖诊断，0 条违规不能解释为完整通过。

历史 codex257 的 03 / 05 / 06 / 08 试算剩余分别为 **4 / 386 / 62 / 14**。`60a77db` 已修复缓存重规划入口遗漏 `rule_id` 的 bug；本节引用 codex257 修复后实测，日志中的基线 HEAD `07b355b` 为当时未提交修复的基线。该历史试算未验证当时的写回数；当前真实写回数见页首 c289 表，不从差值推算动作数。

相对 codex252 历史剩余 615，本次为 **615+3−1−1=616**：05 剩余 383→386，多出的 text:16/pad:202、text:38/pad:247、text:62/pad:295 三条 `silk_pad_overlap` 在 2 mm 内找不到通过全部安全门的位置；历史位移重放到当前包络均与同层图片 `1bea448ab169e5fc` 相交。04 第二板 84→83、08 15→14 各消除一条。历史 ≤615 目标未达到；这三条为历史结果的剩余差异，本次相对输入新增/升级仍为 0，未放宽图片安全门。

codex253 已有 04 两板真实副本 **151→147（64+83）、新增 0**，其中第二板 `text:97/BUCK` 靠边平移 `(0,+0.1270)` mm 后目标消失，本轮试算同为 147。图片包络已作为同层文字移动障碍，未知图片仍全板拒绝移动；`V3_UNSUPPORTED_IMAGE` 与 coverage 缺口继续保留，不宣称图片自身 DFM 已覆盖。

## 历史实测口径与逐工程结果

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

以下区分报告当时的观察与后续实现状态。历史表保留原始实测数值及耗时；当前 HEAD 的全量复跑见页首。下列 05 / 06 更新采用指定 summary 的真实补测；其余工程历史观察保留，当前默认全量复跑见页首。

### 覆盖完整性：字段与 --strict-coverage 已实现

报告发现 07 的图像丝印未建模，仅有 stderr 警告，JSON 当时仍返回空违规列表，消费方可能误读为完整通过。后续已新增结构化 `coverage: {complete, unsupported, affected_rules}`：按类型记录未覆盖数量及可能受影响的规则，多 PCB 同时提供逐板状态与顶层汇总。

`check --strict-coverage` 已实现：覆盖不完整时返回退出码 1，并保留结果输出；默认退出行为保持兼容。详见[检查覆盖完整性说明](report.md#检查覆盖完整性)。该处理使遗漏可见、可设门禁，图片自身 DFM 检查仍未实现，当前已知包络仅参与文字移动避障；`complete=true` 也不保证几何精度或可制造性。

### 槽孔：胶囊模型已实现

报告在 04 的孔间距抽样中发现 `circular drill model; slot geometry unavailable` 提示。原始解析结果未保留完整槽孔轮廓，无法据此确认实际槽形或断定误报。

后续已实现槽孔胶囊模型（线段加半径）：在槽宽、槽高与方向可用时计算槽孔与圆孔、槽孔与槽孔的孔壁间距，以及槽孔到板边距离，并输出槽孔几何证据，见[钻孔检查实现](../dfm_agent/rules/drill.py)。缺失或不支持的孔形仍回退圆孔模型，不能把这一实现理解为任意孔形均精确支持；本页未据此改写 04 的历史计数。

### 文字包络近似：仍为已知限制

报告在 01 的文字重叠抽样中记录 **0.1289 mm**（阈值 **0.15 mm**），并观察到试算规划文字移动。此类重叠、出板结论依赖近似外框，缺少完整字形、对齐与旋转信息，只能标为疑似误报、需编辑器复核，不能视为已确认的检查错误。

保留此限制的原因是：**精确文字包络需要客户端字体度量数据，该数据不纳入仓库**，现有笔画宽、字号和锚点不足以还原真实字形边界。依据见原始报告的文字问题记录（本地实测记录，未随仓库发布）、[解析字段说明](parser.md)与[渲染边界说明](render.md)；`Text.width` 是笔画宽，不是整串文字宽度。因此试算移动通过离线安全闸门也仅表示满足当前近似规则，仍须在编辑器中核对字形与原生 DRC。

本节历史记录为公开工程离线检查与只读试算，不构成全板准确率、误报率、制造良率或桌面 DRC 验收证据。

## 05 半孔四种情况（codex246/247）

05 的 80 个镀铜槽孔是几何候选。默认 CNC 只增加 hint、不改普通违规计数；开启 `--process-option castellated` 后，仅 60 个中心在板内/板边且满足最小孔径的候选可替代普通孔边及焊环项，另 20 个板外中心候选保留普通检查并人工复核。

```sh
python -m dfm_agent check "$P05" --edge cnc
python -m dfm_agent check "$P05" --edge cnc --process-option castellated
python -m dfm_agent check "$P05" --edge vcut
python -m dfm_agent check "$P05" --edge vcut --process-option castellated
```

`P05` 指向本页来源表的 05 原工程。

| 项目 | CNC 默认 | CNC 开启半孔 | V割默认 | V割开启半孔 |
| --- | ---: | ---: | ---: | ---: |
| `drill_to_board_edge` | 80 | 20 | 80 | 80 |
| `min_pth_annular_ring` | 80 | 20 | 80 | 80 |
| `castellated_hole_review` | 0 | 80 | 0 | 80 |
| `castellated_requires_cnc`（error） | 0 | 0 | 80 | 80 |
| 其余 7 个原规则类别合计 | 668 | 668 | 668 | 668 |
| **合计** | **828** | **788** | **908** | **988** |

codex247 的四种完整 check JSON 与 codex246 逐项全等，包含顺序、对象、测量值、hint 及元数据；V割所有 80 条复核均 `ordinary_checks_replaced=false`。早期 748 不是最终结果；CNC 开启时为 `828 - 60 - 60 + 80 = 788`。复核为 warning / `process_review`，不是自动修铜或制造验收通过。

[官方半孔设计说明](https://www.jlc.com/portal/server_guide_4068.html)的 CNC / V割依据已由 codex244/246 快照核对：禁止在半孔边 V割，允许非半孔边 V割拼板。工具的 edge 是全板选项，不能表达逐边加工，需确认实际半孔边 CNC 方案后复检，不能仅改参数冒充生产确认。`castellated_requires_cnc` 为 error / `process_incompatible`，未开启半孔选项及 `check --tier limit` 仍报告。

`check/fix/guide/diff/report/try` 均支持半孔选项；codex247 使用显式后处理钩子覆盖初检、候选整板安全复检、写回后独立复检和报告，不再动态替换函数别名。默认 CNC 的 25 工程 / 31 PCB 剥除 hint 后，完整原违规列表逐项不变。

05 修复目前为**部分验证**：仅有预算实测 `fix --process-option castellated --max-auto-actions 1`，CNC **788→787**、V割 **988→987**，每次仅一个动作，均保留 80 条复核，V割仍有 80 条 error；CNC 预算 0 为 **788→788**。未完成开启半孔后的不限预算全量修复；历史默认试算 828→354 不能作为该结论。

板厚、实际单板尺寸、L 方向、槽孔保留侧铜、板外孔比例及拼版等仍需人工复核。详见[半孔规则与边界](rules.md#金属化半孔--邮票孔边缘焊盘)。

## 06 文字增高＋平移事务（codex248）

codex248 历史真实写回副本并重解析：原工程 **202→62**，新增 **0**，原件 SHA-256 不变；相对既有修后 63 条是 **63→62**，**未达到 61**。

H2 / `text:34` 通过默认 `increase_silk_height_move` 原子动作，高度 **0.8→1.0 mm**，位移 **(-0.9144, -0.9144) mm**，长度约 **1.2932 mm**。单独增高被整板检查拒绝后，按更新的 bbox 搜索短距安全候选，量化后检查并将高度与坐标一次提交，副本重解析验证模型一致。

未达 61 的原因：旧 bbox 修正后，`text:83` 先增高到 1 mm，再移动的候选被 `pad:255` / `pad:261` 的阻焊闸门拒绝，2 mm 范围内没有安全候选。旧小包络曾误放行的一条 `silk_pad_overlap` 现在保留，因此 H2 消除两条的收益被这一条保守拒绝抵消；没有删除或放宽闸门凑计数。

事务默认执行，8 方向、1 mil 网格、欧氏总位移不超过 2 mm；复用板边、焊盘、阻焊外扩、其它文字、丝印线/面、阻焊开窗、未知图片等闸门及整板新增违规检查。`--accept-moves` 仍用于铜图元建议位移。bbox 是近似字体包络，未知几何继续保守拒绝；离线结果不等于原生 DRC/CAM 验收。该历史默认试算为 **202→62**；当前 c289 原件真实写回为 **198→58**，差 4 条来自 POURED 尺度修正。本轮未开启网络归一化，不套用历史网络归一化的 63→17。
