"""Drill wall to board outline screening; circular holes only (mm)."""

import json

from .engine import _has_pad_drill, _inside, _outline_rings, _point_segment


def physical_holes(board):
    """Return first source representatives, without changing board objects.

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
            holes.append((obj.xy, obj.hole / 2, kind, index))
    return holes


def violations(board, rules):
    rule = rules.get("drill_edge")
    if not rule:
        return []
    rings = _outline_rings(board.board_outline)
    edges = [(a, b) for path in board.board_outline for a, b in zip(path, path[1:], strict=False)]
    if not edges:
        return []
    # Reuse the resolved copper limit, including CNC/V-cut and custom profiles.
    threshold = rules.get("edge_clearance", rule)["threshold_mm"]
    holes = [(f"{kind}:{i}", xy, 2 * radius) for xy, radius, kind, i in physical_holes(board) if radius > 0]
    result = []
    for object_id, xy, diameter in holes:
        a, b = min(edges, key=lambda edge: _point_segment(xy, *edge))
        center_distance = _point_segment(xy, a, b)
        # Signed distance also flags holes wholly outside the board or in cutouts.
        distance = (center_distance if not rings or _inside(xy, rings) else -center_distance) - diameter / 2
        if distance < threshold - 1e-6:
            result.append(
                {
                    "rule_id": rule["id"],
                    "severity": rule["severity"],
                    "object": object_id,
                    "object_id": object_id,
                    "location": xy,
                    "hole_diameter_mm": diameter,
                    "edge_segment_mm": [a, b],
                    "measured_mm": round(distance, 6),
                    "threshold_mm": threshold,
                    "source": rule["source_url"],
                    "message": rule["note"],
                    "approximation": (
                        "unverified drill-to-edge limit borrowed from copper_to_board_edge; "
                        "circular drill model; slot geometry unavailable"
                    ),
                }
            )
    return result
