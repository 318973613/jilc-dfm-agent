"""Drill wall spacing for circles and capsule slots (mm)."""

import json
import math

from .engine import (
    _fill_geometry_cache,
    _has_pad_drill,
    _inside,
    _nearest_segment,
    _outline_rings,
    _segment_box,
    _segment_distance,
)


def physical_holes(board, *, include_slots=False):
    """Return first source representatives, without changing board objects.

    By default return circles for engine's legacy circle spacing pass. Slots
    are checked here, including mixed pairs, with include_slots=True.
    Only parser-backed, exactly identical records can alias. Native identity
    retains every field except the source object ID, including unknown fields;
    current model attributes also participate so edits cannot reuse stale
    identity. Missing identity is deliberately not inferred from xy/diameter.
    No tolerance, net-based exemption or cross-kind merging is applied.
    """
    seen = set()
    holes = []
    for kind, objects in (("via", board.vias), ("pad", board.pads)):
        for index, obj in enumerate(objects):
            if kind == "pad" and not _has_pad_drill(obj):
                continue
            key = None
            if getattr(obj, "_drill_identity", None) is not None:
                try:
                    attributes = {k: v for k, v in vars(obj).items() if k != "source_id"}
                    key = (kind, json.dumps(attributes, sort_keys=True, allow_nan=False))
                except (TypeError, ValueError):
                    # Unserializable/unknown runtime attributes cannot prove identity.
                    pass
            if key is not None:
                if key in seen:
                    continue
                seen.add(key)
            if include_slots or not _is_slot(obj):
                holes.append((obj.xy, obj.hole / 2, kind, index))
    return holes


def _object(board, kind, index):
    return (board.pads if kind == "pad" else board.vias)[index]


def _is_slot(obj):
    return (
        getattr(obj, "hole_shape", None) == "SLOT"
        and getattr(obj, "hole_width_mm", 0) > 0
        and getattr(obj, "hole_height_mm", 0) > 0
        and math.isfinite(getattr(obj, "hole_rotation_degrees", float("nan")))
    )


def capsule(obj):
    """Return spine endpoints and radius; missing/unsupported shapes use circle."""
    if not _is_slot(obj):
        return obj.xy, obj.xy, obj.hole / 2
    w, h = obj.hole_width_mm, obj.hole_height_mm
    angle = math.radians(obj.hole_rotation_degrees + (90 if h > w else 0))
    half = abs(w - h) / 2
    dx, dy = half * math.cos(angle), half * math.sin(angle)
    x, y = getattr(obj, "hole_xy", obj.xy)
    return (x - dx, y - dy), (x + dx, y + dy), min(w, h) / 2


def _evidence(obj, kind, index):
    item = {"object_id": f"{kind}:{index}", "location": obj.xy, "hole_diameter_mm": obj.hole}
    if _is_slot(obj):
        a, b, radius = capsule(obj)
        item.update(hole_shape="SLOT", hole_width_mm=obj.hole_width_mm, hole_height_mm=obj.hole_height_mm,
                    hole_rotation_degrees=obj.hole_rotation_degrees, hole_center_mm=getattr(obj, "hole_xy", obj.xy),
                    hole_spine_mm=[a, b], hole_radius_mm=radius)
    return item


def _slot_spacing(board, rules, holes):
    rule = rules.get("pth_hole_spacing")
    if not rule:
        return []
    result = []
    geometries = [capsule(_object(board, kind, i)) for _, _, kind, i in holes]
    slots = [_is_slot(_object(board, kind, i)) for _, _, kind, i in holes]
    previous_slots = []
    for i, (_, _, kind, index) in enumerate(holes):
        obj = _object(board, kind, index)
        a, b, radius = geometries[i]
        for j in (range(i) if slots[i] else previous_slots):
            c, d, other_radius = geometries[j]
            limit = rule["threshold_mm"] + radius + other_radius
            # Expanded spine bounds, rather than center/radius bounds, ensure
            # long slots cannot disappear from the candidate search.
            if (max(a[0], b[0]) + limit < min(c[0], d[0]) or max(c[0], d[0]) + limit < min(a[0], b[0])
                    or max(a[1], b[1]) + limit < min(c[1], d[1]) or max(c[1], d[1]) + limit < min(a[1], b[1])):
                continue
            distance = _segment_distance(a, b, c, d) - radius - other_radius
            if distance >= rule["threshold_mm"] - 1e-6:
                continue
            _, _, other_kind, other_index = holes[j]
            other = _object(board, other_kind, other_index)
            item = {
                "rule_id": rule["id"], "severity": rule["severity"],
                "object": f"{kind}:{index}/{other_kind}:{other_index}", "location": obj.xy,
                "measured_mm": round(distance, 6), "threshold_mm": rule["threshold_mm"],
                "source": rule["source_url"], "geometry_model": "capsule (segment + radius)",
                "objects": [_evidence(obj, kind, index), _evidence(other, other_kind, other_index)],
            }
            if any(k == "pad" and not slot for k, slot in ((kind, slots[i]), (other_kind, slots[j]))):
                item["approximation"] = "non-slot pad: circular drill model; slot geometry unavailable"
            result.append(item)
        if slots[i]:
            previous_slots.append(i)
    return result


def violations(board, rules):
    holes = physical_holes(board, include_slots=True)
    result = _slot_spacing(board, rules, holes)
    rule = rules.get("drill_edge")
    if not rule:
        return result
    rings = _outline_rings(board.board_outline)
    edges = [(a, b) for path in board.board_outline for a, b in zip(path, path[1:], strict=False)]
    if not edges:
        return result
    edge_boxes = [_segment_box(a, b) for a, b in edges]
    cache = _fill_geometry_cache.get()
    distances = None
    if cache is not None:
        # Value keys observe outline and spine edits, while hole radius, rule
        # thresholds and evidence remain evaluated afresh for every finding.
        key = ('drill_boundary', tuple(tuple(map(tuple, path)) for path in board.board_outline))
        distances = cache.setdefault(key, {})
    threshold = rules.get("edge_clearance", rule)["threshold_mm"]
    for _, radius, kind, index in holes:
        if radius <= 0:
            continue
        obj = _object(board, kind, index)
        start, end, radius = capsule(obj)
        key = (tuple(start), tuple(end))
        if distances is not None and key in distances:
            nearest, spine_distance, inside = distances[key]
        else:
            nearest, spine_distance = _nearest_segment(start, end, edges, edge_boxes)
            inside = not rings or _inside(start, rings)
            if distances is not None:
                distances[key] = nearest, spine_distance, inside
        a, b = edges[nearest]
        # If a spine crosses a boundary the distance is zero, hence -radius.
        # Otherwise its side is constant, including cutouts and islands.
        distance = (spine_distance if inside else -spine_distance) - radius
        if distance < threshold - 1e-6:
            item = {
                "rule_id": rule["id"], "severity": rule["severity"],
                "object": f"{kind}:{index}", **_evidence(obj, kind, index),
                "edge_segment_mm": [a, b], "measured_mm": round(distance, 6),
                "threshold_mm": threshold, "source": rule["source_url"], "message": rule["note"],
                "approximation": "unverified drill-to-edge limit borrowed from copper_to_board_edge",
            }
            if _is_slot(obj):
                item["geometry_model"] = "capsule (segment + radius)"
            else:
                item["approximation"] += "; circular drill model; slot geometry unavailable"
            result.append(item)
    from .castellated import HINT, candidates

    half_holes = candidates(board)
    for item in result:
        if item["rule_id"] == "drill_to_board_edge" and item["object"] in half_holes:
            item["hint"] = HINT
    return result
