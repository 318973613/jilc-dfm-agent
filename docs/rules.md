# 规则与工艺档位

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

使用 `dfm-agent rules` 查看默认规则中文表格，无需工程文件；例如 `dfm-agent rules --profile 4layer --edge vcut --format json` 可导出结构化目录。`--profile` 支持 `2layer|4layer|6layer`（默认 `2layer`），`--edge` 支持 `cnc|vcut`（默认 `cnc`），`--format` 支持 `text|json`（默认 `text`）；采用 standard / 1oz 基线，从 `dfm_agent/rules/jlc_default.json` 读取并解析当前档位阈值，列出规则 ID、中文名、阈值及单位、严重级别、来源分类与原始来源、默认启用状态和自动修复能力。来源列给出原始摘句与抓取日期；配置的 `verified` 标记对应逐条核验结果，区分官方来源、unverified 启发式和近似待核实；几何/经验来源不标成官方限值，备注保留近似说明。锐角阈值以度显示且默认关闭；过孔焊环同时列出名义焊环与最小外径。自动修复能力表示支持安全试算，实际动作仍须通过间距及连接校验。

## 插件孔焊环推荐来源

`--recommend-source {serviceguide,capability}` 显式选择推荐值来源，默认 `serviceguide`，保持原有阈值及违规计数。支持 `rules/check/fix/guide/report/agent`；同一次调用中的检查、修复候选、验证和报告阈值重载沿用同一选择。Python 可使用 `load_rules(..., recommend_source="capability")`；涉及完整检查/修复流程时使用 `with recommendation_policy("capability"):`（从 `dfm_agent.rules.engine` 导入），退出作用域后恢复默认，不修改环境变量或规则文件。

