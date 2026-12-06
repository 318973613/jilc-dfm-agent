# 人工修复清单

`guide` 对工程先运行与 `fix` 相同的离线修复试算，再以最终整板复检的剩余违规生成中文清单。工程不会被修改，默认不接受需要人工确认的位移；`--accept-moves` 可试算确认位移后的剩余违规。无需启动嘉立创EDA或联网。

安装后在可写临时目录中执行；`guide-demo`、`guide-demo-v3` 须为全新目录：

```bash
python -m dfm_agent try -o guide-demo
python -m dfm_agent try --format eprj3 -o guide-demo-v3
dfm-agent guide guide-demo/demo.eprj2
dfm-agent guide guide-demo-v3/demo.eprj3 --pcb 1 -o guide.md
dfm-agent guide guide-demo/demo.eprj2 --format html -o guide.html
dfm-agent guide guide-demo/demo.eprj2 --format json -o guide.json
python -m dfm_agent guide guide-demo/demo.eprj2 --pcb 1
dfm-agent guide guide-demo/demo.eprj2 --accept-moves -o guide_moves.md
dfm-agent guide guide-demo/demo.eprj2 --accept-moves track:1,via:1 -o guide_selected.md
```

此演示默认清单剩余 **2** 条，确认全部或上述两个对象的位移后剩余 **0** 条。

支持现有解析器可读取的工程以及 Board JSON。`--pcb` 使用从 1 开始的板序号或板名；不指定时各板独立试算，在同一文件中分别列出。默认输出 Markdown 到标准输出；`.html` 输出可直接浏览的独立 HTML；`--format json` 输出完整结构数据，`.json` 后缀也可自动选择 JSON。显式 `--format` 优先于文件后缀。

HTML 单页沿用报告的配色与卡片样式，内嵌 CSS / JavaScript，无外部字体、脚本或网络请求，可离线打开；支持系统深色模式与移动端阅读。`--format html` 也可输出到标准输出，`.html` / `.htm` 后缀可自动选择 HTML。

| 页面区域 | 说明 |
| --- | --- |
| 顶部摘要卡 | 每块 PCB 独立显示剩余条数、类别数、低于加工极限条数及试算配置。 |
| 类别汇总表 | 显示条数、严重度与操作要点，点击类别跳转到对应分组；手机上转为逐行卡片。 |
| 折叠条目 | 按类别汇集，点击每条展开完整证据与人工步骤；低于加工极限的条目明确标为优先。 |
| 复制定位坐标 | 复制该条违规定位点的 mm / mil 坐标，保留解析器轴向；无定位点时禁用。浏览器拒绝自动复制时显示可选中的坐标供手动复制。 |

`--accept-moves` 与 `try` / `fix` 复用同一套确认位移与安全闸门逻辑：不带值接受所有可接受建议，也可指定从 0 开始的 `track:N,via:N`。仍仅在内存中试算，不写回工程；执行清单前须在工程副本中落实相同的已通过动作。

清单只列最终复检仍存在的违规，包含 `manual_review`、回滚的动作和无法计算位移的建议。已经消除的违规不会再次列入。原因按规则与对象匹配，位移建议基于修复后的几何重新计算，避免排序和前后几何变化导致错配。

## 在编辑器中执行

先在工程副本上落实 `fix` 已通过的动作，再按清单处理剩余问题。若希望检查已经写回的工程，使用 `--as-is` 直接检查副本；默认模式仍会再做内存修复试算，不能代替真实落盘结果。若人工更改了布局，应重新生成清单，不要继续使用旧坐标。

Markdown 正文优先列出 `below_limit`，随后是其余严重度，再按规则类别分组；HTML 按汇总表的类别顺序分组，类别内优先列出低于加工极限的条目。每条包含：

- 规则中文名、类型、对象索引、可用的原生 ID、网络、层、元件及对象坐标。
- 违规定位点与对象折点（超过 6 个时仅显示前 3 个及总数，违规定位点始终保留；JSON 保留完整折点），单位为 mm，同时给出 mil（1 mil = 0.0254 mm）。坐标沿用解析器轴向。`track:26` 等对象索引从 0 开始，与编辑器原生 ID 不同；未提供原生 ID 时可按网络、层和坐标定位。
- 实测值、推荐阈值、独立加工极限及其来源；缺失数据明确显示“未提供”或“无独立依据”。
- 修复动作或建议中的原因，重复分句只显示一次，保留额外限制说明。无法计算时给出原因和定性操作，不推测位移量或方向。
- 按类别给出的操作，例如调整属性、移动标识、局部重布线、检查封装/焊盘或阻焊开窗。可计算建议保留现有算法提供的位移、目标坐标和参考对象；折线建议列出折点及涉及的链路。
- 原样沿用剩余违规的 `consequence`；附带规则来源、规则说明与近似计算限制。不会补写工艺风险或制造数据。

