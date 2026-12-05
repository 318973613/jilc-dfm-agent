#!/usr/bin/env python3
"""Seeded randomized geometry benchmark; labels never depend on checker output."""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.mutate import RULES  # noqa: E402
from dfm_agent.models import Board, Pad, Text, Track, Via  # noqa: E402
from dfm_agent.rules.engine import check, load_rules  # noqa: E402

DEFAULT_OUTPUT = ROOT / "docs" / "accuracy.md"
SEED = 20261205
PROFILE = dict(profile="2layer", copper="1oz", edge="cnc", process="standard")


def _rule_data():
    _, selected = load_rules(**PROFILE)
    return {r["id"]: r for r in selected}


def _key(item):
    return item["rule_id"], "/".join(sorted(item["object"].split("/")))


def _counts(counts):
    tp, fp, fn, tn = (counts[k] for k in ("tp", "fp", "fn", "tn"))
    return dict(tp=tp, fp=fp, fn=fn, tn=tn,
                precision=tp / (tp + fp) if tp + fp else None,
                recall=tp / (tp + fn) if tp + fn else None)


def _case(rng, rule, index, defective, rules):
    """One independent board, with analytically placed target geometry."""
    x, y = rng.uniform(-20, 20), rng.uniform(-20, 20)
    angle = (rng.choice((0, 90, 180, 270)) if index % 3 == 0 else
             rng.choice((45, 135, 225, 315)) if index % 3 == 1 else rng.uniform(0, 360))
    a = math.radians(angle)
    u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    layer = rng.choice((1, 2))
    width, length = rng.uniform(0.16, 0.4), rng.uniform(1.2, 4)
    threshold = rules[rule]["threshold_mm"]
    hole = rng.uniform(0.3, 0.45)
    if rule == "min_via_annular_ring":
        threshold = (rules[rule]["min_diameter_mm"] - hole) / 2
    ratio = rng.uniform(0.5, 0.99) if defective else (1.0 if index == 0 else rng.uniform(1, 1.5))
    gap = threshold * ratio
    # Zero limits describe topology, so percentages have no meaning.
    if threshold == 0:
        gap = -rng.uniform(0.05, 0.3) if defective else (0.0 if index == 0 else rng.uniform(0.05, 0.3))
        if rule == "keepout_violation" and not defective and index == 0:
            gap = 2e-9  # Contact is prohibited, unlike text touching the outline.
    board = Board(board_outline=[[(x-30, y-30), (x+30, y-30), (x+30, y+30),
                                  (x-30, y+30), (x-30, y-30)]])
    auxiliary = []

    def point(t=0, normal=0):
        return x + t*u[0] + normal*v[0], y + t*u[1] + normal*v[1]

    def track(w, normal=0, net="A"):
        board.tracks.append(Track(w, layer, net, [point(-length/2, normal), point(length/2, normal)]))

    if rule in ("min_track_width", "min_clearance", "copper_to_board_edge"):
        track(gap if rule == "min_track_width" else width)
        obj = "track:0"
        if rule == "min_clearance":
            width2 = rng.uniform(0.16, 0.4)
            track(width2, (width + width2)/2 + gap, "B")
            obj += "/track:1"
        if rule == "copper_to_board_edge":
            # Rotate the whole rectangle with the trace; nearest edge is parallel.
            offset = width/2 + gap
            board.board_outline = [[point(-30, -offset), point(30, -offset), point(30, 30),
                                    point(-30, 30), point(-30, -offset)]]
    elif rule in ("min_via_annular_ring", "via_hole_spacing", "drill_to_board_edge"):
        ring = gap if rule == "min_via_annular_ring" else rng.uniform(0.11, 0.18)
        board.vias.append(Via(hole, hole + 2*ring, "A", (x, y)))
        obj = "via:0"
        if rule == "via_hole_spacing":
            hole2 = rng.uniform(0.3, 0.6)
            board.vias.append(Via(hole2, hole2 + 0.3, "A", point((hole + hole2)/2 + gap)))
            obj += "/via:1"
        if rule == "drill_to_board_edge":
            offset = hole/2 + gap
            board.board_outline = [[point(-30, -offset), point(30, -offset), point(30, 30),
                                    point(-30, 30), point(-30, -offset)]]
            if gap - ring < rules["via_board_edge"]["threshold_mm"]:
                auxiliary.append(dict(rule_id="via_board_edge", object=obj))
    elif rule == "min_pth_annular_ring":
        hole = rng.uniform(0.4, 1.2)
        diameter = hole + 2*gap
        board.pads.append(Pad("A", 12, (x, y), "ROUND", diameter, diameter, hole))
        obj = "pad:0"
    elif rule == "solder_mask_bridge":
        # Circular pads permit arbitrary pair orientation without rotation metadata.
        diameter, diameter2 = rng.uniform(0.4, 1), rng.uniform(0.4, 1)
        board.pads.extend([Pad("A", layer, (x, y), "ROUND", diameter, diameter),
                           Pad("B", layer, point((diameter + diameter2)/2 + gap),
                               "ROUND", diameter2, diameter2)])
        obj = "pad:0/pad:1"
    elif rule == "keepout_violation":
        track(width)
        offset = width/2 + gap
        board.parser_info = dict(regions=[dict(
            id="R", layer=layer, region_type="PROHIBIT", prohibit_types=["TRACK", "VIA"],
            rings=[[point(-10, -10), point(10, -10), point(10, -offset),
                    point(-10, -offset), point(-10, -10)]])])
        obj = "track:track:0/region:R"
    else:
        height = rng.uniform(1.1, 2)
        stroke = rng.uniform(0.16, 0.3)
        if rule == "min_silk_width":
            stroke = gap
        if rule == "min_silk_height":
            height = gap
        text = rng.choice(("B", "PCB", "丝印"))
        board.texts.append(Text(layer+2, (x, y), text, stroke, height))
        obj = "text:0"
        if rule == "silk_outside_board":
            advance = sum(1 if ord(c) > 127 else 0.6 for c in text)
            right = x + advance*height + stroke/2 + gap
            board.board_outline = [[(x-30, y-30), (right, y-30), (right, y+30),
                                    (x-30, y+30), (x-30, y-30)]]
            if not defective and gap < rules["silk_on_board_edge"]["threshold_mm"]:
                auxiliary.append(dict(rule_id="silk_on_board_edge", object=obj))
    params = dict(origin_mm=[x, y], angle_deg=angle, layer=layer, ratio=ratio if threshold else None,
                  measured_mm=gap, threshold_mm=threshold, boundary_control=not defective and index == 0)
    return dict(id=f"{rule}/{index}/{'positive' if defective else 'negative'}", rule_id=rule,
                object=obj, defective=defective, group="base", board=board, parameters=params,
                auxiliary=auxiliary)


