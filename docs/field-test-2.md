# 第二批公开工程离线复测

## HEAD 默认真实写回（codex289 全轮重跑）

2026-12-07，codex289 在 HEAD `859c1c9` 从全部原始工程执行默认 `check → fix --apply -o 副本 → 独立 check`，三轮全部重跑。默认 auto profile、standard / 1oz / cnc，不开启 accept-moves 或其它可选规则。25 工程 / 31 PCB 的 75 条命令全部 exit 0、无超时，原件 SHA-256 25/25 不变。原始 before.stdout、fix.stdout、after.stdout 与耗时 run.json 保存在外部 c289 证据目录，未随仓库发布。

修前、修后与动作数全部从 c289 fix.stdout 逐板累加：修前取 `verification.violations_before`，修后取 `verification.violations_after` 并核对 `remaining_violations` 长度、before.stdout 与副本 after.stdout 独立 check。应用数统计最终 `verification.actions` 的 `status=applied`；写回数排除 `writeback.manual_actions` 且要求有输出。拒绝数统计非 applied 的可执行动作（`action != manual_review`）及 writer 拒绝的 applied 动作，同一动作不重复计数，纯人工建议不计。新增/升级按规则、对象身份和档位比较，全部为 0。动作数不从违规差值推算；fix 秒与流程秒（含前后 check）均取 run.json。

| ID | PCB 数 | 修前 | 修后（落盘口径） | 新增/升级 | 应用 | 写回 | 拒绝 | dry-run 剩余 | 写回/复检状态 | fix 秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 02 | 1 | 11 | 1 | 0 | 10 | 10 | 0 | — | 副本已复检 | 3.324 |
| 03 | 1 | 33 | 33 | 0 | 0 | 0 | 0 | — | 副本已复检 | 128.096 |
| 04 | 1 | 24 | 8 | 0 | 11 | 11 | 5 | — | 副本已复检 | 64.599 |
| 05 | 1 | 107 | 14 | 0 | 93 | 93 | 0 | — | 副本已复检 | 20.063 |
| 06 | 1 | 34 | 17 | 0 | 14 | 14 | 4 | — | 副本已复检 | 3.723 |
| 07 | 1 | 52 | 11 | 0 | 36 | 36 | 5 | — | 副本已复检 | 3.072 |
| 08 | 1 | 74 | 8 | 0 | 34 | 34 | 32 | — | 副本已复检 | 18.510 |
| 09 | 1 | 23 | 2 | 0 | 21 | 21 | 0 | — | 副本已复检 | 0.574 |
| 10 | 4 | 386 | 225 | 0 | 161 | 161 | 12 | — | 副本已复检 | 140.614 |

合计 **9 工程 / 12 PCB，744→319**，新增/升级 **0**；真实写回 **380 项**。本轮全部从原件重跑，02 为 **11→1**，耗时采用本轮 run.json，不沿用补验前的旧耗时。

### 原件 SHA-256 前后

| ID | 修前 SHA-256 | 修后 SHA-256 |
| --- | --- | --- |
| 02 | `ed40d02033f715c7446a7c4b6f4454a03a80f21e273e85012808ca2197b9cc88` | `ed40d02033f715c7446a7c4b6f4454a03a80f21e273e85012808ca2197b9cc88` |
| 03 | `20d7e191a50dd32cb00ad2403ea731fa00e9673cd5fbdf488c840be931efc7a0` | `20d7e191a50dd32cb00ad2403ea731fa00e9673cd5fbdf488c840be931efc7a0` |
| 04 | `9de23c01329743c7ec527ee020a2d9c460773e1b87281bbccb25b870d5f60df9` | `9de23c01329743c7ec527ee020a2d9c460773e1b87281bbccb25b870d5f60df9` |
| 05 | `ab2a6c7aead6c336e43793a8693b07c0a3a43acf368e6db8dfdf5d27d4b0cd09` | `ab2a6c7aead6c336e43793a8693b07c0a3a43acf368e6db8dfdf5d27d4b0cd09` |
| 06 | `8e83a2cc3bf28b5d3b2cda0145ac1196eb2dcedc9940cebc3c745660f74addb7` | `8e83a2cc3bf28b5d3b2cda0145ac1196eb2dcedc9940cebc3c745660f74addb7` |
| 07 | `742c765f8963940b574c40914ac76d5f8d0fd3e816d1365520e0589b335cf660` | `742c765f8963940b574c40914ac76d5f8d0fd3e816d1365520e0589b335cf660` |
| 08 | `efabeab68050d4abe56123e99588af3cf7e6e3bd91b650346f575b9fb214bfda` | `efabeab68050d4abe56123e99588af3cf7e6e3bd91b650346f575b9fb214bfda` |
| 09 | `526dcf38edb3c4d44cf9e29f1cfbf8f721f2715eec94550dc5aadb685056dbd2` | `526dcf38edb3c4d44cf9e29f1cfbf8f721f2715eec94550dc5aadb685056dbd2` |
| 10 | `c3169f10a0244958da7742b50e01806e2ca43527b552303ecde6eb5c71f20402` | `c3169f10a0244958da7742b50e01806e2ca43527b552303ecde6eb5c71f20402` |

