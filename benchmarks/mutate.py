"""Seeded geometric fixtures on top of unmodified official PCB examples.

Labels are constructed from dimensions, never from the checker output. Every
positive has a valid control. Object indices remain stable because we only append.
"""

import math
import os
import random
from copy import deepcopy
from pathlib import Path

from dfm_agent.models import Board, Pad, Text, Track, Via
from dfm_agent.parser.eprj2 import parse

EXAMPLE_ROOT = Path(os.environ.get("DFM_EXAMPLE_PROJECTS", str(Path.home() / "LCEDA-Pro/example-projects")))
EXAMPLES = {
    "quickstart": "示例工程_快速入门.eprj2",
    "color-silkscreen": "示例工程_彩色丝印设计.eprj2",
    "fpc-reinforcement": "示例工程_FPC补强设计.eprj2",
}
RULES = (
    "min_track_width",
    "min_clearance",
    "min_via_annular_ring",
    "copper_to_board_edge",
    "min_silk_height",
    "min_silk_width",
    "min_pth_annular_ring",
    "keepout_violation",
    "solder_mask_bridge",
    "silk_outside_board",
    "via_hole_spacing",
    "drill_to_board_edge",
)
AUTO_RULES = ("min_track_width", "min_via_annular_ring", "min_pth_annular_ring")


def distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def outline(board):
    pending = [list(p) for p in board.board_outline if len(p) > 1]
    rings = []
    while pending:
        ring = pending.pop()
        while math.dist(ring[0], ring[-1]) > 1e-6:
            for _i, other in enumerate(pending):
                if math.dist(ring[-1], other[0]) < 1e-6:
                    break
                if math.dist(ring[-1], other[-1]) < 1e-6:
                    other = other[::-1]
                    break
            else:
                raise ValueError("benchmark requires closed board outlines")
            ring.extend(other[1:])
            pending.pop(_i)
        rings.append(ring)
    if not rings:
        raise ValueError("benchmark requires a board outline")
    return rings


def inside(p, rings):
    x, y = p
    result = False
    for ring in rings:
        for a, b in zip(ring, ring[1:], strict=False):
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                result = not result
    return result


