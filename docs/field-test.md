# 真实工程实地测试

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录；`${EPRJ3_SKILL_DIR}` 为本机 easyeda-eprj3 技能目录；`${FIELDCOUNT_SCRIPT}` 为本地计数脚本（未随仓库发布）。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

测试日期：2026-12-04。样本位于 `${FIELDTEST_DIR}/`，8 个公开工程包（2 个 `.epro`、6 个 `.epro2`）及从后者取出的 6 个 `.epru`。本轮只读测试，没有写回工程或提交 git commit。

## 新规则实测（2026-12-05）

以下先保留改进前的实测记录：当时直接调用
`dfm_agent.rules.acute_angle.check_acute_angles(board)` 与
`dfm_agent.rules.drill.violations(board, rules)`，没有用 CLI 总检查的同名告警代替这两个入口。
输入为本文列出的 8 个工程包、6 个独立日志及 2 个官方模板入口；
`parse_all()` 后逐 PCB 检查，不合并多板几何。16 个入口、20 次 PCB 检查均成功，无解析拒绝或规则崩溃。
8 个工程包 SHA-256 与本文来源表一致，运行前后全部输入散列不变。

改进前锐角规则按同网、同层、端点相接的两条走线射线夹角严格小于 90°计数；
这是启发式筛查，不是已经核实的制造限值，也不覆盖单条走线内部折点。
`drill.py` 本轮只有 `drill_to_board_edge`：检查圆孔孔壁到板框的有符号距离，
按自动层数档、standard / 1oz / CNC 加载默认规则，借用铜到板边阈值 **0.3 mm**，容差 0.000001 mm。
此数值不是独立核实的钻孔工艺限值；未执行 engine 中的孔间距、孔径或焊环规则。

下表是**改进前**结果，编号对应本文来源表，PCB 序号从 1 开始。孔数为钻孔规则实际收集的圆孔模型候选数，包含过孔和有孔焊盘。

| 工程 | PCB 序号 / 名称 | 自动档 | 孔数 | 改进前 acute_trace_angle | drill_to_board_edge |
|---|---|---|---:|---:|---:|
| 01 DualBoard | 1 / PCB（`c4b56d39d127c626`） | 6layer | 212 | 36 | 0 |
| 01 DualBoard | 2 / PCB（`16e28971deac77734f94f90e75daf9e1`） | 4layer | 238 | 75 | 0 |
| 02 Strap_FPC_A5B1 | 1 / Strap FPC A - PCB | 2layer | 186 | 0 | 12 |
| 02 Strap_FPC_A5B1 | 2 / Strap FPC B - PCB | 2layer | 84 | 2 | 0 |
| 03 AFE-30P | 1 / PCB1_1 | 4layer | 144 | 60 | 0 |
| 04 C08B | 1 / c08b-afe-d20-k9 | 4layer | 270 | 8 | 0 |
| 05 ADS1292 | 1 / ads1292-2ch | 4layer | 67 | 2 | 0 |
| 06 F04 | 1 / fpc-f04 | 2layer | 0 | 17 | 0 |
| 07 P44e | 1 / p44e | 2layer | 16 | 0 | 0 |
| 08 STM32 | 1 / PCB1 | 2layer | 643 | 11 | 0 |
| **8 个原始工程合计** | **10 块 PCB** | — | **1860** | **211** | **12** |

改进前测试还对 6 个独立日志调用了相同函数；逐板几何及完整命中列表与对应 ZIP 工程完全一致，以下是重复入口验证，不计为新增独立设计。

| 独立日志 | 对应工程 | 各 PCB 锐角数（按序） | 各 PCB 钻孔到板边数（按序） |
|---|---|---|---|
| `1.epru` | 01 | 36 / 75 | 0 / 0 |
| `2.epru` | 02 | 0 / 2 | 12 / 0 |
| `4.epru` | 04 | 8 | 0 |
| `5.epru` | 05 | 2 | 0 |
| `6.epru` | 06 | 17 | 0 |
| `7.epru` | 07 | 0 | 0 |

官方仓库 `templates/project-index.eprj3` 与 `templates/pcb.epcb2` 两入口各 1 块 PCB，
两规则均为 0；它们是同一空白模板，没有走线或孔。06 也没有孔，故这些钻孔零命中不构成有孔工程通过的证据。
以上计数与下文抽查均作为**改进前基线**保留；它们不是本次改进后重跑结果。

### 改进前抽查：3 条旧规则命中

当时仅抽查以下 **3 条命中**，长度均为 mm；对象编号来自对应 PCB 的解析列表，不跨板使用。

1. **03 PCB1_1，`track:346/track:602`，锐角误报。**
   两线均为层 2、网络 `+2.5V`，共点 V=`(31.850330,5.194554)`。
   另一端分别为 A=`(31.723330,5.321554)`、B=`(32.485330,5.829554)`，
   宽度分别 0.1524、0.381。射线 A−V=`(−0.127,0.127)`、B−V=`(0.635,0.635)`，
   手算点积为 0，几何夹角是 **90°，不应触发小于 90°**。
   双精度坐标运算点积却为 `1.4710455076283324e-15`，算得
   `89.99999999999947°`；规则先严格比较再保留 6 位输出，故出现报告角度 `90.0°` 仍命中。
   此处确认是缺少角度比较容差导致的误报；该结论仅描述改进前规则。

2. **01 PCB(1)，`track:4/track:16`，真实的中心线锐角，制造问题尚未证实。**
   两线均为层 1、`USB_DM`、宽 0.1524，共点 V=`(7.747000,−18.660999)`，
   另一端分别为 A=`(7.08300082,−18.660999)`、B=`(7.6691998,−18.5831988)`。
   两射线分别朝左及左上，向量为 `(−0.66399918,0)`、`(−0.0778002,0.0778002)`，
   手算夹角 **45°**，与输出一致，既非不同层交叉也非浮点直角误报。
   同网 `track:3` 从 V 向右延伸至 `(9.13786844,−18.660999)`，因此这里是带分支的连接。
   判定为启发式几何命中成立；短分支长度约 0.110026 mm、与线宽相近，
   仅凭中心线不能确认铜轮廓形成可制造性缺陷，不能将其称为已证实的酸陷或断路。

3. **02 PCB(1)，`via:50`，相对本次 0.3 mm 阈值是真实近边命中。**
   `AGND` 过孔中心 C=`(55.67292650,−37.05483318)`，孔径 0.3048、铜盘外径 0.5588。
   最近板边为水平线段 `(54.84038562,−36.60737154)→(86.09038662,−36.60737154)`；
   C 的垂足 x 位于该段内部、中心位于板内，故中心到边距离为
   `|−37.05483318+36.60737154|=0.44746164`，孔壁净距为
   `0.44746164−0.3048/2=0.29506164`，报告为 **0.295062 < 0.3**，差 0.00493836。
   这里扣的是孔半径而非铜盘半径，计算没有混用钻孔与铜尺寸。
   判定为解析几何上的近边风险成立；该板为 FPC，孔壁专用工艺限值未核实，
   因此不能据此认定工厂必然拒板，也不能将约 5 μm 的差额包装成已证实制造缺陷。

这 3 条旧规则抽查中确认 **1 条数值误报**，另 2 条几何命中成立但实际制造缺陷未证实；
不是对全部 223 条命中的人工认证，也不能以 1/3 外推总体误报率。
另按输出字段统计，8 个工程共有 24 条锐角结果保留 6 位后为 `90.0°`，06 的 17 条结果均为 `0.0°`；
这些其余命中没有逐条几何抽查，不将其全部判为误报或真问题。

### 改进后锐角结果：8 个原始工程包重跑

本次在提交 `677ec5e` 的代码上，只对 `${FIELDTEST_DIR}` 中 8 个原始 `.epro` / `.epro2` 工程包运行
`parse_all()` 和 `dfm_agent.rules.acute_angle.check_acute_angles(board)`；不把独立日志或模板重复计入。
10 块板均解析并完成规则调用。下表按同一批工程逐板对照改进前计数。
改进版只比较恰有两条同网同层走线相接的端点（共点容差 0.000001 mm），默认剔除短于各自线宽 2 倍的端段，并在 90° 阈值留 0.000001° 容差。

| 工程 | PCB 序号 / 名称 | 改进前命中 | 改进后命中 |
|---|---|---:|---:|
| 01 DualBoard | 1 / PCB（`c4b56d39d127c626`） | 36 | 2 |
| 01 DualBoard | 2 / PCB（`16e28971deac77734f94f90e75daf9e1`） | 75 | 3 |
| 02 Strap_FPC_A5B1 | 1 / Strap FPC A - PCB | 0 | 0 |
| 02 Strap_FPC_A5B1 | 2 / Strap FPC B - PCB | 2 | 0 |
| 03 AFE-30P | 1 / PCB1_1 | 60 | 0 |
| 04 C08B | 1 / c08b-afe-d20-k9 | 8 | 1 |
| 05 ADS1292 | 1 / ads1292-2ch | 2 | 0 |
| 06 F04 | 1 / fpc-f04 | 17 | 0 |
| 07 P44e | 1 / p44e | 0 | 0 |
| 08 STM32 | 1 / PCB1 | 11 | 1 |
| **合计** | **10 块 PCB** | **211** | **7** |

