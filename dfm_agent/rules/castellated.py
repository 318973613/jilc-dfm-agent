"""Conservative metal half-hole recognition and explicit process review (mm)."""

import math
from contextlib import contextmanager
from contextvars import ContextVar

from .drill import _is_slot, capsule
from .engine import _inside, _outline_rings, _point_segment, _segment_distance

process_option = ContextVar("castellated_process_option", default=False)
TOLERANCE = 1e-6  # Numerical geometry tolerance, not a manufacturing allowance.
HINT = "可能为金属化半孔；确认工艺后使用 --process-option castellated 进行专用复核。"


@contextmanager
def castellated_policy(enabled=False):
    token = process_option.set(enabled)
    try:
        yield
    finally:
        process_option.reset(token)


def candidates(board):
    """Require explicit plating and a known drill spine on/crossing an outer edge.

    A hole wall merely touching/crossing an edge with its spine wholly inside
    is insufficient. Open outlines, unknown plating/shapes and corner contacts
    cannot prove a half-hole. Never infer intent from repeated pad patterns.
    """
    rings = _outline_rings(board.board_outline)
    outer = [r for i, r in enumerate(rings) if not _inside(r[0], rings[:i] + rings[i + 1:])]
    result = {}
    for i, pad in enumerate(board.pads):
        if getattr(pad, "plated", None) is not True:
            continue
        shape = getattr(pad, "hole_shape", None)
        if shape == "SLOT":
            if not _is_slot(pad):
                continue
            a, b, radius = capsule(pad)
        elif shape in ("ROUND", "CIRCLE", "ELLIPSE") and pad.hole and pad.hole > 0:
            w = getattr(pad, "hole_width_mm", pad.hole)
            h = getattr(pad, "hole_height_mm", pad.hole)
            if abs(w - h) > TOLERANCE:
                continue
            a = b = getattr(pad, "hole_xy", pad.xy)
            radius = pad.hole / 2
        else:
            continue
        if not all(math.isfinite(v) for v in (*a, *b, radius)) or radius <= 0:
            continue
        matches = []
        for ring in outer:
            for c, d in zip(ring, ring[1:], strict=False):
                if math.dist(c, d) <= 2 * radius:
                    continue
                if _segment_distance(a, b, c, d) > TOLERANCE:
                    continue
                # Avoid ambiguous corners or grazing an endpoint of an edge.
                if min(_point_segment(c, a, b), _point_segment(d, a, b)) <= radius + TOLERANCE:
                    continue
                matches.append((c, d))
        if len(matches) == 1:
            result[f"pad:{i}"] = dict(pad=pad, spine=(a, b), radius=radius, edge=matches[0])
    return result


def process_violations(board, violations, rules, process="standard"):
    """Annotate defaults; opt-in replaces only proven, eligible half-hole checks.

    Called before classification so all nested engine users share the same
    policy. No input geometry, copper or drill records are modified.
    """
    found = candidates(board)
    definition = rules.get("drill_edge", {}).get("castellated", {})
    params = definition.get("parameters", {}) if process == "standard" else {}
    minimum = params.get("min_hole_diameter_mm")
    enabled = process_option.get()
    rings = _outline_rings(board.board_outline)
    eligible = {key for key, row in found.items()
                if minimum is not None and 2 * row["radius"] >= minimum - TOLERANCE
                and (_inside(getattr(row["pad"], "hole_xy", row["pad"].xy), rings)
                     or _point_segment(getattr(row["pad"], "hole_xy", row["pad"].xy), *row["edge"]) <= TOLERANCE)}
    replaced = {"drill_to_board_edge", "min_pth_annular_ring"}
    result = []
    for item in violations:
        key = item.get("object")
        if item["rule_id"] in replaced and key in found:
            if enabled and key in eligible:
                continue
            item["hint"] = HINT
        result.append(item)
    if not enabled:
        return result
    for key, row in found.items():
        pad, (a, b), radius = row["pad"], row["spine"], row["radius"]
        checks = []
        if minimum is not None:
            checks.append(dict(parameter="hole_diameter", measured_mm=2 * radius, threshold_mm=minimum,
                               status="fail" if 2 * radius < minimum - TOLERANCE else "pass"))
        center = getattr(pad, "hole_xy", pad.xy)
        if params and not _inside(center, rings) and _point_segment(center, *row["edge"]) > TOLERANCE:
            checks.append(dict(parameter="outside_center_special_design", status="manual_review",
                               message="孔中心在板外：官方要求孔径>1.5mm且至少1/3孔在板内；保留普通检查。"))
        spacing = params.get("min_hole_edge_spacing_mm")
        if spacing is not None:
            neighbors = [(other_key, _segment_distance(a, b, *other["spine"]) - radius - other["radius"])
                         for other_key, other in found.items() if other_key != key]
            if neighbors:
                neighbor, gap = min(neighbors, key=lambda pair: pair[1])
                checks.append(dict(parameter="hole_edge_spacing", other_object=neighbor,
                                   measured_mm=gap, threshold_mm=spacing,
                                   status="fail" if gap < spacing - TOLERANCE else "pass"))
        ring = params.get("recommended_retained_annular_ring_mm")
        if (ring is not None and pad.shape in ("ROUND", "ELLIPSE", "CIRCLE")
                and pad.width and pad.height and abs(pad.width - pad.height) <= TOLERANCE
                and a == b and math.dist(a, pad.xy) <= TOLERANCE):
            value = (pad.width - 2 * radius) / 2
            limit = params["min_retained_annular_ring_mm"]
            checks.append(dict(parameter="retained_annular_ring", measured_mm=value, threshold_mm=ring,
                               limit_mm=limit, source=params["annular_ring_source_url"],
                               status="fail" if value < limit - TOLERANCE else
                               "below_recommended" if value < ring - TOLERANCE else "pass"))
        result.append(dict(
            rule_id="castellated_hole_review", object=key, location=pad.xy,
            severity="warning", tier="process_review", source=definition.get("source_url"),
            message="半孔专用工艺复核；几何识别不等于已选择厂家半孔工艺或制造验收通过。",
            geometry_model="capsule spine on/crossing closed outer board edge",
            hole_spine_mm=[a, b], hole_diameter_mm=2 * radius, edge_segment_mm=row["edge"],
            ordinary_checks_replaced=key in eligible, checks=checks,
            manual_review=[
                "板厚、单板最小尺寸：模型缺少可靠板厚及单板成型尺寸，按官方参数人工复核。",
                "半孔边到板边 L 的方向/对应图示需人工核对，不以到自身切割边的零距离判断。",
                "槽形半孔的生产可行性、孔铜、毛刺、保留侧铜及转角/拼版需厂家确认。",
                "半孔保留侧单边焊环推荐0.25mm、极限0.18mm；槽孔/偏孔保留侧轮廓需人工测量。",
            ] + ([] if params else ["当前工艺无已配置官方半孔参数，保留普通检查，仅人工提示。"]),
            official_parameters=params,
        ))
    return result
