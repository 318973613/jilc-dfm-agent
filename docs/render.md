# SVG 几何预览

路径约定：`${LCEDA_USER_DIR}` 为本机 LCEDA-Pro 用户数据目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

`render` 将解析后的 `Board` 直接画成 SVG，仅使用 Python 标准库，无 matplotlib、EDA 桌面或模型服务依赖。它是解析结果的诊断预览，不是 Gerber、原生 DRC 或可制造性验收结果。

## 使用

```bash
python -m pip install -e '.[dev]'
dfm-agent render tests/fixtures/bad_board.json -o /tmp/board.svg
dfm-agent check tests/fixtures/bad_board.json > /tmp/check.json
dfm-agent render tests/fixtures/bad_board.json --check /tmp/check.json -o /tmp/checked.svg
python -m dfm_agent render /path/to/project.eprj2 -o /tmp/project.svg
```

输入可为 Board JSON 或工程路径；工程通过已有 parser 分派，包括 `.eprj2` 和已有目录解析原型。后者的实际覆盖范围仍取决于 parser。未传 `--check` 时不自动执行规则检查，图例显示“未加载检查报告”。

```bash
dfm-agent render tests/fixtures/bad_board.json -o /tmp/board.svg --png
dfm-agent render tests/fixtures/bad_board.json -o /tmp/board.svg --png /tmp/board-large.png
```

`--png` 默认额外生成同名 `.png`，也可指定目标路径。优先调用已安装的可选 Python 包 `cairosvg`，否则寻找 PATH 中的 `rsvg-convert`。两者都没有时向 stderr 提示，保留 SVG，退出码仍为零；转换器自身报错则不会宣称 PNG 成功。禁止让 PNG 覆盖 SVG。本次运行环境两者均不可用，已实际验证缺依赖提示；没有因此增加项目依赖。

## 坐标、图元和图例

- 单位为毫米，X 向右、EDA 笛卡尔 Y 向上。一个统一的 SVG 视口变换翻转 Y，原始几何坐标保持不变；文字另作局部翻转以保持正向可读。板框、走线、焊盘、过孔、铺铜和违规使用同一坐标系，不为单独某类图元偷偷改符号。
- 顶层（1）走线红色、底层（2）蓝色；`stroke-width` 使用真实模型线宽。其他层线条保留并用辅助颜色显示。板框为多段折线，不会把两个点自动扩成矩形，不会把开路径自动闭合。
- `Board.arcs` 使用 `start`、`end`、`angle`（笛卡尔有符号扫角，度）、`layer` 和 `width`，生成 SVG `A` 圆弧。端点需不同，扫角绝对值在 0 与 360 之间。11 层画作板框；若 parser 同时提供对应弦线，匹配端点、层、宽度后仅画一次真实圆弧，保留原走线编号。圆弧边界采用整圆的保守包围盒。
- 焊盘以模型中心、宽高绘制：`RECT/RECTANGLE` 为矩形，`ROUND/CIRCLE/ELLIPSE` 为椭圆，`OVAL/OBLONG` 为胶囊形。尺寸或形状未知时仅用十字标中心并在图例注明，不臆造实体尺寸；模型未提供旋转信息，不能恢复旋转。过孔按外径画铜盘、孔径画白孔；焊盘有 `hole` 时同样画孔。
- 丝印保留每条文本的坐标和层，并用小十字标记锚点。字高缺失或为零时仅为可见性选用 1 mm 显示字号，元素带 `data-font-size-fallback="1mm"`；不反写模型、不据此更改检查结果。`Text.width` 不被误当成整串文字的宽度。字体度量、字重、对齐和旋转并未完整进入 Board，因此不声称还原原生字形边界。支持多行与 XML 转义。
- 铺铜仅画已归一的轮廓，不求解实际填铜。`pours` 的 `points` 或 `path` 可为毫米点列 `[[x,y],...]`，也可为多个这样的点环（外边界/孔洞）；未知原生路径命令不猜测单位或含义，图例注明“路径未归一，未绘制”。parser 未导出的 POUR 无法在渲染端补回。
- 视口覆盖所有已知图元及板外文字，不以板框裁掉可疑坐标；长字符串采用保守的宽度估计。右侧为中文 SVG 文本图例，由浏览器自身字体回退渲染，不转成位图或字形路径。机器需有支持中文的字体；缺字方框属于字体环境问题。
- `check.json` 的每项违规按报告顺序编号，错误为紫红、其他级别为橙色圆圈；右侧展示中文规则名、对象和“测量值 / 阈值”。优先使用 `location`，否则从对象引用定位。仍无法定位时只保留图例，注明“无坐标”，不画在假想原点。同点多条违规可能重叠，可通过图例和 SVG 内 `title` 核对。

SVG 包含 `class="track"`、`via`、`pad`、`violation`、`board-outline`、`silkscreen`、`pour` 等可检查元素；例如 `track-0` 对应 Board 第一条走线，编号 `violation-1` 对应报告第 1 项（仅该项可定位时生成）。

Python 调用：

```python
from dfm_agent.models import Board
from dfm_agent.render import render, render_svg

board = Board.from_json("tests/fixtures/bad_board.json")
svg_text = render_svg(board)  # 不写文件
render(board, "/tmp/preview.svg")  # 写文件，返回 Path
```

## quickstart 实测与解析问题记录

2026-12-04，读取本机真实 SQLite 样例 `${LCEDA_USER_DIR}/example-projects/示例工程_快速入门.eprj2`，查询 `documents.docType=3` 的逐行 JSON 并对照 `parse()` 结果。未修改 parser 或样例检查 JSON。可复现命令：

