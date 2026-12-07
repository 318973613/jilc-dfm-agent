"""Mask bridge and estimated text envelope screening (all dimensions in mm)."""

import math
from functools import lru_cache

from .engine import (
    _boundary_distance,
    _box_distance,
    _BoxIndex,
    _classify,
    _copper_rings,
    _inside,
    _outline_rings,
    _PreparedCopper,
    _ring_segments,
    _segment_box,
    _segment_distance,
)


def _pad_core(pad):
    """Represent board-space polygons or rotated rectangles/capsules plus radius."""
    if pad.polygon:
        # Polygon vertices already use board coordinates; never rotate twice.
        return _copper_rings(pad.polygon)[0], 0.0
    if not pad.width or not pad.height:
        return None
    core = _unrotated_pad_core(pad)
    if core is None:
        return None
    points, radius = core
    angle = math.radians(getattr(pad, "rotation_degrees", 0))
    c, s = math.cos(angle), math.sin(angle)
    x, y = pad.xy
    return [(x + (px - x) * c - (py - y) * s, y + (px - x) * s + (py - y) * c) for px, py in points], radius


def _unrotated_pad_core(pad):
    x, y = pad.xy
    w, h = pad.width, pad.height
    shape = (pad.shape or "").upper()
    if shape in ("RECT", "RECTANGLE"):
        return [
            (x - w / 2, y - h / 2),
            (x + w / 2, y - h / 2),
            (x + w / 2, y + h / 2),
            (x - w / 2, y + h / 2),
            (x - w / 2, y - h / 2),
        ], 0
    if shape in ("OVAL", "OBLONG", "ROUND", "ELLIPSE", "CIRCLE") or not shape:
        if abs(w - h) < 1e-9:
            return [(x, y), (x, y)], w / 2
        if shape in ("OVAL", "OBLONG", "ROUND"):
            dx, dy = max(0, (w - h) / 2), max(0, (h - w) / 2)
            return [(x - dx, y - dy), (x + dx, y + dy)], min(w, h) / 2
    return None  # Do not invent copper geometry for custom pads/ellipses.


def _pad_gap(a, b, a_core=None, b_core=None):
    ac, ar = _pad_core(a) if a_core is None else a_core
    bc, br = _pad_core(b) if b_core is None else b_core
    if len(ac) > 2 and _inside(bc[0], [ac]) or len(bc) > 2 and _inside(ac[0], [bc]):
        return 0.0
    return max(
        0.0,
        min(
            _segment_distance(p, q, r, s)
            for p, q in zip(ac, ac[1:], strict=False)
            for r, s in zip(bc, bc[1:], strict=False)
        )
        - ar
        - br,
    )


def text_box(text):
    """Estimated left/baseline anchored envelope; width is stroke, not advance."""
    if not text.text.strip() or not text.height or text.height <= 0:
        return None
    lines = text.text.splitlines()
    advance = max(sum(1.0 if ord(c) > 127 else 0.6 for c in line) for line in lines)
    x, y = text.xy
    stroke = max(0, text.width or 0) / 2
    return (x - stroke, y - stroke, x + advance * text.height + stroke, y + len(lines) * text.height + stroke)


def _rectangle(box):
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def _box_outside(rect, rings, prepared=None):
    inside = prepared.inside if prepared is not None else lambda point: _inside(point, rings)
    # Split each rectangle edge at outline vertices/intersections and check
    # interval midpoints too: corners alone miss concavities and narrow slots.
    if any(not inside(p) for p in rect[:-1]):
        return True
    for a, b in zip(rect, rect[1:], strict=False):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length2 = dx * dx + dy * dy
        cuts = [0.0, 1.0]
        for c, d in _ring_segments(rings):
            ex, ey = d[0] - c[0], d[1] - c[1]
            det = dx * ey - dy * ex
            if abs(det) > 1e-15:
                u = ((c[0] - a[0]) * ey - (c[1] - a[1]) * ex) / det
                v = ((c[0] - a[0]) * dy - (c[1] - a[1]) * dx) / det
                if 0 <= u <= 1 and 0 <= v <= 1:
                    cuts.append(u)
            elif length2:
                cuts.extend(max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2)) for p in (c, d))
        cuts.sort()
        if any(
            not inside((a[0] + (u + v) / 2 * dx, a[1] + (u + v) / 2 * dy))
            for u, v in zip(cuts, cuts[1:], strict=False)
        ):
            return True
    # A hole entirely enclosed by the text box has no edge crossings.
    x0, y0 = rect[0]
    x1, y1 = rect[2]
    return any(x0 < p[0] < x1 and y0 < p[1] < y1 for ring in rings for p in ring)