所有源文件/目录散列前后一致；目录散列按排序后的相对文件名、零分隔与内容聚合。输出散列与命令逐条退出码见外部证据。文字尺寸为近似包络，离线新增为零不代表原生 DRC 通过。

codex265 已补齐 02 的四个 `increase_pad_size`：旧版 PAD 宽高标量写回按组件 -90° 旋转交换本地轴，保留孔几何等其它字段；落盘剩余从 5 降至 1。共享封装存在未计划或尺寸不同实例时仍拒绝联动修改，不能将该支持外推至任意封装。补验命令、散列及独立 check 见外部 c265 记录。V3 08 已真实写回至 8，不能沿用旧版仅至 12 的结论。

01 空工程排除，不计为零违规通过。

## 历史 codex257 默认试算

历史复测日期：2026-12-06（UTC）。引用 codex257 修复后实测（实现已提交为 `60a77db`）。历史对照为 `66b4c2a` / `b7f9b5a` 与 codex254 固定代码调查，见下文。

**工程文件不在本仓库内再分发。所有数字均为离线试算，未经桌面 DRC；不能据此认定可直接投产。** 来源与许可证依据本地 `SOURCES.md`、`manifest.json` 及下载的许可证原文；许可证为仓库声明，独立工程权属以原作者声明为准。

输入为第二批原始样本目录（未随仓库发布）的原始文件；有效工程为 02–10，共 9 个。codex257 使用当时修复后的工作目录源码、默认规则、auto profile、standard / 1oz / cnc，不启用 heuristics，不传入 accept-moves。每条命令独立限时 600 秒，超时杀死进程组；耗时为 wall-clock 秒，包含启动、解析和 JSON 输出，第二、三轮共用最多 3 并发；耗时包含共享 CPU 竞争，不据此推断代码性能变化。

```sh
python -m dfm_agent check <project> --format json
python -m dfm_agent fix <project> --dry-run --format json
```

单 PCB 取根级 `violations`；多 PCB 必须逐项累加 `pcbs[].check.violations`。试算剩余取根级或 `pcbs[].check.verification.violations_after`，并与 `remaining_violations` 长度核对。两档为互斥的 `below_limit`（低于加工极限）和 `below_recommended`（低于推荐值）；`invalid_geometry` 独列，因此总数不一定等于前两档之和。试算未写回工程。

本轮原始 stdout、stderr、命令、退出码和耗时保存在外部 c257 证据目录；运行索引为 default-runs.json，逐板汇总为 measurements.json，总结为 summary.md。历史辅助盘点单独保留，不冒充本轮重新盘点。环境设置 `PYTHONDONTWRITEBYTECODE=1`，临时目录和缓存均指向本轮日志目录。

