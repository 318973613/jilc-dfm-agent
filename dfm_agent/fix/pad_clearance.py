"""Shape-aware lower bounds for PTH pad enlargement, without moving copper."""

import math
from copy import copy

from dfm_agent.rules.engine import _box_distance, _copper_rings, _polygon_box, _segment_polygon_distance
from dfm_agent.rules.manufacturing import _pad_core, _pad_gap


def _core(pad):
    valid_size = all(v is not None and math.isfinite(v) and v > 0 for v in (pad.width, pad.height))
    core = _pad_core(pad) if pad.polygon or valid_size else None
    if core is not None:
        return core
    # Preserve the enclosing-circle proof for unsupported native shapes.
    radius = math.hypot(pad.width or 0.5, pad.height or 0.5) / 2
    return [pad.xy, pad.xy], radius


def pad_resize_has_clearance(board, index, width, height, clearance):
    pad = copy(board.pads[index])
    pad.width, pad.height = width, height
    # A polygon's source vertices are not resized by a scalar size action.
    if pad.polygon:
        return False
    core = _core(pad)

    def same(net):
        return bool(pad.net and net and pad.net == net)

    def bounds(value):
        points, radius = value
        if (len(points) < 2 or not math.isfinite(radius) or not 0 <= radius < 1e100
                or any(not math.isfinite(v) or abs(v) >= 1e100 for p in points for v in p)):
            return None
        return _polygon_box([points])

    core_box = bounds(core)

    def safe(other_core):
        other_box = bounds(other_core)
        if core_box is not None and other_box is not None and math.isfinite(clearance):
            lower = _box_distance(core_box, other_box) - core[1] - other_core[1]
            # Disjoint core envelopes exclude containment and every segment
            # contact. Leave rounding/tolerance neighbours to the exact proof.
            if lower > max(0., clearance) + 1e-8:
                return True
        gap = _pad_gap(pad, pad, core, other_core)
        # Keep the existing gate's threshold and floating point tolerance.
        return math.isfinite(gap) and gap >= clearance - 1e-9

    for i, other in enumerate(board.pads):
        if i != index and not same(other.net) and not safe(_core(other)):
            return False
    for via in board.vias:
        if not same(via.net) and not safe(([via.xy, via.xy], via.diameter / 2)):
            return False
    for track in board.tracks:
        if same(track.net):
            continue
        if len(track.points) < 2:
            return False
        if any(not safe(([a, b], track.width / 2))
               for a, b in zip(track.points, track.points[1:], strict=False)):
            return False
    for poly in board.copper_polygons:
        if same(poly.net):
            continue
        rings = _copper_rings(poly.rings)
        if not rings:
            return False
        points, radius = core
        distance = min(_segment_polygon_distance(a, b, rings)
                       for a, b in zip(points, points[1:], strict=False)) - radius
        # Also detect a polygon contained entirely inside a rectangular pad.
        if distance < clearance - 1e-9 or any(not safe((ring, 0)) for ring in rings):
            return False
    for pour in board.pours:
        if same(pour.get("net")):
            continue
        if pad.layer == 12 or pour.get("layer") == pad.layer:
            # A boundary cannot prove filled copper clearance. Keep this veto.
            return False
    return True