| 来源 | 官方依据 | `min_pth_annular_ring` 推荐值 | 现有加工极限 |
| --- | --- | --- | --- |
| `serviceguide`（默认） | [制造工艺要求](https://www.jlc.com/portal/1/serviceGuide) 通用推荐0.25、极限0.18 | 2/4/6层均0.25 mm | 1oz：双层0.18、多层0.15 mm |
| `capability` | [工艺能力页](https://www.jlc.com/portal/vtechnology.html) 明确多层推荐0.20、极限0.15 | 仅 standard 4/6层改为0.20 mm；双层仍0.25 mm | 保持已有极限，不随推荐来源改变 |

来源证据：2026-12-06 官方页面核对记录。仅在规则配置 `recommendation_sources.capability.profile_thresholds_mm` 明确列出的档位上覆盖推荐阈值与 `source_url`；没有明确多层数据的规则、缺少此数据的自定义规则、FPC 工艺均保持原值，不从极限值推导推荐值。铜厚限制下未知的极限仍保持未知。规则目录备注同时展示两个来源和数值；每条违规的 `source` 为实际推荐阈值来源 URL，`limit_source_url` 单独记录极限依据，其他规则继续使用各自来源。

```bash
python -m dfm_agent rules --profile 4layer --recommend-source capability
python -m dfm_agent check board.epro2 --recommend-source capability --format json
python -m dfm_agent fix board.epro2 --recommend-source capability --dry-run
```

比较始终使用原始几何精度与 `1e-6 mm` 容差，先判定、后显示；JSON/文本的4位小数不能反向用于筛选。例：实际焊环0.1999869 mm显示为0.2000，仍小于0.20−0.000001，capability 下仍报推荐级警告；0.20−0.0000009则容差内通过。选择来源不会改变极限 error 的比较或放行条件。

## V3 R 路径圆角半径（codex295）

V3 矩形路径为 `[R, x, y, width, height, angle, radius]`，末项是 **mil 长度**；普通 PCB 路径半径一次乘 **0.0254** 转为 mm，角度保持度数。`c3fb1ff` 将其适配为旧解码布局 `[R, x, y, width, height, angle, 0, radius]`，保留旧格式的方向标志/半径布局，避免将 V3 半径当成布尔方向标志而丢失圆角。

`c3fb1ff` 修正 V3 R 路径的圆角半径：此前将半径误当作布尔方向标志，导致圆角板框丢失圆角。codex295 对 25 工程 / 31 PCB 的默认 check 审计确认，各规则计数不变；唯一完整告警记录差异是 fieldtest3 04 第 2 板的 4 条 `drill_to_board_edge`（`pad:166`、`pad:167`、`pad:200`、`pad:201`）的 `edge_segment_mm` 证据线段端点变化，`measured_mm`、阈值、分级及告警对象均不变。审计依据为 codex295 的外部 summary.md、真实原始记录和修正前后逐板 check；仍沿用现有 1° 圆弧折线精度，未新增编辑器或 Gerber 实测，不能据此声称其他未解析字段已受支持。该 check 结论不代表所有修复候选或写回副本均与旧直角板框基线逐字节一致。

随后 `31fd911` 增加丝印移动板框凸性缓存，`7003ac7` 增加最短平移提前退出与板框包含/最近边索引，`ffc03c0` 增加最近线段查询的缓存 AABB 线段树。`3ef6254` 新增几何坐标感知的深拷贝 memo、过孔到板边 AABB 树、走线到铜多边形复用精确几何索引、矩形包围盒丝印约束角点选取。`a4291e9` 新增板框准备结果与文字包围盒出板/边界距离的有界 LRU 缓存，以及单次提案事务内焊盘包围盒索引。`0271d94` 新增过孔间距按坐标与线宽快照缓存走线空间索引、复用板框距离树，并用铺铜空间索引减少走线/铺铜、铺铜/铺铜、焊盘/铺铜无关配对。`b47f639` 扩展深拷贝 memo，覆盖铺铜轮廓/填充中嵌套的数值坐标叶列表。此前 c312 在 `b47f639` 上复跑的全部 JSON 与写回副本相对 c309 基线逐字节一致（c309 在 `0271d94` 上 fix 合计 328.0 秒）。`dc45187` 优化手工建议的重复间距计算、过孔扩孔判定的铺铜空间筛选、走线缩颈的线段距离缓存与包围盒剪枝，以及丝印移动的板框缓存与约束惰性计算。监督方 c315 的全部 JSON（输出目录归一化后）与写回副本相对 c312 基线一致，写回副本逐字节一致；c312 fix 合计为 313.6 秒。`52ae19e` 在修复事务内复用 keepout 报告，并按板框与孔脊线坐标缓存钻孔最近边、距离及板内判断。监督方 c318 的全部 JSON 与写回副本相对 c315 基线逐字节一致；c315 在 `dc45187` 上 fix 合计为 293.9 秒。`493e2da` 新增连通性比较跳过共享记录、丝印候选浅复制文字、焊盘间距用包围盒证明远处对象安全，并按不可变板框坐标缓存 prepared outline。监督方 c321 的全部 JSON 与写回副本相对 c318 基线逐字节一致；c318 在 `52ae19e` 上 fix 合计为 272.4 秒。`ead166f` 新增规则引擎、keepout 与焊盘放大检查在修复事务内复用 prepared 填充几何与精确距离结果。监督方 c324 的全部 JSON 与写回副本相对 c321 基线逐字节一致；c321 在 `493e2da` 上 fix 合计为 254.1 秒。监督方 c324 在提交 `ead166f` 上的 25 工程默认真实写回复跑仍为 **1393→462、744→319、1248→616**，新增/升级均为 **0**；fix 合计 **239.1 秒**（runs.json 的 fix 步骤原始 seconds 以 math.fsum 未舍入求和后取一位小数，不含前后 check），逐工程一位小数及性能证据见[修复报告](field-fix.md)。

## keepout_violation（禁止区域）

默认启用，所有工艺档位均为 error。出处为官方 [PCB 格式 REGION](https://prodocs.lceda.cn/cn/format/pcb/shape/#region-%E5%8C%BA%E5%9F%9F)；2026-12-05 通过 `curl` 抓取页面，原文摘句：“prohibitType 禁止类型，可同时存在多个”“禁止布线”“禁止元件”“禁止过孔”“禁止覆铜”“禁止内电层”。该来源定义禁用类型，没有 0 mm 几何阈值；0 表示边界相交即违规。旧数组/V3 字符串兼容见 [parser.md](parser.md)。同层或层 12 多层对象与区域相交即报错，含边界接触；复杂多边形内洞不属于禁区。输出包含 `object_id`、`region_id`、`object_type`、`source`，以及可定位的 `object` 字符串。

TRACK 检查走线（含已解析圆弧）中心线与半线宽及泪滴；VIA 检查通孔外径圆盘；FILL 检查实际铜填充多边形；COPPER 检查 POUR 的实际覆铜缓存，INNER 检查内层覆铜缓存。没有缓存的未填充 POUR 边框不构成铜违规。元件按放置原点判断并附 `approximation`，封装外形侵入尚未覆盖；未解析的 V3 圆弧和封装内部 REGION 仍需编辑器复核。禁止类型独立，不把禁止覆铜推断成禁止走线或禁止焊盘。过孔按通孔覆盖所有铜层处理，尚未解析盲埋孔层跨度。

### V3 POURED 缓存尺度（codex285）

V3 POURED 的坐标、圆半径与描边宽度采用内部单位 **10 mil = 0.254 mm**，父 POUR 及普通 PCB 坐标采用 **mil = 0.0254 mm**；圆弧角度不随长度缩放。`8843d5b` 修正此前缓存缩小 10 倍及递归缩放角度的问题，保留填充标志和毫米描边宽度，`fill=false` 描边不作为实心填充。旧版 SQLite / ZIP 缓存不套用 V3 标记分支。

`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。依据为 codex285 的多工程父轮廓/缓存几何与安装客户端读写实现交叉核对，未执行客户端重铺铜或 Gerber 验收。c289 三轮原件真实写回复测见[首轮](field-fix.md)、[第二轮](field-test-2.md)、[第三轮](field-test-3.md)。

### 07/08 实地核查（2026-12-04）

只读输入 `${FIELDTEST_DIR}/07-P44e-XIAO转接板-0.8mm-PCB+3D.epro2` 和 `08-ProPrj_stm32电赛单片机开发板_2025-02-17.epro`，逐板 `parse_all` 后运行完整 `check`。已在终端打印 07 全部 20 条与 08 全部 3 条 REGION 原始记录。

- 07/p44e：20 个区域，顶层 8 个仅 TRACK、顶底各 2 个 TRACK+COPPER、底层 8 个空禁止类型；2 个 POUR 均有缓存。新增告警 **0**。抽查 ie222 的最近同层走线 ie80 铜边距 1.340075 mm；ie230/ie231 最近同层走线 ie83/ie67 铜边距分别 0.201723/0.201700 mm，最近覆铜 ie242/ie243 距离均为 4.868921 mm，均未侵入。
- 08/PCB1：3 个区域 e257/e638/e3524，均为层 12、`[7]`（仅禁止覆铜）；4 个 POUR 均有缓存。新增告警 **0**。三个区域距最近实际覆铜 e5726 均约 0.104136 mm。e638/e3524 内确有走线 e6464/e10823，中心线在禁区内，但该区域允许走线，因此不应报错。e257 原始矩形左上 `(2057.2575,-1066.7507)` mil，宽高 `265.842×244.2857` mil，与命名字段层/类型解释一致。

原板没有新告警可抽查，以上逐项核对了零告警的几何和类型依据；另在内存副本向 07/ie222 中心注入短走线、向 08/e257 中心注入 0.2 mm 方形覆铜，两者各产生且仅产生一条对应区域错误，保留原生区域 ID，未改写工程。合成单测另外手算覆盖跨区但端点均在外、铜边宽度侵入、不同层、全层、过孔半径、内洞、空类型、弃用类型、填充/覆铜区别、重复缓存片段去重及原生 ID。验证命令：`pytest -q tests/test_rules* tests/test_parser*`，141 passed。

2026-12-05 使用 `curl` 通过 HTTPS 抓取[嘉立创制造工艺要求](https://www.jlc.com/portal/1/serviceGuide)原始 HTML（数值位于页面内嵌数据），并抓取阻焊桥图表核对来源摘句和阈值。默认配置 `dfm_agent/rules/jlc_default.json`，默认 **auto + cnc + 1oz**，按每块 PCB 的铜层数自动选择规则档位。制造规则每条保留 `source_url`，违规输出的 `source` 与之对应。阈值采用常规/建议能力；低于建议值不等于超过极限。表中尺寸单位均为 mm。

```bash
python -m dfm_agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc
python -m dfm_agent check tests/fixtures/bad_board.json --profile 4layer --edge vcut
python -m dfm_agent agent tests/fixtures/bad_board.json '检查并报告' --profile 6layer --edge cnc --api responses
```

`--profile {auto,2layer,4layer,6layer}` 默认 `auto`，用于 check/fix/agent/report 及解析器检查入口；显式 `--profile 2layer/4layer/6layer` 始终优先。`--edge {cnc,vcut}` 默认 CNC。检查与 CLI 修复试算采用相同的档位。自动模式按工程层设置和实际铜对象统计，不由旧 `--layers` 默认值强制为双面板；需要指定档位时请使用 `--profile`。

解析器合并已启用的信号层/内电层设置与实际走线、圆弧、焊盘、铺铜及铜多边形使用的铜层，按层 ID 去重；不把丝印、阻焊、介质层及多层焊盘/通孔的公共层 12 算作额外铜层。≤2 层选择 `2layer`，3–4 层选择 `4layer`，≥5 层选择 `6layer`；超过 6 层同时提示按 6 层阈值检查并需按实际叠层复核。只有单面铜或无法识别层数时使用双面档。多 PCB 工程逐板选择。

JSON 检查结果记录实际 `profile`、`detected_copper_layer_count` 和 `profile_source`：例如 `"auto(检测到4层)"` 或显式指定时的 `"user"`；CLI 修复结果也记录这些字段。中文检查/修复摘要首行说明选择来源及档位。quickstart 自动选择 `2layer`，本次新增丝印板外提示见下方样例结果。

| 规则 ID | 2layer | 4layer / 6layer | 核对与实现 | 来源/核验说明（官方原文摘句或原因；抓取日期 2026-12-05） |
|---|---:|---:|---|---|
| keepout_violation | 0 | 0 | REGION 同层禁止类型与图形相交，error；不是制造距离限值 | [官方 PCB 格式 REGION](https://prodocs.lceda.cn/cn/format/pcb/shape/#region-%E5%8C%BA%E5%9F%9F)：“prohibitType 禁止类型，可同时存在多个”；类型列举“禁止布线”“禁止元件”“禁止过孔”“禁止覆铜”“禁止内电层”。 |
| min_track_width | 0.127 | 0.09 | 双面极限0.1；2oz覆写为0.20 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“单面和双面板最小线宽线隙：0.127/0.127mm(极限0.1/0.1mm)”；“四层和六层板最小线宽线隙：0.09/0.09mm”；“2OZ成品铜厚最小线宽线隙：0.20/0.20mm”。 |
| min_clearance | 0.127 | 0.09 | 不同网同层走线边距；双面极限0.1；2oz为0.20 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“单面和双面板最小线宽线隙：0.127/0.127mm(极限0.1/0.1mm)”；“四层和六层板最小线宽线隙：0.09/0.09mm”；“2OZ成品铜厚最小线宽线隙：0.20/0.20mm”。 |
| min_via_hole | 0.3 | 0.2 | 过孔内径 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“单面和双面板最小过孔：内径0.3mm/外径0.5mm”；“四层和六层板最小过孔：内径0.2mm/外径0.45mm”。 |
| min_via_annular_ring | 外径0.5 | 外径0.45 | 保留历史规则ID和修复接口；实际用 `(最小外径−实际孔径)/2` 检查单边焊环，等价于外径检查。配置名义焊环0.1/0.125由标准内外径推导，厂家并未另定该焊环。四六层外径极限0.40，默认不采用 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“内径0.3mm/外径0.5mm”；“内径0.2mm/外径0.45mm（外径极限0.40mm）”。配置焊环值由这些孔径/外径推导，0.1/0.125mm 并非原文独立列出的焊环要求。 |
| min_pth_annular_ring | 0.25 | 默认0.25；capability为0.20 | 插件孔建议焊环，1oz双层极限0.18、多层0.15；`(min(盘宽,盘高)−孔径)/2`；有孔且有尺寸的焊盘参与，未区分孔壁镀铜及槽形，近似说明 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“插件孔焊盘：建议焊环0.25mm（极限0.18mm）”。 |
| via_hole_spacing | 0.254 | 0.254 | 过孔与过孔，按中心距减两个孔半径 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“过孔孔边与孔边最小间距0.254mm”。 |
| pth_hole_spacing | 0.45 | 0.45 | 插件孔与插件孔、插件孔与过孔，完整遍历每对孔一次 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“过孔孔边与孔边最小间距0.254mm（插件孔0.45mm）”。 |
| pad_track_clearance | 0.127 | 0.127 | 页面单列的焊盘边到线边要求，不随层数降至0.09；按焊盘形状和线段中心投影点近似 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“最小焊盘边距离线边:0.127mm”。 |
| copper_to_board_edge | CNC 0.3 / V割0.4 | 同左 | 板框中心线到走线铜边，不是走线中心线间距 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“V-CUT(V割)板框线的中心线距离导线的边线或铜皮（焊盘边）的距离不小于0.4mm”；“CNC (锣边)…距离不小于0.3mm”。 |
| via_board_edge | CNC 0.3 / V割0.4 | 同左 | 过孔铜盘边到全部板框的最近距离，仅输出一次 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“CNC (锣边)板框线的中心线距离导线的边线或铜皮（焊盘边）的距离不小于0.3mm”；“V-CUT(V割)…不小于0.4mm”。规则将铜边距用于过孔铜盘边筛查。 |
| drill_to_board_edge | 近似：CNC 0.3 / V割0.4 | 同左 | 钻孔/过孔孔壁到板边，借用 copper_to_board_edge，官方孔壁专用阈值待核实 | `approximation:copper_to_board_edge`；工艺页未找到孔壁到板边专用值，0.3/0.4mm 是借用的铜边值，非已核实孔壁限值。 |
| min_silk_width | 0.15 | 0.15 | 常规线性字符笔画宽；镂空字体0.2尚未单独识别 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“丝印字符(Silkscreen)常规字体线宽不能小于0.15mm”。 |
| min_silk_height | 1.0 | 1.0 | 常规字符高度；镂空字体1.5尚未单独识别 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“字符高度不能小于1mm（字符选用线性字体）”。 |
| silk_pad_overlap | 0.15 | 0.15 | 已覆盖正间距不足0.15的近似筛查；只用文字锚点笔画到焊盘的距离，不能代表整串文字实际边界 | [嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide)：“字符距离焊盘需不小于0.15mm”。 |
| solder_mask_bridge | 1oz 0.10 / 2oz 0.13 | 同左 | 绿油等彩油常规桥宽；同层不同已知网络SMD铜边距筛查，warning，非实际开窗桥宽 | [嘉立创阻焊桥图表](https://www.jlc.com/pictures/2021-12-30-09-15-30/a4a1f260-bff7-4bd7-8e53-8cf0f6ea5e53.png)：“绿，红，黄，蓝，紫色油墨”1oz“B常规阻焊桥宽度 0.10mm”；2oz“B常规阻焊桥宽度 0.13mm”。页面原文：“阻焊桥依油墨类型及文件设计制作”。 |
| silk_outside_board | 0 | 0 | 丝印文字估算包围盒越过闭合板框，warning，几何判断 | 几何判断 `board_outline`，无厂家数值阈值或官方来源。 |
| silk_on_board_edge | 0.20 | 0.20 | **经验值**，估算包围盒距板边不足阈值，warning | `source=经验值`；2026-12-05 抓取的工艺页未出现丝印至板边数值，0.20mm 为经验提醒。 |
| acute_trace_angle | 90° | 90° | 默认关闭，--heuristics 启用；`source_url=unverified`，几何启发式，非官方工艺要求；历史字段 threshold_mm 在该规则中实际为度 | `source_url=unverified`；启发式，无官方来源。 |
| isolated_short_trace | 1.0 | 1.0 | `source_url=unverified`，局部连接启发式，非官方工艺要求 | `source_url=unverified`；局部连接启发式，无官方来源。 |

`outside_board` 为运行时板框几何错误（source=`board_outline`），无独立厂家阈值。板框可拼接开放路径、处理多个板岛；线宽跨边或走线完全在板外会报错。圆弧离散步长至多1°，存在弦误差。板边规则目前没有覆盖所有焊盘及实际铺铜。

所有阈值比较在毫米单位下使用 `1e-6 mm` 容差，以吸收 mil 到 mm 转换及浮点舍入；测量值等于阈值，以及比阈值低不超过该容差时均不告警。低于阈值超过容差才触发规则。该数值为 0.001 微米，不改变工艺阈值本身。

## 钻孔孔壁检查（2026-12-05）

已有 `via_hole_spacing` 检查过孔与过孔的孔壁间距，采用已核实的[嘉立创工艺要求](https://www.jlc.com/portal/1/serviceGuide) 0.254 mm；已有 `pth_hole_spacing` 检查含插件孔的孔对，沿用0.45 mm。本次保留现有算法与阈值，仅补结构化证据和回归测试。实测值为中心距减两个孔半径，同网也检查，每对只输出一次。既有 `object`、`location`、`measured_mm`、`threshold_mm`、`source` 外，新增 `objects` 数组，各项包含 `object_id`、中心坐标 `location`、孔径 `hole_diameter_mm`。模型未保留过孔/焊盘原生 ID，图元 ID 使用现有 `via:<索引>`、`pad:<索引>`，可对应 Board 列表。

新增 `drill_to_board_edge`（warning）检查正孔径过孔及焊盘的孔壁到闭合板框的最近距离，与既有铜盘边检查 `via_board_edge` 独立。未取得可核实的官方孔壁专用数值（本次 curl 抓取可访问页面，但未找到孔壁到板边专用数值），因此**近似借用现有 copper_to_board_edge 阈值，待核实，非官方钻孔制造限值**：默认 CNC 0.3 mm、V割0.4 mm；运行时优先复用该铜边规则解析后的阈值，含自定义配置。若自定义规则中无铜边规则，则使用本条自身阈值。来源标记 `approximation:copper_to_board_edge`，官方页面仅作为 `reference_url`，并附 `approximation` 与中文说明。

孔壁距按孔中心到板框线段距离减孔半径计算，不使用铜盘外径；中心在板外或内洞中时中心距取负，确保板外孔也告警。证据包含 `object_id`、孔中心 `location`、`hole_diameter_mm`、最近板边线段端点 `edge_segment_mm`、实测和阈值。支持闭合路径拼接、内洞及多板岛；没有闭合板框则跳过。所有钻孔按圆孔处理，槽孔形状、方向、孔壁镀铜和盲埋孔跨度尚未建模；含焊盘孔的间距结果附圆孔近似说明。未标记类型的内框不能解释为独立内槽工艺规则。

`tests/test_rules_drill.py` 覆盖每类孔对及板边检查的违规/合规、不同孔径、同网、跨层、精确阈值和1e-6 mm容差、CNC/V割、自定义铜边阈值、无板框、内洞、多板岛与板外孔；手算孔对间距0.1 mm及孔壁板边距离0.25 mm，并核对结构化证据。

丝印只检查3/4层，隐藏属性与文档层文字不参与。Text.width 是笔画宽度，不能当整串文字宽度；当前 silk_pad_overlap 会携带 `approximation`，仅是未完整覆盖的锚点区域筛查。焊盘缺少尺寸时近似为0.5mm盘；任意旋转、异形焊盘和实际阻焊开窗均未完整建模。

待实现：**字符真实边界到焊盘距离**需要字体轮廓、对齐方式和旋转等信息，目前模型未保留；**内槽到焊盘/导线≥0.3**需要可识别的内槽几何及类别，Board 仅保留未标类型的板框路径，无法可靠区别多板岛、内槽和其他辅助路径，暂不输出独立内槽规则。当前到所有板框路径的走线距离不能代替专门内槽检查。镂空字体专用阈值、全对象铜边距也待实现。

短线检查：长度不足1mm的两点走线，任一端点接触同层同网走线、同网焊盘/过孔或实际填铜，就不判孤立。未填充 POUR 边界不提供连接证据；填铜外环与洞分别处理。空网络不能证明同网，其他层/网络不能消除告警。该规则不能证明整个网络连通。

## FPC 工艺

FPC 数值以用户已核对的[嘉立创工艺能力页 FPC 表](https://www.jlc.com/portal/vtechnology.html)原文为准。
`dfm_agent/rules/fpc.json` 独立覆盖工艺配置：12µm（1/3oz、0.33oz）推荐3/3mil、极限2/2mil；
18µm（0.5oz）推荐3.5/3.5mil；35µm（1oz）推荐4/4mil，后两档未明确独立极限，保持null。
常规过孔推荐0.30/0.55mm，双面极限0.10/0.30mm，多层极限0.15/0.35mm，外径比内径至少大0.20mm。
插件孔焊环推荐0.25、极限0.18；过孔外径到线0.10，开窗焊盘到线0.15；走线及焊盘到板边0.30；字符同PCB。
未确认的FPC极限不会继承PCB值。2oz明确拒绝；cnc/vcut均使用FPC成型0.30，参数可解析不表示FPC支持V割。
现有英文柔性板链接保留为线宽/线距推荐值的历史引用，所有新增极限引用中文能力页。
例如：`python -m dfm_agent check <工程> --process fpc --copper 0.5oz`。检查器不会从工程猜铜厚；请按订单叠层显式提供。FPC补强示例 `samples/fpc-reinforcement/check.json` 本次采用 auto + standard + cnc 通用基线并标注 `process_note`；解析器检测到26个铜层，自动采用6layer并输出叠层复核提示，不能将该基线结果解释成FPC工艺通过。

## 本次样例结果

quickstart、彩色丝印、FPC补强的 `check.json` 于2026-12-04 按默认 auto + 1oz + cnc 重生成，本次仅更新检查 JSON，未改板或 SVG。加入阻焊桥与丝印板边筛查后，三者告警数分别为 20、0、0；quickstart 保留 pad:69–74 的六条插件孔焊环提示，新增14条板外教程丝印文字提示。

| 示例 | 违规数 | 说明 |
|---|---:|---|
| bad_board | 6 | 线宽1、线距1、过孔外径1、板外走线3；夹具文字在铜层，不参与丝印检查 |
| quickstart | 20 | 插件孔焊环6条；板外丝印14条，text:5–18 |
| fpc-reinforcement | 0 | 仅硬板基线，FPC限制见上 |
| color-silkscreen | 0 | 已实现规则未报警 |
| 3d-shell | 不适用 | 原始工程无PCB文档，保留error，不能视为检查通过 |
| panel-print | 不适用 | 原始工程无PCB文档，保留error，不能视为检查通过 |

测试覆盖各档位精确阈值、CNC/V割、2oz、所有孔对组合、插件孔焊环、字符正间距近似、CLI与Agent参数一致性，以及既有几何/连接和2000走线性能回归。

## 阻焊桥与丝印板边筛查（2026-12-04）

通过 HTTPS 读取[嘉立创工艺要求页](https://www.jlc.com/portal/1/serviceGuide)及其[阻焊桥工艺表图](https://www.jlc.com/pictures/2021-12-30-09-15-30/a4a1f260-bff7-4bd7-8e53-8cf0f6ea5e53.png)核对：绿、红、黄、蓝、紫油墨，1oz常规桥宽0.10mm、极限0.08mm，焊盘边到边要求0.20mm；2oz常规桥宽0.13mm、极限0.10mm，焊盘间距0.23mm。黑/白油墨1oz常规桥宽0.13mm、焊盘间距0.22mm，2oz分别0.15mm、0.25mm。默认采用绿油常规值；颜色目前无独立输入，黑/白油等需使用自定义规则并按订单复核，FPC仍仅作通用基线筛查。

`solder_mask_bridge` 比较同一外层（1或2）、不同非空网络、无正孔径且有有效尺寸的SMD焊盘铜边距，一对只报一次；小于阈值才 warning，提示“阻焊桥可能无法保留”。矩形、圆形及长圆形使用边界/胶囊距离，缺尺寸、未知网络、异形和非圆椭圆跳过。解析器未保留任意旋转和实际阻焊开窗扩展，因此输出 `approximation`；铜边距低于桥宽是风险信号，铜边距达到桥宽不能证明满足上面的官方焊盘间距要求，也不能证明能保留实际阻焊桥。

工艺页未找到丝印至板边明确数值，`silk_on_board_edge=0.20mm` 标为**经验值**（`source=经验值`），用于提醒裁切风险，非嘉立创制造限值。`silk_outside_board` 是几何判断（`source=board_outline`），两者均为 warning；越界时只报 outside，不重复报 edge。只有3/4层、非空且有正高度的文字参与，没有闭合板框就跳过。支持拼接闭合板框、多板岛、凹边以及内洞，检查包围盒边与板框交点之间的中点，避免仅查四角漏掉凹边。

当前模型没有真实字体轮廓、文字对齐及旋转信息，包围盒为**估算**：以 `xy` 作左侧基线锚点，ASCII字符宽0.6×字高，非ASCII字符宽1×字高，多行取最长行宽与行数字高，并向四边加半笔画宽；`Text.width` 仅作笔画宽。输出携带 `bbox_mm=[xmin,ymin,xmax,ymax]` 和 `approximation`，须在编辑器复核。估算可能误报或漏报旋转/不同对齐文字，不能作为真实字体边界检查。距离为包围盒边界至板框的最短距离；板外取负值，跨边可能为0，不表示最大越界深度。精确阈值和1e-6mm比较容差内均不报间距不足。

合成手算测试见 `tests/test_rules_manufacturing.py`：1mm焊盘中心距1.08mm得边距0.08mm；对角矩形间距sqrt(0.03²+0.04²)=0.05mm；2×1mm长圆盘中心距2.08mm得0.08mm；字高1、笔画0.2、锚点(9.2,2)的单字符估算盒为[9.1,1.9,9.9,3.1]，距10mm板边0.1mm。另覆盖同网/空网、跨层、插件孔、精确阈值、2oz、底层丝印、无板框、凹边和内洞。

三个官方工程用 `parse_all()` 逐板运行完整 `check()`；彩色丝印两块独立PCB均为0告警，样本沿用原有首板扁平报告结构。抽查 quickstart 的80×60mm板：text:5为“敷铜框”教程，锚点x=85.852、盒左边85.725，距右板边5.725mm，输出-5.725；text:13为“PCB设计常规事项”，锚点x=144.272、盒左边144.145，输出-64.145。14条新告警均为原工程板外教程文字，未移动或删除。阻焊桥零告警也已核对：quickstart无可用SMD候选；彩色丝印两板及FPC补强的最近候选均为pad:1/2或pad:2/3，边距约0.199873mm，大于本规则0.10mm。后两者没有已解析丝印文字，彩色图片不在本次文字规则范围内。

## 走线锐角筛查

`acute_trace_angle` 默认关闭，使用 `check --heuristics` 启用，也可显式调用 `check_acute_angles(board, params)`。旧引擎将 45° 折线误报为锐角的判定已移除；可选启发式检查同一非空网络、同一层且在端点相接的两条走线，夹角小于可配置阈值（默认90°）时输出 warning。CLI 将结果单列在 `heuristics`，不计入 `violations` 或违规总数。证据包含公共端点坐标、角度及两条走线 ID。该筛查只使用模型中的折线端点和线段方向，不是制造限值，也不代表完整的酸角 / acid trap 检测。

[实地测试记录](field-test.md#新规则实测2026-12-05)中，8 个工程（10 块 PCB）共命中 211 条锐角启发式警告；抽查确认存在浮点角度比较导致的直角误报，不能将命中数视为已证实的制造缺陷，仍需人工复核。

## 推荐值与加工极限分级（2026-12-05）

`threshold_mm` 仍为服务指引的常规/推荐值，`violations` 仍按该值收录，修复目标和总数口径不变。
`limit_mm` 为有明确依据的加工极限，`limit_source_url` 指向
[嘉立创工艺能力页](https://www.jlc.com/portal/vtechnology.html)。本次仅使用提供的 2026-12-05 摘录。

每条命中增加 `tier`、`limit`（与 `limit_mm` 相同）、`limit_source_url` 和中文 `consequence`：

| tier | 条件 | severity | 含义 |
| --- | --- | --- | --- |
| `below_limit` | 测量值低于加工极限（沿用几何比较容差） | `error` | 低于加工极限，无法常规生产；具体后果见命中说明 |
| `below_recommended` | 达到极限但低于推荐值，或没有独立极限依据 | `warning` | 未满足常规推荐；无极限依据时需人工复核，不能据此断言无法制造 |

等于极限不归为 `below_limit`。无独立极限的规则输出 `limit=null`、`limit_mm=null`、
`limit_source_url=null`，包括钻孔到板边近似、禁止区域、板框外对象和孤立线筛查。
分级不消除现有几何近似和解析局限。中文字高/笔画低于能力值可能印不出来；字符到露铜焊盘低于能力值会掏空字符。

| 规则/适用工艺 | 推荐值（mm，PCB保持原配置） | 加工极限（mm） |
| --- | --- | --- |
| 1oz 线宽/线距，2层 / 4、6层 | 0.127 / 0.09 | 0.10 / 0.09 |
| 2oz 线宽/线距，2层 / 4、6层 | 0.20 | 0.16 / 0.15 |
| 过孔孔径，2层 / 4、6层 | 0.30 / 0.20 | 0.15 |
| 过孔外径，2层 / 4、6层 | 0.50 / 0.45 | 0.25，且须比内径大0.10 |
| 1oz 插件孔焊环，2层 / 4、6层 | 0.25（原值） | 0.18 / 0.15 |
| 1oz 焊盘到线边 | 0.127 | 0.10 |
| 过孔孔边间距 / 含插件孔间距 | 0.254 / 0.45 | 0.20 / 0.45 |
| 丝印笔画 / 字高 / 到露铜焊盘 | 0.15 / 1.0 / 0.15 | 0.10 / 1.0 / 0.15 |
| 锣边铜距 / V割铜距（含过孔铜盘） | 0.30 / 0.40 | 0.20 / 0.40 |
| 阻焊桥筛查，1oz彩油 / 2oz | 0.10 / 0.13（原值） | 焊盘间距0.10 / 0.20 |

过孔规则沿用焊环测量值 `(外径−孔径)/2`：推荐值按实际孔径换算，极限取
`max(0.10/2, (0.25−实际孔径)/2)`。目录中的 `limit_mm=0.05` 是名义焊环值，
`limit_min_diameter_mm=0.25` 表示绝对外径限制；命中中的 `limit_mm` 是实际孔径下换算值。
例如4/6层0.20孔径、0.40外径仍计入推荐值告警，但属于 `below_recommended`。
服务指引另列0.40外径极限，本次加工极限统一采用能力页0.15/0.25口径。
能力页注明0.15孔径“非常规！费用高请慎用”，双面板非常规孔径过孔需塞油墨（树脂）。

阻焊桥仍以焊盘铜边间距近似，未识别油墨颜色及开窗扩展；1oz按彩油0.10筛查，黑白0.13需人工复核。
2oz能力值0.20高于旧推荐配置0.13；为兼容不扩充命中范围，仅给原已命中的记录分级。
BGA专用0.09与局部3mil条件未被自动识别，不自动放宽普通规则。
1oz专用焊盘线距、插件孔焊环不外推至其他铜厚；未知线宽/线距铜厚无极限。
FPC使用独立工艺覆盖；已确认极限、未知项及铜厚支持范围见下方逐档矩阵。

`check` JSON直接带上述字段；SARIF `results[].level` 随命中severity映射，完整证据在
`results[].properties`；text摘要分别计数“低于极限 N 条 / 低于推荐 M 条”，明细含两档阈值及后果。
HTML清单显示分级、后果和极限，来源表列出推荐及能力依据。
`rules` JSON保留原`threshold`并增加`threshold_mm`、`limit`、`limit_mm`和`limit_source_url`，text补充极限依据。


## 逐档阈值核对矩阵（2026-12-05）

每格为 **threshold / limit**，单位mm（锐角为°）；`null`表示无独立加工极限依据，`—`表示该工艺无此规则，
`拒绝`表示整档不受支持。单个数对同时适用于cnc/vcut；有差异则分别写C（cnc）、V（vcut）。
FPC列内双面/多层差异单独标明，多层同时包括4layer与6layer。
该表覆盖全部配置规则及所有层数×成型×铜厚组合，额外列出FPC受支持的薄铜档。

来源：S＝提供摘录内服务指引推荐值（[serviceGuide](https://www.jlc.com/portal/1/serviceGuide)）；
P＝提供的本地PCB权威摘录 `jlc_vtechnology_2026-12-05.md`（[能力页](https://www.jlc.com/portal/vtechnology.html)）；
F＝用户已核对的同页FPC原文；H＝已有配置的推荐/几何/经验值，不新增官方数值断言。
来源列按“threshold；limit”给出，FPC明确覆盖用F，其他FPC推荐仍为原配置H。
PCB推荐值保留现有兼容口径；所有非null极限仅取P/F。

| 规则 | 2layer 1oz | 2layer 2oz | 4layer 1oz | 4layer 2oz | 6layer 1oz | 6layer 2oz | FPC 1oz | FPC 2oz | FPC 0.5oz | FPC 12µm | 来源（推荐；极限） |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `solder_mask_bridge` | 0.1 / 0.1 | 0.13 / 0.2 | 0.1 / 0.1 | 0.13 / 0.2 | 0.1 / 0.1 | 0.13 / 0.2 | 0.1 / null | 拒绝 | 0.1 / null | 0.1 / null | PCB H；P / FPC H；null |
| `silk_outside_board` | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 拒绝 | 0 / null | 0 / null | H；null |
| `silk_on_board_edge` | 0.2 / null | 0.2 / null | 0.2 / null | 0.2 / null | 0.2 / null | 0.2 / null | 0.2 / null | 拒绝 | 0.2 / null | 0.2 / null | H；null |
| `keepout_violation` | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 0 / null | 拒绝 | 0 / null | 0 / null | H；null |
| `min_track_width` | 0.127 / 0.1 | 0.2 / 0.16 | 0.09 / 0.09 | 0.2 / 0.15 | 0.09 / 0.09 | 0.2 / 0.15 | 0.1016 / null | 拒绝 | 0.0889 / null | 0.0762 / 0.0508 | PCB S；P / FPC F；F或null |
| `min_clearance` | 0.127 / 0.1 | 0.2 / 0.16 | 0.09 / 0.09 | 0.2 / 0.15 | 0.09 / 0.09 | 0.2 / 0.15 | 0.1016 / null | 拒绝 | 0.0889 / null | 0.0762 / 0.0508 | PCB S；P / FPC F；F或null |
| `min_via_hole` | 0.3 / 0.15 | 0.3 / 0.15 | 0.2 / 0.15 | 0.2 / 0.15 | 0.2 / 0.15 | 0.2 / 0.15 | 双面 0.3 / 0.1；多层 0.3 / 0.15 | 拒绝 | 双面 0.3 / 0.1；多层 0.3 / 0.15 | 双面 0.3 / 0.1；多层 0.3 / 0.15 | PCB S；P / FPC F；F |
| `min_via_annular_ring` | 0.1 / 0.05 | 0.1 / 0.05 | 0.125 / 0.05 | 0.125 / 0.05 | 0.125 / 0.05 | 0.125 / 0.05 | 0.125 / 0.1 | 拒绝 | 0.125 / 0.1 | 0.125 / 0.1 | PCB S推导；P推导 / FPC F推导；F推导 |
| `min_silk_width` | 0.15 / 0.1 | 0.15 / 0.1 | 0.15 / 0.1 | 0.15 / 0.1 | 0.15 / 0.1 | 0.15 / 0.1 | 0.15 / 0.1 | 拒绝 | 0.15 / 0.1 | 0.15 / 0.1 | PCB H；P / FPC H；F（同PCB） |
| `min_silk_height` | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 拒绝 | 1 / 1 | 1 / 1 | PCB H；P / FPC H；F（同PCB） |
| `copper_to_board_edge` | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | 0.3 / 0.3 | 拒绝 | 0.3 / 0.3 | 0.3 / 0.3 | PCB H；P / FPC F；F |
| `via_hole_spacing` | 0.254 / 0.2 | 0.254 / 0.2 | 0.254 / 0.2 | 0.254 / 0.2 | 0.254 / 0.2 | 0.254 / 0.2 | 0.254 / null | 拒绝 | 0.254 / null | 0.254 / null | PCB S；P / FPC H；null |
| `pth_hole_spacing` | 0.45 / 0.45 | 0.45 / 0.45 | 0.45 / 0.45 | 0.45 / 0.45 | 0.45 / 0.45 | 0.45 / 0.45 | 0.45 / null | 拒绝 | 0.45 / null | 0.45 / null | PCB S；P / FPC H；null |
| `pad_track_clearance` | 0.127 / 0.1 | 0.127 / null | 0.127 / 0.1 | 0.127 / null | 0.127 / 0.1 | 0.127 / null | 0.15 / 0.15 | 拒绝 | 0.15 / 0.15 | 0.15 / 0.15 | PCB S；P（仅1oz） / FPC F；F |
| `silk_pad_overlap` | 0.15 / 0.15 | 0.15 / 0.15 | 0.15 / 0.15 | 0.15 / 0.15 | 0.15 / 0.15 | 0.15 / 0.15 | 0.15 / 0.15 | 拒绝 | 0.15 / 0.15 | 0.15 / 0.15 | PCB H；P / FPC H；F（同PCB） |
| `drill_to_board_edge` | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | 拒绝 | C 0.3 / null；V 0.4 / null | C 0.3 / null；V 0.4 / null | H；null |
| `via_board_edge` | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | C 0.3 / 0.2；V 0.4 / 0.4 | 0.3 / 0.3 | 拒绝 | 0.3 / 0.3 | 0.3 / 0.3 | PCB H；P / FPC F；F（铜盘类推） |
| `acute_trace_angle` | 90 / null | 90 / null | 90 / null | 90 / null | 90 / null | 90 / null | 90 / null | 拒绝 | 90 / null | 90 / null | H；null |
| `isolated_short_trace` | 1 / null | 1 / null | 1 / null | 1 / null | 1 / null | 1 / null | 1 / null | 拒绝 | 1 / null | 1 / null | H；null |
| `min_pth_annular_ring` | 0.25 / 0.18 | 0.25 / null | 0.25 / 0.15 | 0.25 / null | 0.25 / 0.15 | 0.25 / null | 0.25 / 0.18 | 拒绝 | 0.25 / 0.18 | 0.25 / 0.18 | PCB H；P（仅1oz） / FPC F；F |
| `via_track_clearance` | — | — | — | — | — | — | 0.1 / 0.1 | 拒绝 | 0.1 / 0.1 | 0.1 / 0.1 | F；F |

过孔焊环列是名义值，运行时按实际孔径d换算：PCB推荐 `max(0,(D推荐−d)/2)`，
极限 `max(0.05,(0.25−d)/2)`；FPC推荐 `max(0.10,(0.55−d)/2)`，
极限 `max(0.10,(D极限−d)/2)`，其中双面D极限=0.30，多层=0.35。
目录中的FPC外径约束见 `limit_min_diameter_mm`；12µm的 `0.33oz` 是 `1/3oz` 别名。

FPC `pad_track_clearance` 用铜盘近似开窗焊盘，尚未建模开窗扩展；`via_board_edge` 将铜焊盘板边值用于过孔铜盘。
PCB 2oz阻焊桥保留推荐0.13，能力页焊盘间距极限0.20；两者物理含义及命中范围兼容限制见上文。
FPC未知极限（阻焊桥、两种孔间距、孔壁板边、启发式等）均为null，不把PCB值外推为FPC制造极限。
普通比较容差1e-6mm，走线对间距为吸收原生坐标量化沿用1e-5mm；精确极限不会分为below_limit。

本次修正列表：

- FPC原先仅覆盖线宽/线距推荐值；现增加12µm极限0.0508，并保留18/35µm极限null。
- FPC过孔各层推荐统一0.30/0.55，极限按双面0.10/0.30、多层0.15/0.35，并约束外径差至少0.20（包含大孔径时推荐外径不再起约束的情况）。
- FPC插件孔焊环改为0.25/0.18；盘线距改为0.15/0.15，标注铜盘近似开窗。
- 新增仅FPC启用的过孔外径到异网线规则0.10/0.10。
- FPC走线/铜盘到板边统一0.30/0.30，字符极限0.10/1.0/0.15；不受PCB成型及铜厚极限覆盖影响。
- 清除未知FPC极限的PCB继承值及来源，避免将硬板能力误报为柔性板能力。
- PCB多层1oz线宽/线距0.09、2oz双面0.16/多层0.15、V割板边0.40、过孔孔边间距0.20、
  插件孔双面/多层极限0.18/0.15已正确，本次保持并增加逐档参数化回归。

PCB多层1oz插件孔焊环：能力摘录建议0.20、极限0.15；当前推荐阈值保留历史更保守的0.25，
矩阵将其标为H，不能把0.25说成能力页多层建议原文。
`drill_to_board_edge` 目录阈值仍为历史近似C 0.30 / V 0.40，运行时优先借用已解析铜边规则；
因此FPC实际使用0.30，极限仍为null。新规则 `via_track_clearance` 仅随FPC加载，
现有 `rules` CLI只列standard/1oz目录，FPC与2oz的完整解析结果以本矩阵及 `load_rules` 为准。

## 原有疑似 FPC 命名提示与实板复查（2026-12-05）

`--profile auto` 仍只按铜层数选择 2/4/6layer，`--process` 默认仍为 `standard`。
新增识别只作提示，**不自动切换工艺、不改变违规、分级或修复计划**。`check` / `fix`
的中文输出提示“疑似软板，建议 --process fpc 复查”并逐项列出依据；JSON 新增
`process_notice` 和 `process_evidence`（每项包含 `source`、原始 `value`、命中 `keyword`）。
提示不计入违规数，`--tier limit` 过滤后仍保留。多 PCB 工程按板输出；显式选择 profile
不屏蔽工艺提示。已指定 `--process fpc` 时不再提示复查。

本次实际核实、采用或排除的信号如下：

| 信号 | 文件中实际可得的依据 | 本次用途 |
| --- | --- | --- |
| PCB 名 | 02 的 PCB `META.title` 为 `Strap FPC A - PCB`、`Strap FPC B - PCB`；06 为 `fpc-f04`，解析为 `board.pcb_name` | 命中 `FPC`，作为逐板提示依据 `pcb_name` |
| 工程文件名 | `02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2`；`06-F04-八通道软板-原理图+PCB.epro2` | CLI 取输入路径最后一级名称，分别命中 `FPC` / `软板`，作为 `project_name` 依据；不扫描父目录 |
| 命名通用规则 | `FPC` / `flex` 大小写不敏感，英文关键字两侧不得紧邻英文字母（下划线、数字、空格等可作分隔）；`软板` 按中文子串匹配 | 支持 `Strap_FPC_A5`、`fpc-f04`、`Flex board`；不将 `reflex` 或元件/连接器名称当作板工艺证据 |
| 铜层数 | 两份文件中的全部三块 PCB 均检测到铜层 1、2 | 仅选择 `2layer`；双面本身不能说明是否软板 |
| 叠层材料 | 原始 PCB `LAYER_PHYS` 既有空/缺失材料，也有 `FR4`；02 有空对象记录，06 的 FR4 项 `thickness=0` 且 `isKeepIsland=false` | 不作为可靠软板或硬板判据；不能推翻板名提示 |
| 叠层厚度 | 02 原始厚度字段含 `1.063`、`0.472`、`0.984` 及零/缺失；06 含 `1.379`、`1.378`、`0.394` 及零；当前 Board 未保留物理叠层/成品板厚 | 不把原始值直接解释为 mm 成品厚度，不求和、不引入“薄板即软板”的未核实阈值 |

规则层 API `check(board)` 可以使用保留的 PCB 名；CLI 额外提供工程路径末级名称。
Board JSON 当前不保留原生 PCB 名/物理叠层，因此 CLI 检查该格式时可用其文件名提示。
无匹配名称则不加字段；提示属于命名启发式，仍需人工确认实际订板工艺。以下保留原有 `process_notice` 行为；
新增的结构化 `profile_hint` 及证据扩展见本文末尾“FPC 工艺只读对照”。

以下数字来自本次对现场原文件实际运行 `check` 的 JSON 输出，而非旧报告或估算。
现场没有名为 `${FIELDTEST_DIR}/02`、`06` 的目录，实际输入为上述两个前缀文件。
复现命令如下，第一条省略 `--process` 即默认 standard：

```bash
python -m dfm_agent check ${FIELDTEST_DIR}/02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2
python -m dfm_agent check ${FIELDTEST_DIR}/02-OpenEMG_v0.01_Strap_FPC_A5B1.epro2 --process fpc
python -m dfm_agent check "${FIELDTEST_DIR}/06-F04-八通道软板-原理图+PCB.epro2"
python -m dfm_agent check "${FIELDTEST_DIR}/06-F04-八通道软板-原理图+PCB.epro2" --process fpc
```

全部沿用默认 auto / 1oz / cnc，未启用 heuristics 或 tier 过滤，全部选择 `2layer`。

| 实板 / PCB | standard 总数 | standard 低于极限 / 低于推荐 | fpc 总数 | fpc 低于极限 / 低于推荐 |
| --- | ---: | ---: | ---: | ---: |
| 02 / Strap FPC A - PCB | 71 | 14 / 57 | 135 | 18 / 117 |
| 02 / Strap FPC B - PCB | 93 | 0 / 93 | 177 | 9 / 168 |
| 02 合计 | 164 | 14 / 150 | 312 | 27 / 285 |
| 06 / fpc-f04 | 253 | 28 / 225 | 101 | 0 / 101 |

| 实板 / PCB | 规则 ID | standard | fpc |
| --- | --- | ---: | ---: |
| 02 / A | `min_via_hole` | 42 | 42 |
| 02 / A | `min_via_annular_ring` | 0 | 64 |
| 02 / A | `copper_to_board_edge` | 2 | 2 |
| 02 / A | `drill_to_board_edge` | 12 | 12 |
| 02 / A | `via_board_edge` | 15 | 15 |
| 02 / B | `min_via_hole` | 84 | 84 |
| 02 / B | `min_via_annular_ring` | 0 | 84 |
| 02 / B | `copper_to_board_edge` | 7 | 7 |
| 02 / B | `via_board_edge` | 2 | 2 |
| 06 | `min_clearance` | 252 | 100 |
| 06 | `silk_on_board_edge` | 1 | 1 |

其余规则本次均为零。06 切换后减少 152 条线距命中，但仍有 100 条；FPC 1oz
线距独立极限未知，因此不能从 `below_limit=0` 推断全部可制造。
02 的孔径均为 0.25mm，仍低于两工艺的推荐值 0.30mm；42/84 条全部为
`below_recommended`。双面孔径极限由 standard 的 0.15mm 改为 FPC 的 0.10mm，
这批孔在两者下均未低于极限。FPC 推荐外径/焊环要求还产生 64/84 条额外命中，
所以不能将选择 FPC 等同于消除告警。

FPC 阈值、未知极限及官方来源全部沿用 `dfm_agent/rules/fpc.json` 已标注的
[嘉立创能力页](https://www.jlc.com/portal/vtechnology.html) 和已有规则加载逻辑，
本次未修改配置或新增任何制造阈值。

### 网络名大小写身份诊断

解析模型的 `net_table_names` 保存每块 PCB 原始 NET 声明拼写（V2 数组的名称字段，
V3 复合 `header.id` 的名称部分），`net_table_status` 为 `known` 或 `unknown`。
EPRJ2、旧版 ZIP、V3 EPRU/ZIP、EPRJ3/epcb2 共用此证据；无声明或存在无法读取的声明时为
`unknown`。绝不从图元名、相接坐标或其它 PCB 推造 NET 表。Board JSON 往返保留这两个字段，旧 JSON 默认为 unknown。

默认大小写敏感比较及违规计数保持不变。如果一条电气间距违规的两端名字不同、casefold 相同，
且本板 NET 表中该 casefold 恰有一个不同拼写，则增加 `net_identity: "suspected_same_net"`，
`net_identity_evidence` 保存两端对象、两原始名、规范名和 NET 表唯一匹配证据。
这表示强疑似同网，仍需编辑器 DRC 确认。孔距、丝印和阻焊等物理间距不会因此标注或豁免。

单板检查和每板 `check` JSON 提供 `net_name_conflicts` 列表（无差异时为空）；多板顶层在有 NET 表证据或
拼写差异时汇总该列表并带 `pcb`，全为 unknown 且无差异时保留原有聚合结构。
列表包含 `original_names`、`declared_names`、`canonical_name`、`status` 和 `evidence`：
唯一声明为 `suspected_same_net`，多个大小写拼写声明为 `ambiguous`，无声明匹配为 `unknown`。
重复的完全相同声明不构成歧义；空网络名不参与身份推断。文本摘要和 HTML 报告展示诊断与复核提示。

`check --net-canonicalize` 默认关闭。打开后，仅在检查模型的内存副本内用每板 NET 表唯一匹配名
比较 tracks/pads/vias/polygons/pours/arcs；NET 表缺失、读取状态 unknown、该名称无匹配或其 casefold
存在多个声明时一律维持原名。其它无歧义网络仍可独立归一化。不修改源 Board 或工程，不等于编辑器确认合网。
`fix`、`guide`、`diff` 和 `report` 接受相同选项；CLI 使用有界上下文将该策略传递给其内的初检、
候选验证和最终复检，退出命令后恢复默认。修复写回仍只写获准的几何动作，不写回网络名。
Python 调用可用 `check(board, net_canonicalize=True)`；多阶段流程用
`with dfm_agent.net_identity.net_policy(True): ...`，显式传入 check 的值优先于上下文。

## 金属化半孔 / 邮票孔边缘焊盘

默认关闭半孔工艺。只有闭合外板框、明确 `plated=true`、已知圆孔或完整槽孔几何，且孔中心/槽中脊在外板框线上或穿过外板框时，才形成几何候选。采用 1e-6 mm 数值容差；仅孔壁靠近或越过板边、内槽孔、板角接触、未知孔形/镀铜状态均不豁免。未选择工艺时，相关普通孔边/插件孔焊环违规仅增加 `hint`，计数与数值保持不变。

显式选项示例：

```sh
python -m dfm_agent check project.epro2 --process-option castellated
```

`check`、`fix`、`guide`、`diff`、`report`、`try` 均接受此选项。CLI 有界上下文将策略透传到初检、修复候选安全闸门、写回后的独立复检和报告/差异；退出时恢复。`try` 通过有界环境变量 `DFM_PROCESS_OPTION=castellated` 传给子命令（也可供显式外部调用继承），结束后恢复原环境。半孔启用时，对含候选的修复采用整板复检，避免局部规则子集丢失半孔参数或邻孔。`guide` 提供嘉立创EDA焊盘/板框定位、测量及下单选择半孔工艺的步骤。

仅 `--edge cnc` 下，满足已配置官方最小孔径且孔中心在板内/板边的确定候选，以每孔一条 `castellated_hole_review` 替代 `drill_to_board_edge` / `min_pth_annular_ring`；其它规则仍执行。小于最小孔径的候选保留普通违规，并报告半孔孔径失败。半孔复核始终是人工工艺复核项（`tier=process_review`），不是自动修铜动作或制造通过证明。

依据 [嘉立创 FR4 能力页](https://www.jlc.com/portal/vtechnology.html)、[制造工艺要求](https://www.jlc.com/portal/1/serviceGuide)及其中链接的[半孔板设计说明](https://www.jlc.com/portal/server_guide_4068.html)：孔径≥0.5 mm，孔边间距≥0.5 mm，单板尺寸≥10×10 mm、板厚≥0.6 mm；半孔边到板边 L≥1 mm，保留侧单边焊环推荐0.25 mm、极限0.18 mm，半孔边必须CNC成形。serviceGuide 对尺寸使用“大于10MM”，能力页/专文使用最小10×10 / ≥10，边界需厂家确认。参数及来源存于 `jlc_default.json` 的 `drill_to_board_edge.castellated`，没有更改任何原有阈值。

专用报告检查实际孔短轴尺寸及相邻候选孔壁最小间隙（槽孔用 capsule）；对同心圆形铜盘和圆孔可确定的保留侧焊环，单独按半孔依据检查。槽形/偏孔/方盘的保留侧焊环、L方向、板厚、实际单板尺寸、铜完整性、表面处理和拼版成形等列人工复核，不以未知模型量冒充检查通过。官方允许圆形和椭圆形半孔，特殊外偏孔及长槽仍需厂家确认。FPC不套用此组FR4参数，保留普通检查并提示人工确认。没有官方依据的参数不设经验数值门槛。

孔中心位于板外的特殊设计：官方专文要求孔径大于1.5 mm且至少1/3孔在板内。当前不自动证明该比例，保留普通检查并增加专用人工复核，避免把所有跨边槽孔直接放行。

`--edge vcut` 且识别到半孔候选时，无论是否开启专用替代，都逐孔报告 error 级 `castellated_requires_cnc`（`tier=process_incompatible`），保留普通孔检查，不自动豁免；`check --tier limit` 仍显示此工艺错误。c244 的 `guide-castellated-visible.txt` 与 `244b-guide-castellated.html` 保存[官方专文](https://www.jlc.com/portal/server_guide_4068.html)原文：“半孔边不可做V割成形（因为V割会拉铜丝，造成孔内无铜），一定要锣空（CNC）成形。” 同文允许“V割拼板（仅限非半孔边V割）”。本工具的 `edge` 是全板选项，不能表达逐边加工；该错误要求确认半孔边的CNC方案，不表示禁止非半孔边V割拼板。错误携带原文与URL；不将工艺类别伪装为数值间距失败。

半孔后处理实现已由 codex247 重构为规则引擎显式 `PostProcessor` / `post_processor_policy` 钩子，按已解析规则及当前 process/edge 处理已分类违规；不扫描模块或替换 check 别名。候选涉及半孔启用或 V割时采用整板安全复检，计划缓存校验钩子上下文；空元组可显式禁用钩子，默认无钩子保持原路径。四种 05 完整输出与 codex246 全等，详见[05 实测表](field-test-3.md#05-半孔四种情况codex246247)。

文字高度变化会刷新旋转/镜像后的近似 bbox；默认 `increase_silk_height_move` 原子增高并平移，8 方向、1 mil 网格、欧氏位移≤2 mm。量化后经过几何闸门及整板新增违规检查，写回高度与坐标后再重解析核对。fieldtest3 06 的 codex248 历史副本 **202→62**、新增 **0**；codex257 修复后默认试算为 **202→62**，详见第三轮报告的 HEAD 复跑表。codex248 的 bbox 修正后保守保留 text:83 的一条重叠，未达 61，详见[06 实测](field-test-3.md#06-文字增高平移事务codex248)。这是近似字体包络，仍需编辑器复核。

## 图片障碍、靠边文字平移与旧 EPRO 写回

IMAGE 作为文字移动的保守障碍保存在 `parser_info.image_envelopes`，含源身份、源层、变换、known 与 `bbox_mm`。已知尺寸以起点正负完整宽高扩展，经过局部镜像、旋转及封装坐标变换取轴对齐包络；底面封装换层。候选文字完整包络须避开同层图片矩形；该矩形不作为走线参与规则统计。缺字段、未知字段、非正或非有限尺寸、未知 mirror、截断 IMAGE 等无法建立可靠包络时，整板保守拒绝文字移动。V3 识别已知外观字段仍保留 `V3_UNSUPPORTED_IMAGE` 与 coverage 缺口，图片障碍不等于已实现图片自身 DFM 检查。

`silk_on_board_edge` 的文字目标接入 `move_silk_text`，显式复核目标规则消失；保持 0.2 mm 板边裕量、8 方向、1 mil 网格、欧氏位移最多 2 mm，以及焊盘、阻焊、邻字、板框和整板新增违规闸门。封装线条不进入文字平移入口。文字增高后同步刷新 bbox；不能用旧小包络放行候选。

旧版 `.epro` writer 已支持现有 `translate_silk` 的 STRING / 可见 ATTR 坐标写回，允许负坐标；仅修改对应文字位置。codex253 首轮 08 默认真实副本 **83→71、新增 0**，包括 5 个图片避让移动及 7 个原有出板文字平移；后 7 个收益来自补齐旧 EPRO 写回。仅执行 5 个图片避让动作的独立副本为 **83→78、新增 0**。第二轮 08 靠边 Q1 / U4、第三轮 04 第二板 BUCK 均有落盘复检证据，见[第二轮](field-test-2.md)与[第三轮](field-test-3.md)。这些仍是离线近似规则结果，原生编辑器 DRC 待验证。


## 已知限制：文字尺寸为近似包络

解析器已修正文字包络的变换顺序：局部 origin 对齐、旋转、按底层与显式 mirror 的异或关系反射，再平移至锚点；旧数组 STRING / ATTR 的 mirror 与 reverse 字段分别读取。此修正解决位置与方向问题，字符推进仍约为 0.7 倍字高并外扩半笔宽，尺寸不是字体实际笔画边界。

`text_box` 改用解析器包络的候选经过 codex259、codex262 两次评估均被拒，当前没有采用该候选。第一次评估暴露新增边界告警和不必要移动；在变换修正后再次评估，尺寸近似仍偏大，继续产生已由客户端参考确认的板边误报。例如 RA6E2 的文字解析器距边 0.106261 mm，客户端参考距边 0.569234 mm，近似框跨越了 0.20 mm 阈值。总违规数下降或离线修复新增为零，均不足以证明候选准确；消失项也未全部证实为误报，故保留现行规则。

制造判定与移动安全门使用的近似几何仍有差异。已有安全门也可能保守拒绝可行候选或驱动不必要移动；缺少完整字体和障碍物参考，不能宣称全部移动必要。离线复检不替代编辑器字形、原生 DRC 与制造验收。

## FPC 工艺只读对照（codex267）

`check`、`report`、`guide` 在 auto + standard 且有 FPC 迹象时新增 `profile_hint`，
默认违规、分级和修复结果不变。提示列证据及其强弱，建议按订单确认 `--process fpc`
与 `--copper 1oz` / `0.5oz`，对同一输入 PCB 以这两档实际只读复检，展示消失、保留、
新增和分级变化数，以及新增规则分布（包括反向增加的过孔焊环）。这些是工艺适用性
对照，不是已修复数；guide 对照的是输入板，不是 guide 修复试算后的几何。

三条命令均可加 `--profile-compare fpc`，即使没有迹象或显式选了 profile，也输出完整
逐规则/对象对照；JSON 中 `comparisons[].rows` 保留 before/after 全部检查数据。
每块 PCB 独立比较，键为同一解析板内的规则、对象及重复序号，不跨板合并。
`--tier limit` 仅过滤默认清单，对照始终使用完整检查结果。

解析证据边界已逐一核对：PCB 名、工程末级文件名（不扫描父目录）、层名称中的
FPC/flex/软板/柔性以及自定义“补强”只作弱证据，不推断订单。`board.layers` 保留名称，
不保留启用状态或层类型；普遍存在的 `Top/Bottom Stiffener Layer` 预设名称不作证据。
Strap 的自定义“补强-F/B”是弱线索；`parser_info.unknown_primitives.FPC_FILL` 计数
则能证明出现过该原生图元类型，但其几何未受支持，不代表补强已经合规。
LAYER_PHYS 在旧格式仅有忽略计数、V3 转换时被丢弃，介质、厚度及覆盖膜属性均未进入
Board，当前无法据此判断 PI/聚酰亚胺、FR4 或成品厚度。不得将缺失信息当作刚性板证据，
也不得把预设补强层误判成所有工程都是 FPC。使用编辑器叠层和订单核对这些信息。


codex267 对实际落盘副本的 **25 工程 / 31 PCB / 1411 条**默认 violations 数组逐条比对不变，输入散列不变；仅首轮 02（两板）、06 出现 `profile_hint`，其它 23 工程无提示。对同一输入的实际对照如下，不是阈值估算或修复结果：

| PCB | 默认 | FPC 1oz | FPC 0.5oz | 反向影响 |
| --- | ---: | ---: | ---: | --- |
| F04 | 225 | 101 | 1 | 两档无新增，分别消失 124 / 224 条 |
| Strap A | 42 | 106 | 106 | 两档均新增 64 条 `min_via_annular_ring` |
| Strap B | 15 | 99 | 99 | 两档均新增 84 条 `min_via_annular_ring` |

不得按告警最少者自动选择铜厚。`profile_hint` 由 CLI 展示适配器及 HTML 报告渲染器附加；MCP `dfm_check` / `dfm_manual_guide` 未接入该适配器，`dfm_report_html` 复用渲染器，auto 档位且有保留迹象时可显示自动提示。显式 `--profile-compare fpc` **仅 CLI**；MCP 的 `process=fpc` 单次检查不等于完整逐项对照。