|ID|工程|PCB 数|低于加工极限|低于推荐值|无效几何|check 总数|试算剩余|check / fix 秒|
|---|---|---:|---:|---:|---:|---:|---:|---|
|02|ProPrj_USB_FLARM_UPDATER_2026-05-29.epro|1|5|6|0|11|1|0.571 / 3.955|
|03|Daaga1.3V.epro|1|23|9|1|33|33|82.459 / 177.383|
|04|ProPrj_ESP32S3_USB_2026-05-20.epro2|1|6|18|0|24|8|1.844 / 125.775|
|05|single-channel-bldc-esc.epro2|1|19|88|0|107|13|0.893 / 16.331|
|06|ip5310-power-bank-module.epro2|1|19|15|0|34|17|0.423 / 3.991|
|07|uart-to-can-gps-adapter.epro2|1|36|16|0|52|11|0.681 / 3.533|
|08|src.epro2|1|4|70|0|74|8|0.474 / 34.388|
|09|ldo-breakout.eprj3|1|10|13|0|23|2|0.377 / 0.638|
|10|RA6E2.eprj3|4|245|141|0|386|225|57.859 / 136.149|

有效工程合计 **9 工程 / 12 PCB，744→318**，新增/升级 **0**。02–10 的 18 次 check / fix 命令均 exit 0，无崩溃、无超时。01 空工程排除，本轮不重复执行；历史 check / fix 均受控 exit 2，不能记为 0 条通过。

## 固定来源与许可证