def _interference(case, rng):
    """Append spatially separated, compliant objects inside the existing outline."""
    case = deepcopy(case)
    case["group"] = "interference"
    case["id"] += "/interference"
    board = case["board"]
    # All board shapes contain this patch, 8 mm above/left of the target.
    x, y = case["parameters"]["origin_mm"]
    a = math.radians(case["parameters"]["angle_deg"])
    # Edge-track/drill rectangles use rotated local coordinates.
    rotated = case["rule_id"] in ("copper_to_board_edge", "drill_to_board_edge", "keepout_violation")
    objects = []
    for i in range(rng.randint(3, 6)):
        px, py = -22 + i*3, 10
        q = ((x + px*math.cos(a) - py*math.sin(a), y + px*math.sin(a) + py*math.cos(a))
             if rotated else (x+px, y+py))
        layer = rng.choice((1, 2))
        kind = rng.choice(("track", "via", "pad", "text"))
        size = rng.uniform(0.2, 0.35)
        if kind == "track":
            theta = rng.uniform(0, 2*math.pi)
            board.tracks.append(Track(size, layer, f"D{i}",
                                      [q, (q[0]+1.5*math.cos(theta), q[1]+1.5*math.sin(theta))]))
        elif kind == "via":
            board.vias.append(Via(0.35, 0.7, f"D{i}", q))
        elif kind == "pad":
            board.pads.append(Pad(f"D{i}", layer, q, "ROUND", 0.8, 0.8))
        else:
            board.texts.append(Text(layer+2, q, "D", size, 1.2))
        objects.append(dict(kind=kind, xy=q, layer=layer, size_mm=size))
    case["parameters"]["interference"] = objects
    return case


def build_cases(seed=SEED, n=25):
    """Return N positives, N negatives and N noisy positives for each rule."""
    if n < 1:
        raise ValueError("n must be positive")
    rng = random.Random(seed)
    rules = _rule_data()
    cases = []
    for rule in RULES:
        for defective in (True, False):
            for i in range(n):
                case = _case(rng, rule, i, defective, rules)
                cases.append(case)
                if defective:
                    cases.append(_interference(case, rng))
    return cases, rules


