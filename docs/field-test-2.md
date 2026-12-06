# 第二批公开工程离线复测

复测日期：2026-12-06（UTC）。代码 HEAD：`c234e519d4484c01434ced3d5d99aeb390a4d64c`。上一轮代码：`f35a9564382a43fd27af9c3f319d945b7edd0e5f`；对照记录为 `/workspace/work/fieldtest2/results.md`。

**工程文件不在本仓库内再分发。所有数字均为离线试算，未经桌面 DRC；不能据此认定可直接投产。** 来源与许可证依据本地 `SOURCES.md`、`manifest.json` 及下载的许可证原文；许可证为仓库声明，独立工程权属以原作者声明为准。

输入为 `/workspace/work/fieldtest2/downloads/` 的原始文件；有效工程为 02–10，共 9 个。使用当前工作目录源码、默认规则、auto profile、standard / 1oz / cnc，不启用 heuristics，不传入 accept-moves。每条命令独立限时 300 秒，超时杀死进程组；耗时为 wall-clock 秒，包含启动、解析和 JSON 输出，逐项串行执行。

```sh
python -m dfm_agent check <project> --format json
python -m dfm_agent fix <project> --dry-run --format json
```

单 PCB 取根级 `violations`；多 PCB 必须逐项累加 `pcbs[].check.violations`。试算剩余取根级或 `pcbs[].check.verification.violations_after`，并与 `remaining_violations` 长度核对。两档为互斥的 `below_limit`（低于加工极限）和 `below_recommended`（低于推荐值）；`invalid_geometry` 独列，因此总数不一定等于前两档之和。试算未写回工程。

原始 stdout、stderr、命令、退出码、开始时间、耗时及辅助盘点均在 [rerun](/workspace/work/fieldtest2/rerun/)，索引为 [results.json](/workspace/work/fieldtest2/rerun/results.json)，汇总为 [summary.json](/workspace/work/fieldtest2/rerun/summary.json)。环境设置 `PYTHONDONTWRITEBYTECODE=1`，临时目录和缓存均指向 rerun。

|ID|工程|PCB 数|低于加工极限|低于推荐值|无效几何|check 总数|试算剩余|check / fix 秒|
|---|---|---:|---:|---:|---:|---:|---:|---|
|02|ProPrj_USB_FLARM_UPDATER_2026-05-29.epro|1|5|6|0|11|7|0.371 / 1.073|
|03|Daaga1.3V.epro|1|38|9|1|48|48|26.554 / 61.629|
|04|ProPrj_ESP32S3_USB_2026-05-20.epro2|1|6|18|0|24|12|0.867 / 60.148|
|05|single-channel-bldc-esc.epro2|1|19|88|0|107|13|0.572 / 9.845|
|06|ip5310-power-bank-module.epro2|1|19|15|0|34|17|0.217 / 2.471|
|07|uart-to-can-gps-adapter.epro2|1|36|16|0|52|11|0.216 / 2.422|
|08|src.epro2|1|4|70|0|74|10|0.316 / 16.364|
|09|ldo-breakout.eprj3|1|10|13|0|23|2|0.170 / 0.216|
|10|RA6E2.eprj3|4|245|141|0|386|236|28.074 / 71.569|

有效工程合计 12 块 PCB；check 共 759 条，试算剩余 356 条。02–10 的 18 次 check / fix 命令均完成且退出码为 0；无超时。

本批次 01 的补跑耗时：check 0.171 秒、fix 0.170 秒，均为受控空工程拒绝，退出码 2；辅助 inventory 退出码 1 的异常栈同样源自空工程拒绝，不属于正式 CLI 未捕获异常。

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

固定 commit 的完整 SHA 已包含在以上链接中。本次逐文件 SHA-256 对照 manifest 的结果见 [manifest-verification.json](/workspace/work/fieldtest2/rerun/manifest-verification.json)；输入运行前后哈希见 `inputs-before.json` / `inputs-after.json`。

