# DFM 规则准确度基准

此基准使用仓库内 `benchmarks.mutate` 几何夹具生成器，在空白矩形板上构造每条规则的一个明确违规样本及一个阈值边界合规样本。阈值来自 `dfm_agent/rules/jlc_default.json`，配置档为双层、1oz、CNC、standard；检查器只产生预测，不参与标签生成。

这是受控几何样本上的条件准确度，不是实际客户板的总体准确率、制造良率或缺陷发生率。插件孔环和钻孔到板边仍受规则配置本身标注的几何近似限制。零阈值的禁止区接触样本按规则边界语义处理；丝印边界样本的估算文字框恰好贴合板边。

随机种子：`20261205`。每条规则 1 个正例、1 个阈值边界反例。对象按规则 ID 与对象标识精确匹配，对象对忽略次序。

| 规则 | 阈值来源 | 正例数 | 反例数 | TP | FP | FN | 精确率 | 召回率 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| min_track_width | `dfm_agent/rules/jlc_default.json#min_track_width.profile_thresholds_mm[2layer]` = 0.127 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| min_clearance | `dfm_agent/rules/jlc_default.json#min_clearance.profile_thresholds_mm[2layer]` = 0.127 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| min_via_annular_ring | `dfm_agent/rules/jlc_default.json#min_via_annular_ring.profile_min_diameters_mm[2layer] = 0.5 mm; (0.5−0.3 mm drill)/2` = 0.1 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| copper_to_board_edge | `dfm_agent/rules/jlc_default.json#copper_to_board_edge.edge_thresholds_mm[cnc]` = 0.3 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| min_silk_height | `dfm_agent/rules/jlc_default.json#min_silk_height.threshold_mm` = 1 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| min_silk_width | `dfm_agent/rules/jlc_default.json#min_silk_width.threshold_mm` = 0.15 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| min_pth_annular_ring | `dfm_agent/rules/jlc_default.json#min_pth_annular_ring.threshold_mm` = 0.25 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| keepout_violation | `dfm_agent/rules/jlc_default.json#keepout_violation.threshold_mm` = 0 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| solder_mask_bridge | `dfm_agent/rules/jlc_default.json#solder_mask_bridge.threshold_mm` = 0.1 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| silk_outside_board | `dfm_agent/rules/jlc_default.json#silk_outside_board.threshold_mm` = 0 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| via_hole_spacing | `dfm_agent/rules/jlc_default.json#via_hole_spacing.threshold_mm` = 0.254 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| drill_to_board_edge | `dfm_agent/rules/jlc_default.json#copper_to_board_edge.edge_thresholds_mm[cnc] (used by drill_to_board_edge)` = 0.3 mm | 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |

精确率 = TP/(TP+FP)，召回率 = TP/(TP+FN)；分母为零时显示 N/A。正例是几何测量低于规则阈值的违规，反例位于阈值上并应被接受。禁止区无正数间距阈值：线路或过孔与禁止区域的铜边界恰好相切作为零间隙边界对照。所有结果只涵盖表内标注对象，未标注的附带告警不计入 TP/FP/FN。

复现：`python scripts/accuracy_bench.py`；可用 `--output PATH` 改写目标文档。
