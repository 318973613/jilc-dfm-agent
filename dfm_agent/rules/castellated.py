"""Conservative metal half-hole recognition and explicit process review (mm)."""

import math
import os
from contextlib import contextmanager
from contextvars import ContextVar
from functools import partial

from .drill import _is_slot, capsule
from .engine import _inside, _outline_rings, _point_segment, _segment_distance

process_option = ContextVar("castellated_process_option", default=False)
TOLERANCE = 1e-6  # Numerical geometry tolerance, not a manufacturing allowance.
HINT = "可能为金属化半孔；确认工艺后使用 --process-option castellated 进行专用复核。"


# Exact wording preserved in c244/guide-castellated-visible.txt and HTML snapshot.
CNC_SOURCE = "https://www.jlc.com/portal/server_guide_4068.html"
CNC_QUOTE = "半孔边不可做V割成形（因为V割会拉铜丝，造成孔内无铜），一定要锣空（CNC）成形。"
INHERITED_OPTION = "DFM_PROCESS_OPTION"


def post_processors(enabled=False):
    """Bind half-hole policy explicitly; no checker or method aliases are changed."""
    from .engine import PostProcessor

    return (PostProcessor(
        partial(process_violations, enabled=enabled),
        lambda board, edge: (enabled or edge == "vcut") and bool(candidates(board)),
    ),)


@contextmanager
def castellated_policy(enabled=False, *, inherit=False):
    """Scope the engine pipeline and, for try, its child-process option."""
    from .engine import get_post_processors, post_processor_policy

    token = process_option.set(enabled)
    previous = os.environ.get(INHERITED_OPTION)
    if inherit:
        if enabled:
            os.environ[INHERITED_OPTION] = "castellated"
        else:
            os.environ.pop(INHERITED_OPTION, None)
    try:
        # Replace this policy when nested, retaining unrelated engine hooks.
        hooks = tuple(hook for hook in get_post_processors()
                      if not (isinstance(hook.process, partial) and hook.process.func is process_violations))
        with post_processor_policy(hooks + post_processors(enabled)):
            yield
    finally:
        if inherit:
            if previous is None:
                os.environ.pop(INHERITED_OPTION, None)
            else:
                os.environ[INHERITED_OPTION] = previous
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


def process_violations(board, violations, rules, process="standard", edge="cnc", *, enabled=None):
    """Annotate defaults; opt-in replaces only proven, eligible half-hole checks.

    Used by the engine post-check hook and the CLI's tier-filtered view.
    Repeated processing refreshes dedicated entries without duplicating them.
    No input geometry, copper or drill records are modified.
    """
    found = candidates(board)
    definition = rules.get("drill_edge", {}).get("castellated", {})
    params = definition.get("parameters", {}) if process == "standard" else {}
    minimum = params.get("min_hole_diameter_mm")
    enabled = process_option.get() if enabled is None else enabled
    rings = _outline_rings(board.board_outline)
    eligible = {key for key, row in found.items()
                if edge == "cnc" and minimum is not None and 2 * row["radius"] >= minimum - TOLERANCE
                and (_inside(getattr(row["pad"], "hole_xy", row["pad"].xy), rings)
                     or _point_segment(getattr(row["pad"], "hole_xy", row["pad"].xy), *row["edge"]) <= TOLERANCE)}
    replaced = {"drill_to_board_edge", "min_pth_annular_ring"}
    result = []
    for item in violations:
        if item["rule_id"] in {"castellated_hole_review", "castellated_requires_cnc"}:
            continue
        key = item.get("object")
        if item["rule_id"] in replaced and key in found:
            if enabled and key in eligible:
                continue
            item["hint"] = HINT
        result.append(item)
    if edge == "vcut":
        for key, row in found.items():
            result.append(dict(
                rule_id="castellated_requires_cnc", object=key, location=row["pad"].xy,
                severity="error", tier="process_incompatible", source=CNC_SOURCE,
                source_quote=CNC_QUOTE, edge_segment_mm=row["edge"],
                measured_mm=None, threshold_mm=None, limit=None, limit_mm=None,
                limit_source_url=CNC_SOURCE,
                message="识别到半孔候选，但 --edge vcut 与半孔边成形要求冲突；请确认半孔边采用 CNC。",
                consequence="V割会拉铜丝，造成孔内无铜；普通孔检查继续保留。",
                approximation="全板 edge 选项不能表达逐边工艺；非半孔边可V割，需核对拼板。",
            ))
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
            measured_mm=None, threshold_mm=None, limit=None, limit_mm=None, limit_source_url=None,
            consequence="半孔需厂家专用工艺及人工复核，几何检查不等于制造验收通过。",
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