## 逐板计数与未覆盖图元

下表“档位”依次为加工极限 / 推荐值 / 无效几何，均直接统计 JSON。未覆盖计数分别取 `parser_info.unknown_primitives` 和 `silkscreen_images`；后者为旧格式 IMAGE，没有图片几何包围盒，单列以免漏算。V3 图片在 unknown 中以 `V3_UNSUPPORTED_IMAGE`（或封装前缀）计数，不重复相加。FONT、DIMENSION 等未覆盖记录与忽略的元数据不是同一口径；这些计数不能当作全部图形覆盖率。

|ID / PCB|auto profile|check 档位|剩余档位|未支持图元（类型:数量）|旧格式丝印 IMAGE|计数合计|
|---|---|---|---|---|---:|---:|
|02 / PCB1|2layer|5 / 6 / 0|5 / 2 / 0|FONT:1|1|2|
|03 / PCB_2020-10-18_20-24-53|2layer|38 / 9 / 1|38 / 9 / 1|FONT:19；DIMENSION:16；footprint:FONT:51|0|86|
|04 / PCB2|2layer|6 / 18 / 0|6 / 6 / 0|ELE_PLACEHOLDER:31|0|31|
|05 / PCB1|4layer|19 / 88 / 0|13 / 0 / 0|ELE_PLACEHOLDER:303；DIMENSION:1|0|304|
|06 / PCB1|2layer|19 / 15 / 0|16 / 1 / 0|ELE_PLACEHOLDER:55|0|55|
|07 / PCB1|2layer|36 / 16 / 0|10 / 1 / 0|ELE_PLACEHOLDER:54|0|54|
|08 / PCB1|2layer|4 / 70 / 0|4 / 6 / 0|ELE_PLACEHOLDER:68|0|68|
|09 / PCB1|2layer|10 / 13 / 0|0 / 2 / 0|D3_ATTRIBUTE:1|0|1|
|10 / PCB1|2layer|14 / 101 / 0|14 / 89 / 0|ELE_PLACEHOLDER:724；V3_UNSUPPORTED_IMAGE:3；DIMENSION:2|0|729|
|10 / PCB1_1|2layer|101 / 40 / 0|101 / 28 / 0|ELE_PLACEHOLDER:659；V3_UNSUPPORTED_IMAGE:3；DIMENSION:2|0|664|
|10 / PCB2|2layer|65 / 0 / 0|3 / 0 / 0|0|0|0|
|10 / PCB3|2layer|65 / 0 / 0|1 / 0 / 0|D3_ATTRIBUTE:1|0|1|

逐板走线、焊盘、过孔、铜多边形、源板框路径和顶点数保存在 summary.json；完整 parser_info 及缺失封装列表保存在各 `NN-inventory.stdout`。`outline_rings` 是源路径容器数，不代表已确认闭合环数。

## 与上一轮的实测对比

|ID|check 上轮 → 本轮|剩余上轮 → 本轮|check 秒上轮 → 本轮|fix 秒上轮 → 本轮|
|---|---|---|---|---|
|02|11 → 11|7 → 7|0.367 → 0.371|1.319 → 1.073|
|03|1316 → 48|1316 → 48|109.657 → 26.554|233.211 → 61.629|
|04|24 → 24|12 → 12|0.969 → 0.867|63.972 → 60.148|
|05|107 → 107|13 → 13|0.568 → 0.572|10.604 → 9.845|
|06|34 → 34|17 → 17|0.216 → 0.217|2.778 → 2.471|
|07|52 → 52|11 → 11|0.223 → 0.216|2.726 → 2.422|
|08|74 → 74|10 → 10|0.320 → 0.316|16.805 → 16.364|
|09|23 → 23|2 → 2|0.167 → 0.170|0.267 → 0.216|
|10|解析失败 → 386|无结果 → 236|0.267 → 28.074|0.266 → 71.569|

变化原因以 HEAD 相对上一轮的三项代码变更为依据：