def mutate(base, seed=20261204, n=3):
    """Return (board, labels); n positive AND n negative cases per rule.

    Requires the default 2-layer, 1oz, CNC profile. A failure to find room raises
    rather than silently moving fixtures outside the board or reducing n.
    """
    if n < 1:
        raise ValueError("n must be positive")
    board = deepcopy(base)
    rng = random.Random(seed)
    fixture_layer = min((1, 2), key=lambda layer: sum(t.layer == layer for t in base.tracks))
    rings = outline(base)
    edges = [(a, b) for ring in rings for a, b in zip(ring, ring[1:], strict=False)]
    xs, ys = zip(*(p for ring in rings for p in ring), strict=False)
    reserved = []
    labels = []

    def free(p, edge=False):
        if not inside(p, rings):
            return False
        if not edge and min(distance(p, a, b) for a, b in edges) < 1.5:
            return False
        if any(math.dist(p, q) < 2.0 for q in reserved):
            return False
        if any(
            distance(p, a, b) < 1.0 + t.width / 2
            for t in base.tracks
            if t.layer == fixture_layer
            for a, b in zip(t.points, t.points[1:], strict=False)
        ):
            return False
        if any(math.dist(p, v.xy) < 1.0 + v.diameter / 2 for v in base.vias):
            return False
        if any(
            math.dist(p, v.xy) < 1.0 + math.hypot(v.width or 0.5, v.height or 0.5) / 2
            for v in base.pads
            if v.layer in (fixture_layer, 12)
        ):
            return False
        if any(math.dist(p, t.xy) < 1.5 for t in base.texts):
            return False
        return True

    def place(edge=False, defective=False, edge_offset=None):
        for _ in range(100000):
            if edge:
                a, b = rng.choice(edges)
                length = math.dist(a, b)
                if length < 3:
                    continue
                u = rng.uniform(1 / length, 1 - 1 / length)
                x, y = a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])
                tangent = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
                side = rng.choice((-1, 1))
                normal = (-tangent[1] * side, tangent[0] * side)
                offset = 0.2 if defective else 0.55  # width .2: copper gaps .1 / .45
                if edge_offset is not None:
                    offset = edge_offset
                p = (x + offset * normal[0], y + offset * normal[1])
                ends = [(p[0] + v * tangent[0], p[1] + v * tangent[1]) for v in (-0.6, 0.6)]
                # Check the entire copper capsule stays in the board, even near corners.
                if not all(inside(q, rings) and min(distance(q, c, d) for c, d in edges) > offset - 1e-6 for q in ends):
                    continue
            else:
                p = (rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)))
                ends = None
            if free(p, edge):
                reserved.append(p)
                return p, ends
        raise ValueError(f"no free fixture location (seed={seed}, n={n}); reduce n")

    # Reserve scarce edge locations first.
    for rule in (RULES[3], *RULES[:3], *RULES[4:7]):
        for defective in (True, False):
            for _ in range(n):
                p, ends = place(rule == "copper_to_board_edge", defective)
                x, y = p
                net = f"BENCH_{seed}_{len(labels)}"
                measured = None
                threshold = None
                if rule in ("min_track_width", "copper_to_board_edge", "min_clearance"):
                    i = len(board.tracks)
                    width = (0.08 if defective else 0.2) if rule == "min_track_width" else 0.2
                    board.tracks.append(Track(width, fixture_layer, net, ends or [(x - 0.6, y), (x + 0.6, y)]))
                    obj = f"track:{i}"
                    if rule == "min_clearance":
                        gap = 0.08 if defective else 0.22
                        board.tracks.append(
                            Track(
                                0.2, fixture_layer, net + "_OTHER", [(x - 0.6, y + 0.2 + gap), (x + 0.6, y + 0.2 + gap)]
                            )
                        )
                        obj += f"/track:{i + 1}"
                        measured, threshold = gap, 0.127
                    elif rule == "min_track_width":
                        measured, threshold = width, 0.127
                    else:
                        measured, threshold = (0.1 if defective else 0.45), 0.3
                elif rule == "min_via_annular_ring":
                    obj = f"via:{len(board.vias)}"
                    diameter = 0.4 if defective else 0.65
                    board.vias.append(Via(0.3, diameter, net, p))
                    measured, threshold = (diameter - 0.3) / 2, 0.1
                elif rule == "min_pth_annular_ring":
                    obj = f"pad:{len(board.pads)}"
                    diameter = 0.7 if defective else 1.2
                    board.pads.append(Pad(net, 12, p, "ROUND", diameter, diameter, 0.6))
                    measured, threshold = (diameter - 0.6) / 2, 0.25
                else:
                    obj = f"text:{len(board.texts)}"
                    width = 0.08 if defective and rule == "min_silk_width" else 0.2
                    height = 0.6 if defective and rule == "min_silk_height" else 1.2
                    board.texts.append(Text(fixture_layer + 2, p, "B", width, height))
                    measured, threshold = (width, 0.15) if rule == "min_silk_width" else (height, 1.0)
                labels.append(
                    dict(object=obj, rule_id=rule, defective=defective, measured_mm=measured, threshold_mm=threshold)
                )

    # Keep each positive/control pair geometrically identical except for the
    # intended gap or position. Never derive ground truth from check().
    info = getattr(board, "parser_info", {})
    board.parser_info = info
    for rule in RULES[7:10]:
        for case in range(n):
            if rule == "keepout_violation":
                (x, y), _ = place()
                region_id = f"BENCH_{seed}_REGION_{case}"
                ring = [
                    (x - 0.75, y - 0.4),
                    (x + 0.05, y - 0.4),
                    (x + 0.05, y + 0.4),
                    (x - 0.75, y + 0.4),
                    (x - 0.75, y - 0.4),
                ]
                info.setdefault("regions", []).append(
                    dict(
                        id=region_id,
                        layer=fixture_layer,
                        region_type="PROHIBIT",
                        prohibit_types=["TRACK", "VIA"],
                        rings=[ring],
                    )
                )
            for defective in (True, False):
                net = f"BENCH_{seed}_{len(labels)}"
                extra = {}
                if rule == "keepout_violation":
                    q = (x - 0.35 if defective else x + 0.65, y)
                    if case % 2:
                        kind, index = "via", len(board.vias)
                        board.vias.append(Via(0.3, 0.65, net, q))
                        points, radius = [q], 0.325
                        measured = -0.725 if defective else 0.275
                    else:
                        kind, index = "track", len(board.tracks)
                        points, radius = [(q[0] - 0.3, y), (q[0] + 0.3, y)], 0.1
                        board.tracks.append(Track(0.2, fixture_layer, net, points))
                        measured = -0.2 if defective else 0.2
                    object_id = f"{kind}:{index}"
                    # Parsed boards may carry a native-ID object cache. Extend
                    # it without dropping those original objects or IDs.
                    if info.get("keepout_objects"):
                        info["keepout_objects"].append(
                            dict(
                                id=object_id,
                                kind=kind.upper(),
                                layer=fixture_layer,
                                points=points,
                                radius=radius,
                            )
                        )
                    obj = f"{kind}:{object_id}/region:{region_id}"
                    threshold = 0
                    extra = dict(region_id=region_id, object_id=object_id, geometry="signed copper/region gap")
                elif rule == "solder_mask_bridge":
                    (px, py), _ = place()
                    gap = 0.06 if defective else 0.18
                    i = len(board.pads)
                    pitch = 0.5 + gap
                    board.pads.extend(
                        [
                            Pad(net, fixture_layer, (px - pitch / 2, py), "RECT", 0.5, 0.6),
                            Pad(net + "_OTHER", fixture_layer, (px + pitch / 2, py), "RECT", 0.5, 0.6),
                        ]
                    )
                    obj = f"pad:{i}/pad:{i + 1}"
                    measured, threshold = gap, 0.1
                else:
                    (px, py), _ = place()
                    # Move the entire estimated .92 x 1.4 mm glyph envelope
                    # beyond the board's rightmost extent, with a .5 mm gap.
                    if defective:
                        px = max(xs) + 0.6
                    box = (px - 0.1, py - 0.1, px + 0.82, py + 1.3)
                    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]), (box[0], box[1])]
                    # Independent rectangle/outline distance (all edges are
                    # disjoint here). The sign distinguishes outside/inside.
                    gap = min(
                        min(distance(a, c, d), distance(b, c, d), distance(c, a, b), distance(d, a, b))
                        for a, b in zip(corners, corners[1:], strict=False)
                        for c, d in edges
                    )
                    obj = f"text:{len(board.texts)}"
                    board.texts.append(Text(fixture_layer + 2, (px, py), "B", 0.2, 1.2))
                    measured, threshold = (-gap if defective else gap), 0
                    extra = dict(bbox_mm=box, geometry="signed estimated glyph bbox/outline gap")
                labels.append(
                    dict(
                        object=obj,
                        rule_id=rule,
                        defective=defective,
                        measured_mm=measured,
                        threshold_mm=threshold,
                        **extra,
                    )
                )
    # Append drill fixtures last to preserve the seeded legacy fixtures. Drill
    # truth uses hole radii, not the (larger) copper diameters or checker output.
    for rule in RULES[10:]:
        for defective in (True, False):
            for _ in range(n):
                gap = (0.15 if defective else 0.4) if rule == "via_hole_spacing" else (0.2 if defective else 0.5)
                for _attempt in range(100000):
                    p, _ = place(rule == "drill_to_board_edge", defective, edge_offset=gap + 0.15)
                    points = (
                        [(p[0] - (0.3 + gap) / 2, p[1]), (p[0] + (0.3 + gap) / 2, p[1])]
                        if rule == "via_hole_spacing"
                        else [p]
                    )
                    # Holes are through-layer objects. Check all existing holes,
                    # including earlier injections, rather than just fixture_layer.
                    holes = [(v.xy, v.hole) for v in board.vias]
                    holes += [(v.xy, v.hole) for v in board.pads if v.hole and v.hole > 0]
                    if all(
                        inside(q, rings)
                        and min(distance(q, a, b) for a, b in edges) > 0.25
                        and all(math.dist(q, xy) - (0.3 + diameter) / 2 > 0.45 for xy, diameter in holes)
                        for q in points
                    ):
                        break
                else:
                    raise ValueError(f"no free drill fixture location (seed={seed}, n={n})")
                i = len(board.vias)
                net = f"BENCH_{seed}_{len(labels)}"
                board.vias.extend(Via(0.3, 0.5, net, q) for q in points)
                obj = f"via:{i}"
                if rule == "via_hole_spacing":
                    obj += f"/via:{i + 1}"
                    measured = math.dist(*points) - 0.3
                    threshold = 0.254
                else:
                    measured = min(distance(p, a, b) for a, b in edges) - 0.15
                    threshold = 0.3
                labels.append(
                    dict(object=obj, rule_id=rule, defective=defective, measured_mm=measured, threshold_mm=threshold)
                )
    return board, labels


