"""Quantized via drill enlargement, with independent cumulative safety proofs."""

import math
from copy import copy

from dfm_agent.rules.engine import _inside, _outline_rings, _point_segment, _ring_segments, check

from .quantization import planned_mm, written_mm
from .via_clearance import via_resize_reason

ACTION = "increase_via_hole"


def hole_dimensions(board, index, selected):
    """Use the active profile's recommended drill and actual-hole ring threshold."""
    rules = {r["kind"]: r for r in selected}
    if "via_hole" not in rules or "via_ring" not in rules:
        raise ValueError("缺少孔径或焊环规则，无法证明增孔安全")
    via = board.vias[index]
    hole = planned_mm(board, rules["via_hole"]["threshold_mm"])
    ring = rules["via_ring"]
    required = ring.get("min_annular_ring_mm", 0) if "min_diameter_mm" in ring else ring["threshold_mm"]
    diameter = max(via.diameter, hole + 2 * required, ring.get("min_diameter_mm", 0))
    return {"hole": hole, "diameter": planned_mm(board, diameter)}


def resize_hole(board, action):
    category, number = action["target"].split(":")
    index = int(number)
    if category != "via" or index < 0:
        raise ValueError("增孔目标必须是过孔")
    candidate = copy(board)
    candidate.vias = list(board.vias)
    via = candidate.vias[index] = copy(board.vias[index])
    via.hole, via.diameter = (planned_mm(board, action["after"][key]) for key in ("hole", "diameter"))
    if any(not math.isfinite(v) or v <= 0 for v in (via.hole, via.diameter)):
        raise ValueError("孔径与外径必须是有限正数")
    if via.hole < board.vias[index].hole or via.diameter < board.vias[index].diameter:
        raise ValueError("增孔动作不得缩小孔径或外径")
    return candidate


def hole_reason(before, after, index, selected):
    """Prove ring, drill spacing, copper and signed outline gaps at written sizes.

    Existing spacing/edge findings may remain only at the same tier; copper
    clearance uses the shared conservative proof, including unknown geometry.
    """
    old, via = before.vias[index], after.vias[index]
    rules = {r["kind"]: r for r in selected}
    for kind in ("via_hole", "via_ring", "via_hole_spacing", "pth_hole_spacing", "via_edge", "drill_edge"):
        if kind not in rules:
            return f"缺少 {kind} 规则，无法证明增孔安全"
    hole, diameter = written_mm(via.hole), written_mm(via.diameter)
    ring = rules["via_ring"]
    required = (max(ring.get("min_annular_ring_mm", 0), (ring["min_diameter_mm"] - hole) / 2)
                if "min_diameter_mm" in ring else ring["threshold_mm"])
    if hole < rules["via_hole"]["threshold_mm"] - 1e-9 or (diameter - hole) / 2 < required - 1e-9:
        return "量化后孔径或 min_via_annular_ring 焊环未达到当前档位阈值"

    def worse(gap, old_gap, rule, label):
        def tier(value):
            if value >= rule["threshold_mm"] - 1e-9:
                return 0
            return 2 if rule.get("limit_mm") is not None and value < rule["limit_mm"] - 1e-9 else 1

        if tier(gap) > tier(old_gap):
            return (f"{rule['id']}：增大后与 {label} 间距 {gap:.6g} mm，"
                    f"低于 {rule['threshold_mm']:.6g} mm（新增或升级违规）")
        return None

    for category, objects in (("via", after.vias), ("pad", after.pads)):
        for i, other in enumerate(objects):
            if (category == "via" and i == index) or not other.hole:
                continue
            rule = rules["via_hole_spacing" if category == "via" else "pth_hole_spacing"]
            distance = math.dist(via.xy, other.xy) - written_mm(other.hole) / 2
            reason = worse(distance - hole / 2, distance - old.hole / 2, rule, f"{category}:{i}")
            if reason:
                return reason
    reason = via_resize_reason(after, index, diameter, selected, old.diameter)
    if reason:
        return reason
    rings = _outline_rings(after.board_outline)
    edges = _ring_segments(rings or after.board_outline)
    if not edges:
        return "板框几何缺失，无法证明过孔/钻孔到板边距离"
    distance = min(_point_segment(via.xy, a, b) for a, b in edges)
    distance = distance if not rings or _inside(via.xy, rings) else -distance
    for kind, new_size, old_size in (("via_edge", diameter, old.diameter), ("drill_edge", hole, old.hole)):
        reason = worse(distance - new_size / 2, distance - old_size / 2, rules[kind], "板边")
        if reason:
            return reason
    return None


def evaluate_hole(board, action, selected, options, baseline):
    from .planner import gate_reason, new_violations

    candidate = resize_hole(board, action)
    index = int(action["target"].split(":")[1])
    reason = hole_reason(board, candidate, index, selected)
    if reason:
        return candidate, baseline, reason
    findings = check(candidate, *options)["violations"]
    added = new_violations(baseline, findings)
    remains = any(v["rule_id"] == "min_via_hole" and v["object"] == action["target"] for v in findings)
    return candidate, findings, gate_reason(added) if added else ("增孔后目标违规仍存在" if remains else None)