- `15bf72a`（V3 IMAGE）：旧版将 V3 图片回退为字段不足的 IMAGE，RA6E2 在解析时受控退出 2；现在记录为未支持图元，四块 PCB 可继续检查。新增的可见结果不表示图片已经参与几何检查。上轮 RA6E2 的短耗时是解析失败耗时，不能用来计算正常检查的性能提升。
- `d2ab42e`（未闭合板框）：链条可从两端拼接；保留真实缺口，输出 `unclosed_board_outline`。存在未闭合链时，不用部分闭合环推断板内外，但仍计算到已知板边的距离。Daaga 的大幅降数来自检查口径纠正及不再从不完整板框推断内外，源板框未被修复。
- `c234e51`（fix 性能）：丝印移动候选仅复查受影响规则，并减少试算副本的深复制；应用阶段仍保留整板审计。上表列出本轮与上轮的实测耗时，不能将所有时间差都归因于该项优化；Daaga 同时受板框处理改变影响。

Daaga 按规则实测变化：`outside_board` 677 → 1、`drill_to_board_edge` 542 → 0、`silk_outside_board` 59 → 0；`copper_to_board_edge` 1 → 4、`silk_on_board_edge` 0 → 5，新增 `unclosed_board_outline` 1 条。孔距 30 / 6 条及丝印压焊盘 1 条保持不变。此处的 0 表示本轮该规则未产生条目，不代表未闭合板框条件下已完成完整板内外验证。规则对照保存在 `03-rule-comparison.json`。

## 边界与源几何核实

本批次 **01 nes-rom-reader** 是空工程：只读 SQLite 实测 `documents` 为 0 行，PCB 数为 0。补跑 check / fix 均受控退出 2，违规数与剩余均记为“无结果”，不能记为 0；不纳入 9 个有效工程的统计。详情见 `01-empty.json` 和 `01-check.stderr` / `01-fix.stderr`。

Daaga 源板框有真实缺口。本轮只读拼接实测 32 个闭合环、47 条未闭合链；其中一条端点 `(38.227254, 8.536686)` 与 `(38.227254, 7.3366376)` 相距 1.2000484 mm。不能通过提高拼接容差或自动补线声称其闭合。当前仍有一条 `outside_board`（`track:6`，-0.508 mm），来自走线铜宽与已知板边相交；它不表示恢复了完整板内外判定。完整端点与距离见 [outline-evidence.json](/workspace/work/fieldtest2/rerun/outline-evidence.json)。

旧批次 **01 OpenEMG v0.01 DualBoard 的 PCB(1)** 与本批次空工程 01 不同，不计入本表。为核实已知限制，本次只读解析其源文件：PCB(1) 一条开链两端为 `(0.30649672, -13.5730742)` 与 `(0.30649672, -22.92215888)`，实测间距 9.34908468 mm（约 9.35 mm）；PCB(2) 实测闭合。证据同见 outline-evidence.json。

RA6E2 含 IMAGE / DIMENSION，均按上表所列类型计数，未纳入几何检查。图元可解析并继续检查，不等于已支持其几何。旧格式丝印图片也缺少几何包围盒，会限制自动丝印移动候选。FONT 等图元以及原始解析警告必须连同结果阅读。

文字包围盒、阻焊开窗等仍受模型近似和源字段完整性限制；具体近似与默认外扩提示见违规及修复 JSON。`fix --dry-run` 的剩余只是在内存中应用自动动作后的复检数量，人工建议并未实际落实，亦未验证导回编辑器后的连通性或桌面 DRC。未闭合板框、未支持图元和解析未覆盖项不能因违规数减少而视为通过。

## 执行完整性

本次只新建 `docs/field-test-2.md`，原始日志与辅助脚本均写在 `/workspace/work/fieldtest2/rerun/`。未修改源工程、规则或实现，未运行 git commit。仓库前后文件哈希（排除 .git 与 Python/测试缓存）及输入完整性核对保存在 rerun 的 `integrity.json`。