def synthetic_board(count):
    """Sparse short tracks; no pads/vias/pours. Not a dense routing model.

    A 100 mm pitch keeps the checker’s broad-phase grid sparse. The current
    checker derives its grid cell size from thresholds that include an angle
    rule expressed in degrees, so a conventional 2 mm pitch would create huge
    candidate sets unrelated to actual copper proximity.
    """
    side = math.ceil(math.sqrt(count))
    pitch = 100.0
    return Board(
        tracks=[
            Track(
                0.2,
                1,
                f"N{i}",
                [
                    (2 + pitch * (i % side), 2 + pitch * (i // side)),
                    (3.2 + pitch * (i % side), 2 + pitch * (i // side)),
                ],
            )
            for i in range(count)
        ],
        board_outline=[
            [(0, 0), (pitch * side + 4, 0), (pitch * side + 4, pitch * side + 4), (0, pitch * side + 4), (0, 0)]
        ],
    )


def dense_synthetic_board(count, clearance_gap=0.2):
    """Parallel short tracks with a fixed copper gap and no other objects.

    Each 0.2 mm-wide trace is 0.2 mm from its neighbours, both along and
    between rows. This exercises the broad-phase grid at routing-like density
    without making a quadratic all-pairs fixture.
    """
    side = math.ceil(math.sqrt(count))
    width = 0.2
    pitch_x = 1.2 + width + clearance_gap
    pitch_y = width + clearance_gap
    return Board(
        tracks=[
            Track(
                width,
                1,
                f"N{i}",
                [
                    (2 + pitch_x * (i % side), 2 + pitch_y * (i // side)),
                    (3.2 + pitch_x * (i % side), 2 + pitch_y * (i // side)),
                ],
            )
            for i in range(count)
        ],
        board_outline=[
            [(0, 0), (pitch_x * side + 4, 0), (pitch_x * side + 4, pitch_y * side + 4), (0, pitch_y * side + 4), (0, 0)]
        ],
    )


def load_examples(root=EXAMPLE_ROOT):
    return {name: parse(Path(root) / filename) for name, filename in EXAMPLES.items()}
