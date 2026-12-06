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

先在工程副本上落实 `fix` 已通过的动作，再按清单处理剩余问题。若只希望从已经写回的工程生成清单，可将修复副本作为输入。若人工更改了布局，应重新生成清单，不要继续使用旧坐标。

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