def evaluate(seed=SEED, n=25):
    cases, rules = build_cases(seed, n)
    counts = {rule: Counter() for rule in RULES}
    groups = {name: Counter() for name in ("base", "interference")}
    errors = []
    auxiliary_count = 0
    for case in cases:
        predictions = check(case["board"], **PROFILE)["violations"]
        target = _key(case)
        predicted = {_key(v) for v in predictions}
        outcome = ("tp" if target in predicted else "fn") if case["defective"] else (
            "fp" if target in predicted else "tn")
        counts[case["rule_id"]][outcome] += 1
        groups[case["group"]][outcome] += 1
        if outcome in ("fp", "fn"):
            errors.append(dict(sample=case["id"], outcome=outcome, rule_id=case["rule_id"],
                               object=case["object"], parameters=case["parameters"]))
        expected = {_key(v) for v in case["auxiliary"]}
        auxiliary_count += len(predicted & expected)
        # Every unexpected emitted alert counts, including rules outside RULES.
        for violation in predictions:
            key = _key(violation)
            if key == target or key in expected:
                continue
            rule = violation["rule_id"]
            counts.setdefault(rule, Counter())["fp"] += 1
            groups[case["group"]]["fp"] += 1
            errors.append(dict(sample=case["id"], outcome="fp", rule_id=rule, object=violation["object"],
                               parameters=case["parameters"], prediction=violation))
    by_id = {case["id"]: case for case in cases}
    for error in errors:
        case = by_id[error["sample"]]
        error["geometry"] = case["board"].to_dict()
        error["regions"] = getattr(case["board"], "parser_info", {}).get("regions", [])
    total = sum(counts.values(), Counter())
    return dict(seed=seed, n=n, cases=cases, rules=rules, metrics={r: _counts(c) for r, c in counts.items()},
                groups={g: _counts(c) for g, c in groups.items()}, total=_counts(total), errors=errors,
                auxiliary_count=auxiliary_count)


def _pct(value):
    return "N/A" if value is None else f"{value:.1%}"


def markdown(data):
    lines = ["# DFM 规则准确度基准", "",
             "独立合成板，配置为双层、1oz、CNC、standard。几何标签独立于检查器生成；"
             "这是受控样本的条件准确度，不代表生产板准确率或制造良率。", "",
             f"种子 `{data['seed']}`；N={data['n']}：每条规则 N 个正例、N 个反例，另加 N 个干扰正例。"
             "干扰组复用对应正例并追加 3–6 个无关合规对象。", "",
             "随机化包含平移、尺寸、顶/底层、轴向、45°及任意角度走线；文字模型没有旋转字段。"
             "正数阈值的测量值取阈值的 50%–99%，反例取 100%–150%，每条规则首个反例恰好等于阈值。"
             "过孔环阈值随实际随机孔径按 (最小外径−孔径)/2 计算。", "",
             "零阈值不能按百分比取样：禁止区和丝印越界使用 0.05–0.30 mm 重叠/正间隙；"
             "丝印首个反例贴边，禁止区首个反例留 2e-9 mm（接触本身违规，检查器接触容差 1e-9 mm）。"
             "丝印标签基于估算文字包围盒；插件孔与钻孔到板边沿用现有几何近似。", "",
             "| 规则 | TP | FP | FN | TN | 精确率 | 召回率 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for rule, c in [*data["metrics"].items(), ("总计", data["total"])]:
        lines.append(f"| {rule} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} | "
                     f"{_pct(c['precision'])} | {_pct(c['recall'])} |")
    lines += ["", "| 样本组 | TP | FP | FN | TN | 精确率 | 召回率 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for group, c in data["groups"].items():
        lines.append(f"| {group} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} | "
                     f"{_pct(c['precision'])} | {_pct(c['recall'])} |")
    lines += ["", "TP/FP/FN 按规则和对象标识匹配，对象对忽略顺序；精确率=TP/(TP+FP)，"
              "召回率=TP/(TP+FN)，零分母为 N/A。所有未预期告警均计 FP，包含表外规则，"
              "FP 不作为反例数。干扰组没有负标签，因此 TN=0。", "",
              "钻孔靠边同时产生的 via_board_edge、合规丝印贴边产生的 silk_on_board_edge，"
              "按已知几何预先标为附带真告警，不混入目标规则的计数；"
              f"本次共匹配 {data['auxiliary_count']} 条。其他附带告警不会被忽略。", "",
              "阈值来源：`dfm_agent/rules/jlc_default.json`（加载双层/1oz/CNC 覆盖值）：", ""]
    for rule in RULES:
        lines.append(f"- `{rule}`：{data['rules'][rule]['threshold_mm']:g} mm。")
    lines += ["", f"复现：`python scripts/accuracy_bench.py --seed {data['seed']} --n {data['n']}`；"
              "`--output PATH` 指定报告路径。", "", "误判样本（完整参数）：", ""]
    if not data["errors"]:
        lines.append("本次未观察到误判；这不证明真实工程没有误判。")
    for error in data["errors"]:
        lines += ["```json", json.dumps(error, ensure_ascii=False, sort_keys=True), "```"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--n", type=int, default=25)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    if args.n < 1:
        parser.error("--n must be positive")
    result = evaluate(args.seed, args.n)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown(result), encoding="utf-8")
    print(f"wrote {args.output}; TP={result['total']['tp']} FP={result['total']['fp']} FN={result['total']['fn']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
