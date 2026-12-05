# DFM 规则准确度基准

独立合成板，配置为双层、1oz、CNC、standard。几何标签独立于检查器生成；这是受控样本的条件准确度，不代表生产板准确率或制造良率。

种子 `20261205`；N=25：每条规则 N 个正例、N 个反例，另加 N 个干扰正例。干扰组复用对应正例并追加 3–6 个无关合规对象。

随机化包含平移、尺寸、顶/底层、轴向、45°及任意角度走线；文字模型没有旋转字段。正数阈值的测量值取阈值的 50%–99%，反例取 100%–150%，每条规则首个反例恰好等于阈值。过孔环阈值随实际随机孔径按 (最小外径−孔径)/2 计算。

零阈值不能按百分比取样：禁止区和丝印越界使用 0.05–0.30 mm 重叠/正间隙；丝印首个反例贴边，禁止区首个反例留 2e-9 mm（接触本身违规，检查器接触容差 1e-9 mm）。丝印标签基于估算文字包围盒；插件孔与钻孔到板边沿用现有几何近似。

| 规则 | TP | FP | FN | TN | 精确率 | 召回率 |
|---|---:|---:|---:|---:|---:|---:|
| min_track_width | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| min_clearance | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| min_via_annular_ring | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| copper_to_board_edge | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| min_silk_height | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| min_silk_width | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| min_pth_annular_ring | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| keepout_violation | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| solder_mask_bridge | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| silk_outside_board | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| via_hole_spacing | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| drill_to_board_edge | 50 | 0 | 0 | 25 | 100.0% | 100.0% |
| 总计 | 600 | 0 | 0 | 300 | 100.0% | 100.0% |

| 样本组 | TP | FP | FN | TN | 精确率 | 召回率 |
|---|---:|---:|---:|---:|---:|---:|
| base | 300 | 0 | 0 | 300 | 100.0% | 100.0% |
| interference | 300 | 0 | 0 | 0 | 100.0% | 100.0% |

TP/FP/FN 按规则和对象标识匹配，对象对忽略顺序；精确率=TP/(TP+FP)，召回率=TP/(TP+FN)，零分母为 N/A。所有未预期告警均计 FP，包含表外规则，FP 不作为反例数。干扰组没有负标签，因此 TN=0。

钻孔靠边同时产生的 via_board_edge、合规丝印贴边产生的 silk_on_board_edge，按已知几何预先标为附带真告警，不混入目标规则的计数；本次共匹配 93 条。其他附带告警不会被忽略。

阈值来源：`dfm_agent/rules/jlc_default.json`（加载双层/1oz/CNC 覆盖值）：

- `min_track_width`：0.127 mm。
- `min_clearance`：0.127 mm。
- `min_via_annular_ring`：0.1 mm。
- `copper_to_board_edge`：0.3 mm。
- `min_silk_height`：1 mm。
- `min_silk_width`：0.15 mm。
- `min_pth_annular_ring`：0.25 mm。
- `keepout_violation`：0 mm。
- `solder_mask_bridge`：0.1 mm。
- `silk_outside_board`：0 mm。
- `via_hole_spacing`：0.254 mm。
- `drill_to_board_edge`：0.3 mm。

复现：`python scripts/accuracy_bench.py --seed 20261205 --n 25`；`--output PATH` 指定报告路径。

误判样本（完整参数）：

本次未观察到误判；这不证明真实工程没有误判。