以下逐条核对全部 7 个改进后命中。角度由端点射线中心线计算，长度均为 mm；`track:N` 是该块板解析列表中的零起始索引。
“真”仅指该几何结构确为锐角连接；不等同于已证实的制造缺陷。

| 工程 / PCB | 命中 | 角度 / 层 / 网络 | 判断及几何依据 |
|---|---|---|---|
| 01 DualBoard / 1 | `track:114/track:491` @ `(4.659884, -28.448)` | 45° / L2 / `3V3` | **真锐角。** 两条射线长度 1.270、0.637810，线宽均 0.2032；长度分别为线宽的 6.25、3.14 倍。端点同位、同网同层，向下与左下形成清楚的 45° 夹角。 |
| 01 DualBoard / 1 | `track:347/track:423` @ `(23.368, -8.55749876)` | 89.999931° / L1 / `ILK_GATE` | **疑似数值误报。** 一条射线竖直，另一条几乎水平：后者端点纵向偏差仅 `0.00000254 mm`，两线宽均 0.3048 mm。原始数值确实略小于 90°，但该偏差相对线宽可忽略，更像近直角坐标残差而非可辨认的真实锐角；当前角容差 `0.000001°` 未过滤此值。 |
| 01 DualBoard / 2 | `track:21/track:2011` @ `(24.20688072, -8.10133)` | 0.415171° / L1 / `AGND` | **误报（重叠走线）。** 射线长度 1.143970、2.224151，线宽 0.1524、0.127；两射线几乎同向，沿共同长度的中心线侧向偏移约 0.0083 mm，小于半宽之和 0.1397 mm。铜带大段重叠，没有由两条分叉铜边形成的尖角。 |
| 01 DualBoard / 2 | `track:1026/track:1066` @ `(32.004, 6.135116)` | 45° / L1 / `-2.5V` | **真锐角。** 射线长度 0.395850、0.635，线宽均 0.1524；分别为线宽的 2.60、4.17 倍。两条同层同网线在共点处向左上与向上延伸，形成 45° 夹角。 |
| 01 DualBoard / 2 | `track:2085/track:2086` @ `(15.72133, -8.10133)` | 88.923681° / L15 / `AGND` | **真锐角（近直角）。** 射线长度 2.145942、1.016，线宽均 0.127；角度比 90° 小约 1.0763°，明显大于数值容差，路径方向为左上与向左。其几何命中成立，制造影响未证实。 |
| 04 C08B / 1 | `track:568/track:572` @ `(25.686, -29.391)` | 45° / L1 / `AFE_CLK_IN` | **真锐角。** 射线长度 0.409、3.831105，线宽均 0.127；分别为线宽的 3.22、30.17 倍。共点处一条向下、另一条向右下，中心线夹角 45°。 |
| 08 STM32 / 1 | `track:669/track:671` @ `(30.519624, -58.6232)` | 45° / L1 / `VCC+3.3V` | **真锐角。** 射线长度 0.782360、1.433576，线宽均 0.254；分别为线宽的 3.08、5.64 倍。共点处一条向右上、另一条向右，中心线夹角 45°。 |

人工几何复核为 **5 条明确锐角、1 条重叠走线误报、1 条极小偏差的疑似数值误报**。
5 条明确命中仅表示解析到的端点几何满足锐角筛查，不代表违反已验证制造限值；没有用这 7 条推断制造良率。

改进后计数可用以下只读命令复现：

```bash
PYTHONDONTWRITEBYTECODE=1 python - <<'PY'
from pathlib import Path
from os import environ
from dfm_agent.parser import parse_all
from dfm_agent.rules.acute_angle import check_acute_angles
root = Path(environ["FIELDTEST_DIR"])
paths = sorted(root.glob("*.epro")) + sorted(root.glob("*.epro2"))
for path in paths:
    for i, board in enumerate(parse_all(path), 1):
        print(path.name, i, board.pcb_name, len(check_acute_angles(board)))
PY
```

本次只读重跑未写入样本工程，未改规则代码或提交 git commit；新增记录仅写入本文档。

### 改进前解析限制与复现

改进前批次记录的未支持图元警告如下，独立日志与对应工程相同：
01 PCB(1) `ELE_PLACEHOLDER:633, LAYER_FILL:3, V3_UNSUPPORTED_ARC:11, D3_ATTRIBUTE:1`，
01 PCB(2) `ELE_PLACEHOLDER:274, D3_ATTRIBUTE:1`；
02 PCB(1) `ELE_PLACEHOLDER:307, V3_UNSUPPORTED_ARC:42, DIMENSION:2, FPC_FILL:1`，
02 PCB(2) `ELE_PLACEHOLDER:260, DIMENSION:2, FPC_FILL:1`；
03 `DIMENSION:3`；04 `ELE_PLACEHOLDER:31`；08 `FONT:30`；两个模板各 `D3_ATTRIBUTE:1`。
05/06/07 无未支持项警告。结果只覆盖解析器当前纳入的几何，未进行原生编辑器 DRC 对照。

下方保留的旧批次命令可复核原输入与钻孔统计；其中 `check_acute_angles` 现在调用改进版，故不能用其输出重建上方 **211 条改进前**计数。

以下命令可独立复现逐板计数（输入只读，禁止生成 Python 字节码缓存）：

```bash
PYTHONDONTWRITEBYTECODE=1 python -c '
from pathlib import Path
from os import environ
from dfm_agent.parser import parse_all
from dfm_agent.rules.acute_angle import check_acute_angles
from dfm_agent.rules.drill import violations as drill_violations
from dfm_agent.rules.engine import load_rules, resolve_profile
root = Path(environ["FIELDTEST_DIR"])
paths = sorted(root.glob("*.epro")) + sorted(root.glob("*.epro2")) + sorted(root.glob("*.epru"))
templates = root / "eprj3/easyeda-eprj3-skill/templates"
paths += [templates / "project-index.eprj3", templates / "pcb.epcb2"]
for path in paths:
    for i, board in enumerate(parse_all(path), 1):
        profile, _, _ = resolve_profile(board, "auto")
        _, selected = load_rules(profile=profile, copper="1oz", edge="cnc", process="standard")
        rules = {r["kind"]: r for r in selected}
        acute = check_acute_angles(board)
        drill = drill_violations(board, rules)
        print(path.name, i, board.pcb_name, profile, len(acute), len(drill))
'
```

本轮完整命中、输入散列、逐板几何及解析警告保存在 `/tmp/dfm-new-rules-20261205/results.json`
及同目录临时 JSON；调用脚本为 `/tmp/dfm-new-rules-20261205.py`，
抽查与一致性复核脚本为 `/tmp/dfm-new-rules-review-20261205.py`、`/tmp/dfm-new-rules-metadata-20261205.py`。
临时文件不保证长期保留，本文保留了计数、抽查数据和独立复现命令。
改进前记录当时仅修改本文档，未改代码、未写回或提交第三方工程、未执行 git commit。

## 官方 eprj3 样例

测试日期：2026-12-05。本节独立于下文 2026-12-04 的其他格式实测。
来源为本地官方 MIT 仓库 `${EPRJ3_SKILL_DIR}/`，
其 origin 为 `https://github.com/easyeda/easyeda-eprj3-skill.git`，
固定提交 `acb1ed3a8c25cd4365cff95198885e46902b054d`；测试时该来源仓库工作区干净，
根目录 `LICENSE` 声明 MIT。未联网核实上游最新版本。

递归扫描整个来源目录（不依赖 `.gitignore`，后缀不区分大小写），实际仅找到以下 **2 个文件**。
`test/`、`test/fixtures/`、`test/corpus/`、`eval/` 均无 `.eprj3` / `.epcb2` 文件，
`examples/` 不存在；模板说明虽然引用 `examples/blink`，本次检出没有该目录。
测试脚本和 eval 的 JSON 设计描述不属于现成工程，未将其当成已实测 PCB。
这两个入口实际指向**同一块空白模板板**，不是两个独立真实设计。

以下来源路径相对于上述仓库根目录；散列均为逐文件 SHA-256 前 12 位。
图元按 `stats.counts` 的“走线/过孔/焊盘/文本/板框”计数，不把配置记录算作几何图元。

