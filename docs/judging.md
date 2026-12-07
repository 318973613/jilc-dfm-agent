# 评审速览

核对日期：2026-12-07（UTC）。实测采用监督方 c324 在提交 `ead166f` 上的复跑：25 工程 / 31 PCB 全部从原始工程真实写回并独立 check，三轮分别 **1393→462 / 744→319 / 1248→616**，新增/升级均为 **0**，默认修后合计 **1397** 条，原件 SHA-256 25/25 不变。`8843d5b` 修正 V3 POURED 填充缓存尺度：此前缩小 10 倍；codex285 核对仅消除 13 条误报 `keepout_violation`（f1-04 −9、f3-06 −4），没有放宽规则。故首轮修前 1402→1393、第三轮 1252→1248；第二轮仍为 744。首轮 accept-moves 本轮未重跑，历史 codex264 的 1402→469 仅作对照。f3-05 仍保留 4 项共享封装写回拒绝。外部 c324 原始 JSON 与 runs.json 未随仓库发布；本次文档同步仅运行指定文档测试与 ruff。状态统一为“已验证 / 离线已验证 / 部分验证 / 待桌面验证 / 待外部key”。文档、mock、格式校验与离线规则通过均不能替代桌面原生 DRC 或制造验收。

## 最新能力与证据边界

