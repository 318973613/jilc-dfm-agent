# EPRJ2 PCB 解析

只读打开 SQLite，读取 `documents.docType=3` 的逐行 JSON；不会读取原理图文本。PCB/封装坐标单位 mil，乘 0.0254 得到毫米，保留原生笛卡尔坐标（不全局翻转 Y）。字段索引从 0 开始。官方格式说明：[图形与路径](https://prodocs.lceda.cn/cn/format/pcb/shape/)、[焊盘与过孔](https://prodocs.lceda.cn/cn/format/pcb/pad_via/)、[文字](https://prodocs.lceda.cn/cn/format/pcb/text/)。当前在线说明已采用命名字段，旧版数组字段另通过本机真实 EPRJ2 记录及回归用例核对。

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

## 真实示例（2026-12-04）

| 示例 | 走线 | 过孔 | 焊盘 | 可见丝印文字 | 板框路径 | 铺铜定义 | 圆弧 | 层 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3d-shell | — | — | — | — | — | — | — | — |
| fpc-reinforcement | 16 | 0 | 36 | 0 | 2 | 0 | 0 | 90 |
| color-silkscreen | 22 | 4 | 22 | 0 | 2 | 0 | 0 | 209 |
| quickstart | 98 | 0 | 83 | 52 | 1 | 1 | 0 | 119 |
| panel-print | — | — | — | — | — | — | — | — |

两组无 PCB 文档的示例仍输出错误，不能当作 DFM 通过。五组 `stats.json/check.json` 已重新调用解析器和规则生成。测试真实示例缺文件时 skip，合成 SQLite 测试不依赖本机样例。

快速入门板框现在是 `(0,0)→(80,0)→(80,-60)→(0,-60)→(0,0)`，83 个焊盘中心均在板内，独立 PAD 铜盘直径 1.524 mm、孔径 0.9144 mm。52 条文字含原来的 19 条 STRING 和 33 条显示的实例属性。另两个有 PCB 的示例原 STRING 均为文档层 13，不再触发丝印检查。

```bash
python -m dfm_agent render /home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2 --check samples/quickstart/check.json -o samples/quickstart/preview.svg
python -m pytest -q
```

已用系统 librsvg/cairo 将该 SVG 转成 `/tmp/dfm-quickstart-qa.png` 目视检查：板框为包住走线和焊盘的矩形；板外教程文字仍可见。环境缺少中文字库，栅格图中文为缺字框，SVG 保留中文原文。`docs/render.md` 中之前记录的是修复前现象。
