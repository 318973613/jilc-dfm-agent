"""Drill wall to board outline screening; circular holes only (mm)."""

from .engine import _has_pad_drill, _inside, _outline_rings, _point_segment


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
    holes = [(f"via:{i}", v.xy, v.hole) for i, v in enumerate(board.vias) if v.hole > 0]
    holes += [(f"pad:{i}", p.xy, p.hole) for i, p in enumerate(board.pads) if _has_pad_drill(p)]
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
