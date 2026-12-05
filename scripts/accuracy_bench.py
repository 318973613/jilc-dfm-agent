#!/usr/bin/env python3
"""Score configured DFM rules against deterministic generated boundary fixtures.

The generated measurements are conditional geometry checks, not an estimate of
production-board prevalence.  Positive and negative labels come from geometry;
checker output is used only for predictions.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.mutate import RULES, distance, mutate, outline  # noqa: E402
from benchmarks.run import score  # noqa: E402
from dfm_agent.models import Board  # noqa: E402
from dfm_agent.rules.engine import _segment_distance, check, load_rules  # noqa: E402
from dfm_agent.rules.manufacturing import text_box  # noqa: E402

DEFAULT_OUTPUT = ROOT / "docs" / "accuracy.md"
SEED = 20261205
PROFILE = dict(profile="2layer", copper="1oz", edge="cnc", process="standard")
def _rule_data():
    _, selected = load_rules(**PROFILE)
    by_id = {rule["id"]: rule for rule in selected}
    result = {}
    for rule_id in RULES:
        rule = by_id[rule_id]
        source = "dfm_agent/rules/jlc_default.json#" + rule_id + "."
        threshold = float(rule["threshold_mm"])
        if rule_id == "drill_to_board_edge":
            threshold = float(by_id["copper_to_board_edge"]["threshold_mm"])
            source = (
                "dfm_agent/rules/jlc_default.json#copper_to_board_edge.edge_thresholds_mm[cnc] "
                "(used by drill_to_board_edge)"
            )
        elif rule_id == "min_via_annular_ring":
            source += "profile_min_diameters_mm[2layer] = 0.5 mm; (0.5−0.3 mm drill)/2"
        elif "profile_thresholds_mm" in rule:
            source += "profile_thresholds_mm[2layer]"
        elif "edge_thresholds_mm" in rule:
            source += "edge_thresholds_mm[cnc]"
        else:
            source += "threshold_mm"
        result[rule_id] = dict(threshold=threshold, source=source)
    return result


def _parts(label):
    return [int(value.split(":", 1)[1]) for value in label["object"].split("/")]


def _translate(points, dx, dy):
    return [(x + dx, y + dy) for x, y in points]


def _nearest_point(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    fraction = 0 if length2 == 0 else max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length2))
    return a[0] + fraction * dx, a[1] + fraction * dy


def _set_edge_track_boundary(board, track, threshold):
    rings = outline(board)
    edges = [(a, b) for ring in rings for a, b in zip(ring, ring[1:], strict=False)]
    segments = list(zip(track.points, track.points[1:], strict=False))
    edge = min(edges, key=lambda item: min(_segment_distance(p, q, *item) for p, q in segments))
    midpoint = tuple((track.points[0][i] + track.points[-1][i]) / 2 for i in (0, 1))
    closest = _nearest_point(midpoint, *edge)
    dx, dy = midpoint[0] - closest[0], midpoint[1] - closest[1]
    center_distance = math.hypot(dx, dy)
    if center_distance == 0:
        raise ValueError("cannot place copper-to-edge fixture on an outline")
    current_gap = center_distance - track.width / 2
    shift = threshold - current_gap
    track.points = _translate(track.points, shift * dx / center_distance, shift * dy / center_distance)


def _set_drill_edge_boundary(board, via, threshold):
    rings = outline(board)
    edges = [(a, b) for ring in rings for a, b in zip(ring, ring[1:], strict=False)]
    edge = min(edges, key=lambda item: distance(via.xy, *item))
    closest = _nearest_point(via.xy, *edge)
    dx, dy = via.xy[0] - closest[0], via.xy[1] - closest[1]
    center_distance = math.hypot(dx, dy)
    if center_distance == 0:
        raise ValueError("cannot place drill-to-edge fixture on an outline")
    wanted = threshold + via.hole / 2
    shift = wanted - center_distance
    via.xy = (via.xy[0] + shift * dx / center_distance, via.xy[1] + shift * dy / center_distance)


def _set_boundary_control(board, label, threshold):
    """Move one generated compliant control to its configured limit."""
    rule = label["rule_id"]
    indices = [] if rule == "keepout_violation" else _parts(label)
    if rule == "min_track_width":
        board.tracks[indices[0]].width = threshold
    elif rule == "min_clearance":
        first, second = (board.tracks[index] for index in indices)
        delta = (first.width + second.width) / 2 + threshold
        y = first.points[0][1] + delta
        second.points = [(x, y) for x, _ in second.points]
    elif rule == "min_via_annular_ring":
        via = board.vias[indices[0]]
        via.diameter = via.hole + 2 * threshold
    elif rule == "copper_to_board_edge":
        _set_edge_track_boundary(board, board.tracks[indices[0]], threshold)
    elif rule == "min_silk_width":
        board.texts[indices[0]].width = threshold
    elif rule == "min_silk_height":
        board.texts[indices[0]].height = threshold
    elif rule == "min_pth_annular_ring":
        pad = board.pads[indices[0]]
        pad.width = pad.height = pad.hole + 2 * threshold
    elif rule == "keepout_violation":
        region = next(item for item in board.parser_info["regions"] if item["id"] == label["region_id"])
        ring = region["rings"][0]
        x0, y0 = min(p[0] for p in ring), min(p[1] for p in ring)
        x1, y1 = max(p[0] for p in ring), max(p[1] for p in ring)
        contact_gap = 2e-9  # Exact contact is itself prohibited; clear the checker's 1e-9 contact epsilon.
        kind, index = label["object_id"].split(":", 1)
        if kind == "track":
            track = board.tracks[int(index)]
            center_y = y1 + track.width / 2 + contact_gap
            track.points = [(x0 - 0.3, center_y), (x1 + 0.3, center_y)]
        else:
            via = board.vias[int(index)]
            via.xy = (x1 + via.diameter / 2 + contact_gap, (y0 + y1) / 2)
    elif rule == "solder_mask_bridge":
        first, second = (board.pads[index] for index in indices)
        second.xy = (first.xy[0] + (first.width + second.width) / 2 + threshold, first.xy[1])
    elif rule == "silk_outside_board":
        text = board.texts[indices[0]]
        right = max(point[0] for ring in outline(board) for point in ring)
        advance = sum(1.0 if ord(char) > 127 else 0.6 for char in text.text)
        text.xy = (right - advance * text.height - (text.width or 0) / 2, 2.0)
        box = text_box(text)
        if box is None or not math.isclose(box[2], right, rel_tol=0, abs_tol=1e-12):
            raise AssertionError("could not place the silkscreen control on the board-edge boundary")
    elif rule == "via_hole_spacing":
        first, second = (board.vias[index] for index in indices)
        second.xy = (first.xy[0] + (first.hole + second.hole) / 2 + threshold, first.xy[1])
    elif rule == "drill_to_board_edge":
        _set_drill_edge_boundary(board, board.vias[indices[0]], threshold)
    else:
        raise ValueError(f"no boundary fixture for {rule}")

    label["measured_mm"] = 2e-9 if rule == "keepout_violation" else threshold
    label["threshold_mm"] = threshold
    label["boundary_control"] = True


def build_cases(seed=SEED):
    """Generate one violating and one threshold-boundary control per rule."""
    board = Board(board_outline=[[(0, 0), (80, 0), (80, 80), (0, 80), (0, 0)]])
    board, labels = mutate(board, seed=seed, n=1)
    rules = _rule_data()
    for label in labels:
        threshold = rules[label["rule_id"]]["threshold"]
        if not math.isclose(label["threshold_mm"], threshold, rel_tol=0, abs_tol=1e-12):
            raise ValueError(
                f"fixture threshold for {label['rule_id']} ({label['threshold_mm']}) "
                f"does not match configured threshold ({threshold})"
            )
        if label["defective"]:
            if not label["measured_mm"] < threshold:
                raise ValueError(f"fixture positive for {label['rule_id']} is not below the configured threshold")
        else:
            _set_boundary_control(board, label, threshold)
    return board, labels, rules


def evaluate(seed=SEED):
    board, labels, rules = build_cases(seed)
    report = check(board, **PROFILE)
    predictions = report["violations"]
    return dict(board=board, labels=labels, rules=rules, violations=predictions, metrics=score(labels, predictions))


def _pct(value):
    return "N/A" if value is None else f"{value:.1%}"


def markdown(data):
    positives = sum(label["defective"] for label in data["labels"]) // len(data["rules"])
    negatives = sum(not label["defective"] for label in data["labels"]) // len(data["rules"])
    lines = [
        "# DFM 规则准确度基准",
        "",
        (
            "此基准使用仓库内 `benchmarks.mutate` 几何夹具生成器，在空白矩形板上，"
            "为每条规则构造一个违规样本和一个阈值边界合规样本。"
            "阈值来自 `dfm_agent/rules/jlc_default.json`，配置档为双层、1oz、CNC、standard；"
            "检查器只负责产生预测，不参与标签生成。"
        ),
        "",
        (
            "这是受控几何样本上的条件准确度，不是实际客户板的总体准确率、制造良率或缺陷发生率。"
            "插件孔环和钻孔到板边仍受规则配置本身标注的几何近似限制。"
            "禁止区阈值为零且边界接触本身违规，因此对照仅留 2e-9 mm 正间隙；"
            "丝印边界样本的估算文字框恰好贴合板边。"
        ),
        "",
        (
            f"随机种子：`{data['seed']}`。每条规则 {positives} 个正例、{negatives} 个阈值边界反例。"
            "对象按规则 ID 与对象标识精确匹配，对象对忽略次序。"
        ),
        "",
        "| 规则 | 阈值来源 | 正例数 | 反例数 | TP | FP | FN | 精确率 | 召回率 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rule in RULES:
        counts = data["metrics"][rule]
        source = data["rules"][rule]["source"]
        lines.append(
            f"| {rule} | `{source}` = {data['rules'][rule]['threshold']:g} mm | "
            f"{counts['tp'] + counts['fn']} | {counts['tn'] + counts['fp']} | "
            f"{counts['tp']} | {counts['fp']} | {counts['fn']} | "
            f"{_pct(counts['precision'])} | {_pct(counts['recall'])} |"
        )
    lines += [
        "",
        (
            "精确率 = TP/(TP+FP)，召回率 = TP/(TP+FN)；分母为零时显示 N/A。"
            "正例是几何测量低于规则阈值的违规，反例按该规则的边界语义构造并应被接受。"
            "正数阈值规则的对照恰位于阈值；零阈值禁止区对照保留 2e-9 mm 正间隙，"
            "因为边界接触本身即违规。"
            "所有结果只涵盖表内标注对象，未标注的附带告警不计入 TP/FP/FN。"
        ),
        "",
        "复现：`python scripts/accuracy_bench.py`；可用 `--output PATH` 改写目标文档。",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    result = evaluate(args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown({**result, "seed": args.seed}), encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
