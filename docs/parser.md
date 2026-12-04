# EasyEDA Pro PCB 解析

## eprj3 现状

2026-12-04 的调查确认，现代 `.eprj3` 是文件夹工程，而不是 ZIP 或 SQLite：根目录有同名的 JSON 索引（`format: "folder"`、`profile.pcbs`），PCB 数据在 `pcb/<标题>.epcb2`。`.epcb2` 是 `DOCHEAD||JSON|` 逐行容器，最后一个 `PCB` 文档是主板，记录字段采用命名形式（例如 `LINE.layerId/startX/endX`、`POLY.path`、`PAD.defaultPad`）。解析器复用 `epru` 的严格分隔记录、嵌入 `FOOTPRINT`/`DEVICE` 收集和 EPRJ2 几何解码；旧版目录中的数组 JSON 仍兼容，板名优先从索引 `profile.pcbs` 映射。

资料核查：本地 `/workspace/work/eda/easyeda-cli-skill` 全文 grep 只确认 `.eprj3` 为双向同步的文件夹工程及 `open --path` 支持；官方格式字段与路径说明来自 [嘉立创EDA Pro 文档](https://prodocs.lceda.cn/cn/format/pcb/shape/) 和客户端 `doc format --search PCB`。GitHub 代码搜索 `extension:eprj3` 找到官方 [easyeda/easyeda-eprj3-skill](https://github.com/easyeda/easyeda-eprj3-skill)，其 MIT 许可样本已下载到 `/workspace/work/fieldtest/eprj3/easyeda-eprj3-skill/`（仅实地调查，不入库），其中 `templates/project-index.eprj3` 与 `templates/pcb.epcb2` 已用解析器烟测。

本机 JLCEDA Pro `4.1.126.e878aa07` 的 `--help` 接受 `.eprj3` 的 `open --path`；`doc api --search eprj3` 只有坐标轴方向类型，`doc api --search save` 只有 `PCB_Document.save`、`SCH_Document.save` 和文件流保存接口，没有工程新建/另存为 `.eprj3` 方法。因而没有把未核实的 API 当作导出证据，也没有生成客户端另存样本；真实样本结构以 GitHub 许可样本和上述官方格式查询为依据。

对下载的 `templates/pcb.epcb2` 运行 `lceda-pro format validate` 返回顶层 `ok:true` 但嵌套 `value.ok:false`，报告 5 个旧模板缺少 `PREFERENCE/PRIMITIVE` 必填字段；这属于样本与 4.1.126 校验器版本差异，不影响其 `DOCHEAD`、PCB 记录和解析烟测结果。`python -m dfm_agent.parser stats/check` 均已对该样本执行完成。

## 工程格式识别与 ZIP 导出

`parse_all()` 优先识别 SQLite 文件头（即使后缀是 `.epro2`），ZIP 则交给 `archive.py`；目录和 `.eprj3` 仍走 EPRJ3 读取器。旧版 `.epro/.epro2` ZIP 必须包含 `project.json` 的 `pcbs` 映射及 `PCB/<uuid>.epcb`，封装来自 `FOOTPRINT/<uuid>.efoo` 或 PCB 文件前置的 `DOCTYPE FOOTPRINT`/`HEAD.uuid` 文档。这些逐行 JSON 数组复用 EPRJ2 解码器，不把封装行混作 PCB 图元；Device 属性可通过 project.json 的器件属性查找封装。旧版空数组占位忽略，HEAD 作为元数据；POURED 缓存按所属 PCB 及父 POUR 处理，仍使用 10 mil 单位。

V3 `.epro2` ZIP 采用 `project2.json` 加一个 `.epru` 对象日志；独立 `.epru` 文本也可直接读取。日志中的 `DOCHEAD || JSON` 对象记录会将已核实的 LINE、VIA、PAD、COMPONENT、ATTR、PAD_NET、POLY、FILL、TEARDROP、POUR、STRING、LAYER 和 POURED 字段转换成共享几何解码器使用的记录。封装 PAD 会按器件实例镜像、旋转、平移，实例网络从 PAD_NET 关联。尚未确认的 V3 ARC/CIRCLE 不猜字段，按未知图元计数。

ZIP 不落盘解压，拒绝重名成员、坏编码/元数据、缺失 PCB/封装以及读取成员超过 128 MiB 或累计超过 512 MiB。SQLite magic 优先于 ZIP 内容嗅探；直接的 DOCHEAD/|| 文本只在 `.epru` 后缀走 V3 解码，改名日志给出中文错误。V3 指格式协议，也可能由 4.x 编辑器导出；这不代表所有 V3 图元都已实现。

8 个工程包和 6 个独立日志的来源、结构和逐样本 stats/check 结果见 [真实工程实地测试](field-test.md)。

只读打开 SQLite，读取 `documents.docType=3` 的逐行 JSON；不会读取原理图文本。PCB/封装坐标单位 mil，乘 0.0254 得到毫米，保留原生笛卡尔坐标（不全局翻转 Y）。字段索引从 0 开始。官方格式说明：[图形与路径](https://prodocs.lceda.cn/cn/format/pcb/shape/)、[焊盘与过孔](https://prodocs.lceda.cn/cn/format/pcb/pad_via/)、[文字](https://prodocs.lceda.cn/cn/format/pcb/text/)、[尺寸工具](https://prodocs.lceda.cn/cn/format/pcb/dimension/)。当前在线说明已采用命名字段，旧版数组字段另通过本机真实 EPRJ2 记录及回归用例核对。

| 记录 | 数组字段与处理 |
|---|---|
| LINE | 网络 3、层 4、起终点 5～8、线宽 9；层 11 进入板框，不当作铜线 |
| ARC | 起终点 5～8、扫角 9、线宽 10；逆时针为正；保留 `arcs`，检查用不超过 1° 步进的折线，避免把圆弧当弦 |
| POLY | 层 4、路径 6；仅层 11 进入板框 |
| VIA | 网络 3、中心 5～6、孔径 7、铜盘直径 8 |
| PAD | 网络 3、层 4、编号 5、中心 6～7、旋转 8、孔 9、铜盘外形 10；孔与铜盘分别读取 |
| STRING | 层 3、位置 4～5、正文 6、字体 7、字号 8、笔画宽 9；10～11 是字重/斜体标志，不能读作字高 |
| ATTR | 所属对象 3、层 4、位置 5～6、名称/值 7～8、名称/值显示标志 9～10、字体 11、字号 12、笔画宽 13 |
| POUR | 网络 3、层 4、边界 8；边界归一为毫米 `points`，`filled=false`，不把敷铜范围当实际铜 |

路径按命令解释：`R x y width height rot isCCW [round]` 从左上点向负 Y 延伸高度，并应用旋转；可选圆角采用圆弧离散。`CIRCLE cx cy radius [isCCW]` 生成闭合圆；普通路径 `x y L x y … ARC angle x y …`（含 CARC）保留各线段和带符号圆弧，不把命令参数机械配成坐标。未知命令不猜测；贝塞尔目前不支持。开放板框不会强行闭合，规则端可拼接端点吻合的板框片段。

封装来自 `components.docType=4`，按 PCB 实例的 Footprint 属性，或 Device 对应的 `attributes.Footprint` 查找；每个实例独立展开 PAD。局部坐标先在底层沿 Y 方向镜像，再应用实例旋转和平移；顶底铜层随实例翻转，多层焊盘保持 12 层。`PAD_NET` 按实例 ID 和焊盘编号赋网络，独立 PAD 不再误挂到前一个 COMPONENT。真实示例验证了 90° 顶层旋转及底层镜像后的同网连接。

Board.Pad 没有旋转字段：保留铜盘原始形状尺寸，90°/270° 时交换宽高；任意角度焊盘轮廓、特殊层铜盘、多边形焊盘轮廓尚不能完整表达，相关几何检查不能替代原生 DRC。长圆孔以短轴记录标称孔径，不能还原完整槽孔。文本的 `width` 是笔画宽、`height` 是字号，并非字符串包围盒；只导出丝印层 3/4 的 STRING 及至少显示名称或值的 ATTR。板外教学文字保持原坐标，不凭位置删除。

若存在 `coppers`，只读取同一 PCB 的缓存及存在的父 POUR；旧版 `POURED` 缓存使用 10 mil 坐标，归一为毫米 `fill_points`（每个铜岛含外环/洞）。规则端只用这些实际填铜环建立连接，不用未填充的边界。缓存可能过期，仍需编辑器重新铺铜和 DRC 确认。

## FILL、TEARDROP 与 IMAGE

字段语义参照官方[形状图元格式](https://prodocs.lceda.cn/cn/format/pcb/shape/)；该页目前展示命名字段，以下旧版 EPRJ2 数组下标根据本机官方样本原始行核对。FILL 的网络/层/边宽/填充样式/复杂路径依次位于数组下标 3/4/5/6/7；TEARDROP 的网络/层/简单多边形路径/组 ID 位于 2/3/4/5；IMAGE 的层、起点、宽高、角度、镜像、路径位于 3、4～5、6～7、8、9、10。

quickstart FILL e107 的圆心 (90,-95) mil 换算为 (2.286,-2.413) mm，半径 61.0236 mil 换算为 1.55 mm；同板 IMAGE 起点 (640,-2140) mil 为 (16.256,-54.356) mm，尺寸 937.5327×157.4803 mil 为约 23.8133×4.0000 mm。TEARDROP 原始路径坐标使用同一 mil→mm 系数。

核查解析后的 quickstart FILL：e107 位于 layer 12，空网络，361 点近似圆，顶点样本 (3.836,-2.413)、(3.836,-2.386)、(3.835,-2.359) mm；e108 同为 layer 12，顶点约 (79.020,-2.286)、(79.020,-2.259)、(79.019,-2.232) mm；e111/e112 也在 layer 12，分别位于板右下和左下。它们均是贴着板边的圆形定位图形，解析为圆形铜 FILL。器件内封装 FILL 需按所属原始层判断，不能因名称含 FILL 自动视作铜；当前代码只把官方铜层号 1、2、12、15～46 纳入铜几何，器件丝印/阻焊层不进入铜检查。依据官方层定义，1/2 为顶/底铜，12 为多层对象，15～46 为内电层编号；封装变换后的铜层按底面镜像规则处理。非铜层仍作为已识别图元保留在解析路径中，不参与铜间距。

FILL 仅在铜层（1、2、12、15～46）进入检查；层 12 按全铜层对象处理。封装 FILL 先在局部坐标解析，再按实例镜像、旋转和平移，底层实例同时交换顶/底铜层。官方定义的 fillStyle 取值为 0 实心、1 网格、2 内电层；当前检查将路径范围作为完整多边形铜处理，不模拟网格空隙、热焊盘、动态避让或已求解敷铜间隙。非铜层 FILL 被识别但不当成铜。TEARDROP 多边形参与铜间距和板边检查，可证明同层同网短线端点连通，同网铜间距豁免。IMAGE 在层 3/4 仅计入 Board.silkscreen_images，不将图片路径或包围矩形当作铜/丝印碰撞几何。

## 多 PCB 和命令入口

本任务约束 `dfm_agent/cli.py` 只改错误处理，因此多板功能放在 parser 模块的新入口中：

```bash
python -m dfm_agent.parser stats "中文 空格/工程.eprj2"
python -m dfm_agent.parser check "工程.eprj2"                 # 默认逐板独立检查
python -m dfm_agent.parser check "工程.eprj2" --pcb "PCB名称"
python -m dfm_agent.parser check "工程.eprj2" --pcb 2         # 序号从 1 开始
python -m dfm_agent.parser check "工程.eprj2" --profile 4layer --edge cnc
python -m dfm_agent.parser stats "工程.eprj2" --debug
```

JSON 输出为 `{"pcb_count": N, "pcbs": [...]}`，每组含 `pcb`（名称、ID、序号）、`outline_size_mm`、`parser` 诊断和 `result`（原 stats/check 结构）。`pcb_count` 是本次选中的板数；未指定 `--pcb` 时就是全部板数。板框尺寸是本板所有 11 层板框路径的轴对齐包围盒，不是整份工程叠加的包围盒。没有板框时为 `null`。检查引擎每次只收到一块板，板间重叠不会误报间距违规。

名称先精确匹配，否则解释为从 1 开始的序号。重复名称需用序号；错误名称/越界序号显示可选列表。顺序为 SQLite `sort_ticket, rowid`，旧表无 `sort_ticket` 时使用 `rowid`。优先使用 `display_title`，其次 `title`，最后文档 ID。选中某板时不解码其他板的损坏行。

API：`from dfm_agent.parser import parse_all; boards = parse_all(path, pcb=None)`。返回各自独立的 `Board`，附带 `pcb_name/pcb_id/pcb_index/parser_info`。`parse(path, pcb=...)` 返回单板。为兼容现有调用方和旧基准测试，未指定选择器的旧 `parse()` 在多板时仍返回合并视图，并发出中文警告；**新 DFM 调用必须使用 parse_all()**。原 `python -m dfm_agent check/stats` 遇到多板会报错，引导使用上述新入口，避免把合并几何当成单板检查。原入口尚未增加 `--pcb` 参数。

## REGION 禁止区域

2026-12-04 直接读取官方 [PCB 形状格式 REGION](https://prodocs.lceda.cn/cn/format/pcb/shape/#region-区域)。命名字段为 `id`、`layerId`、`width`、`prohibitType`、`path`、可选 `name`；path 为复杂多边形，第一环外框、后续环内洞，未闭合时自动闭合。旧数组通过 08 原始记录核对：下标 1/3/4/5/6 分别为 ID/层/描边宽/禁止类型/多边形。描边宽是显示属性，不作为禁区外扩距离。

| prohibitType 数字 | 规范化类型 | 含义 |
|---|---|---|
| 1 | TRACK + FILL | 禁止布线与填充（旧版兼容） |
| 2 | COMPONENT | 禁止元件 |
| 3 | VIA | 禁止过孔 |
| 4 | COPPER + INNER | 禁止覆铜与内电层（旧版兼容） |
| 5 | TRACK | 禁止布线 |
| 6 | FILL | 禁止填充 |
| 7 | COPPER | 禁止覆铜 |
| 8 | INNER | 禁止内电层 |

07 的 V3 实录采用字符串 `TRACK`、`COPPER`，同时支持上述规范化字符串。空数组表示未禁止任何类型；未知值保存在 `unknown_types`，不推测其语义。`regionType` 非 PROHIBIT 的区域不触发禁止规则。层 12 表示多层对象，同层或多层参与检查。

结果保存在 `board.parser_info['regions']`（毫米多边形、原始 ID、层、类型），原始走线/过孔/元件标识与几何保存在 `keepout_objects`；parser CLI JSON 的 `parser` 字段包含这些信息。Board 通用 JSON 序列化目前不保存动态 parser_info，需直接检查解析所得 Board，不能先经 Board.to_json/from_json 中转。封装内部 REGION 尚未展开；元件仅核对放置原点，输出附近似说明，不能替代封装外形检查。

## 异常和只读行为

- 非 SQLite 文件、零字节文件、缺失/不兼容表、空工程、仅有原理图的工程，均给出中文原因和重新导出/添加 PCB 等操作提示；不创建不存在的输入数据库。
- 损坏 JSON 不再跳过：标明 PCB、原始行号；短记录、错误结构、无效数值、坏封装和坏铺铜缓存均失败，不输出看似成功的部分几何。空白行及官方 FPC 封装中的合法 `[]` 占位记录仍允许。未选中的 PCB 和未引用封装不解码。
- 解析到但未支持的图元按类型计入 `parser.unknown_primitives`，封装内部用 `footprint:` 前缀，每个实例分别计数。API 的同一信息在 `board.parser_info`；所有入口还发出中文警告，避免旧 stats/check 调用静默遗漏。规则/画布等元数据单独计入 `ignored_metadata`。这些数量不是违规数量，也不代表已完成对应几何检查。
- REGION 已解析并参与 `keepout_violation`，字段和限制见下文；不再计入未知图元。官方[尺寸工具格式](https://prodocs.lceda.cn/cn/format/pcb/dimension/)说明 DIMENSION 是标注工具，仍只计数。独立 FONT 仍为未知类型，不猜作 STRING 或铜。
- 原生坐标/尺寸必须为有限数，绝对值不超过 10⁹ mil；超大值、NaN、Infinity、布尔值均失败，提示检查单位/对应图元。这是防溢出的宽松上限，不是制造尺寸规范。
- 路径使用 SQLite URI 编码，支持中文、空格及 `# ? %`。数据库以 `mode=ro` 和同一读取事务读取，及时关闭连接；只读文件/目录且无有效 WAL 时用 `immutable=1`，避免尝试生成 `-shm`。有未清空 WAL 时不启用 immutable，以免漏掉最新提交；若系统无法在只读目录访问 WAL 共享内存，提示连同 `-wal/-shm` 复制到可读目录。解析器不写工程内容。
- CLI 运行时错误退出码为 2，默认只显示中文可操作错误信息；主入口和 parser 入口均仅在显式 `--debug` 时打印异常栈。参数语法错误仍由 argparse 处理。
- EPRJ3 目录中的旧数组 PCB 文档共用同一严格解码器，保留旧的无 DOCTYPE 几何 JSON 兼容；V3 日志只支持上文列出的实测类型与属性映射，尚不能宣称完整支持现代 EPRJ3。缺少本地封装库的元件会明确失败，不假装焊盘数为零。

## 五个官方示例黄金结果（2026-12-04）

来源：`~/LCEDA-Pro/example-projects/`。冻结数据在 `tests/fixtures/parser_official_golden.json`，逐板测试在 `tests/test_parser_golden.py`；PCB 数另直接查 SQLite `docType=3` 交叉确认。尺寸单位 mm，显示到 4 位小数。丝印计数指可见 STRING/ATTR 文本，**不含图形丝印线、图片、填充**；走线遵循前述 LINE/ARC 口径。

| 工程 | PCB 总数 | PCB 名称/序号 | 板框尺寸 mm | 走线 | 焊盘 | 过孔 | 可见丝印文字 | 板框路径 |
|---|---:|---|---|---:|---:|---:|---:|---:|
| 3D外壳设计 | 0 | — | — | — | — | — | — | — |
| FPC补强设计 | 1 | 1 / PCB1 | 56.8960 × 13.5890 | 16 | 36 | 0 | 0 | 2 |
| 彩色丝印设计 | 2 | 1 / 安排上了_V-CUT拼板 | 42.1640 × 42.2910 | 11 | 11 | 2 | 0 | 1 |
| 彩色丝印设计 | 2 | 2 / 安排上了_邮票孔拼板 | 41.9999 × 41.9999 | 11 | 11 | 2 | 0 | 1 |
| 快速入门 | 1 | 1 / PCB | 80.0000 × 60.0000 | 98 | 83 | 0 | 52 | 1 |
| 面板打印设计 | 0 | — | — | — | — | — | — | — |

旧表中的“彩色丝印 22/22/4”和两条板框，是两块板合计，不能当作一块板；新黄金测试固定每块板的 11/11/2。3D外壳工程 documents 表无行；面板打印有 6 个 docType=26 文档，无 PCB。二者解析错误，不当作 DFM 通过。FPC 中两条板框的包围盒一起计入上述尺寸。

快速入门 83 个焊盘为 1 个独立 PAD 加 82 个实例焊盘，52 条丝印是 19 条 STRING 加 33 条显示的 ATTR；板框约 `(0,0)→(80,0)→(80,-60)→(0,-60)→(0,0)`。彩色丝印/FPC 的 STRING 在文档层 13，故可见丝印文本数为零，不表示没有丝印图形。

（FILL/TEARDROP 支持前的历史记录）当时尚未纳入几何的类型：FPC 有 `FPC_FILL:2`、`footprint:FILL:40`；彩色丝印每板 `OBJ:2`；快速入门有 `FILL:4`、`TEARDROP:84`、`IMAGE:2`、`footprint:FILL:181`。这些遗漏必须结合原生 DRC 复核，不能按零风险理解。

## headless CLI 交叉核对与限制

本机检测脚本未在常规安装路径找到客户端；根据现有 `scripts/with-session.sh` 的路径验证实际安装为大陆版 **JLCEDA Pro 4.1.126.e878aa07**，可执行文件 `/workspace/work/eda/client/lceda-pro/lceda-pro`。无 DISPLAY 直接启动失败，使用 `xvfb-run -a dbus-run-session` 后 `--help` 和本地 `doc api` 正常。实际查询了 `PCB_PrimitiveLine/Pad/Via.getAll`、`DMT_Project.waitForReady/openProject`、`DMT_Pcb`、`DMT_EditorControl.openDocument/waitForDocumentReady`、`PCB_PrimitiveString.getAll` 文档。

先在一个 headless 会话尝试通过 `dmt_Project.openProject(绝对路径)` 切换五个工程，第一次调用整段脚本就在 180000 ms invoke 预算内未返回：`REQUEST_TIMEOUT`；会话随后按脚本关闭。又通过 `PROJECT_PATH=... scripts/with-session.sh ...` 为五个工程逐一创建会话，`waitForReady` 返回 false，没有得到可激活的 PCB。不能把这些情况当作 getAll() 返回 0。

后续直接探测 `pcb_PrimitiveLine.getAll()`、`pcb_PrimitivePad.getAll()`、`pcb_PrimitiveVia.getAll()`，无活动 PCB 时三者均返回/抛出 `TypeError: Cannot read properties of null (reading 'map')`。**因此本轮没有取得有效的 CLI 图元计数，不宣称与解析器数值相等，也不把差值记为零。** 每工程的状态/错误保存在小型 JSON 证据夹具 `tests/fixtures/parser_cli_crosscheck.json`；未将几十 MB 的工程或 Electron 日志提交进仓库。

| 工程 | SQLite PCB 数 | headless getAll 计数 | 可确认的差异 |
|---|---:|---|---|
| 3D外壳设计 | 0 | 未核对，无活动 PCB | 数值不可比；SQLite 明确无 PCB |
| FPC补强设计 | 1 | 未核对，无活动 PCB | 不填造差值 |
| 彩色丝印设计 | 2 | 未核对，无活动 PCB | 旧解析器合并两板；新结果分板 |
| 快速入门 | 1 | 未核对，无活动 PCB | 不填造差值 |
| 面板打印设计 | 0 | 未核对，无活动 PCB | 数值不可比；面板文档不是 PCB |

结束时 `doctor` 返回 endpoint=`JLCEDAPro65e51dd2`、connected=false、bridgeVersion/versionMatch=null；`mode query` 为 HALF_OFFLINE，`session list` 为空。最终五个独立探测会话均确认 closed，未使用 Source API；没有遗留本次创建的会话。

可复核命令（JS 可在 /tmp 创建，仓库脚本不改；从 /tmp 运行可避免现有包装脚本将 step 结果复制进仓库 samples）：

```bash
PROJECT_PATH="$HOME/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2"   /绝对仓库路径/scripts/with-session.sh /tmp/count-pcb.js
```

有效计数必须先 `await eda.dmt_Project.waitForReady(...)`、`await eda.dmt_Pcb.getAllPcbsInfo()`，对每板 `openDocument(uuid)` 和 `waitForDocumentReady(tabId)`；仅二者成功后才能比较 `await eda.pcb_PrimitiveLine.getAll()` 等数组长度。Line API 可能包含非铜层直线；Pad API 的独立焊盘与封装展开口径要另核对；String API 不保证包含显示的 ATTR。即使可调用也不能直接把任意返回值当作与本表相同口径。

## 回归运行

```bash
python -m pytest -q
DFM_EXAMPLE_PROJECTS="$HOME/LCEDA-Pro/example-projects" python -m pytest -q tests/test_parser*.py
```

没有安装官方工程时，仅逐工程黄金测试 skip；合成异常、多板、CLI、只读和 WAL 测试不依赖本机大样例，fixture 由代码在 pytest 临时目录生成。八类必测输入及额外的截断数据库、字段缺失、重名选择器、未选中坏板、缺失封装、EPRJ3 版本不支持都有回归覆盖。

前轮最终验证：`python -m pytest -q` 为 **213 passed**；22 条 UserWarning 是未支持图元与旧多板兼容接口的显式诊断。`git diff --check` 通过。

V3 日志解析与归档回归完成后的验证：以 `python -m pytest -q` 为准；真实 `.epro*` 和 `.epru` 样本的逐项结果见 [现场记录](field-test.md)。