|ID|仓库 / 工程（链接固定 commit）|仓库许可证|
|---|---|---|
|01|[GOROman/nes-rom-reader / nes-rom-reader.eprj2](https://github.com/GOROman/nes-rom-reader/blob/1cc9dcb2ae9b9cb26d0e833594ff0ba654db1f75/hardware/nes-rom-reader.eprj2)|[NULL License（自定义、商业受限，非标准开源）](https://github.com/GOROman/nes-rom-reader/blob/1cc9dcb2ae9b9cb26d0e833594ff0ba654db1f75/LICENSE)|
|02|[rikvdb229/FLARM-USB-Updater / ProPrj_USB_FLARM_UPDATER_2026-05-29.epro](https://github.com/rikvdb229/FLARM-USB-Updater/blob/f8a57d0c92b17d8cf69a88e4d9365f54a2f488d6/EDA/ProPrj_USB_FLARM_UPDATER_2026-05-29.epro)|[CERN-OHL-S-2.0](https://github.com/rikvdb229/FLARM-USB-Updater/blob/f8a57d0c92b17d8cf69a88e4d9365f54a2f488d6/LICENSE)|
|03|[enkhbold470/epro2kicad / Daaga1.3V.epro](https://github.com/enkhbold470/epro2kicad/blob/d805e7593cfe58de4ea8900e796f709039add29c/examples/Daaga1.3V.epro)|[MIT](https://github.com/enkhbold470/epro2kicad/blob/d805e7593cfe58de4ea8900e796f709039add29c/LICENSE)|
|04|[11cookies11/esp32s3-usb-devboard / ProPrj_ESP32S3_USB_2026-05-20.epro2](https://github.com/11cookies11/esp32s3-usb-devboard/blob/9b6cda28db622729026245b0ae54e2d63ee63d5d/design/ProPrj_ESP32S3_USB_2026-05-20.epro2)|[CERN-OHL-S-2.0](https://github.com/11cookies11/esp32s3-usb-devboard/blob/9b6cda28db622729026245b0ae54e2d63ee63d5d/LICENSE)|
|05|[Prateek-elec/single-channel-bldc-esc / single-channel-bldc-esc.epro2](https://github.com/Prateek-elec/single-channel-bldc-esc/blob/57806ad7b9e5399045ba67bcf4f46738570ba438/easyeda/single-channel-bldc-esc.epro2)|[MIT](https://github.com/Prateek-elec/single-channel-bldc-esc/blob/57806ad7b9e5399045ba67bcf4f46738570ba438/LICENSE)|
|06|[Prateek-elec/ip5310-power-bank-module / ip5310-power-bank-module.epro2](https://github.com/Prateek-elec/ip5310-power-bank-module/blob/8e66d5648ee3181256dcdeda2b7152157207d241/easyeda/ip5310-power-bank-module.epro2)|[MIT](https://github.com/Prateek-elec/ip5310-power-bank-module/blob/8e66d5648ee3181256dcdeda2b7152157207d241/LICENSE)|
|07|[Prateek-elec/uart-to-can-gps-adapter / uart-to-can-gps-adapter.epro2](https://github.com/Prateek-elec/uart-to-can-gps-adapter/blob/ea595429ccebf599b1be293eec6c483ed5a8b2c4/easyeda/uart-to-can-gps-adapter.epro2)|[MIT](https://github.com/Prateek-elec/uart-to-can-gps-adapter/blob/ea595429ccebf599b1be293eec6c483ed5a8b2c4/LICENSE)|
|08|[chilly23/GD32-Based-Temperature-and-Humidity-Detection-Board / src.epro2](https://github.com/chilly23/GD32-Based-Temperature-and-Humidity-Detection-Board/blob/aedd35b7fd25df1aad62aeed92af49277fc4c7bb/src.epro2)|[MIT](https://github.com/chilly23/GD32-Based-Temperature-and-Humidity-Detection-Board/blob/aedd35b7fd25df1aad62aeed92af49277fc4c7bb/LICENSE)|
|09|[v0id-byte/lceda-pcb-automation / ldo-breakout.eprj3](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/examples/ldo-breakout/routed/ldo-breakout/ldo-breakout.eprj3)|[MIT](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/LICENSE)|
|10|[easyeda/easyeda-viewer / RA6E2.eprj3](https://github.com/easyeda/easyeda-viewer/blob/6277485e405449557185f5112fc6ba69defc21f0/samples/RA6E2-eprj3/RA6E2.eprj3)|[Apache-2.0](https://github.com/easyeda/easyeda-viewer/blob/6277485e405449557185f5112fc6ba69defc21f0/LICENSE)|

固定 commit 的完整 SHA 已包含在以上链接中。上一轮逐文件 SHA-256 对照 manifest 的结果见 manifest-verification.json（本地实测记录，未随仓库发布）；本轮输入运行前后散列见各工程 run.json 的 sha_before / sha_after，汇总核验见 integrity.json（均为外部证据）。

## 历史试算逐板计数与未覆盖图元

下表“档位”依次为加工极限 / 推荐值 / 无效几何，均直接统计 JSON。未覆盖计数分别取 `parser_info.unknown_primitives` 和 `silkscreen_images`；后者为旧格式 IMAGE，单列以免漏算；当前已知包络参与文字移动避障，仍不意味着覆盖完整。V3 图片在 unknown 中以 `V3_UNSUPPORTED_IMAGE`（或封装前缀）计数，不重复相加。FONT、DIMENSION 等未覆盖记录与忽略的元数据不是同一口径；这些计数不能当作全部图形覆盖率。

|ID / PCB|auto profile|check 档位|剩余档位|未支持图元（类型:数量）|旧格式丝印 IMAGE|计数合计|
|---|---|---|---|---|---:|---:|
|02 / PCB1|2layer|5 / 6 / 0|1 / 0 / 0|FONT:1|1|2|
|03 / PCB_2020-10-18_20-24-53|2layer|23 / 9 / 1|23 / 9 / 1|FONT:19；DIMENSION:16；footprint:FONT:51|0|86|
|04 / PCB2|2layer|6 / 18 / 0|6 / 2 / 0|ELE_PLACEHOLDER:31|0|31|
|05 / PCB1|4layer|19 / 88 / 0|13 / 0 / 0|ELE_PLACEHOLDER:303；DIMENSION:1|0|304|
|06 / PCB1|2layer|19 / 15 / 0|16 / 1 / 0|ELE_PLACEHOLDER:55|0|55|
|07 / PCB1|2layer|36 / 16 / 0|10 / 1 / 0|ELE_PLACEHOLDER:54|0|54|
|08 / PCB1|2layer|4 / 70 / 0|4 / 4 / 0|ELE_PLACEHOLDER:68|0|68|
|09 / PCB1|2layer|10 / 13 / 0|0 / 2 / 0|D3_ATTRIBUTE:1|0|1|
|10 / PCB1|2layer|14 / 101 / 0|14 / 78 / 0|ELE_PLACEHOLDER:724；V3_UNSUPPORTED_IMAGE:3；DIMENSION:2|0|729|
|10 / PCB1_1|2layer|101 / 40 / 0|101 / 17 / 0|ELE_PLACEHOLDER:659；V3_UNSUPPORTED_IMAGE:3；DIMENSION:2|0|664|
|10 / PCB2|2layer|65 / 0 / 0|8 / 0 / 0|0|0|0|
|10 / PCB3|2layer|65 / 0 / 0|7 / 0 / 0|D3_ATTRIBUTE:1|0|1|

历史逐板走线、焊盘、过孔、铜多边形、源板框路径和顶点数保存在原盘点 summary.json；完整 parser_info 及缺失封装列表保存在历史 `NN-inventory.stdout`，本轮不重复盘点。`outline_rings` 是源路径容器数，不代表已确认闭合环数。

## 历史实测对比（c234e51 → 66b4c2a）

下表仅保留历史两轮实测：`c234e51` → `66b4c2a`；当前 HEAD 落盘数字见页首。

|ID|check 上轮 → 本轮|剩余上轮 → 本轮|check 秒上轮 → 本轮|fix 秒上轮 → 本轮|
|---|---|---|---|---|
|02|11 → 11|7 → 6|0.371 → 0.840|1.073 → 2.382|
|03|48 → 33|48 → 33|26.554 → 49.027|61.629 → 149.275|
|04|24 → 24|12 → 8|0.867 → 2.196|60.148 → 165.404|
|05|107 → 107|13 → 13|0.572 → 1.542|9.845 → 26.222|
|06|34 → 34|17 → 17|0.217 → 0.636|2.471 → 6.458|
|07|52 → 52|11 → 11|0.216 → 0.641|2.422 → 6.528|
|08|74 → 74|10 → 10|0.316 → 0.827|16.364 → 43.317|
|09|23 → 23|2 → 2|0.170 → 0.382|0.216 → 0.630|
|10|386 → 386|236 → 214|28.074 → 71.436|71.569 → 183.278|

上述历史变化原因：

- `9443434`：丝印最短平移在六位小数量化后重新验证边距；必要时加入 0.000002 mm 向内余量，避免舍入后仍未达到板边距。仍须通过原有安全闸门，不放宽制造阈值。
- `66b4c2a`：钻孔孔距及孔到板边检查仅合并有解析器原始身份、除对象 ID 外完全相同的物理孔；保留源几何，不按坐标容差、同网或跨类型豁免真实近孔。
- 当前 HEAD 相对上轮还包含 `fd8d68d` 的 PTH 焊环扩径真实焊盘包络修正；旧版 `.epro` 可在内存试算中消除的项目，不代表支持写回该动作。因此不能把全部剩余数变化都归因于丝印或同孔去重。

- 02 剩余：`min_pth_annular_ring` 1 → 0。
- 03 check：`via_hole_spacing` 30 → 15。
- 03 剩余：`via_hole_spacing` 30 → 15。
- 04 剩余：`silk_outside_board` 6 → 2。
- 10 剩余：`silk_outside_board` 24 → 2。

历史板框 / 图片修正：`d2ab42e` 保留真实板框缺口，停止从不完整板框推断板内外；`15bf72a` 允许含 V3 IMAGE 的工程继续检查，当时图片未参与几何检查。当前已知图片包络参与文字移动避障，仍不检查图片自身 DFM。上轮 Daaga 1316→48 及 RA6E2 从解析失败到可检查的历史变化，不计作本轮修复量。

## 边界与源几何核实

本批次 **01 nes-rom-reader** 是空工程：只读 SQLite 实测 `documents` 为 0 行，PCB 数为 0。补跑 check / fix 均受控退出 2，违规数与剩余均记为“无结果”，不能记为 0；不纳入 9 个有效工程的统计。空工程历史盘点见 01-empty.json（本地实测记录，未随仓库发布），历史 CLI 拒绝见历史日志目录的 `01-check.stderr` / `01-fix.stderr`。

Daaga 源板框有真实缺口。上轮只读拼接实测 32 个闭合环、47 条未闭合链；其中一条端点 `(38.227254, 8.536686)` 与 `(38.227254, 7.3366376)` 相距 1.2000484 mm。不能通过提高拼接容差或自动补线声称其闭合。本轮 JSON 仍有一条 `outside_board`（`track:6`，-0.508 mm），来自走线铜宽与已知板边相交；它不表示恢复了完整板内外判定。完整端点与距离见 outline-evidence.json（本地实测记录，未随仓库发布）。

旧批次 **01 OpenEMG v0.01 DualBoard 的 PCB(1)** 与本批次空工程 01 不同，不计入本表。上轮为核实已知限制，只读解析其源文件：PCB(1) 一条开链两端为 `(0.30649672, -13.5730742)` 与 `(0.30649672, -22.92215888)`，实测间距 9.34908468 mm（约 9.35 mm）；PCB(2) 实测闭合。证据同见 outline-evidence.json。

RA6E2 含 IMAGE / DIMENSION，按上表所列类型保留覆盖诊断。图元可解析并继续检查，不等于已支持其几何。当前旧格式及 V3 已知 IMAGE 包络参与文字候选避障，未知包络仍保守拒绝移动；图片自身几何检查及覆盖缺口仍保留。FONT 等图元以及原始解析警告必须连同结果阅读。

文字包围盒、阻焊开窗等仍受模型近似和源字段完整性限制；具体近似与默认外扩提示见违规及修复 JSON。`fix --dry-run` 的剩余只是在内存中应用自动动作后的复检数量，人工建议并未实际落实，亦未验证导回编辑器后的连通性或桌面 DRC。未闭合板框、未支持图元和解析未覆盖项不能因违规数减少而视为通过。

## 314 → 325 的历史差异与本次改进

codex254 的 summary 固定两端代码和相同输入、默认参数，确认 **744→314**（`66b4c2a` / `b7f9b5a`）到 **744→325**（`7bd86e5`）是行为变化，首个提交为 `ebda897`，并非统计口径差。文字增高后刷新 bbox，旧版在过小包络上放行的 12 个文字移动，在正确包络下全部被安全门拒绝：RA6E2 PCB2、PCB3 各保留 6 条 `silk_pad_overlap`；同时 PCB2 的 text:15 联合增高平移真实消除 1 条 `min_silk_height`，净变化 **+12−1=+11**。旧 bbox / 刷新 bbox 的同动作重放分别为 12/12 通过、12/12 拒绝；不能把历史 314 当作更安全的修复基线，也不应恢复旧包络。

历史 codex257 图片障碍与靠边平移后，默认试算最新为 **744→318**；02 / 08 / RA6E2 分别剩余 **1 / 8 / 225**，逐板结果见上表。codex253 的第二轮 08 真实写回 **74→12、新增 0**；Q1 / text:22 位移 `(0,-0.1016)` mm、U4 / text:43 位移 `(0,-0.1270)` mm，靠边目标均消失。内存试算可进一步消除 4 项 `increase_pad_size`，当时 V3 writer 不支持这些焊盘动作。当前 HEAD 已支持相应 defaultPad 尺寸写回，08 实测落盘为 8，见页首；历史试算仍不作为写回证据。

`60a77db` 已修复缓存重规划入口遗漏 `rule_id` 的 bug；codex257 复测第二轮最新 **744→318、新增/升级 0**。历史 bbox 刷新解释的是 **314→325**，仍然成立；随后 02 剩余 6→1、08 剩余 10→8，RA6E2 保持 225（逐板 **92 / 118 / 8 / 7**），合计 **325−5−2=318**。不能恢复旧小包络来压低剩余数。


## 历史执行完整性

codex258 仅更新指定文档，第二、三轮引用 codex257 的实测记录；其修复实现已提交为 `60a77db`，运行记录中的基线 HEAD `07b355b` 是当时尚未提交修复的基线，不表示使用旧实现。输入散列、退出码、耗时及逐板结果见外部 c257 的 run.json、measurements.json 与 summary.md；首轮两种模式真实写回由 codex258 在当前 HEAD 重跑。未修改源工程、规则或实现，未提交 commit，未运行 ci_local.sh。历史 c233 / c254 证据继续保留。
