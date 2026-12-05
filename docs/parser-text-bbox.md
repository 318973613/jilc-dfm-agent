# 丝印文字近似包围盒与阻焊扩展

解析器为可见的丝印层 `STRING` 和 `ATTR` 文本增加可选 `Text.bbox_mm`，格式为
`[min_x, min_y, max_x, max_y]`，坐标使用板坐标系毫米。原有 `Text.xy`、`width`
（笔画宽）和 `height`（字号）保持不变。不可见 ATTR 和非丝印层文本仍不进入
`Board.texts`。

包围盒是近似值，不是字体轮廓或光栅化边界。字符宽按等宽保守估算 `0.7 × 字高`，
以最长一行为宽度，多行按每行一个字高；笔画宽向文字四周扩展一半。原点按
`LEFT/CENTER/RIGHT` 与 `BOTTOM/MIDDLE/TOP` 定位，随后应用镜像和旋转，并取旋转后
四角的轴对齐包围盒。已知命名对齐来源保留原始对齐语义；旧数组中的对齐枚举 `3`
映射为已观察到的 `LEFT_BOTTOM`。原点字段缺省时使用该格式的默认 `LEFT_BOTTOM`；
无法识别非缺省对齐值或字号无效时，`bbox_mm` 为 `None`。角度按记录中的度数使用。

旧版 EPRJ2/EPRO 数组从 STRING 的对齐/角度字段和 ATTR 的对齐/角度字段读取变换；
V3 命名记录（EPRJ3、EPRO2）读取 `origin`（或 `align`）、`angle`（或旧字段
`rotation`）和显式 `mirror`。EPRJ3、EPRO2 与 ZIP 内 V3 日志共用相同解码路径；旧版
EPRO ZIP 与 EPRJ2 SQLite 共用旧数组解码路径。没有足够文字尺寸数据时不会构造 bbox。

焊盘新增可选 `Pad.mask_expansion_mm`，兼容旧 Board JSON 的默认值为 `None`。
它是可用上下表面阻焊扩展中的非负最大值，作为可供后续闸门使用的保守标量；
缺失或无法读取时为 `None`，不会从铜盘尺寸推算。V3 PAD 映射命名字段
`topSolderExpansion` 和 `bottomSolderExpansion`；旧数组读取其对应的两个扩展字段。
输入为原生 mil，输出为 mm。负扩展表示缩小开窗，不扩大此非负上界。当前只暴露
解析数据，本字段和 `bbox_mm` 不会自行改变规则判定或修复行为。

可用 `Board.to_dict()/to_json()` 序列化这些值，旧 JSON 通过 `Board.from_dict()`
读取时缺失字段会保留 `None`。测试覆盖左右/中心对齐、旋转和镜像、可见 ATTR、
旧数组与 V3 命名字段、阻焊扩展单位换算及 JSON 往返。