可计算位移仍需人工确认并检查其他间距、网络连接及元件关联。若走线端点焊盘/过孔本身间距不足，需要调整封装、焊盘尺寸或器件位置，单移走线中段不能解决。近似筛查须在编辑器中核对实际轮廓。每次修改后重新检查。

## 汇总与数据接口

明细之前按类别列出汇总表，包含条数、严重度与一句话人工操作要点；覆盖范围提示用中文说明未检查的图元和数量。Markdown 保留原始文字，不作 HTML 实体转义；HTML 输出单独转义。

末尾列出各规则数量及预计工作量的相对排序：封装/布局/开窗调整优先排期，其次局部重布线、标识或规格调整，最后属性调整；同档按条数降序排列。不估算分钟、工时或精确编辑次数。一个对象可能有多条违规，一次编辑也可能消除多条违规。此排序用于排期，处理严重度仍以正文为准。

Python 接口：`build_guide(board)` 返回单板字典，`render_markdown(guide)` 生成 Markdown，`render_html(guides)` 将单板字典列表渲染为一个独立 HTML 页面。可通过关键字传入现有 `rules_path`、`profile`、`edge`、`process`、`copper`、`accept_moves`（默认 `None`，空字符串表示全部确认）；CLI 使用现有默认配置（自动层数、1oz、CNC、standard）。JSON 顶层包含输入 `source`、独立单板 `pcbs` 数组和总条数 `total`。每板包含 `items`、试算前数量、配置及 `summary`；每条保留原始违规证据并增加 `objects`、`position`、`cannot_auto_fix`、`suggestion`、`manual_steps` 等字段。

清单覆盖现有检查器可计算的范围，不代表未解析图元或未建模工艺已通过制造审核；解析警告与规则中的近似说明仍适用。

## 半孔工艺与默认文字事务