| 来源路径 | 字节 | SHA-256（前12位） | 能否解析 / PCB数 | 图元（线/孔/盘/字/框） | check违规数 | stats/check退出码 | 警告 | 崩溃 |
|---|---:|---|---|---|---:|---|---|---|
| `templates/project-index.eprj3` | 1825 | `fd98918691d8` | 是 / 1 | 0/0/0/0/1 | 0 | 0/0 | 两命令各1条：`D3_ATTRIBUTE:1` 未支持提示 | 无 |
| `templates/pcb.epcb2` | 30803 | `843ca1a65eea` | 是 / 1 | 0/0/0/0/1 | 0 | 0/0 | 两命令各1条：`D3_ATTRIBUTE:1` 未支持提示 | 无 |

逐个实际运行了 `dfm-agent stats` 和 `dfm-agent check --profile auto`，共 4 条命令。
`stats` 没有 `--profile` 参数；`check` 均输出 `profile=2layer`、
`profile_source=auto(检测到2层)`，违规列表为空。
PCB 容器共有 155 条原始记录（含 60 条 LAYER、57 条 PRIMITIVE 等配置记录），
只有 1 条 POLY 板框，没有 LINE/VIA/PAD/STRING。
`D3_ATTRIBUTE` 原始字段描述板色、材质等 3D 显示属性；当前通用解码器仍将其列为未支持项，
本轮保留警告，没有通过屏蔽警告来制造“完整支持”的结果。

复核命令（输入只读）：

```bash
sample_root=${EPRJ3_SKILL_DIR}
find "$sample_root" -type f \( -iname '*.eprj3' -o -iname '*.epcb2' \) -print0 |
while IFS= read -r -d '' f; do
  sha256sum "$f"
  dfm-agent stats "$f"
  dfm-agent check "$f" --profile auto
done
```

本轮原始 stdout/stderr、完整散列、退出码和耗时记录在临时目录
`/tmp/dfm-official-eprj3-q0qkjxe1/`，汇总为其中 `results.json`；临时文件不保证长期保留，
本节保留可复现命令与结果。未将第三方文件复制入本仓库，也未修改来源工程。

本轮没有发现需要修复的解析 bug，因此 `dfm_agent/parser/eprj3.py` 未改动。
在 `tests/test_parser_eprj3.py` 增加独立最小重写的 tmp 夹具，覆盖目录、索引、
独立容器三个入口、无 ticket/id 的 DOCHEAD、mil 到 mm 的板框尺寸、自动双层档位、
空违规列表以及未支持项警告保留；不依赖第三方仓库存在。
结论仅为**本次检出的空白模板可解析且检查未崩溃**；零违规不能证明有元件或布线的真实工程兼容，
也不能证明完整图元支持或制造合格，尚无原生编辑器 DRC 交叉验证。