@lru_cache(maxsize=16)
def _text_outline(outline):
    """Coordinate snapshots observe edits; bounded caches retain no board objects."""
    rings = _outline_rings(outline)
    edges = [(a, b) for path in outline for a, b in zip(path, path[1:], strict=False)]
    boxes = [_segment_box(a, b) for a, b in edges]
    prepared = _PreparedCopper(rings)

    @lru_cache(maxsize=4096)
    def outside(box):
        return bool(rings) and _box_outside(_rectangle(box), rings, prepared)

    @lru_cache(maxsize=4096)
    def distance(box):
        rect = _rectangle(box)
        return _boundary_distance(zip(rect, rect[1:], strict=False), edges, boxes)

    return bool(edges), outside, distance


def violations(board, rules):
    result = []

    def emit(rule, obj, distance, location, approximation, **extra):
        result.append(
            dict(
                rule_id=rule["id"],
                severity=rule["severity"],
                object=obj,
                measured_mm=round(distance, 6),
                threshold_mm=rule["threshold_mm"],
                location=location,
                source=rule["source_url"],
                approximation=approximation,
                message=rule["note"],
                **extra,
            )
        )
        _classify(result[-1], rule, distance)

    rule = rules.get("solder_mask_bridge")
    if rule:
        pads = [
            (i, p)
            for i, p in enumerate(board.pads)
            if p.layer in (1, 2)
            and not (p.hole and p.hole > 0)
            and p.width
            and p.height
            and p.width > 0
            and p.height > 0
            and _pad_core(p) is not None
        ]
        boxes = {}
        cores = {}
        for i, p in pads:
            core, radius = cores[i] = _pad_core(p)
            boxes[i] = (
                min(x for x, y in core) - radius,
                min(y for x, y in core) - radius,
                max(x for x, y in core) + radius,
                max(y for x, y in core) + radius,
            )
        index = _BoxIndex([boxes.get(i) for i in range(len(board.pads))])
        for i, a in pads:
            for j in index.query(boxes[i], rule["threshold_mm"]):
                if j >= i:
                    continue
                b = board.pads[j]
                if a.layer != b.layer or not a.net or not b.net or a.net == b.net:
                    continue
                if _box_distance(boxes[i], boxes[j]) >= rule["threshold_mm"]:
                    continue
                gap = _pad_gap(a, b, cores[i], cores[j])
                if gap < rule["threshold_mm"] - 1e-6:
                    emit(
                        rule,
                        f"pad:{j}/pad:{i}",
                        gap,
                        a.xy,
                        (
                            "pad copper gap; actual mask openings unavailable"
                            if a.polygon or b.polygon
                            else "pad copper gap; custom shapes and actual mask openings unavailable"
                        ),
                    )

    outline = tuple(tuple(tuple(p) for p in path) for path in board.board_outline)
    has_edges, outside_box, distance_to_outline = _text_outline(outline)
    if not has_edges:
        return result
    for i, text in enumerate(board.texts):
        if text.layer not in (3, 4):
            continue
        box = text_box(text)
        if box is None:
            continue
        outside = outside_box(box)
        key = "silk_outside_board" if outside else "silk_on_board_edge"
        rule = rules.get(key)
        if not rule:
            continue
        distance = distance_to_outline(box)
        if outside or distance < rule["threshold_mm"] - 1e-6:
            emit(
                rule,
                f"text:{i}",
                -distance if outside else distance,
                text.xy,
                (
                    "estimated left/baseline bbox: ASCII advance=0.6h, non-ASCII=1h, plus half stroke; "
                    "font/alignment/rotation unavailable"
                ),
                bbox_mm=list(box),
            )
    return result