CLI `guide` 支持 `--process-option castellated`，与 `check/fix/diff/report/try` 一致继承半孔策略，候选修复采用整板复检。CNC 的专用项 `castellated_hole_review` 为人工复核 warning，清单给出嘉立创EDA焊盘属性、孔形/孔径/镀铜、板框定位、保留侧铜测量、CNC 拼板与下单选择半孔工艺的步骤。V割候选报告 error 级 `castellated_requires_cnc`，保留普通检查，并展示官方依据及操作步骤；全板 edge 无法表达逐边加工。参见[规则与边界](rules.md#金属化半孔--邮票孔边缘焊盘)。

默认文字修复试算包含增高＋短距平移原子事务，不需要 `--accept-moves`；该选项仍用于铜图元建议位移。量化后高度和位置必须通过全部几何闸门、整板新增违规检查与写回重解析核对。codex248 的 fieldtest3 06 真实副本为 **202→62**、新增 **0**，相对旧修后 **63→62**；未达到 61 的保守拒绝原因见[06 实测](field-test-3.md#06-文字增高平移事务codex248)。清单仍可能保留无法在 2 mm 内安全移动的文字，不将近似 bbox 当精确字体或原生 DRC 证明。

## 孔/焊环联合处置卡

`min_pth_annular_ring`、`drill_to_board_edge`、`pth_hole_spacing` 按共享孔关联成联合处置卡；孔距涉及的两孔及其关联告警合并在同一卡中。JSON 的 `items`、`total`、类别和严重度统计仍逐条计数，`hole_cards` 提供卡片、`coverage_count` 和完整 `items`；`hole_card_count` 是卡数，`hole_coverage_count` 是覆盖的原始告警数，两者不可混用。MD/HTML 每张卡只显示一次，卡内保留全部原始规则、尺寸、阈值、来源、近似限制和写回拒绝原因。

卡片复用半孔检查器的候选识别，先复核孔中心/槽中脊、金属化和板框。半孔候选先核对模块接口、下单选择半孔工艺，再执行 `check <工程> --process-option castellated --edge cnc`；未确认工艺前保持孔位。候选卡不提供向板内移动建议，也不把专用复核当作放行；默认 check 告警和阈值不变。

普通孔按证据给出嘉立创EDA焊盘属性中的外径、孔径操作。同心圆孔列出 `D≥d+2r` 推荐尺寸；槽孔、偏孔、非圆盘或形状未知时要求测量各侧焊环。孔距列实际孔中心和圆孔中心距目标，先核对器件安装图；整组件平移不能解决同组件内部孔距。孔边先确认外伸接口、安装孔和机壳约束，确认可移动后才修改安装孔位置。所有修改须在副本中重新铺铜、DRC、DFM 及机械复核。

落盘结果与 writer 审计可通过以下方式关联（全部只读）：

```bash
dfm-agent guide fixed.epro2 --as-is --writer-audit fix.json -o holes.json
dfm-agent guide fixed.epro2 --as-is --writer-audit fix.json -o holes.md
dfm-agent guide fixed.epro2 --as-is --writer-audit fix.json -o holes.html
```

`fix.json` 是生成该副本的 fix JSON 输出，CLI 核对其 `writeback.output` 与输入工程路径，并按原 PCB 序号匹配多板结果；不匹配时报错。审计文件仅提供归因，告警始终来自对当前输入的直接 check，不沿用旧 verification 的计数。`--as-is` 不能与 `--accept-moves` 同用，`--writer-audit` 必须配合 `--as-is`。共享封装多实例写回被拒的项目仍标为“落盘仍未修”，保留 writer 原因，不能因 planner 标记 applied 就消失。审计路径相同不证明内容未变，工程改动后应重新生成审计和清单。

Python 接口对应 `build_guide(board, as_is=True, writer_audit=<该PCB的fix结果字典>)`；调用者负责提供匹配的 PCB 审计。每条 `original_violation` 保留原始告警；`state` 区分 `input_check` 与默认 `fix_simulation`。联合卡只是组织人工处置，不是自动修复或制造误报豁免。

### 铜冲突处置任务卡

`min_clearance`、`pad_track_clearance`、`min_track_width` 的剩余告警按同一 PCB
共享走线/焊盘/过孔做并查集关联，JSON 提供 `copper_cards`、`copper_card_count`、
`copper_coverage_count`。FPC 与网络大小写候选也保留入卡，覆盖数等于三类原告警总数。
卡内列出全部对象定位信息、原始告警（含极限级/推荐级、阈值及来源）、不能自动修复原因、
已有建议和 EDA 操作顺序；网络大小写候选另附 net identity 证据，无声明/歧义时不推断同网。

一般先确认网络身份和极限级问题，再评估推荐级；需要加宽时先核对通道，通道不足则先绕线再加宽，
随后调间距，必要时换层。铺铜缓存/圆弧证据不足时先在原生编辑器重铺铜、DRC 和测量。
修改后复核连通、差分/阻抗与新增违规。卡片只组织任务，不改变原始 `items`、计数或检查规则，
逐条清单仍保留。HTML guide 与 report 复用同一卡片生成和展示函数。

卡片 ID 由 PCB 身份/序号、对象引用、原生映射及当前坐标生成，只用于当前输入副本内定位，
不保证跨几何修改稳定；不同工程须连同输入路径识别，编辑后重新建卡。
共享对象集合不保证空间独立，也不代表已完成修复。对真实落盘结果使用 `guide <副本> --as-is`，
不要用再次修复试算替代落盘检查。

## 实测口径与 FPC 对照

codex268 对 12 个含目标规则的历史工程 / 15 PCB 验证 **186 张孔卡覆盖 391 条**（焊环 224、孔边 96、孔距 71）；f3-05 为 **80 张半孔卡覆盖 160 条**。输入直接 check、原始 items 与卡内明细逐条对应，合卡不减少原告警。

codex270 对 25 工程 / 31 PCB 的实际落盘副本使用 `as_is=True`，三类铜告警 **746 条组织为 101 张卡**。单独排除 FPC 与 54 条大小写候选后，重新关联为 **468 条 / 73 张卡**（极限级 273、推荐级 195）；这是分析口径，产品不会删除 FPC 或大小写候选。默认检查仍为首轮 472、第二轮 319、第三轮 620，共 1411 条。

CLI `guide` 支持 `profile_hint` 和 `--profile-compare fpc`，对照同一输入 PCB 的 FPC 1oz/0.5oz 真实只读 check，完整列出新增、消失、保留与分级变化；默认清单仍按原工艺生成。对照输入几何与默认 guide 的修复试算几何须分别理解，不把对照减数视为已落盘修复。25 工程默认结果不变，仅首轮 02、06 出现提示。叠层、铜厚和订单须人工确认，详见[规则与证据](rules.md#fpc-工艺只读对照codex267)。

```bash
dfm-agent guide fixed.epro2 --as-is --profile-compare fpc -o input-compare.html
```

`--as-is`、`--writer-audit`、`--profile-compare` 当前**仅 CLI**；MCP `dfm_manual_guide` 未暴露这三个参数，仍生成内存试算后的清单。MCP 可返回联合卡数据，但不能据此称已支持落盘清单模式。