人工确认位移 `--accept-moves`、解析器畸形输入健壮性、HTML 建议位移展示、保守丝印文字平移 `silk_move` 与实板 08 号工程 fix 性能的状态、复现命令及证据见 [README 目标验收表对应行](../README.md#目标验收表)（本机存档链接需在原验证环境查看）。

- 历史新增的覆盖完整性、槽孔胶囊模型、网络名大小写身份诊断与推荐来源选择，其原验证范围、实测口径及边界见[验收表](#要求与证据)。默认网络比较仍大小写敏感，推荐来源仍为 `serviceguide`；两个显式选项带来的降数不视为物理修复或桌面 DRC 通过。
- [在线体验页](https://318973613.github.io/jilc-dfm-agent/)已上线，可免安装查看报告与修复对比；自己的工程使用本地 CLI。
- [准确度基准](accuracy.md)：12 条规则、900 个受控几何样本，TP=600、TN=300、FP=0、FN=0。原文限定：“这是受控样本的条件准确度，不代表生产板准确率或制造良率。”本次未观察到误判不证明真实工程没有误判。复现为 `python scripts/accuracy_bench.py`；默认写入该文档，可加 `--output /tmp/dfm-accuracy.md`，本次未重跑。
- **真实板端到端：离线已验证，桌面DRC待验证。** 8 个工程默认 **1393→462**，新增违规 **0**；`--accept-moves` 本轮未重跑（历史 codex264：1402→469），所有原件 SHA-256 不变。[逐工程报告](field-fix.md)记录默认 917 项真实写回，08 为 83→70 且副本已复检；当前默认结果来自 codex289 的真实写回与独立复检，动作数按原始 JSON 统计。
- 解析器文字包络变换已修正，V3 defaultPad 焊盘尺寸支持有限写回；`text_box` 改用解析器包络两次评估均因尺寸近似偏大导致误报等原因被拒，当前未采用。见[规则限制](rules.md#已知限制文字尺寸为近似包络)。
- 第二轮公开工程实测：codex289 全轮重跑，9 个有效工程 / 12 PCB，默认落盘口径 **744→319**，逐工程值见[逐工程报告](field-test-2.md)。01 空工程排除。
- 第三轮公开工程实测：codex289 全轮重跑，8 工程 / 9 PCB，默认落盘口径 **1248→616**，共享封装拒绝与覆盖限制见[第三轮报告](field-test-3.md)。
- 新增 `31fd911` 丝印移动板框凸性缓存、`7003ac7` 最短平移提前退出与板框索引、`ffc03c0` 最近线段查询缓存 AABB 线段树。`3ef6254` 新增几何坐标感知的深拷贝 memo、过孔到板边 AABB 树、走线到铜多边形复用精确几何索引、矩形包围盒丝印约束角点选取。`a4291e9` 新增板框准备结果与文字包围盒出板/边界距离的有界 LRU 缓存，以及单次提案事务内焊盘包围盒索引。`0271d94` 新增过孔间距按坐标与线宽快照缓存走线空间索引、复用板框距离树，并用铺铜空间索引减少走线/铺铜、铺铜/铺铜、焊盘/铺铜无关配对。`b47f639` 扩展深拷贝 memo，覆盖铺铜轮廓/填充中嵌套的数值坐标叶列表。此前 c312 在 `b47f639` 上复跑的全部 JSON 与写回副本相对 c309 基线逐字节一致（c309 在 `0271d94` 上 fix 合计 328.0 秒）。`dc45187` 优化手工建议的重复间距计算、过孔扩孔判定的铺铜空间筛选、走线缩颈的线段距离缓存与包围盒剪枝，以及丝印移动的板框缓存与约束惰性计算。监督方 c315 的全部 JSON（输出目录归一化后）与写回副本相对 c312 基线一致，写回副本逐字节一致；c312 fix 合计为 313.6 秒。`52ae19e` 在修复事务内复用 keepout 报告，并按板框与孔脊线坐标缓存钻孔最近边、距离及板内判断。监督方 c318 的全部 JSON 与写回副本相对 c315 基线逐字节一致；c315 在 `dc45187` 上 fix 合计为 293.9 秒。`493e2da` 新增连通性比较跳过共享记录、丝印候选浅复制文字、焊盘间距用包围盒证明远处对象安全，并按不可变板框坐标缓存 prepared outline。监督方 c321 的全部 JSON 与写回副本相对 c318 基线逐字节一致；c318 在 `52ae19e` 上 fix 合计为 272.4 秒。`ead166f` 新增规则引擎、keepout 与焊盘放大检查在修复事务内复用 prepared 填充几何与精确距离结果。监督方 c324 的全部 JSON 与写回副本相对 c321 基线逐字节一致；c321 在 `493e2da` 上 fix 合计为 254.1 秒。监督方 c324 在提交 `ead166f` 上重跑 25 工程默认真实写回，fix 合计 **239.1 秒**（逐工程读取 runs.json 中 fix 步骤的 seconds，以 math.fsum 对未舍入值求和后保留一位小数，不含前后 check）。f1-01 / f1-02 / f1-04 / f1-08 分别为 **23.8 / 22.0 / 21.3 / 16.7 秒**。首轮 **1393→462**、第二轮 **744→319**、第三轮 **1248→616**，违规计数不变，新增/升级均为 **0**；单次耗时不作为普遍加速比例。[逐工程报告及输出等价性边界](field-fix.md)。
- `c3fb1ff` 修正 V3 R 路径的圆角半径：此前将半径误当作布尔方向标志，导致圆角板框丢失圆角。codex295 对 25 工程 / 31 PCB 的默认 check 审计确认，各规则计数不变；唯一完整告警记录差异是 fieldtest3 04 第 2 板的 4 条 `drill_to_board_edge`（`pad:166`、`pad:167`、`pad:200`、`pad:201`）的 `edge_segment_mm` 证据线段端点变化，`measured_mm`、阈值、分级及告警对象均不变。[半径说明与验证边界](rules.md#v3-r-路径圆角半径codex295)。
- 三轮落盘结果均见逐工程报告；历史 dry-run 基线仅作对照，不冒充本次写回结果。
- 历史 `66b4c2a` 批次记录：`9443434` 为丝印平移加入量化后边距验证及必要的向内余量；`66b4c2a` 在钻孔检查中去重完全相同的物理孔记录，保留真实近孔。试算变化还包含 `fd8d68d` 的 PTH 焊环扩径包络修正；离线降数不代表桌面 DRC 通过。
- [自动修复](fix.md)在原有线宽、过孔/插件孔焊环候选之外，新增 `min_via_hole` 孔径放大与针对 `min_clearance` / `pad_track_clearance` 的走线局部收窄（`neck_track`）；丝印覆盖 `min_silk_width`、`min_silk_height`、`silk_outside_board`：放大丝印尺寸，或将文字/丝印 LINE 按最短安全向量移入板框并留边距。规划和累计应用均检查新增违规，结束时整板审计；副本重解析要求目标消失、对象数一致且无新增违规。无法证明安全则转人工。三种支持写回的格式均有[丝印回归](../tests/test_fix_silk.py)；文字尺寸仍为近似包络，变换已修正但不代表字形边界准确，gate 通过不替代编辑器复核。
- [系统性误报排查](field-test.md#系统性误报排查)覆盖 8 个原始工程、10 块 PCB，确认并消除两条 mil 坐标量化边界误报；仅走线对走线容差调整为 1e-5 mm，工艺阈值不变。间距告警 296→294、总告警 1395→1393；640 条过孔焊环告警现归为 `below_recommended`（warning），不据此判为无法常规生产；最新两级统计见下节。顺序定向抽样不能推算总体误报率，实际订单工艺待桌面 DRC 对照。
- 项目按 [MIT 许可证](../LICENSE)开源，第三方参考资料遵循各自许可证。逐项状态和验证命令见 [README 目标验收表](../README.md#目标验收表)；本次未重跑准确度或变异基准，现场数字引用 c289 原始 JSON。

## 两级阈值与实板分级

推荐值来自[嘉立创制造工艺要求](https://www.jlc.com/portal/1/serviceGuide)，加工极限来自[嘉立创工艺能力页](https://www.jlc.com/portal/vtechnology.html)。本次按仓库[规则末节](rules.md#推荐值与加工极限分级2026-12-05)和[实板复跑末节](field-test.md#两级阈值实板复跑2026-12-05)核对，未重跑现场检查。

| 分级 | 严重性 | 判定与存档数量 |
| --- | --- | --- |
| `below_limit` | `error` | 低于有依据的加工极限：217 条 |
| `below_recommended` | `warning` | 达到极限但低于推荐值，或没有独立极限依据：1176 条 |

输入为 8 个工程、10 块 PCB，配置为 auto / standard / 1oz / cnc；总数 **1393 条**，仍按推荐值收录，修复目标不变。等于极限不属于低于极限（沿用几何比较容差）；无独立极限依据时 `limit_mm=null`，转人工复核，不能据此断言无法制造。

其中 640 条过孔焊环告警是 4/6 层过孔外径 0.40 mm 低于推荐 0.45 mm，按能力页最小外径 0.25 mm、外径须比孔径大 0.10 mm 的依据归为 `below_recommended`，未判为无法常规生产。服务指引另列的外径极限与当前能力页口径的区别见[规则解释](rules.md#推荐值与加工极限分级2026-12-05)。两级分级不消除几何近似、解析范围及实际订单工艺的限制，不替代桌面原生 DRC 或制造验收。

## 评审一分钟体验

准备好 Python 3.10+ 后，在仓库根目录运行（无需安装依赖、API key、EDA 客户端或联网）：

```bash
bash scripts/judge_demo.sh
# 可选：指定仓库外的全新输出目录（支持空格）
bash scripts/judge_demo.sh /tmp/my-dfm-review
```

Windows PowerShell：

```powershell
powershell -File scripts/judge_demo.ps1
# 可选：指定仓库外的全新目录
powershell -File scripts/judge_demo.ps1 -OutputDir "$env:TEMP/dfm-review"
```

默认在 `$TMPDIR` 下创建唯一目录；未设置时使用系统临时目录（Windows 通常为 `%TEMP%`）。
可用 `PYTHON` 环境变量选择 Python 可执行文件。已有输出目录或仓库内路径会被拒绝，所有生成文件均在输出目录内。
脚本依次运行环境自检（失败仅提示）、`try --format eprj3` 合成演示、检查（文本 / JSON / SARIF）、
修复试算、写入副本、独立复检和 HTML 报告；`try` 自身也会执行一次完整演示，保存在 `try/` 子目录。
最后的汇总表给出修复前后违规数和各输出路径，打开其中的 `report.html` 即可评审。
合成 EPRJ3 预期 **4 → 2**，剩余项需人工复核；此结果不代表原生 DRC 或制造验收。
PowerShell 脚本仅做静态测试，Windows 实机执行尚未验证。

## 要求与证据

[赛事页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)的要求来源于本仓库此前的联网核对，本次仅核对仓库代码与历史，不重新验证赛事规则或远端状态。当前规则以主办方发布为准；“至少两家模型实测兼容”是本项目的进一步目标，不据预设端点推算厂商数或得分。

| 要求或目标 | 状态 | 仓库证据及边界 |
| --- | --- | --- |
| 半孔识别与 `--process-option castellated` | 离线已验证；制造工艺部分验证 | codex246/247：05 CNC 默认 **828**、开启后 **788**；80 个候选仅 60 个可替代普通孔边/焊环项，20 个板外中心候选保留普通项；复核为 warning / `process_review`，不等于制造通过。[四种情况](field-test-3.md#05-半孔四种情况codex246247) |
| V割半孔 `castellated_requires_cnc` | 离线已验证 | 识别到候选即逐孔 error / `process_incompatible`，无论是否开启半孔替代均保留普通检查，`--tier limit` 仍补报；05 V割默认 **908**、开启 **988**，均有 **80** 条 error。全板 edge 无法表达逐边加工；仅禁止半孔边 V割。[规则](rules.md#金属化半孔--邮票孔边缘焊盘) |
| 文字增高＋平移原子事务 | 离线已验证；桌面待验证 | codex248：默认 `increase_silk_height_move`，8 方向、1 mil 网格、欧氏位移≤2 mm，量化后全闸门和整板复检、四种格式原子写回及重解析一致性；fieldtest3 06 **202→62**、新增 **0**，相对旧修后 **63→62**，未达 61 的保守拒绝原因见[实测](field-test-3.md#06-文字增高平移事务codex248)。字体仍为近似包络；[测试](../tests/test_text_height_move.py) |
| 半孔后处理与安全复检 | 离线已验证 | codex247：显式 `PostProcessor` 钩子，无函数别名替换；候选相关修复整板复检，缓存隔离上下文。四种 05 check 完整输出与 codex246 全等；25 工程 / 31 PCB 默认剥除 hint 后全部原违规逐项一致；[测试](../tests/test_post_hooks.py) |
| 检查覆盖完整性 `coverage` / `--strict-coverage`（`45ba805`） | 离线已验证 | codex236 summary：fieldtest3 07 违规 **0** 但 `complete=false`，未覆盖类型计数含 **71** 个 IMAGE，默认/严格退出码 **0/1**；demo 原板及修复副本均完整、退出码均 **0/0**。JSON、SARIF、HTML、MCP 逐板/汇总携带覆盖状态，`complete=true` 不保证精度或可生产；[字段说明](report.md#检查覆盖完整性)、[回归入口](../tests/test_coverage_status.py) |
| 槽孔胶囊模型（`cfb73d5`） | 离线已验证 | codex237 summary：旧 **17** 工程钻孔告警集合与测量值不变；fieldtest3 04 总数 **151→151**、`pth_hole_spacing` **64→64**，这 **64** 条均为 ROUND/ROUND，不因旧提示删除。完整 SLOT 用于圆/槽、槽/槽孔壁间距及孔到板边，板边测量有修正、无新增告警；缺失信息及未支持孔形仍用圆模型提示；[实现](../dfm_agent/rules/drill.py)、[回归入口](../tests/test_rules_drill_slot.py) |
| 网络名大小写身份诊断 / `--net-canonicalize` | 部分验证 | 默认大小写敏感，显式开启仅按本板 NET 表唯一 casefold 匹配在检查副本中归一化，不写回网络名。旧版修后 63 条的归一化对照不是当前物理修复结果；codex248 历史副本为 **202→62**、新增 **0**；codex257 修复后默认试算为 **202→62**，HEAD 写回与开启归一化后的计数未重验；见[规则说明](rules.md#网络名大小写身份诊断) |
| 推荐来源 `--recommend-source capability`（`1cffd36`） | 离线已验证 | codex242 summary：fieldtest3 六块四层板原板 **1184→1168**、极限 error **831→831**；同一修复后模型 **520→504**、极限 error **381→381**。均仅减少推荐级 **16** 条、新增 **0**，不是物理修复；默认 `serviceguide`，仅 standard 4/6 层 PTH 焊环推荐值 **0.25→0.20 mm**，其他规则及加工极限不变；[来源说明](rules.md#插件孔焊环推荐来源)、[回归入口](../tests/test_recommend_source.py) |
| 新立项、公开仓库与连续提交记录 | 部分验证 | [设计目标](design.md)、[README](../README.md)；本地历史有分步提交，公开可访问性与整个赛期连续性不能由本地测试证明 |
| 中文 README、功能列表与目标验收表 | 已验证 | [功能列表](../README.md#功能列表)、[目标验收表](../README.md#目标验收表)；逐项标明状态和证据，设计目标不算已完成 |
| 至少 3 个可运行测试案例，附安装、命令及预期 | 已验证 | [CLI subprocess 测试](../tests/test_cli_smoke.py)、[输入夹具](../tests/fixtures/bad_board.json)、[README 案例表](../README.md#至少-3-个可运行测试)；无需桌面或 key |
| 视频展示用户、场景、真实过程、结果及异常 | 部分验证 | [生成器](../scripts/demo/make_demo.py)、[解说 JSON](../demo/narration.json)、[分镜与混音说明](demo.md)；111.4 秒静音草稿，已实现 `--voiceover-dir` 本地混音；本次未生成配音成片，待桌面实录、解说内容核实、异常处理成片与外部发布，无已核验公开视频地址 |
| README 与发布简介统一标签 | 部分验证 | [README](../README.md)、[生成器](../scripts/demo/make_demo.py)已含 `#嘉立创EDA AI生态热身赛`；发布简介待核验 |
| 模型接入与可复现材料 | 部分验证 | [原 MCP 试算记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)为 6→5；新增 [Codex CLI 0.174.0 / gpt-6.1-sol 真实副本写回](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)，经 `dfm_fix_apply_copy` 写副本 4→2、复检 2，与离线 CLI 一致；[`agent --backend codex-cli` 实跑记录](../samples/agent_codex_cli/codex_gpt-6.1-sol.md)同为 4→2；限合成 EPRJ3，未固定后端快照，本次未重跑模型，原生 DRC 待桌面验证 |
| `dfm-agent rules` 规则目录与 `check --format sarif` | 已验证 | [规则 CLI 测试](../tests/test_cli_rules.py)、[SARIF 测试](../tests/test_sarif.py)、[SARIF 接入说明](ci-integration.md)；规则目录和 SARIF 2.1.0 输出有自动化测试 |
| 本仓库 DFM SARIF 上传 Code Scanning | 已验证 | [工作流](../.github/workflows/dfm-sarif.yml)、[提交 46137b7 成功运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)；运行名 `DFM SARIF demo`，结论 success |
| 覆盖率记录与 README 演示 GIF | 已验证 | [82.72% 本地覆盖率说明](testing.md)、[README](../README.md) 顶部 [EPRJ3 演示 GIF](../docs/img/try.gif)；覆盖率为本地全量样例结果 |
| `agent --backend codex-cli` 与贡献指南 | 部分验证 | [后端实现](../dfm_agent/agent/codex_backend.py)、[假 CLI 回归测试](../tests/test_agent_codex_backend.py)、[Agent 文档](agent.md)、[贡献指南](../CONTRIBUTING.md)；真实运行记录：待真实运行记录 |
| 同版本、同样例的多厂商真实兼容 | 待外部key | [客户端](../dfm_agent/agent/client.py)、[Agent 说明](agent.md)、[mock 测试](../tests/test_agent.py)；上述 Codex / gpt-6.1-sol 两份记录属同一模型厂商，不计多厂商兼容；四家预设均未带 key 实测 |
| 离线多格式解析、规则检查与有限副本写回 | 离线已验证，桌面DRC待验证 | [实板端到端报告](field-fix.md)、[修复机制与格式边界](fix.md)：8 个公开开源工程 1393→462、默认新增 0；accept-moves 本轮未重跑（历史 codex264：1402→469），原文件 SHA-256 8/8 不变；本轮覆盖旧版 `.epro` 与 V3 `.epro2`，`.eprj2` / 现代 `.eprj3` 另见修复说明，独立 `.epru` 不支持写回；限可映射安全动作，无全面兼容结论 |
| 人工修复清单 `dfm-agent guide` / MCP `dfm_manual_guide` | 离线已验证 | 对自动修不了的剩余违规生成按类别汇总及逐条定位、原因、嘉立创EDA操作步骤、加工后果的清单（md/html/json，支持 `--accept-moves`）；证据：[tests/test_manual_guide.py](../tests/test_manual_guide.py)、[MCP 测试](../tests/test_mcp_server.py)；codex248 公开工程 04 默认修后 **61**、accept-moves 后 **58**，新增 **0**；当前逐类别清单计数部分验证，未从旧记录外推 |
| FPC `profile_hint` / `--profile-compare fpc` | 离线已验证 | CLI check/report/guide 对同一输入只读复检 1oz/0.5oz，含反向新增项，不自动切换工艺；25 工程默认结果不变，仅首轮 02、06 出提示；[规则与证据](rules.md#fpc-工艺只读对照codex267)。对照选项仅 CLI |
| 孔/焊环联合处置卡 | 离线已验证 | 186 张卡覆盖 391 条原告警；f3-05 的 80 张半孔卡覆盖 160 条，先确认半孔订单与 CNC 工艺；`guide --as-is / --writer-audit` 仅 CLI；[使用与边界](guide.md#孔焊环联合处置卡) |
| 铜冲突处置任务卡 | 离线已验证 | 746 条铜告警组织为 101 张卡；排除 FPC 与大小写候选后 468 条对应 73 张卡。原始告警、分级和计数保留，集合数不等于修复数；[清单与报告](guide.md#铜冲突处置任务卡) |
| 版本对比 `dfm-agent diff` | 离线已验证 | 比较两个工程版本，输出新增 / 已解决 / 仍存在三组违规及按规则汇总；有新增 `error` 级违规时退出码为 `1`，可用于 CI 门禁；实板例子：公开工程 04 原工程对比其自动修复写回副本，已解决 **279**、仍存在 **61**、新增 **0**；demo 工程修复前后：已解决 **2**、仍存在 **2**、新增 **0**；[版本对比测试](../tests/test_diff.py)；本次仅同步文档，未重跑 |
| 桌面修改、保存、重开与原生 DRC | 待桌面验证 | [Windows 入口](../scripts/desktop/run_windows.ps1)、[runner](../dfm_agent/desktop.py)、[桌面记录](desktop-verify.md)；mock / dry-run 不代表实机闭环 |
| Gerber 落盘与独立查看器复核 | 待桌面验证 | [runner](../dfm_agent/desktop.py)、[桌面说明](desktop-verify.md)；尚无真实导出内容复核证据 |
| 对照立项目标、代码、测试与视频验收 | 部分验证 | [目标表](../README.md#目标验收表)、[报告测试](../tests/test_report_html.py)、[变异基准](benchmark.md)；桌面、视频、厂商材料尚未齐全；未做实板制造验收 |

仓库已提供 [MIT 许可证](../LICENSE)，见 [README 许可证说明](../README.md#许可证)。报名账号、赛道选择、原创权属与材料持续可访问性不由本地测试证明。

## 历史 12 个提交的功能核对（截至 `60c96b0`）

| 提交与功能 | 状态 | 仓库证据及验收边界 |
| --- | --- | --- |
| `60c96b0`：`agent --backend codex-cli`、贡献指南与 Issue 模板 | 部分验证 | [后端测试](../tests/test_agent_codex_backend.py)使用假 Codex 覆盖工具循环、超时与失败回退；[实现](../dfm_agent/agent/codex_backend.py)、[Agent 文档](agent.md)、[贡献指南](../CONTRIBUTING.md)已补齐；真实运行记录：待真实运行记录 |
| `5fca81f`：覆盖率报告与 README EPRJ3 GIF | 已验证 | [覆盖率说明](testing.md)记录本地 82.72%；[GIF](../docs/img/try.gif)展示真实 `try --format eprj3` 终端输出；[CI 配置](../.github/workflows/ci.yml)收集覆盖率 artifact |
| `46137b7`：本仓库 DFM SARIF 上传 Code Scanning | 已验证 | [工作流](../.github/workflows/dfm-sarif.yml)；[Actions 运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)对应提交 `46137b7`，运行名 `DFM SARIF demo` 且已成功 |
| `1d38711`：`check --format sarif` 与 GitHub Actions 接入 | 已验证 | [SARIF 序列化测试](../tests/test_sarif.py)、[实现](../dfm_agent/sarif.py)、[硬件仓库集成说明](ci-integration.md)；输出 SARIF 2.1.0 |
| `d1ce84b`：`dfm-agent rules` 与性能优化 | 已验证 | [规则 CLI 测试](../tests/test_cli_rules.py)、[规则说明](rules.md)；规则目录输出阈值、来源、核实状态和修复能力 |
| `f460fed`：文档 CLI 命令防漂移测试 | 已验证 | [文档命令测试](../tests/test_docs_commands.py)通过 argparse 验证 README 与文档中的 `dfm-agent` 命令 |
| `1530336`：钻孔网格预筛及修复复检优化 | 已验证 | [规则性能测试](../tests/test_rules_perf.py)、[修复性能测试](../tests/test_fix_perf.py)、[基准记录](benchmark.md)；仅覆盖记载的稀疏合成工程 |
| `bdb6da9`：wheel / 全新 venv 打包验证与 EPRJ3 性能基准 | 已验证 | [打包测试](../tests/test_packaging.py)、[EPRJ3 基准](../benchmarks/perf_eprj3.py)、[基准说明](benchmark.md)；本地构建安装验证不代表其他平台矩阵 |
| `41f39c0`：MCP 相对路径回退与子工程目录提示 | 已验证 | [MCP 测试](../tests/test_mcp_server.py)、[MCP 文档](mcp.md)；覆盖路径回退和子工程输入提示 |
| `5dde051`：角度容差、重叠铜带过滤与真实 MCP 副本写回 | 已验证 | [锐角测试](../tests/test_rules_acute_angle.py)、[真实模型记录](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)；默认角容差 0.01°，过滤复核中的两条误报；8 工程 10 PCB 本机只读重跑合计 5 条，基线 211→5；MCP 写副本 4→2 与离线一致，同厂商，桌面原生 DRC 未执行 |
| `25c7581`：报告启发式小节与 SVG 顶点标记 | 已验证 | [报告测试](../tests/test_report_heuristics.py)；HTML 单列“启发式提示（非制造违规）”、角度与筛查阈值，SVG 标顶点，不计违规总数；[逐条复核](field-test.md#改进后锐角结果8-个原始工程包重跑)保留中间 7 条记录：5 条明确几何命中、2 条数值/重叠误报，非制造验收 |
| `677ec5e`：过滤 T 型汇合和极短端段 | 已验证 | [锐角实现](../dfm_agent/rules/acute_angle.py)、[锐角测试](../tests/test_rules_acute_angle.py)、[实测记录](field-test.md)；恰有两条同网同层线相接，端段默认至少为自身线宽两倍；中间结果 211→7 |

钻孔阈值来源与近似以 [rules.md](rules.md#钻孔孔壁检查2026-12-05) 为准：`via_hole_spacing` 使用已核实的嘉立创孔壁间距 0.254 mm，`pth_hole_spacing` 沿用含插件孔孔对的 0.45 mm；圆孔按中心距减两个孔半径，完整 SLOT 现用旋转中心线段加半径的胶囊模型。同网也检查，每对只报一次。`objects` 数组含对象索引、孔中心及孔径，槽孔补充长宽、角度、中心线、半径及 `geometry_model`，不冒充原生 ID。

`drill_to_board_edge`（warning）圆孔按孔中心到闭合板框距离减孔半径，完整 SLOT 按中心线到板边距离减半径，独立于铜盘边检查；**近似借用 `copper_to_board_edge`：CNC 0.3 mm / V割 0.4 mm，官方孔壁专用阈值待核实，非官方钻孔制造限值**。优先复用自定义铜边阈值，来源 `approximation:copper_to_board_edge`，附最近板边线段等证据。无闭合板框则跳过；缺失槽尺寸/角度及 RECT/ROUND_RECT 等未支持孔形仍用圆模型并保留提示，孔壁镀铜与盲埋孔跨度仍未建模，不代表完整制造检查。

配音解说 [demo/narration.json](../demo/narration.json) 共 11 项 `[开始秒, 时长上限, 中文解说]`。在 `demo/out/` 外准备 `s00.mp3`–`s10.mp3`，按[生成依赖说明](demo.md#生成)准备环境，从仓库根目录执行：

```bash
python scripts/demo/make_demo.py --voiceover-dir /path/to/voiceovers
```

保留 `demo/out/demo_draft.mp4`，另输出 `demo/out/demo_voiced.mp4`；按 JSON 时间混音、截断超长片段，缺段报错，不调用 TTS 服务。本次未运行混音；解说中的桌面 DRC、Gerber 等目标描述须在发布前核实，当前占位画面不能证明完成。

`40d162c` 提交说明记录官方格式校验前后 0 错误；[写回测试](../tests/test_writer_eprj3.py)只有找到客户端才调用该校验，断言为错误数不增加。无客户端时 pytest 通过不能证明执行过官方校验。单文件格式校验、工程结构验证、原生 DRC、网表和 Gerber 是不同的验收项。

实际工程可使用下列入口，输入路径须存在，输出须为全新目录/文件；参数均已核对 [dfm_agent/cli.py](../dfm_agent/cli.py)：

```bash
dfm-agent check "工程.eprj3" --profile 2layer --edge cnc
dfm-agent fix "工程.eprj3" --apply --profile 2layer --edge cnc -o "修复后.eprj3"
dfm-agent report "工程.eprj3" --fixed "修复后.eprj3" -o "修复对比.html"
```

MCP `dfm_fix_plan` 始终只做内存试算；写回副本可走 `dfm_fix_apply_copy` 或本地 `fix --apply`，真实 MCP 证据见[副本写回记录](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)。官方技能联用细节见 [skill/SKILL.md](../skill/SKILL.md)，桌面结果须另行保存证据。

## 三条可运行案例

在仓库根目录、Python 3.10+ 下先安装 `python -m pip install -e '.[dev]'`。以下命令与安装后的 `dfm-agent` 使用同一入口，无需桌面或模型 key；预期由 [CLI 测试](../tests/test_cli_smoke.py)断言。

| 用例 | 命令 | 预期 |
| --- | --- | --- |
| 对象统计 | `python -m dfm_agent stats tests/fixtures/bad_board.json` | 毫米单位，3 条走线、1 个过孔，最小线宽 0.08 mm |
| DFM 检查 | `python -m dfm_agent check tests/fixtures/bad_board.json --format text` | 自动双层档，6 条违规，含细线、间距、过孔焊环 |
| 安全修复试算 | `python -m dfm_agent fix tests/fixtures/bad_board.json --dry-run --format text` | 违规 6→5，试算通过 1、人工复核 5、回滚 0，输入不变 |

退出码 0 仅表示命令完成；`network_unchanged` 只比较模型中的网络名和走线/过孔坐标，不证明完整原生电气连通性。零违规也不代表可生产。

## 模型复现与证据边界

[版本对比与人工清单真实记录](../samples/mcp_e2e/codex_gpt-6.1-sol_diff_guide.md)：2026-12-06，Codex CLI 0.174.0 + gpt-6.1-sol 真实调用 `dfm_check` → `dfm_fix_apply_copy` → `dfm_diff` → `dfm_manual_guide`，初检 4 项、副本 4→2、已解决 2 / 新增 0 / 仍存在 2，桌面 DRC 未执行。

按 [MCP 接入](mcp.md)配置宿主后，使用有对应权限的模型，仅调用 `dfm_check` 与 `dfm_fix_plan` 读取仓库 bad_board 夹具，参数固定为 `profile=2layer, edge=cnc`，核对 [真实记录](../samples/mcp_e2e/codex_gpt-6.1-sol.md)中的 6→5 结果。存档时间 2026-12-05 02:08 CST 即 2026-12-04 18:08 UTC，本次未重跑模型。

四家国产厂商后续应固定同一提交、同一夹具，按 [Agent 说明](agent.md)带 key 运行，保存厂商、模型 ID/版本、真实工具回执与离线规则比对；mock、配置预设和离线模板不计真实厂商实测。

新增[真实副本写回存档](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)：Codex + gpt-6.1-sol 经 MCP `dfm_check` → `dfm_fix_apply_copy` → `dfm_check`，合成 EPRJ3 违规 4→2，线宽与过孔外径两项修改及离线复检一致；路径错误及重试已保留。这些存档属同一模型厂商，不能计为多厂商兼容；`desktop_verified=false`，桌面原生 DRC 仍待桌面验证，本次文档核对未重跑模型。

## 3 分钟体验路径

前提：Python 3.10+，从仓库根目录执行；首次安装耗时取决于网络，3 分钟是体验预算。

1. **0:00–0:30** 安装：`python -m pip install -e .`。
2. **0:30–1:30** 执行：`dfm-agent try --format eprj3 -o out/judging-demo/`。使用全新目录，无需外部工程、桌面或 key；默认不传 `--format` 则生成 EPRJ2。
3. **1:30–2:30** 打开 `out/judging-demo/report.html`，查看原创合成文件夹工程、违规定位、实际副本修复前后对比、独立复检和人工复核项。EPRJ3 预期 4→2，证据见 [体验测试](../tests/test_quickstart_eprj3.py)；默认 EPRJ2 同样为 4→2，见 [test_try_command](../tests/test_quickstart_cmd.py)。
4. **2:30–3:00** 对照本页状态、[模型存档](../samples/mcp_e2e/codex_gpt-6.1-sol.md)与[视频分镜](demo.md)，确认待桌面、待 key 和待发布项。

**人工确认位移**：`python -m dfm_agent try` 默认 **4→2**；剩余两项为走线离板边仅 **0.075 mm**、过孔出板框，需挪动带网络的铜，工具给出建议位移但默认不改。用户确认后运行 `python -m dfm_agent try --accept-moves`，演示结果为 **4→0**；再次运行须使用全新输出目录。

位移须通过同网重合端点跟随、拓扑不变、板框与板边阈值、原生 mil 量化、整板及副本重解析复检等闸门；仅写修复副本，原文件 **SHA-256 不变**。依据见[人工确认建议位移](fix.md#人工确认建议位移---accept-moves)，结果限离线合成演示，不代表桌面原生 DRC 或制造验收。

后续桌面路线按 [Windows 指南](user-guide-windows.md)在工程副本上执行，保存真实重开、原生 DRC、Gerber 落盘与查看器证据。

2026-12-05（UTC）本机实际运行等价模块命令（退出码 0）：

```bash
python -m dfm_agent try --format eprj3 -o /tmp/x
```

实际输出最后两行原样摘录：

```text
完成：违规 4 → 2 条；原工程未改动，剩余项需人工复核。
请打开 /tmp/x/report.html
```

## 历史本地检查

以下为仓库此前保存的 2026-12-05 运行记录，退出码均为 0，本次文档同步未重跑这些完整检查：

| 检查命令 | 实际结果 |
| --- | --- |
| `python -m ruff check .` | `All checks passed!` |
| `bash scripts/ci_local.sh` | `610 passed, 23 skipped, 1 warning in 39.47s` |

[本地脚本](../scripts/ci_local.sh)将外部工程目录指向不存在的临时路径；23 项因缺少外部样例跳过，跳过不计验证通过。1 条警告为未注册的 `slow` 标记。EPRJ3 生成夹具测试属于该次通过范围，但可选官方格式校验分支未单独确认执行，不能记为该次官方校验通过。远端 Python 版本矩阵不由本地结果证明；耗时随环境变化。

## README 迁入的详细证据

以下保留原 README 的逐项证据、终端输出与历史测试记录；各记录仅证明当时所列范围，不代表本次重跑或最新全量检查通过。命令均从仓库根目录执行。

<details>
<summary>展开功能、演示、样例、性能与模型历史证据</summary>

## 功能列表

以下于 2026-12-05 核对仓库文档，并保留截至 `60c96b0` 的此前功能证据。已验证只覆盖所列证据范围；部分验证表示已有实现或局部证据，完整目标尚未验收。

| 功能 | 状态 | 仓库证据与边界 |
| --- | --- | --- |
| 在线体验页 | 已验证 | [已上线页面](https://318973613.github.io/jilc-dfm-agent/)、[页面生成脚本](../scripts/build_site.py)；浏览报告与修复对比，运行自己的工程请使用本地 CLI |
| 独立合成几何准确度基准 | 已验证 | [准确度记录](../docs/accuracy.md)、[脚本](../scripts/accuracy_bench.py)；900 个受控样本，FP=0、FN=0；这是受控样本的条件准确度，不代表生产板准确率或制造良率 |
| 丝印尺寸与出板自动修复候选 | 已验证 | [修复说明](../docs/fix.md)、[丝印回归](../tests/test_fix_silk.py)；新增 `min_silk_width`、`min_silk_height`、`silk_outside_board`，通过 gate 后才可写入副本，桌面仍待复核 |
| 真实板系统性误报排查 | 已验证 | [定向核查记录](../docs/field-test.md#系统性误报排查)；消除两条 mil 坐标量化边界误报，不据此推算总体误报率 |
| MIT 开源授权 | 已验证 | [LICENSE](../LICENSE)；第三方参考资料遵循各自许可证 |
| 多格式离线解析、多 PCB、FPC 档位 | 已验证 | [解析测试](../tests/test_parser.py)、[多板 CLI 测试](../tests/test_cli_multi.py)、[FPC 测试](../tests/test_rules_fpc.py)；仅覆盖支持的图元 |
| 现代 `.eprj3` 索引与命名字段记录解析（`f5290e9`） | 部分验证 | [解析器](../dfm_agent/parser/eprj3.py)、[test_realistic_epcb2_container_is_decoded](../tests/test_parser_eprj3.py)；读取 `profile.pcbs` 与 `pcb/*.epcb2`，生成夹具通过，非真实工程全面兼容 |
| `.eprj3` 文件夹副本离线写回（`40d162c`） | 部分验证 | [写回实现](../dfm_agent/writer/eprj3.py)、[test_eprj3_writeback_copies_folder_and_changes_only_target_scalars](../tests/test_writer_eprj3.py)；验证原件/非目标文件不变、仅两处标量修改和重新解析复检；桌面重开未验收 |
| 规则检查与局部修复安全闸门 | 已验证 | [规则测试](../tests/test_rules.py)、[禁止区域测试](../tests/test_rules_keepout.py)、[制造规则测试](../tests/test_rules_manufacturing.py)、[增量复检测试](../tests/test_fix_incremental.py)；新增阻焊桥按焊盘铜边距近似、板外丝印按包围盒近似 |
| 人工修复清单 `dfm-agent guide` / MCP `dfm_manual_guide` | 离线已验证 | 对自动修不了的剩余违规生成按类别汇总及逐条定位、原因、嘉立创EDA操作步骤、加工后果的清单（md/html/json，支持 `--accept-moves`）；证据：[tests/test_manual_guide.py](../tests/test_manual_guide.py)、[MCP 测试](../tests/test_mcp_server.py)；codex248 公开工程 04 默认修后 **61**、accept-moves 后 **58**，新增 **0**；当前逐类别清单计数部分验证，未从旧记录外推 |
| FPC `profile_hint` / `--profile-compare fpc` | 离线已验证 | CLI check/report/guide 对同一输入只读复检 1oz/0.5oz，含反向新增项，不自动切换工艺；25 工程默认结果不变，仅首轮 02、06 出提示；[规则与证据](rules.md#fpc-工艺只读对照codex267)。对照选项仅 CLI |
| 孔/焊环联合处置卡 | 离线已验证 | 186 张卡覆盖 391 条原告警；f3-05 的 80 张半孔卡覆盖 160 条，先确认半孔订单与 CNC 工艺；`guide --as-is / --writer-audit` 仅 CLI；[使用与边界](guide.md#孔焊环联合处置卡) |
| 铜冲突处置任务卡 | 离线已验证 | 746 条铜告警组织为 101 张卡；排除 FPC 与大小写候选后 468 条对应 73 张卡。原始告警、分级和计数保留，集合数不等于修复数；[清单与报告](guide.md#铜冲突处置任务卡) |
| 版本对比 `dfm-agent diff` | 离线已验证 | 比较两个工程版本，输出新增 / 已解决 / 仍存在三组违规及按规则汇总；有新增 `error` 级违规时退出码为 `1`，可用于 CI 门禁；实板例子：公开工程 04 原工程对比其自动修复写回副本，已解决 **279**、仍存在 **61**、新增 **0**；demo 工程修复前后：已解决 **2**、仍存在 **2**、新增 **0**；[版本对比测试](../tests/test_diff.py)；本次仅同步文档，未重跑 |
| 可选锐角启发式与报告小节（`677ec5e`、`25c7581`、`5dde051`） | 已验证 | [锐角测试](../tests/test_rules_acute_angle.py)、[报告测试](../tests/test_report_heuristics.py)、[逐条复核](../docs/field-test.md#改进后锐角结果8-个原始工程包重跑)；过滤 T 型汇合、极短端段、角度残差与重叠铜带，本机只读重跑 8 工程 10 PCB 命中 211→5；HTML 单列启发式、SVG 标顶点，不计违规总数，非制造验收 |
| 钻孔孔壁间距与孔到板边（`28ebd84`） | 已验证 | [钻孔测试](../tests/test_rules_drill.py)、[阈值与近似说明](../docs/rules.md#钻孔孔壁检查2026-12-05)；孔对补充结构化证据，孔边 warning 借用铜边阈值，非官方钻孔制造限值 |
| `.eprj2` 与 V3 `.epro2` 副本写回 | 已验证 | [SQLite 写回测试](../tests/test_writer_eprj2.py)、[V3 写回测试](../tests/test_writer_epro2.py)；仅支持可映射动作，非桌面验证 |
| 一键体验与报告修复前后对比（`ef4eca7`、`ec0b4c9`） | 已验证 | [一键体验测试](../tests/test_quickstart_cmd.py)、[test_report_fixed_compares_persisted_values_and_rechecks](../tests/test_report_html.py)、[演示说明](../docs/demo.md)；草稿 111.4 秒，含桌面占位卡 |
| EPRJ3 一键体验（`28ebd84`） | 已验证 | [体验测试](../tests/test_quickstart_eprj3.py)；本机运行 `try --format eprj3` 为 4→2，限原创合成工程，非真实工程全面兼容 |
| 中文解说稿与本地配音混音（`2c7bf36`） | 部分验证 | [解说稿](../demo/narration.json)、[生成器](../scripts/demo/make_demo.py)支持 `--voiceover-dir`；本次未生成配音成片，桌面实录与发布仍待完成 |
| 十类变异基准与静态检查（`c315d12`、`b291406`） | 已验证 | [基准结果](../benchmarks/results.json)、[基准测试](../tests/test_benchmark.py)、[ruff 配置](../pyproject.toml)；标注范围内指标不代表真实全板准确率 |
| MCP 8 个工具与官方格式 skill 联用说明（`21d6cdd`、`5dde051`） | 部分验证 | [MCP 测试](../tests/test_mcp_server.py)、[真实 Codex + gpt-6.1-sol 写副本](../samples/mcp_e2e/codex_gpt-6.1-sol_fix_copy.md)、[联用说明](../docs/mcp.md)；`dfm_fix_apply_copy` 4→2 与离线一致，完整桌面链路未验证 |
| `dfm-agent rules` 规则目录与中文帮助（`d1ce84b`） | 已验证 | [规则 CLI 测试](../tests/test_cli_rules.py)、[命令实现](../dfm_agent/cli.py)、[规则说明](../docs/rules.md)；列出阈值、来源、核实状态及修复能力 |
| `check --format sarif` 输出（`1d38711`） | 已验证 | [SARIF 测试](../tests/test_sarif.py)、[序列化实现](../dfm_agent/sarif.py)、[CI 接入说明](../docs/ci-integration.md)；输出 SARIF 2.1.0 |
| 本仓库 DFM SARIF 上传 Code Scanning（`46137b7`） | 已验证 | [工作流](../.github/workflows/dfm-sarif.yml)、[提交 46137b7 的成功运行](https://github.com/318973613/jilc-dfm-agent/actions/runs/47474097829)；运行名 `DFM SARIF demo`，结论 success |
| 本地覆盖率报告 82.72%（`5fca81f`） | 已验证 | [覆盖率实测与限制](../docs/testing.md)；为本地全量样例结果，不代表 CI 环境覆盖率 |
| README EPRJ3 体验 GIF（`5fca81f`） | 已验证 | [README 演示图](../docs/img/try.gif)、[生成脚本](../scripts/demo/make_try_gif.py)；展示 `try --format eprj3` 真实终端输出 |
| `agent --backend codex-cli`（`60c96b0`） | 部分验证 | [后端测试](../tests/test_agent_codex_backend.py)、[实现](../dfm_agent/agent/codex_backend.py)、[使用说明](../docs/agent.md)；真实运行记录：待真实运行记录 |
| 贡献指南与 Issue 模板（`60c96b0`） | 已验证 | [贡献指南](../CONTRIBUTING.md)、[缺陷模板](../.github/ISSUE_TEMPLATE/bug_report.md)、[规则需求模板](../.github/ISSUE_TEMPLATE/rule_request.md) |
| Windows 保存、原生 DRC、Gerber | 待桌面验证 | [桌面入口](../scripts/desktop/run_windows.ps1)、[验证记录](../docs/desktop-verify.md)；mock 不代表实机成功 |
| 多厂商模型真实兼容 | 待外部key | [客户端](../dfm_agent/agent/client.py)、[模型说明](../docs/agent.md)；Codex / gpt-6.1-sol 记录属同一模型厂商，不算多厂商兼容；四家预设与 mock 不计真实兼容厂商 |


## 体验说明与证据

环境自检：`dfm-agent doctor`（默认表格），或 `dfm-agent doctor --format json`；有 fail 退出 1，否则 0；可选项缺失为 warn，密钥仅显示 set/unset。

原创演示板包含 80×60 mm 圆角板框、LQFP-48 MCU、0603 阻容、USB、4 个安装孔和顶底层 45° 走线。两种格式均为 4→2；[当前检查样例](../samples/try_demo/README.md)与[具体坐标及故意板外孔说明](../docs/quickstart.md)。

默认不传 `--format` 时生成 EPRJ2；EPRJ3 生成最小文件夹工程。2026-12-05（UTC）本机实际执行以下等价模块命令：

```bash
python -m dfm_agent try --format eprj3 -o /tmp/x
```

实际输出最后两行原样摘录（退出码 0）：

```text
完成：违规 4 → 2 条；原工程未改动，剩余项需人工复核。
请打开 /tmp/x/report.html
```

演示配音解说见 [demo/narration.json](../demo/narration.json)：11 项 `[开始秒, 时长上限, 中文解说]`。按顺序准备 `s00.mp3`–`s10.mp3`，放在 `demo/out/` 外的自有目录，再从仓库根目录运行：

```bash
python scripts/demo/make_demo.py --voiceover-dir /path/to/voiceovers
```

生成器依赖与示例工程准备见[演示说明](../docs/demo.md)。脚本保留 `demo/out/demo_draft.mp4`，另生成 `demo/out/demo_voiced.mp4`；按 JSON 时间延迟混音，超长片段截断，缺段报错，不调用 TTS 服务。本次未运行混音或验收配音成片；稿中桌面 DRC、Gerber 等目标描述须在发布前用真实证据核实，当前仍有桌面占位卡。

### 评审一分钟体验

准备好 Python 3.10+ 后，在仓库根目录运行（无需安装依赖、API key、EDA 客户端或联网）：

```bash
bash scripts/judge_demo.sh
# 可选：指定仓库外的全新输出目录（支持空格）
bash scripts/judge_demo.sh /tmp/my-dfm-review
```

Windows PowerShell：

```powershell
powershell -File scripts/judge_demo.ps1
# 可选：指定仓库外的全新目录
powershell -File scripts/judge_demo.ps1 -OutputDir "$env:TEMP/dfm-review"
```

默认在 `$TMPDIR` 下创建唯一目录；未设置时使用系统临时目录（Windows 通常为 `%TEMP%`）。
可用 `PYTHON` 环境变量选择 Python 可执行文件。已有输出目录或仓库内路径会被拒绝，所有生成文件均在输出目录内。
脚本依次运行环境自检（失败仅提示）、`try --format eprj3` 合成演示、检查（文本 / JSON / SARIF）、
修复试算、写入副本、独立复检和 HTML 报告；`try` 自身也会执行一次完整演示，保存在 `try/` 子目录。
最后的汇总表给出修复前后违规数和各输出路径，打开其中的 `report.html` 即可评审。
合成 EPRJ3 预期 **4 → 2**，剩余项需人工复核；此结果不代表原生 DRC 或制造验收。
PowerShell 脚本仅做静态测试，Windows 实机执行尚未验证。


## 至少 3 个可运行测试

在仓库根目录安装并运行（Python 3.10+，无需桌面或模型密钥）：

```bash
python -m pip install -e '.[dev]'
python -m pytest -q -rs
```

历史记录（2026-12-05，UTC）：本机执行 `bash scripts/ci_local.sh`，输出为 **610 passed, 23 skipped, 1 warning in 39.47s**，退出码 0。23 项因脚本隐藏外部样例而跳过，不计通过；1 条警告为未注册的 `slow` 标记，耗时随环境变化。

[脚本](../scripts/ci_local.sh)将 `DFM_EXAMPLE_PROJECTS`、`DFM_FIELDTEST` 指向不存在的临时路径，再执行 `python -m pytest -q -rs`；依赖外部工程的用例会跳过，跳过数量以实际输出为准。可追加 pytest 参数，例如 `bash scripts/ci_local.sh tests/test_cli_smoke.py`。

以下五例均由 [tests/test_cli_smoke.py](../tests/test_cli_smoke.py) 使用 subprocess 实际运行，每例分别覆盖模块入口和安装后的 `dfm-agent`；该文件还覆盖中文摘要、vendor 离线降级、SVG 等行为。表内命令均预期退出码 0。

| 用例 | 命令 | 输入 | 预期输出与断言 |
| --- | --- | --- | --- |
| 对象统计 | `dfm-agent stats tests/fixtures/bad_board.json` | PCB JSON 夹具 | JSON：`units=mm`；3 条走线、1 个过孔、0 个焊盘、1 条文字、1 个板框；最小线宽 0.08 mm、孔径 0.3 mm |
| DFM 检查 | `dfm-agent check tests/fixtures/bad_board.json` | 同一 PCB 夹具，默认双层 1oz | `violations` 含 `min_track_width`、`min_clearance`、`min_via_annular_ring`；线宽违规定位 `track:0`，含实测值和来源 |
| 修复试算 | `dfm-agent fix tests/fixtures/bad_board.json --dry-run` | 同一 PCB 夹具 | `plan.actions` 非空；`verification` 含 `applied` 与 `manual_review`；违规数减少、`network_unchanged=true`；输入文件字节不变 |
| BOM 检查 | `dfm-agent bom tests/fixtures/bom_bad.json --snapshot data/jlc_parts_snapshot.csv --output /tmp/dfm-bom.json` | BOM JSON + 手工库存 CSV | `is_sample=true`；R1 缺编号、C1 零库存、U1 封装不符；`--output` 文件保存导入 BOM，标准输出为检查报告 |
| Agent 离线降级 | `OPENAI_API_KEY='' dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序'` | PCB 夹具 + 中文请求，无密钥 | 输出“报告已写入”；Markdown 含原始需求、违规摘要、修复计划及 `dry-run` 说明 |

前三例也已单独运行；下列为真实输出摘录，复现时预期得到这些关键字段或行（违规数仅对应当前夹具与规则版本）：

```bash
dfm-agent stats tests/fixtures/bad_board.json
```

```text
  "counts": {
    "tracks": 3,
    "vias": 1,
    "pads": 0,
    "texts": 1,
    "board_outline": 1
  },
  "min_track_width_mm": 0.08,
  "min_via_hole_mm": 0.3,
```

```bash
dfm-agent check tests/fixtures/bad_board.json --format text
```

```text
DFM 检查摘要（auto(检测到2层) → 2layer）
规则配置：2layer / cnc；单位：mm
发现违规：6 条（离线规则结果）
- track:0：min_track_width
  测量 0.0800 mm；阈值 0.1270 mm
```

```bash
dfm-agent fix tests/fixtures/bad_board.json --dry-run --format text
```

```text
修复试算摘要（dry-run，未写回工程）（auto(检测到2层) → 2layer）
违规：6 → 5 条
试算通过：1；人工复核：5；已回滚：0
网络连接保持不变：是
```

冒烟测试在临时目录运行，显式清空密钥；BOM 路径为绝对路径，不依赖桌面或外部网络。GitHub Actions 已配置 Python 3.10/3.11/3.12 的完整 pytest 矩阵，本次未核验远端运行结果。真实 EDA 示例工程不随仓库提供；相关测试发现本机路径不存在时 `skip`，不会把缺样本视为通过验证。用 `-rs` 查看跳过原因。

2026-12-04 重新核对本机五个官方示例：三块含 PCB 的工程实际检查所得 `violations` 与 `samples/*/check.json` 一致，基线为 `2layer + cnc`；FPC 存档另含工艺范围说明。另两块工程解析报错，未执行 PCB 检查：

| 样例 | 当前结果 | 边界 |
| --- | --- | --- |
| [quickstart](../samples/quickstart/check.json) | 20 条：6 条 `min_pth_annular_ring`、14 条 `silk_outside_board` | 焊环为建议值 warning；新增板外丝印来自教程注释文字，按包围盒近似，需编辑器复核 |
| [FPC 补强](../samples/fpc-reinforcement/check.json) | 0 条 | 只表示当前规则未检出问题 |
| [彩色丝印](../samples/color-silkscreen/check.json) | 0 条 | 同上 |
| [3D 外壳](../samples/3d-shell/check.json)、[面板打印](../samples/panel-print/check.json) | 保存的 violations 均为 0 条 | 两者均无 PCB 文档，解析报错；未执行 PCB 检查，不能算通过 |

插件孔焊环规则只检查有孔且有尺寸的焊盘，尚未区分孔镀铜和槽孔。更多统计见[解析文档](../docs/parser.md)。零违规不等于制造验收；`bad_board` 是故意违规的测试夹具，不属于上述官方示例。

最近一次本地 CI（2026-12-07，`bash scripts/ci_local.sh`，提交 8a8fb00）：**2416 passed, 23 skipped**，退出码 0；23 项因外部工程目录被刻意隐藏而跳过，不算验证通过。

历史本地检查记录（2026-12-05，UTC，非本次文档同步重跑）：`python -m pytest -q` 为 **596 passed, 19 warnings in 66.28s (0:01:06)**；`python -m ruff check .` 输出 `All checks passed!`；`bash scripts/ci_local.sh` 为 **573 passed, 23 skipped in 33.73s**，三者退出码均为 0。完整 pytest 使用本机可用样例；本地 CI 脚本刻意隐藏外部工程，23 项因此跳过，不算验证通过；这不是远端 CI 矩阵验收。


## 真实工程实测与近期修复

[实地测试记录](../docs/field-test.md)列出 8 个公开工程包（2 个旧版 `.epro`、6 个 V3 `.epro2`）及其中 6 个 `.epru` 的来源、散列和逐样本结果。按记录中的命令逐项运行未发生进程崩溃；不支持的 V3 工程会给出格式错误提示，尚未支持的图元会被警告并排除于检查之外，这些都不能记作完整兼容或零违规。

实测发现并修复了 V3 `ATTR` 字号与笔画宽字段对调：真实板的丝印焊盘重叠近似告警由 65 条降至 7 条；剩余结果仍需字体轮廓或编辑器 DRC 核验。真实 C08B 板完整检查从 36.152 秒降至 3.309 秒，优化前后均为 389 条违规且内容逐项相同。修复安全闸门使用增量邻域复检后，01 号双板报告耗时从 36.5 秒降至 19.9 秒；候选复检仍与全板检查逐项对照，应用结束另做全板审计。详情、适用边界与复核命令见[现场记录](../docs/field-test.md)和[修复说明](../docs/fix.md)。

[系统性误报排查](../docs/field-test.md#系统性误报排查)对 8 个原始工程、10 块 PCB 逐板核查：走线间距的 mil 坐标量化造成两条边界误报，仅走线对走线比较容差调整为 1e-5 mm，工艺阈值不变；`min_clearance` 296→294，总告警 1395→1393。640 条过孔焊环告警归为 `below_recommended`（warning），仅低于推荐值，不据此判定无法常规生产。两级阈值复跑仍为 1393 条，其中 `below_limit`（error）217 条、`below_recommended`（warning）1176 条，见[末节记录](../docs/field-test.md#两级阈值实板复跑2026-12-05)。抽样按工程及输出顺序定向选取，不能推算总体误报率；实际订单工艺仍待桌面 DRC 对照。


## 变异基准：准确性、修复率与性能

以下数字引用 [docs/benchmark.md](../docs/benchmark.md)与 [benchmarks/results.json](../benchmarks/results.json)，属于存档实测而非本次重跑。固定种子 `20261204`，三块官方示例基底、十类规则，每板每类注入 3 个缺陷与 3 个合格对照；新增禁止区域、阻焊桥、板外丝印三类。

| 变异基准指标 | 已记录结果 |
| --- | --- |
| 标注范围内检测准确性 | 十类规则各 TP=9、FP=0、FN=0、TN=9；各类 Precision / Recall / F1 均为 100.0% |
| 线宽、过孔焊环自动修复复检通过率 | 各 9/9（100.0%） |
| 插件孔焊环自动修复复检通过率 | 3/9（33.3%）；其余由保守邻铜闸门转人工复核 |
| 三块变异板检查中位数（各 5 次） | quickstart 0.066232 s；彩色丝印 0.157322 s；FPC 0.018422 s |
| 稀疏合成 2000 / 10000 条走线检查中位数 | 0.054433 / 0.282096 s |
| 密集合成 2000 / 10000 条走线检查中位数 | 0.440490 / 2.801530 s |

这是**变异基准**，不是全板准确率、真实工程缺陷分布或制造验收。上述十类是存档基准覆盖范围，不是当前默认规则配置总数。未标注交互告警单列，不计入上述 P/R/F1；修复率分母含全部可修复注入缺陷，分子要求通过内存安全闸门、目标告警消失且全板无新增或恶化告警，不代表全板零告警或原生 DRC 通过。该存档基准运行时其余七类规则不支持自动修复；当前新增丝印候选见[修复说明](../docs/fix.md)，存档指标未因此重算。

性能记录环境为 Linux aarch64 / Python 3.12.16，预热后取 5 次中位数，仅计完整 `check`，不含解析、修复和导出。合成板无焊盘、过孔或铺铜，不能据此宣称复杂板“检查+导出≤5分钟”已验收。方法、逐板结果、闸门原因与局限见 [变异基准文档](../docs/benchmark.md)。复现需本机官方示例；以下把结果写到临时目录，避免覆盖仓库基准记录：

```bash
python -m benchmarks.run --seed 20261204 --n 3 --repeats 5 --output /tmp/dfm-benchmark-results.json --doc /tmp/dfm-benchmark.md
```

缺样本可加 `--examples-root /absolute/example-projects`；基准命令缺文件会报错，相应 pytest 用例则跳过。


## 模型兼容

当前开发中转仅允许指定编程客户端，独立 Agent 请求返回 HTTP 403 `client_not_allowed`。最新 `samples/bad_board/agent_report.md` 和 `samples/quickstart/agent_report.md` 均为 **offline**，HTTP 请求各 1 次、工具调用 0 次，不能作为模型成功证据。旧中转成功记录不代表当前链路可用，不通过伪装客户端绕过限制。

Agent 真实模型调用待接入 DeepSeek、通义千问、智谱或 Kimi 的官方 OpenAI 兼容端点。客户端 vendor 预设和 `DFM_VENDOR` 已可用；`agent` 与 `report --agent` 均支持 `--vendor {openai,deepseek,dashscope,glm,kimi}`，优先于 `DFM_VENDOR`。四家预设均使用 POST `/chat/completions`（`--api chat`），发送嵌套 `function` 工具定义，按 `tool_calls[].id` 回传 `role=tool`、`tool_call_id` 和 JSON 字符串结果。已验证：离线模板、Chat Completions 多轮/多工具本地 HTTP mock、Responses 协议 Fake 测试；**四家均未做带密钥的真实服务验证，也未完成两家模型实测兼容验收**。

| vendor（`DFM_VENDOR`） | 官方 base_url | 默认模型 | 密钥环境变量 | 来源 |
| --- | --- | --- | --- | --- |
| `deepseek` | `https://api.deepseek.com` | `deepseek-flash` | `DEEPSEEK_API_KEY` | [DeepSeek 官方文档](https://api-docs.deepseek.com/) |
| `dashscope` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen4-max` | `DASHSCOPE_API_KEY` | [百炼官方文档](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) |
| `glm` | `https://open.bigmodel.cn/api/paas/v4` | `glm-5.3-flash` | `ZHIPU_API_KEY` | [智谱 OpenAI 兼容文档](https://docs.bigmodel.cn/cn/guide/develop/openai/introduction) |
| `kimi` | `https://api.moonshot.cn/v1` | `kimi-k3.1-pro` | `MOONSHOT_API_KEY` | [Moonshot 官方文档](https://platform.kimi.com/docs/get-api-key) |

```bash
# 密钥在环境中注入；示例不包含实际密钥
export DEEPSEEK_API_KEY='替换为自己的密钥'
dfm-agent agent tests/fixtures/bad_board.json '总结违规并提出修复顺序' --vendor deepseek --profile 2layer --edge cnc
# HTML 的可选 Agent 解读同样支持 --vendor
dfm-agent report tests/fixtures/bad_board.json --agent --vendor deepseek -o /tmp/report.html
```

2026-12-04 联网逐项读取官方文档，四个模型 ID 均有明确示例，予以保留。百炼官方说明公共域名仍可使用，默认无需 Workspace ID；设置 `DASHSCOPE_WORKSPACE_ID` 可切换北京工作空间域名，并须使用同地域密钥。逐项出处与核对记录见 [Agent 文档](../docs/agent.md)。

`DFM_MODEL` 可覆盖默认模型，`DFM_API_KEY_ENV` 指定密钥变量名；选择四家厂商后不继承通用 `OPENAI_BASE_URL/OPENAI_API_KEY`，避免误发到旧中转。不选 vendor 或指定 `--vendor openai` 时支持原有通用配置和 `--api responses`。默认模型只是配置预设，可用性、地域与工具能力以控制台为准。缺密钥或调用失败会标注离线降级。完整优先级、地域配置和验证记录见 [Agent 文档](../docs/agent.md)。

另可通过 `agent --backend codex-cli` 使用本机已安装并登录的 Codex CLI，经 MCP 检查并写入独立修复副本后复检：

```bash
dfm-agent agent tests/fixtures/bad_board.json '检查工程并报告人工处理项' --backend codex-cli --profile 2layer --edge cnc
```

后端回归测试使用假 Codex；该后端的真实运行记录：待真实运行记录。参数、写回边界和失败回退见 [Agent 文档](../docs/agent.md)。


## MCP 服务器与 skill/

安装后可用 `dfm-agent-mcp` 或 `python -m dfm_agent.mcp_server` 启动标准库 stdio 服务器，无需桌面客户端或模型密钥。当前共 8 个工具：`dfm_stats`、`dfm_check`、`dfm_fix_plan`、`dfm_fix_apply_copy`、`dfm_manual_guide`、`dfm_render_svg`、`dfm_report_html` 及新增的只读 `dfm_diff`；`dfm_fix_plan` 仅在内存中试算，报告只新增文件，拒绝覆盖工程或已有输出。协议固定兼容 MCP `2025-11-25`，客户端须支持该版本。

以下每个客户端各一行配置；将 `/absolute/...` 换成实际绝对路径，脚本须已安装在指定虚拟环境中：

- Codex：`codex mcp add jlc_dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results`
- Claude Code：`claude mcp add --transport stdio --scope user jlc-dfm -- /absolute/dfm-agent/.venv/bin/dfm-agent-mcp --root /absolute/board-inputs --output-dir /absolute/dfm-results`
- Cursor：在项目 `.cursor/mcp.json` 写入 `{"mcpServers":{"jlc-dfm":{"type":"stdio","command":"/absolute/dfm-agent/.venv/bin/dfm-agent-mcp","args":["--root","/absolute/board-inputs","--output-dir","/absolute/dfm-results"]}}}`。

独立技能 [`skill/SKILL.md`](../skill/SKILL.md) 名为 `jlc-dfm-check`，包含 MCP 优先、CLI 备用、结果解释及桌面复核流程。将 `skill/` 内容复制到宿主支持的技能目录下的 `jlc-dfm-check/`（例如 Claude Code 的 `~/.claude/skills/jlc-dfm-check/`），保留仓库供桌面脚本使用；技能安装与 MCP 配置相互独立。Windows 脚本路径、权限边界、完整配置与排错见 [MCP 接入文档](../docs/mcp.md)。子进程协议集成测试已通过，Codex / Claude Code / Cursor 的真实客户端接入仍待本机验证。

</details>