```bash
python -m dfm_agent render \
  "${LCEDA_USER_DIR}/example-projects/示例工程_快速入门.eprj2" \
  --check samples/quickstart/check.json -o samples/quickstart/preview.svg
```

产物为 [preview.svg](../samples/quickstart/preview.svg)。已实际对该 SVG 作栅格化目视检查（仅用于 QA，通过系统 librsvg/cairo 动态库调用，不作为 `--png` 的第三种后端）：板框是一条位于走线上方的斜线，左下为走线，右侧有两列板外教学文字锚点，图例列出报告中的 19 项丝印字高告警。QA 环境未装中文字库，栅格预览出现缺字方框；SVG 原文保留完整中文，浏览器有中文字库时按字体渲染。

### 板框：确认是矩形命令被当作点对

原始记录：

```json
["POLY","e102",0,"",11,10,["R",0,0,3149.6063,2362.2047,0,0],1]
```

实际 `Board.board_outline`：

```text
[[(0.0, 0.0), (80.00000002, 59.99999938), (0.0, 0.0)]]
```

这三个点只有去回同一条对角线，没有矩形四边。按当前 parser 的 0.0254 缩放，两个尺寸约为 80 × 60 mm。对照源码可确认：parser 从索引 1 开始机械地两两取数，没有解释 `R` 矩形命令，因而把宽高当第二个坐标，末尾两个零当回原点。

98 条走线的坐标范围实测为 X≈3.5600～78.0385 mm、Y≈−50.0004～−11.0000 mm。板框却延伸到 Y≈+60 mm，所以在统一 Y 变换后位于走线上方。**推测**：`R` 的高度可能是向下的正尺寸，不能直接当作笛卡尔正 Y 端点；正确矩形很可能覆盖 X=0～80、Y=−60～0。仅凭此原始记录不能宣布已完成全部格式语义验证，因此渲染不修成这个推测矩形。

### 焊盘：不是空列表，而是只剩一个显式 PAD

本次 `Board.pads` 实测 **1 个**，中心约 `(46.500001, −27.750000)`，`shape='ROUND'`，宽高均 `0.9144`，`hole=None`。这修正了“似乎为空”的初步印象；预览确实只会画这一枚模型焊盘，其他封装焊盘不出现。

原 PCB 记录计数为 1 条 `PAD`、82 条 `PAD_NET`、33 条 `COMPONENT`。唯一显式 PAD 的相关字段为：

```text
... layer=12, ..., x=1830.7087, y=-1092.5197,
r[8]=0, r[9]=["ROUND",36,36], r[10]=["ELLIPSE",60,60], ...
```

parser 把 `r[9]` 作为焊盘外形、`r[8]` 作为孔信息，实际未使用 `r[10]`。**推测**：此处圆形孔和铜盘外形的字段可能读错；36 与 60 若分别为孔径与铜盘尺寸，模型外径与孔信息都会失真。另一个待查方向是封装库图元与 `PAD_NET` 的实例展开；`PAD_NET` 的存在本身不等于已经验证有 82 个可直接绘制的实体焊盘。渲染器只忠实画模型尺寸，不能补造库焊盘或把 60 擅自换入模型。

### 文字：板外教学说明确实存在，不能一概归为坐标错误

19 条文字全部在 3 层。其 X 总范围为 **13.750000～144.272 mm**；4 条 VO1/GND/VO2/GND 锚点在 X≈73.926～74.456，仍处在假设的 0～80 mm 板宽内；14 条锚点 X>80 mm，确在板外。

原始 `STRING` 已含相同的坐标，例如标题 `PCB设计常规事项` 的原始 X=5680，乘 0.0254 恰为 144.272 mm。板外内容还包括“敷铜框：大面积敷铜功能”“放置板框：板子外形设置”“设计检查”“生产文件导出”等教程文字。**推测**：不少板外注释本来就是教学画布内容，并非 renderer 移错位置；仅凭板外位置无法指控 parser 的 X 字段错位。本预览保留其位置。

另有可确认的数据异常：全部 `Text.height=0.0`。如首条原始 STRING 在字体名后依次为 `120,10,0,...`，parser 却取 `r[10]=0` 作字高；其余常见为 `100,10,0,...`。**推测**：字号可能位于 `r[8]`，而 `r[10]` 可能是旋转等非尺寸字段，需要 parser 另行核实。本任务不更正，也不把显示回退字号当检查输入。现有检查报告的 19 项 `min_silk_height` 因此被如实标记，不能据此断言原生设计真的全是零字高。

### 铺铜：原始一条，Board 中零条

SQLite PCB 中实测有 1 条 `POUR`，而 `Board.pours` 为空。原始记录在索引 6 为字符串 `POUR2`，在索引 8 有 `[["R",-88.5827,88.6424,3287.3968,2529.5874,0,0]]`。当前 parser 尝试把索引 6 转为层号并吞掉转换异常，足以解释为何此样例没有铺铜被导出。层号和路径字段的完整语义仍应由 parser 任务验证；预览不会从工程私自额外读出再拼回此轮廓。

## 验证

```bash
python -m pytest tests/test_render.py tests/test_cli_smoke.py -q
python -m pytest -q -rs
```

测试覆盖夹具 SVG 的 XML 合法性及 track/via/violation 数量、线宽与层色、统一 Y 方向、矩形/椭圆/胶囊焊盘与钻孔、文字锚点和转义、多段板框及圆弧、铺铜轮廓、无坐标报告、缺转换器提示路径和两种可选转换器调用。console 入口测试先 `shutil.which`，再查当前 Python 与 user scheme 的 scripts 目录，均不存在时 `pytest.skip`，不会因 `~/.local/bin` 未加入 PATH 而直接 assert 失败。