验证结果：`python -m pytest -q tests/test_parser_eprj3.py` 为 **5 passed**；
`python -m ruff check .` 通过；`bash scripts/ci_local.sh` 为
**372 passed, 23 skipped in 26.64s**（退出 0）。23 项跳过是该脚本按设计隔离的
外部示例/实测目录依赖，不代表这些外部样本已通过；上表官方模板已另行实际运行。
本轮只修改本测试文件和本文档，未 git commit。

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
for f in ${FIELDTEST_DIR}/*.epro*; do
  python -m dfm_agent.cli stats "$f"
  python -m dfm_agent.cli check "$f"
done
for f in ${FIELDTEST_DIR}/*.epru; do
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

## 01 PCB(1) 丝印专项抽查（2026-12-04）

对象为 `01-OpenEMG_v0.01_DualBoard.epro2` 的第一板（UUID `c4b56d39d127c626`，当前解析标题 `PCB`）。从 ZIP 中的 `OpenEMG-Review.epru` 只读提取原始对象日志，先复现 `min_silk_height=115`、`silk_pad_overlap=65`，分别取规则输出的前三条。以下数值均直接来自日志；长度原始单位 mil，统一乘 0.0254 得 mm，没有加字体行高系数。字号仅代表名义高度，不声称已测得实际字形墨迹高度。

### 原始文本打印

前三条高度对象为 text:0/1/2；前三条重叠对象为 text:0/pad:146、text:8/pad:28、text:9/pad:30。因此共五个不同文本。以下保留所需原始字段及标识（其他非测量字段省略）；STRING 没有属性显示开关，记录中也没有隐藏字段，按普通文字处理；ATTR 的两个显示开关原样打印。

```json
{"type":"STRING","id":"e047daf19e64aaaa","layerId":3,"x":340,"y":-770,"text":"RST DIO","fontFamily":"default","fontSize":36,"strokeWidth":8,"origin":"LEFT_BOTTOM","angle":0}
{"type":"STRING","id":"97042623f892449c","layerId":3,"x":335,"y":-695,"text":"SWD GND","fontFamily":"default","fontSize":36,"strokeWidth":8,"origin":"LEFT_BOTTOM","angle":0}
{"type":"STRING","id":"21a673d67e5a8f44","layerId":3,"x":350,"y":-730,"text":"TX 3V3","fontFamily":"default","fontSize":36,"strokeWidth":8,"origin":"LEFT_BOTTOM","angle":0}
{"type":"ATTR","id":"2841e6b70b02c271e2","parentId":"2841e6b70b02c271","layerId":3,"x":840,"y":-95,"key":"Designator","value":"R2","keyVisible":false,"valueVisible":true,"fontFamily":"default","fontSize":37,"strokeWidth":6,"origin":"LEFT_BOTTOM","angle":0}
{"type":"ATTR","id":"0c6c094bb0a8f84ce2","parentId":"0c6c094bb0a8f84c","layerId":3,"x":240,"y":-330,"key":"Designator","value":"R3","keyVisible":false,"valueVisible":true,"fontFamily":"default","fontSize":37,"strokeWidth":6,"origin":"LEFT_BOTTOM","angle":450}
```

### 对应焊盘打印与手算

高度规则不涉及焊盘，仍给出各文本锚点最近的同面焊盘作为定位依据：text:0→pad:146、text:1→pad:185、text:2→pad:146。重叠抽样的配对则严格取告警中的 pad 编号。封装原始 PAD 字段与实例变换如下；均为矩形、层 1，孔为 0（pad:185 的原始 hole 为 null）。

```json
{"pad":146,"footprint":"4b2b51252771fb9d","id":"ie7","layerId":1,"num":"4","centerX":0,"centerY":-102.3622,"padAngle":0,"defaultPad":{"padType":"RECT","width":27.55906,"height":59.05512,"radius":0},"component":{"id":"08a80d952f2b1b8e","x":470,"y":-780,"angle":-90},"net":"MCU_SWDCLK"}
{"pad":185,"footprint":"0a2a0582337277f7","id":"e10","layerId":1,"num":"4","centerX":37.4,"centerY":45.24,"padAngle":0,"defaultPad":{"padType":"RECT","width":20.945,"height":42.205,"radius":0},"component":{"id":"5edf821654b93013","x":380,"y":-585,"angle":180},"net":"USB_DM"}
{"pad":28,"footprint":"f371e79c3452f775","id":"e15","layerId":1,"num":"2","centerX":17.04,"centerY":0,"padAngle":0,"defaultPad":{"padType":"RECT","width":22.27,"height":21.26,"radius":0},"component":{"id":"2841e6b70b02c271","x":795,"y":-70,"angle":0},"net":"3V3"}
{"pad":30,"footprint":"f371e79c3452f775","id":"e15","layerId":1,"num":"2","centerX":17.04,"centerY":0,"padAngle":0,"defaultPad":{"padType":"RECT","width":22.27,"height":21.26,"radius":0},"component":{"id":"0c6c094bb0a8f84c","x":220,"y":-375,"angle":90},"net":"MCU_DM"}
```

实例旋转、平移后，pad:146 的中心 `(9.33800012,-19.812)`、宽高 `1.500000048×0.700000124` mm；pad:185 为 `(8.70204,-16.008096)`、`0.532003×1.072007`；pad:28 为 `(20.625816,-1.778)`、`0.565658×0.540004`；pad:30 为 `(5.588,-9.092184)`、`0.540004×0.565658`。

手算锚点到矩形的距离：`dx=max(|tx-px|-w/2,0)`、`dy=max(|ty-py|-h/2,0)`，`d=sqrt(dx²+dy²)`；当前规则的近似净距为 `max(0,d-strokeWidth/2)`。例如 R2 的 dx=0.427355、dy=0.364998，d=0.562011；R3 的 dx=0.237998、dy=0.427355，d=0.489158。RST DIO 的锚点落在 pad:146 矩形内，故 d=0。SWD GND、TX 3V3 对所列最近焊盘的 d 分别为 1.108901、0.920000 mm。

| 规则 | 对象 | 原始值 | 测量（mm） | 阈值（mm） | 判定 | 依据 |
|---|---|---|---|---|---|---|
| min_silk_height | text:0 / RST DIO | 高36、宽8 mil；层3，default，未隐藏 | 36×0.0254=0.9144 | 1.0 | 真（名义字号） | 原始 fontSize，不是线宽或行高 |
| min_silk_height | text:1 / SWD GND | 高36、宽8 mil；层3，default，未隐藏 | 0.9144 | 1.0 | 真（名义字号） | 同上；坐标(8.509,-17.653) |
| min_silk_height | text:2 / TX 3V3 | 高36、宽8 mil；层3，default，未隐藏 | 0.9144 | 1.0 | 真（名义字号） | 同上；坐标(8.89,-18.542) |
| silk_pad_overlap | text:0/pad:146 | STRING 高36、笔画8 mil；锚点(340,-770) | max(0,0−0.2032/2)=0 | 0.15 | 锚点模型告警成立；实际字形待复核 | 锚点在铜盘内，但 origin=LEFT_BOTTOM 不保证锚点处有笔画 |
| silk_pad_overlap | text:8/pad:28 / R2 | ATTR 高37、笔画6 mil；名称隐藏、值可见 | 旧0.092111；正确0.562011−0.1524/2=0.485811 | 0.15 | 旧告警误报（锚点模型） | 错把37 mil字号当笔画；实际字形边界尚未计算 |
| silk_pad_overlap | text:9/pad:30 / R3 | ATTR 高37、笔画6 mil；名称隐藏、值可见 | 旧0.019258；正确0.489158−0.1524/2=0.412958 | 0.15 | 旧告警误报（锚点模型） | 同上；文字450°旋转未被锚点模型表达 |

### 根因、修复及验证

根因在 `epru._array_record()` 的 ATTR 转换：旧格式的字段11/12/13应为字体/字号/笔画宽，转换器却写成角度/笔画宽/字号。共享 EPRJ2 解码器的读取顺序正确，本次仅修 V3 转换，保留旧格式语义。R2/R3 从错误的 width=0.9398、height=0.1524 恢复为 width=0.1524、height=0.9398 mm。没有证据支持额外字体行高倍率。

本板实际纳入 115 个文本：16 STRING、99 可见 ATTR；405 个层3/4的隐藏 ATTR 和1个层9隐藏 ATTR 均未纳入。所有纳入的文字层号均为3/4，没有装配/文档层混入。修后字号分布（mm×数量）：0.7366×4、0.8128×5、0.9144×3、0.9398×99、0.9652×1、0.9906×3，全部低于1 mm，所以高度告警仍为115；其中99条 ATTR 的旧测量值错误，但修正后仍触发同一阈值。

重叠告警 **65→7**；其余规则计数不变（min_clearance=180、pad_track_clearance=23、min_pth_annular_ring=8、via_board_edge=4、isolated_short_trace=3）。移除的58条是错误线宽引入的锚点模型告警，不能据此声称这58处真实字形全部合格；剩余7条也不是7处已证实的实体交叠，仍需原生字体轮廓或编辑器DRC确认。未将这种近似筛查包装成实际字形手工测量。

新增合成回归覆盖 V3/旧数组字体映射一致性、45 mil字号通过1 mm阈值、6 mil线宽及对应净距、STRING真实小字、隐藏Designator、装配/文档层排除，以及名称/值显示开关四种组合。执行 `pytest -q tests/test_rules* tests/test_parser*`：**123 passed in 4.47s**。本次未写回工程、未修改 writer/cli.py/docs/fix.md，未 git commit。

## 01 PCB(2) 钻孔字段与告警复核（2026-12-04）

复核 `16e28971deac77734f94f90e75daf9e1`（第二块 PCB）的原始 `.epru` 对象。启用铜层 ID 为 1、2、15、16，检测为 4 层。VIA 的 `holeDiameter`、`viaDiameter` 和 PAD 的孔/焊盘尺寸均按 mil 导出，换算为 mm 时乘 0.0254。234 条 `min_via_annular_ring` 不是本次误报：首、中、末 VIA `e456`、`e1755`、`c6cbcba16cf558ba` 分别记录孔径约 11.811 mil（0.3 mm）、外径约 15.748 mil（0.4 mm），实测环宽约 0.05 mm；4 层规则按最小外径 0.45 mm 得到 0.075 mm 阈值，三条手算均确实低于阈值。

此前 27 条 `pth_hole_spacing` 和 68 条 `min_pth_annular_ring` 都来自实心焊盘的空孔占位值，而非真实钻孔。抽查的 3 组孔间距为：`pad:260/pad:90` 两侧 raw PAD `e225/e49`、`e9/e75`，中心距 0.0240284 mm，错误按两个 0.03937 mil 孔径扣半径后算得 0.0230284 mm；`pad:261/pad:89`（`e225/e50`、`e9/e74`）中心距 0.0237744 mm、错误净距 0.0227744 mm；`pad:262/pad:88`（`e225/e51`、`e9/e73`）与第一组相同。六个孔字段都为 ROUND、宽高各 0.03937 mil，换算约 0.001 mm，V3 在该字段用它表示无钻孔，因此这些距离不应进入钻孔间距判断。

焊环抽样 `pad:64`、`pad:65`、`pad:66`（raw PAD `e9/e49`、`e9/e50`、`e9/e51`）均是 31.496 × 11.811 mil（约 0.8 × 0.3 mm）的矩形焊盘，孔字段同为 0.03937 mil。旧计算 `(0.3−0.001)/2 = 0.1495 mm`，低于 0.25 mm 限值；但空孔没有可判定的 PTH 焊环。该 PCB 的 561 个 PAD 中，491 个孔为零、64 个为此占位值、4 个实际圆孔为 78.7402 mil（约 2 mm），另有 2 个缺孔字段；原始 PAD 未见槽孔或 NPTH，记录的 plating 均为 true。4 个实际大孔仍有 4 条焊环告警：其原始外形约 2 mm、孔径约 2 mm，计算焊环为 0 mm。引擎继续排除显式 `plated=false` 的焊盘焊环检查。

修复在 V3 解析处只把 ROUND 且宽、高均精确匹配 0.03937 mil 的字段归一为零，保留其它钻孔尺寸；回归同时确认两个相邻占位焊盘不会触发孔间距/焊环规则。PCB(2) 检测为 4 层，建议显式使用 `--profile 4layer`；该档仍报告 234 条过孔焊环、4 条真实 PTH 焊环及 1 条丝印高度告警，共 **239 条 warning**；误报的孔间距 27 条和焊环 64 条已消失。实跑命令：`python -m dfm_agent.cli check ${FIELDTEST_DIR}/01-OpenEMG_v0.01_DualBoard.epro2 --pcb 2 --profile 4layer --format text`。`pytest -q tests/test_rules* tests/test_parser*`：**126 passed**。

### 原始记录抽样与手算

以下字段为原始 V3 记录值（尺寸和本地坐标单位均为 mil）；PAD 的板坐标是按所列器件实例变换后的 mm。VIA 记录本身没有 `layerId`，不据此猜层；其 `viaType` 为 `NORMAL`。三条 VIA 原始记录尺寸一致：

```json
{"type":"VIA","id":"e456","owner":null,"layerId":null,"netName":"AGND","center_mil":[716.0463,-318.95],"holeDiameter_mil":11.811,"viaDiameter_mil":15.748,"viaType":"NORMAL"}
{"type":"VIA","id":"e457","owner":null,"layerId":null,"netName":"AGND","center_mil":[773.8888,-318.95],"holeDiameter_mil":11.811,"viaDiameter_mil":15.748,"viaType":"NORMAL"}
{"type":"VIA","id":"e458","owner":null,"layerId":null,"netName":"AGND","center_mil":[832.9335,-318.95],"holeDiameter_mil":11.811,"viaDiameter_mil":15.748,"viaType":"NORMAL"}
```

手算任一条：孔径 `11.811×0.0254=0.2999994 mm`，外径 `15.748×0.0254=0.3999992 mm`，环宽 `(0.3999992−0.2999994)/2=0.0499999 mm`。4 层档最小外径 0.45 mm 对应所需环宽 `(0.45−0.2999994)/2=0.0750003 mm`，故确实告警；不是 VIA 字段对调或单位误读。

前三条旧 `pth_hole_spacing` 告警均把空孔占位值当成实际钻孔。下面列出三组所涉原始 PAD；左右两焊盘分别属于不同器件 FPC3/FPC1，都是 1 层矩形 SMT 焊盘，不是同一器件安装孔：

```json
{"type":"PAD","id":"e49","owner":"FPC3","componentId":"e225","num":"1","layerId":1,"padAngle":0,"center_local_mil":[285.435,49.215],"center_board_mm":[16.218357,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
{"type":"PAD","id":"e75","owner":"FPC1","componentId":"e9","num":"27","layerId":1,"padAngle":0,"center_local_mil":[-226.375,49.215],"center_board_mm":[16.194329,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
{"type":"PAD","id":"e50","owner":"FPC3","componentId":"e225","num":"2","layerId":1,"padAngle":0,"center_local_mil":[265.755,49.215],"center_board_mm":[16.718229,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
{"type":"PAD","id":"e74","owner":"FPC1","componentId":"e9","num":"26","layerId":1,"padAngle":0,"center_local_mil":[-206.685,49.215],"center_board_mm":[16.694455,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
{"type":"PAD","id":"e51","owner":"FPC3","componentId":"e225","num":"3","layerId":1,"padAngle":0,"center_local_mil":[246.065,49.215],"center_board_mm":[17.218355,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
{"type":"PAD","id":"e73","owner":"FPC1","componentId":"e9","num":"25","layerId":1,"padAngle":0,"center_local_mil":[-187.005,49.215],"center_board_mm":[17.194327,-6.944792],"hole":{"holeType":"ROUND","width":0.03937,"height":0.03937},"defaultPad":{"padType":"RECT","width":31.496,"height":11.811},"plated":true}
```

占位孔直径换算为 `0.03937×0.0254≈0.001 mm`。以第一组为例，中心距约 `0.0240284 mm`，若错误地扣除两个半径则得 `0.0240284−0.001/2−0.001/2=0.0230284 mm`；另外两组分别为 `0.0237744−0.001=0.0227744 mm`、`0.0240284−0.001=0.0230284 mm`。实际孔径为空，不应对中心距扣孔半径，也不应检查孔间距。

前三条旧 `min_pth_annular_ring` 告警的 PAD `e49/e50/e51` 属于 FPC1，孔字段也都是同一空孔占位值；外形为 `31.496×11.811 mil = 0.8×0.3 mm`。误把占位孔作为实钻时，近似最小环宽为 `(min(0.8,0.3)−0.001)/2=0.1495 mm < 0.25 mm`；归一为空孔后没有 PTH 焊环可判。所列实例化焊盘中没有槽孔或椭圆孔；压缩包里另有未被 PCB(2) 实例化的封装库槽孔 PAD，不参与本板检查。PCB(2) 没有显式 `plated=false` 的孔；4 个 SCREW 焊盘均在原始数据中标为 `plated=true`，孔和焊盘直径同为约 2 mm，因此保留其 4 条零环宽告警，不擅自按 NPTH 忽略。

## 系统性误报排查

2026-12-05，在本轮修改前、后分别对 `${FIELDTEST_DIR}/` 的 8 个原始工程逐 PCB 执行 `python -m dfm_agent check <工程> --pcb N --format json`，共 10 块 PCB。不合并多板，不重复计算独立 epru，不复制工程进仓库。抽样采用原始工程及规则输出顺序的前 10 条，属于定向核查，不代表随机总体误报率。以下所有坐标、尺寸、净距、阈值均为 **mm**；原始格式尺寸以 mil 存储，乘 0.0254；网络名保持原样。

### 先核查最大类：过孔与工艺档

`jlc_default.json` 现有、已标来源 `https://www.jlc.com/portal/1/serviceGuide` 的标准档：2 层孔径 0.30、外径 0.50；4/6 层孔径 0.20、外径 0.45；线距分别为 0.127/0.09/0.09。2oz 线距覆盖为 0.20。仓库没有 0.15/0.25 的多层孔径/外径条目，本轮不据口述例子引入新阈值，也不重新宣称已在线核验厂家现行工艺。`resolve_profile` 已按检测层数自动选择，各板见下表，显式 profile 优先。

V3 的 `holeDiameter` → VIA[7] → `Via.hole`、`viaDiameter` → VIA[8] → `Via.diameter`，旧格式读取相同索引；都是直径，只有环宽计算除以 2。640 条分布为 01 PCB2 的 234、03 的 140、04 的 266：外径均约 0.40，低于现有 4layer 最小外径 0.45。抽样 01 PCB2 的孔径 11.811 mil=0.2999994、外径 15.748 mil=0.3999992，环宽 0.0499999，阈值 `(0.45−0.2999994)/2=0.0750003`。这是**相对仓库阈值的真命中，全部保留**，不证明厂家必定拒板；实际订单工艺待桌面 DRC 对照。

### 确认并修复的根因

02 PCB2 的 `track:76/track:370`、`track:76/track:79` 均在 L2，网络 CH12_P / CH12_N，宽均 0.2032。线段距离扣两半宽后为 **0.12699862941804135**，比 0.127 少 **0.000001370581959 mm（约 1.37 nm）**。原始 mil 坐标四位小数量化导致标称边界误报；原容差 1e-6 mm 是 1 nm，并非旧注释所称的 1 μm。仅走线对走线间距比较使用 1e-5 mm（10 nm）容差，覆盖两端坐标及宽度量化误差；不改工艺阈值，不扩大到孔径/焊环，也不改多边形判定。构造 45°、8 mil 线宽、5 mil 净距的量化回归，边界通过，再减少约 0.000071 mm 净距仍告警。

同网、异铜层的构造回归均不报告，异网同层低于阈值仍报告。现有多边形路径会跳过同网及异层，POUR 设计边界不当成实铜，只检查实际填充，泪滴按实际铜轮廓；本轮 296 条 min_clearance 全为走线对，未发现铺铜/泪滴混算证据。没有按网名或成熟项目身份豁免告警。

### 前后逐规则计数

| 规则 | 修前 | 修后 |
|---|---:|---:|
| copper_to_board_edge | 9 | 9 |
| drill_to_board_edge | 12 | 12 |
| keepout_violation | 9 | 9 |
| min_clearance | 296 | 294 |
| min_pth_annular_ring | 34 | 34 |
| min_silk_height | 128 | 128 |
| min_silk_width | 4 | 4 |
| min_via_annular_ring | 640 | 640 |
| min_via_hole | 126 | 126 |
| pad_track_clearance | 78 | 78 |
| silk_on_board_edge | 10 | 10 |
| silk_outside_board | 10 | 10 |
| silk_pad_overlap | 13 | 13 |
| via_board_edge | 21 | 21 |
| via_hole_spacing | 5 | 5 |
| **合计** | **1395** | **1393** |

### 前后逐 PCB 总数及所选档

| 工程 / PCB | profile | 修前 | 修后 |
|---|---|---:|---:|
| 01 / 1 | 6layer | 157 | 157 |
| 01 / 2 | 4layer | 240 | 240 |
| 02 / 1 | 2layer | 71 | 71 |
| 02 / 2 | 2layer | 95 | 93 |
| 03 / 1 | 4layer | 145 | 145 |
| 04 / 1 | 4layer | 340 | 340 |
| 05 / 1 | 4layer | 7 | 7 |
| 06 / 1 | 2layer | 253 | 253 |
| 07 / 1 | 2layer | 4 | 4 |
| 08 / 1 | 2layer | 83 | 83 |

### 五大类逐条几何抽样（各 10 条）

过孔 layer=null 表示当前标准化模型没有保留过孔层跨度，不能据此声称只属于某一内/外层；孔径/外径规则自身不比较电气间距。文字没有网络，以“—”记；字高取 fontSize，笔画取 strokeWidth，未乘猜测的字体倍率。pad/track 表包含各自层、网与完整线段；焊盘可能旋转，下面打印的宽高来自解析几何，最终制造结论保守标注待对照。

#### min_via_annular_ring

相对仓库外径阈值真命中；保留，实际工艺待桌面 DRC 对照。

| # | 工程/PCB/profile | 对象几何（mm，层/网络） | 测量 / 阈值 |
|---:|---|---|---|
| 1 | 01/2/4layer | `{"ref":"via:0","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[18.187576019999998,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 2 | 01/2/4layer | `{"ref":"via:1","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[19.656775519999997,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 3 | 01/2/4layer | `{"ref":"via:2","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[21.156510899999997,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 4 | 01/2/4layer | `{"ref":"via:3","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[22.700358459999997,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 5 | 01/2/4layer | `{"ref":"via:4","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[24.206880719999997,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 6 | 01/2/4layer | `{"ref":"via:5","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[25.7032252,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 7 | 01/2/4layer | `{"ref":"via:6","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[27.199569680000003,-8.101329999999999],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 8 | 01/2/4layer | `{"ref":"via:7","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[16.88918898,-5.54889924],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 9 | 01/2/4layer | `{"ref":"via:8","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[18.17485062,-5.87723742],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
| 10 | 01/2/4layer | `{"ref":"via:9","hole":0.29999939999999997,"diameter":0.39999919999999994,"net":"AGND","xy":[19.666104939999997,-5.87723742],"layer":null,"hole_mil":11.811,"diameter_mil":15.748}` | 0.05 / 0.075 |
#### min_clearance

异网同铜层；前两条确认为量化误报已消除。其余F04样本按标准档真命中，实际FPC工艺待桌面 DRC 对照。

| # | 工程/PCB/profile | 对象几何（mm，层/网络） | 测量 / 阈值 |
|---:|---|---|---|
| 1 | 02/2/2layer | `{"ref":"track:76","width":0.2032,"layer":2,"net":"CH12_P","points":[[-40.95478474,1.71426124],[-36.80212349999999,-2.4383999999999997]]}`; `{"ref":"track:370","width":0.2032,"layer":2,"net":"CH12_N","points":[[-41.09155612,1.3840612399999999],[-48.16857777999999,1.3840612399999999]]}` | 0.127 / 0.127 |
| 2 | 02/2/2layer | `{"ref":"track:76","width":0.2032,"layer":2,"net":"CH12_P","points":[[-40.95478474,1.71426124],[-36.80212349999999,-2.4383999999999997]]}`; `{"ref":"track:79","width":0.2032,"layer":2,"net":"CH12_N","points":[[-36.91349742,-2.794],[-41.09155612,1.3840612399999999]]}` | 0.127 / 0.127 |
| 3 | 06/1/2layer | `{"ref":"track:3","width":0.15,"layer":1,"net":"E1P","points":[[92.7,-97.984512],[92.4,-97.9391]]}`; `{"ref":"track:126","width":0.15,"layer":1,"net":"E2P","points":[[92.7,-98.236448],[92.4,-98.196712]]}` | 0.0998 / 0.127 |
| 4 | 06/1/2layer | `{"ref":"track:555","width":0.15,"layer":1,"net":"E6N","points":[[92.4,-100.772837],[92.1,-100.800498]]}`; `{"ref":"track:639","width":0.15,"layer":1,"net":"E7N","points":[[92.7,-100.503871],[92.4,-100.515225]]}` | 0.1076 / 0.127 |
| 5 | 06/1/2layer | `{"ref":"track:498","width":0.15,"layer":1,"net":"E6P","points":[[92.4,-99.227162],[92.1,-99.199501]]}`; `{"ref":"track:565","width":0.15,"layer":1,"net":"E7P","points":[[92.4,-99.484775],[92.1,-99.466334]]}` | 0.1071 / 0.127 |
| 6 | 06/1/2layer | `{"ref":"track:300","width":0.15,"layer":1,"net":"E4P","points":[[91.8,-98.603],[91.5,-98.524414]]}`; `{"ref":"track:417","width":0.15,"layer":1,"net":"E5P","points":[[91.8,-98.8824],[91.5,-98.819531]]}` | 0.1235 / 0.127 |
| 7 | 06/1/2layer | `{"ref":"track:285","width":0.15,"layer":1,"net":"E4P","points":[[92.4,-98.711937],[92.1,-98.665835]]}`; `{"ref":"track:404","width":0.15,"layer":1,"net":"E5P","points":[[92.1,-98.932668],[91.8,-98.8824]]}` | 0.1132 / 0.127 |
| 8 | 06/1/2layer | `{"ref":"track:174","width":0.15,"layer":1,"net":"E2N","points":[[92.4,-101.803287],[92.1,-101.867829]]}`; `{"ref":"track:252","width":0.15,"layer":1,"net":"E3N","points":[[92.7,-101.511615],[92.4,-101.545675]]}` | 0.1076 / 0.127 |
| 9 | 06/1/2layer | `{"ref":"track:423","width":0.15,"layer":1,"net":"E5N","points":[[92.4,-101.03045],[92.1,-101.067331]]}`; `{"ref":"track:555","width":0.15,"layer":1,"net":"E6N","points":[[92.4,-100.772837],[92.1,-100.800498]]}` | 0.1065 / 0.127 |
| 10 | 06/1/2layer | `{"ref":"track:71","width":0.15,"layer":1,"net":"E1N","points":[[91.8,-102.2352],[91.5,-102.360937]]}`; `{"ref":"track:154","width":0.15,"layer":1,"net":"E2N","points":[[91.8,-101.9558],[91.5,-102.06582]]}` | 0.1123 / 0.127 |
#### min_via_hole

孔径约0.250002 < 2layer标准档0.30，非孔径/外径颠倒；标准档命中保留，FPC孔工艺待桌面 DRC 对照。

| # | 工程/PCB/profile | 对象几何（mm，层/网络） | 测量 / 阈值 |
|---:|---|---|---|
| 1 | 02/1/2layer | `{"ref":"via:144","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[90.0889994,-54.81800059999999],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 2 | 02/1/2layer | `{"ref":"via:145","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[18.160999999999998,-39.623999999999995],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 3 | 02/1/2layer | `{"ref":"via:146","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[21.44038638,-39.58204682],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 4 | 02/1/2layer | `{"ref":"via:147","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[26.035,-39.497],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 5 | 02/1/2layer | `{"ref":"via:148","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[29.464,-39.623999999999995],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 6 | 02/1/2layer | `{"ref":"via:149","hole":0.25000204,"diameter":0.49999899999999997,"net":"AGND","xy":[34.20182644,-39.623999999999995],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 7 | 02/1/2layer | `{"ref":"via:150","hole":0.25000204,"diameter":0.49999899999999997,"net":"$1N7","xy":[105.84038522,-57.48037272],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 8 | 02/1/2layer | `{"ref":"via:151","hole":0.25000204,"diameter":0.49999899999999997,"net":"$1N8","xy":[113.84038699999999,-57.50737292],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 9 | 02/1/2layer | `{"ref":"via:152","hole":0.25000204,"diameter":0.49999899999999997,"net":"$1N9","xy":[113.84038699999999,-41.607371699999995],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
| 10 | 02/1/2layer | `{"ref":"via:153","hole":0.25000204,"diameter":0.49999899999999997,"net":"$1N6","xy":[105.84038522,-41.607371699999995],"layer":null,"hole_mil":9.8426,"diameter_mil":19.685}` | 0.25 / 0.3 |
#### min_silk_height

字高0.9144/0.9906/0.9652/0.9398来自36/39/38/37 mil字号，笔画为8/6 mil，未互换；相对1.0字高阈值真命中并保留，实际字形高度待桌面 DRC 对照。

| # | 工程/PCB/profile | 对象几何（mm，层/网络） | 测量 / 阈值 |
|---:|---|---|---|
| 1 | 01/1/6layer | `{"ref":"text:0","layer":3,"xy":[8.636,-19.558],"text":"RST DIO","width":0.2032,"height":0.9144,"net":"—","fontSize_mil":36.0,"strokeWidth_mil":8.0}` | 0.9144 / 1.0 |
| 2 | 01/1/6layer | `{"ref":"text:1","layer":3,"xy":[8.509,-17.653],"text":"SWD GND","width":0.2032,"height":0.9144,"net":"—","fontSize_mil":36.0,"strokeWidth_mil":8.0}` | 0.9144 / 1.0 |
| 3 | 01/1/6layer | `{"ref":"text:2","layer":3,"xy":[8.889999999999999,-18.541999999999998],"text":"TX 3V3","width":0.2032,"height":0.9144,"net":"—","fontSize_mil":36.0,"strokeWidth_mil":8.0}` | 0.9144 / 1.0 |
| 4 | 01/1/6layer | `{"ref":"text:3","layer":4,"xy":[20.701,-12.827],"text":"BAT","width":0.2032,"height":0.9905999999999999,"net":"—","fontSize_mil":39.0,"strokeWidth_mil":8.0}` | 0.9906 / 1.0 |
| 5 | 01/1/6layer | `{"ref":"text:4","layer":4,"xy":[20.066,-11.811],"text":"VBAT","width":0.2032,"height":0.9905999999999999,"net":"—","fontSize_mil":39.0,"strokeWidth_mil":8.0}` | 0.9906 / 1.0 |
| 6 | 01/1/6layer | `{"ref":"text:5","layer":4,"xy":[19.811999999999998,-12.953999999999999],"text":"GND","width":0.2032,"height":0.9905999999999999,"net":"—","fontSize_mil":39.0,"strokeWidth_mil":8.0}` | 0.9906 / 1.0 |
| 7 | 01/1/6layer | `{"ref":"text:6","layer":3,"xy":[25.654,-35.940999999999995],"text":"OpenEMG v0.01  \|  Main Controller","width":0.15239999999999998,"height":0.9652,"net":"—","fontSize_mil":38.0,"strokeWidth_mil":6.0}` | 0.9652 / 1.0 |
| 8 | 01/1/6layer | `{"ref":"text:7","layer":3,"xy":[15.748,-2.286],"text":"R1","width":0.15239999999999998,"height":0.9398,"net":"—","fontSize_mil":37.0,"strokeWidth_mil":6.0}` | 0.9398 / 1.0 |
| 9 | 01/1/6layer | `{"ref":"text:8","layer":3,"xy":[21.336,-2.413],"text":"R2","width":0.15239999999999998,"height":0.9398,"net":"—","fontSize_mil":37.0,"strokeWidth_mil":6.0}` | 0.9398 / 1.0 |
| 10 | 01/1/6layer | `{"ref":"text:9","layer":3,"xy":[6.096,-8.382],"text":"R3","width":0.15239999999999998,"height":0.9398,"net":"—","fontSize_mil":37.0,"strokeWidth_mil":6.0}` | 0.9398 / 1.0 |
#### pad_track_clearance

异网同铜层，低于独立pad_track阈值0.127；多层不会将此阈值降为0.09。保留近似筛查，旋转焊盘/中心投影非完整精确边距，待桌面 DRC 对照。

| # | 工程/PCB/profile | 对象几何（mm，层/网络） | 测量 / 阈值 |
|---:|---|---|---|
| 1 | 01/1/6layer | `{"ref":"pad:61","net":"GND","layer":1,"xy":[24.840184,-12.763804799999999],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"bf034276acf6ab04"}`; `{"ref":"track:363","width":0.2032,"layer":1,"net":"U7_EN","points":[[25.1340112,-12.192],[25.705816,-12.763804799999999]]}` | 0.1198 / 0.127 |
| 2 | 01/1/6layer | `{"ref":"pad:66","net":"GND","layer":2,"xy":[20.268184,-7.0358],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"3ef7113997d351fa"}`; `{"ref":"track:765","width":0.15239999999999998,"layer":2,"net":"XIAO_SCLK","points":[[20.664815159999996,-7.504800840000001],[17.28380084,-7.504800840000001]]}` | 0.1228 / 0.127 |
| 3 | 01/1/6layer | `{"ref":"pad:70","net":"GND","layer":2,"xy":[20.268184,-3.7592],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"701e4f7fc92c41fc"}`; `{"ref":"track:1102","width":0.15239999999999998,"layer":2,"net":"XIAO_RESET","points":[[20.67943286,-3.302],[17.57374184,-3.302]]}` | 0.111 / 0.127 |
| 4 | 01/1/6layer | `{"ref":"pad:72","net":"GND","layer":2,"xy":[21.133816,-2.667],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"6e7a8d7c9c97f97c"}`; `{"ref":"track:751","width":0.15239999999999998,"layer":2,"net":"XIAO_PWDN","points":[[20.40148574,-2.66710668],[20.90937906,-3.175]]}` | 0.0511 / 0.127 |
| 5 | 01/1/6layer | `{"ref":"pad:86","net":"VBUS","layer":1,"xy":[22.581776020000003,-10.3494078],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"b70fadb48283e6ec"}`; `{"ref":"track:435","width":0.15239999999999998,"layer":1,"net":"ANA_EN","points":[[21.209,-10.795],[24.13,-10.795]]}` | 0.0994 / 0.127 |
| 6 | 01/1/6layer | `{"ref":"pad:87","net":"ILK_GATE","layer":1,"xy":[23.44740802,-10.3494078],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"b70fadb48283e6ec"}`; `{"ref":"track:435","width":0.15239999999999998,"layer":1,"net":"ANA_EN","points":[[21.209,-10.795],[24.13,-10.795]]}` | 0.0994 / 0.127 |
| 7 | 01/1/6layer | `{"ref":"pad:98","net":"AFE_SCLK","layer":2,"xy":[29.134815999999997,-6.984999999999999],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"4d78e31e75cbb9f5"}`; `{"ref":"track:644","width":0.15239999999999998,"layer":2,"net":"ADS_CS_A","points":[[28.679013,-6.251829],[28.679013,-7.328799159999999]]}` | 0.0968 / 0.127 |
| 8 | 01/1/6layer | `{"ref":"pad:98","net":"AFE_SCLK","layer":2,"xy":[29.134815999999997,-6.984999999999999],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"4d78e31e75cbb9f5"}`; `{"ref":"track:645","width":0.15239999999999998,"layer":2,"net":"ADS_CS_A","points":[[28.679013,-7.328799159999999],[28.526613,-7.481199159999999]]}` | 0.1119 / 0.127 |
| 9 | 01/1/6layer | `{"ref":"pad:99","net":"SCLK_B","layer":2,"xy":[28.269184,-6.984999999999999],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"4d78e31e75cbb9f5"}`; `{"ref":"track:644","width":0.15239999999999998,"layer":2,"net":"ADS_CS_A","points":[[28.679013,-6.251829],[28.679013,-7.328799159999999]]}` | 0.0508 / 0.127 |
| 10 | 01/1/6layer | `{"ref":"pad:99","net":"SCLK_B","layer":2,"xy":[28.269184,-6.984999999999999],"shape":"RECT","width":0.565658,"height":0.540004,"hole":0.0,"component":"4d78e31e75cbb9f5"}`; `{"ref":"track:645","width":0.15239999999999998,"layer":2,"net":"ADS_CS_A","points":[[28.679013,-7.328799159999999],[28.526613,-7.481199159999999]]}` | 0.0661 / 0.127 |

### 适用性及保留项

孔径126条均在02的两块2层FPC：42/84，0.25孔径相对标准板0.30阈值成立；当前FPC配置仅覆盖线宽/线距，没有已收录的FPC孔径阈值，因此不能自动免除或强判实际制造不合格。F04的252条min_clearance在标准档成立；不能仅据文件名自动改工艺，显式FPC档作为独立对照，不能混入本次前后总数。

其余规则保留原计算及计数；没有把其余未抽查命中当成已逐条人工认证。silk_pad、silk_outside、silk_on_edge使用字形估算，pad_track使用中心投影近似，keepout及孔间距还依赖未完整支持的原始对象；实际制造有效性统一待桌面 DRC 对照。新增最小构造回归覆盖自动4/6层外径真违规、V3直径字段/坐标mil换算、STRING与ATTR字号/笔画分离、同网/异层豁免及量化边界。

F04 显式 `--process fpc`（仍为 auto→2layer、1oz）实跑：min_clearance=100，全规则101条；这说明工艺选择能显著影响结果，但本次标准档前后统计没有偷换为FPC档。

### 验证记录

`python -m dfm_agent try` 实跑仍为 **4→2**；`python scripts/accuracy_bench.py --n 5` 为 **TP=120、FP=0、FN=0**；`python -m ruff check .` 通过。构造几何与解析专项为 **15 passed**。上述演示/基准命令生成的 out 与其余 Markdown 已恢复为运行前状态，最终仅保留本任务允许范围的修改；没有 git commit。完整 CI 的演示测试会比较运行前后工作树状态，因此最终验证须在文档写入结束后进行。

工作树稳定后重跑 `bash scripts/ci_local.sh tests/test_judge_demo.py`：**4 passed in 46.62s**。首次完整 CI 与清理演示产物并行，工作树快照测试受到干扰；此环境性失败单独记录，不能计为规则误判。

首次完整 `bash scripts/ci_local.sh` 结果为 **729 passed、23 skipped、2 failed**（196.54s）；两个失败均在 `test_bash_demo_is_offline_and_preserves_checkout` 的 git status 比较，因本轮同时清理 try 生成的 out 而触发，非几何断言。停止清理后演示测试4项已全部通过；不将首次完整运行记为一次全绿。

随后执行 `bash scripts/ci_local.sh --lf`：**2 passed、10 deselected in 30.19s**，退出0；两个失败项已通过重跑。全套其余729项已在首次运行通过，23项按本地CI脚本缺少外部样本而跳过。本轮未再次执行一整套无参数CI，故保留上述首次失败与重跑记录，不宣称完整运行一次全绿。最终 ruff 与 `git diff --check` 均通过。

## 两级阈值实板复跑（2026-12-05）

输入为 `${FIELDTEST_DIR}/manifest.json` 的8个工程、共10块PCB，逐板调用 `parse_all` 与 `check(profile="auto", process="standard", copper="1oz", edge="cnc")`。保持原标准档统计口径，不按文件名自动切换FPC；结果只对解析模型中可用几何负责。

推荐值未变，总计仍为 **1393** 条。`below_limit` 为低于能力页加工极限（error），`below_recommended` 为仅低于推荐值或无独立极限依据（warning）。

| 工程 | PCB（按工程内顺序） | profile | below_limit | below_recommended | 总数 |
| --- | --- | --- | ---: | ---: | ---: |
| 01-OpenEMG_v0.01_DualBoard.epro2 | PCB（1） | 6layer | 137 | 20 | 157 |
| 01-OpenEMG_v0.01_DualBoard.epro2 | PCB（2） | 4layer | 5 | 235 | 240 |
| 02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2 | Strap FPC A - PCB（1） | 2layer | 14 | 57 | 71 |
| 02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2 | Strap FPC B - PCB（2） | 2layer | 0 | 93 | 93 |
| 03-AFE-30P.epro | PCB1_1（1） | 4layer | 4 | 141 | 145 |
| 04-C08B-AFE采集板-D20-原理图+PCB+3D.epro2 | c08b-afe-d20-k9（1） | 4layer | 11 | 329 | 340 |
| 05-ADS1292-2ch-R9-原理图+PCB+3D.epro2 | ads1292-2ch（1） | 4layer | 5 | 2 | 7 |
| 06-F04-八通道软板-原理图+PCB.epro2 | fpc-f04（1） | 2layer | 28 | 225 | 253 |
| 07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2 | p44e（1） | 2layer | 3 | 1 | 4 |
| 08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro | PCB1（1） | 2layer | 10 | 73 | 83 |
| 合计 | 10块 | auto | 217 | 1176 | 1393 |

4/6层过孔0.40mm外径相对0.45mm推荐值的640条告警仍计入总数，依据能力页0.25mm最小外径及外径须比孔径大0.10mm的要求，归为低于推荐值，未当作板厂无法常规生产。板框外、禁止区域等没有独立极限依据的命中统一为warning；原几何证据继续保留。

本轮验证：`try --output /tmp/dfm-tiers-try` 为 **4→2**；`accuracy_bench.py --n 5 --output /tmp/dfm-tiers-accuracy.md` 为 **TP=120、FP=0、FN=0**，产物均写到仓库外。`python -m ruff check .` 通过。新增10个测试函数（参数化后14项），覆盖两档、极限边界、无极限/FPC、层数与铜厚、SARIF、CLI、HTML及未舍入间距分级。

最终完整 `bash scripts/ci_local.sh`：**745 passed、23 skipped、1 failed**（195.90s）。唯一失败为范围外 `tests/test_sarif.py:106`：旧断言要求0.05mm线宽为warning，本次能力极限0.10mm下按要求输出error。遵守范围限制未修改该文件；新分级SARIF测试已通过。首次完整CI另有两个text旧格式兼容失败，已在允许范围内保留“阈值 …（推荐值）”措辞修复，最终完整运行这两项均通过。没有git commit，未修改或还原本任务范围外文件。

## POLY 焊盘真实轮廓复跑（2026-12-05）

本轮仅修改规则引擎、manufacturing 几何、`tests/test_rules*.py` 及本新增小节，未 git commit。
`Pad.polygon` 是板坐标 mm 顶点，不再次应用焊盘旋转；闭合/未重复首点均支持。
点到轮廓复用 `models.point_polygon_distance`；线段到多边形检查端点包含与全部边的距离，
多边形配对检查包含与边交叉，不取凸包，保留凹口。走线扣半线宽、圆形/胶囊伙伴扣半径。
`silk_pad_overlap` 仍只筛查文字锚点笔画，真实焊盘轮廓不意味着已得到完整字形。
无 polygon 的焊盘保留原中心投影/形状近似及既有规则覆盖。

检查当前代码发现：此前 `min_clearance` 实际仅覆盖走线及独立铜多边形，**没有焊盘配对入口**，
因此不能把本轮描述成替换已有的焊盘间外接框算法。本轮为有 polygon 的焊盘补充与走线、焊盘、
独立铜多边形及过孔的距离检查；非 polygon 焊盘伙伴沿用 manufacturing 的矩形/圆/胶囊几何，
无法表示的形状仍跳过。两个均无 polygon 的焊盘不新增检查。
manufacturing 的焊盘核心也接受真实轮廓，因此其阻焊桥筛查可以利用 POLY；仍未解析实际阻焊开窗。

### 同口径前后计数

修改前、修改后分别执行 `python3 "${FIELDCOUNT_SCRIPT}" "$PWD"`。
输入仍为 `${FIELDTEST_DIR}/0*` 的8个原始工程包、10块PCB，CLI 默认 auto/standard/1oz/CNC，
不重复计入独立日志，不切换FPC档。前值与任务给定的1393条一致。

| 规则 | 修改前 | 修改后 | 差值 |
| --- | ---: | ---: | ---: |
| pad_track_clearance | 78 | 82 | +4 |
| min_clearance | 294 | 294 | 0 |
| silk_pad_overlap | 13 | 14 | +1 |
| min_pth_annular_ring | 34 | 34 | 0 |
| via_board_edge | 21 | 21 | 0 |
| min_silk_height | 128 | 128 | 0 |
| min_via_annular_ring | 640 | 640 | 0 |
| silk_outside_board | 10 | 10 | 0 |
| copper_to_board_edge | 9 | 9 | 0 |
| min_via_hole | 126 | 126 | 0 |
| drill_to_board_edge | 12 | 12 | 0 |
| keepout_violation | 9 | 9 | 0 |
| via_hole_spacing | 5 | 5 | 0 |
| min_silk_width | 4 | 4 | 0 |
| silk_on_board_edge | 10 | 10 | 0 |
| **合计** | **1393** | **1398** | **+5** |

逐板总数仅01/PCB(1)从157变为162；其余01/PCB(2)、02/PCB(1)、02/PCB(2)、03、04、05、06、07、08
分别保持240、71、93、145、340、7、253、4、83。没有新增阻焊桥命中。

### 变化项逐条核查：本批没有减少项

将修改前两个规则模块的副本加载到独立模块，使用同一次 `parse_all` 得到的板对象，
按 `(rule_id, object)` 对照完整报告和测量值：**移除0条，新增5条，已有命中的测量值变化0条**。
因此不存在可抽查的“减少项”，不能宣称本批实板消除了外接框误报；构造回归另行证明该情形。
以下核查全部5条新增，均来自01/PCB(1)的底层 GND 焊盘 `pad:318`，器件 `d56073d495b17b8c`。
其中心为 `(24.4227096,-5.3239797)`，POLY有21个顶点（含重复首点），旋转字段90°，
`width/height` 均缺失。旧算法把它当成直径0.5mm的默认圆，真实轮廓横跨
`x=23.4227116..25.4227330`、`y=-8.4739861..-2.1739733`，并有凹口；新算法直接读取板坐标轮廓。

| 新增对象 | 旧近似净距 mm | 真实轮廓净距 mm | 阈值 mm | 几何核查 |
| --- | ---: | ---: | ---: | --- |
| pad:318/track:797 | 2.027009 | 0.122911 | 0.127 | L2/3V3，宽0.254，端点 `(23.6726476,-7.6706476)→(23.5759117,-7.5739117)` |
| pad:318/track:798 | 2.027009 | 0.122911 | 0.127 | L2/3V3，宽0.254，端点 `(23.5759117,-7.5739117)→(22.6977956,-7.5739117)` |
| pad:318/track:799 | 2.044918 | 0.122911 | 0.127 | L2/3V3，宽0.254，端点 `(26.1476236,-7.5739117)→(25.3190883,-7.5739117)` |
| pad:318/track:800 | 2.044918 | 0.122911 | 0.127 | L2/3V3，宽0.254，端点 `(25.3190883,-7.5739117)→(25.1727716,-7.7202284)` |
| text:62/pad:318 | 2.978767 | 0.065773 | 0.15 | L4，U16，锚点 `(24.13,-2.032)`，笔画0.1524，字高0.9398 |

四条走线最近点在焊盘水平边 `y=-7.3240011` 的有效区间内，
故手算净距为 `|-7.5739117-(-7.3240011)|-0.254/2=0.1229106 mm`。
异网同层，低于独立 pad_track 推荐值0.127，旧默认圆漏报；该净距高于6layer的
min_clearance阈值0.09，因此新增焊盘覆盖没有增加该规则计数。
文字锚点x=24.13在焊盘顶部短边 `[24.022685,24.222837]` 内，
净距 `|-2.032-(-2.1739733)|-0.1524/2=0.0657733 mm`，低于0.15，旧默认圆也漏报。
这些结论确认解析几何的筛查命中，未将文字锚点近似称为完整丝印DRC或已证实的制造拒板问题。

### 构造回归与验证

新增 `tests/test_rules_polygon.py` 共30个参数化用例：45°旋转POLY、L形凹口在旧包络内而实际安全，
三条目标规则均不误报，靠近真实边的违规仍报；另覆盖多边形配对、解析矩形/圆/胶囊伙伴、过孔、
边交叉、完全包含、顶点接触、闭合边、反向顶点顺序、无尺寸但有polygon、多层焊盘、
同网/异层豁免、阈值容差及无polygon回退。

`python -m dfm_agent try --output /tmp/dfm-poly-try`：**4→2**；
`python scripts/accuracy_bench.py --n 5 --output /tmp/dfm-poly-accuracy.md`：**TP=120、FP=0、FN=0**。
产物均写仓库外。`python -m ruff check .` 与 `git diff --check` 通过。

最终无参数 `bash scripts/ci_local.sh`：**971 passed、23 skipped**，退出0，耗时199.89s；
跳过项为脚本主动隔离的外部官方示例/实板样本，实板已另用上面的fieldcount完成检查。
另有既有 `pytest.mark.slow` 未注册警告，不影响通过。最终全仓库 `python -m ruff check .` 与
`git diff --check` 均通过。运行期间检测到其他任务创建的范围外
`scripts/field_fix_report.py`、`tests/test_field_fix_report.py`，本任务未修改或还原它们。
