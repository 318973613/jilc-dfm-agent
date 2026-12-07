import json
import math
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from dfm_agent.models import point_polygon_distance
from dfm_agent.rules.profile_hint import fpc_hint


@dataclass(frozen=True)
class PostProcessor:
    """Post-check findings transform, given the original board and selected rules.

    ``process`` takes (board, violations, rules_by_kind, process, edge) and returns
    findings. It runs after classification/net annotation, in registration order.
    Hooks must not mutate board geometry or rules. By default they require full
    board rechecks; a predicate may opt into the existing incremental path.
    """

    process: Callable
    requires_full_check: Callable = lambda board, edge: True


_post_processors = ContextVar("check_post_processors", default=())


def get_post_processors(post_processors=None):
    """None inherits the invocation context; an explicit empty tuple disables it."""
    return _post_processors.get() if post_processors is None else tuple(post_processors)


@contextmanager
def post_processor_policy(post_processors):
    """Scope hooks for all engine consumers, including pre-imported aliases.

    Replaces the inherited pipeline within this context; nest with an explicitly
    combined tuple to compose policies. ContextVar tokens restore on any exit.
    """
    token = _post_processors.set(tuple(post_processors))
    try:
        yield
    finally:
        _post_processors.reset(token)


def process_findings(board, violations, rules, process="standard", edge="cnc", *, post_processors=None):
    """Apply the ordered pipeline, also usable after a consumer filters findings."""
    for hook in get_post_processors(post_processors):
        violations = hook.process(board, violations, rules, process, edge)
    return violations


def requires_full_check(board, edge, post_processors=None):
    return any(hook.requires_full_check(board, edge) for hook in get_post_processors(post_processors))


def _point_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _segment_distance(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on(p, q, r):
        return (
            min(p[0], r[0]) - 1e-12 <= q[0] <= max(p[0], r[0]) + 1e-12
            and min(p[1], r[1]) - 1e-12 <= q[1] <= max(p[1], r[1]) + 1e-12
        )

    o = [orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)]
    if (o[0] * o[1] < 0 and o[2] * o[3] < 0) or any(
        abs(x) <= 1e-12 and on(*args) for x, args in zip(o, [(a, c, b), (a, d, b), (c, a, d), (c, b, d)], strict=False)
    ):
        return 0.0
    return min(_point_segment(a, c, d), _point_segment(b, c, d), _point_segment(c, a, b), _point_segment(d, a, b))


def _inside(point, rings):
    inside = False
    x, y = point
    for ring in rings:
        for a, b in zip(ring, ring[1:], strict=False):
            # A point within 1e-8 mm of a segment must also lie in this tiny
            # expanded segment box; reject the usual far-away case cheaply.
            if (
                min(a[0], b[0]) - 1e-8 <= x <= max(a[0], b[0]) + 1e-8
                and min(a[1], b[1]) - 1e-8 <= y <= max(a[1], b[1]) + 1e-8
                and _point_segment(point, a, b) < 1e-8
            ):
                return True
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                inside = not inside
    return inside


def _ring_segments(rings):
    return [(a, b) for ring in rings for a, b in zip(ring, ring[1:], strict=False)]


def _segment_polygon_distance(a, b, rings):
    if not rings:
        return float("inf")
    if _inside(a, rings) or _inside(b, rings):
        return 0.0
    return min((_segment_distance(a, b, p, q) for p, q in _ring_segments(rings)), default=float("inf"))


def _polygon_distance(first, second, first_box=None, second_box=None):
    if not first or not second:
        return float("inf")
    if first_box is None:
        first_box = _polygon_box(first)
    if second_box is None:
        second_box = _polygon_box(second)
    # Disjoint bounding boxes prove neither polygon can contain a vertex of
    # the other, so skip the expensive point-in-polygon checks.
    if _boxes_near(first_box, second_box):
        if any(_inside(p, second) for ring in first for p in ring) or any(
            _inside(p, first) for ring in second for p in ring
        ):
            return 0.0
    # Keep the exact minimum, but never evaluate edge pairs whose AABB
    # lower bound exceeds it. The slack preserves segment/inside tolerances.
    second_edges = [(c, d, _segment_box(c, d)) for c, d in _ring_segments(second)]
    distance = float("inf")
    for a, b in _ring_segments(first):
        box = _segment_box(a, b)
        for c, d, other_box in second_edges:
            if _box_distance(box, other_box) <= distance + 1e-8:
                distance = min(distance, _segment_distance(a, b, c, d))
                if distance == 0:
                    return 0.0
    return distance


def _polygon_box(rings):
    points = [p for ring in rings for p in ring]
    if not points:
        return None
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def _boxes_near(a, b, margin=0.0):
    return a[0] - margin <= b[2] and b[0] - margin <= a[2] and a[1] - margin <= b[3] and b[1] - margin <= a[3]


def _segment_box(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def _box_distance(a, b):
    dx = max(0.0, a[0] - b[2], b[0] - a[2])
    dy = max(0.0, a[1] - b[3], b[1] - a[3])
    return math.hypot(dx, dy)


class _SegmentTree:
    """Immutable AABB hierarchy; leaves retain the original exact predicates."""

    def __init__(self, edges, boxes):
        self.edges = edges
        self.boxes = boxes
        self.finite = all(math.isfinite(x) and abs(x) < 1e100
                          for edge in edges for point in edge for x in point)
        self.root = self._build(list(range(len(edges)))) if edges and self.finite else None

    def _build(self, indices):
        boxes = self.boxes
        bounds = (min(boxes[i][0] for i in indices), min(boxes[i][1] for i in indices),
                  max(boxes[i][2] for i in indices), max(boxes[i][3] for i in indices))
        if len(indices) <= 8:
            return bounds, indices, None
        axis = 0 if bounds[2] - bounds[0] >= bounds[3] - bounds[1] else 1
        indices.sort(key=lambda i: boxes[i][axis] + boxes[i][axis + 2])
        middle = len(indices) // 2
        return bounds, self._build(indices[:middle]), self._build(indices[middle:])

    def nearest(self, a, b, *, point=False):
        box = _segment_box(a, b)
        best_index, distance = None, float("inf")
        pending = [(0., self.root)]
        while pending:
            bound, node = pending.pop()
            if bound > distance + 1e-8:
                continue
            _, left, right = node
            if right is None:
                for i in left:
                    if _box_distance(box, self.boxes[i]) > distance + 1e-8:
                        continue
                    c, d = self.edges[i]
                    value = _point_segment(a, c, d) if point else _segment_distance(a, b, c, d)
                    if best_index is None or value < distance or value == distance and i < best_index:
                        best_index, distance = i, value
            else:
                lo, hi = _box_distance(box, left[0]), _box_distance(box, right[0])
                # Visit the nearer child first to tighten the exact upper bound.
                if lo <= hi:
                    pending.append((hi, right))
                    pending.append((lo, left))
                else:
                    pending.append((lo, left))
                    pending.append((hi, right))
        return best_index, distance


@lru_cache(maxsize=16)
def _cached_segment_tree(coordinates):
    # Coordinate keys observe in-place edits, and retain no mutable board data.
    edges = [((x, y), (u, v)) for x, y, u, v in coordinates]
    return _SegmentTree(edges, [_segment_box(a, b) for a, b in edges])


def _nearest_segment(a, b, edges, boxes):
    """Exact first minimum, pruning only bounds safely beyond the current best.

    The slack exceeds the segment intersection predicate's coordinate tolerance.
    Nonfinite bounds deliberately take the original distance path.
    """
    if len(edges) >= 32:
        tree = _cached_segment_tree(tuple((c[0], c[1], d[0], d[1]) for c, d in edges))
        if tree.finite and all(math.isfinite(x) and abs(x) < 1e100 for p in (a, b) for x in p):
            return tree.nearest(a, b)
    box = _segment_box(a, b)
    best_index, distance = None, float("inf")
    bounds = None
    if len(edges) >= 32:
        bounds = [_box_distance(box, other_box) for other_box in boxes]
        # Seed a tight upper bound before the source-order pass. Rounded edges
        # otherwise repeatedly improve an initially distant first edge.
        # Unusual arithmetic keeps the original traversal below.
        if (all(math.isfinite(bound) for bound in bounds)
                and all(math.isfinite(x) and abs(x) < 1e100
                        for segment in [(a, b), *edges] for point in segment for x in point)):
            seed = min(range(len(bounds)), key=bounds.__getitem__)
            value = _segment_distance(a, b, *edges[seed])
            if math.isfinite(value):
                best_index, distance = seed, value
    for i, ((c, d), other_box) in enumerate(zip(edges, boxes, strict=True)):
        bound = bounds[i] if bounds is not None else _box_distance(box, other_box)
        if math.isfinite(bound) and bound > distance + 1e-8:
            continue
        value = _segment_distance(a, b, c, d)
        if best_index is None or value < distance or value == distance and i < best_index:
            best_index, distance = i, value
            if distance == 0:
                break
    return best_index, distance


def _point_boundary_distance(point, edges, boxes, tree=None):
    if len(edges) >= 32 and all(math.isfinite(x) and abs(x) < 1e100 for x in point):
        if tree is None:
            tree = _cached_segment_tree(tuple((a[0], a[1], b[0], b[1]) for a, b in edges))
        if tree.finite:
            return tree.nearest(point, point, point=True)[1]
    return min((_point_segment(point, a, b) for a, b in edges), default=float("inf"))


def _boundary_distance(segments, edges, boxes):
    """Exact minimum between boundaries; zero is the global distance lower bound."""
    segments = list(segments)
    # Retain the flattened min's behavior for nonfinite/overflowing arithmetic.
    if any(not math.isfinite(x) or abs(x) > 1e100
           for pair in (segments, edges) for segment in pair for point in segment for x in point):
        return min((_segment_distance(a, b, c, d) for a, b in segments for c, d in edges),
                   default=float("inf"))
    distance = float("inf")
    for a, b in segments:
        distance = min(distance, _nearest_segment(a, b, edges, boxes)[1])
        if distance == 0:
            break
    return distance


class _BoxIndex:
    """Conservative AABB grid; large envelopes use a bounded fallback list."""

    def __init__(self, boxes, cell=2.0):
        self.cell = cell
        self.boxes = boxes
        self.grid = defaultdict(list)
        self.large = []
        for i, box in enumerate(boxes):
            if box is None:
                continue
            x0, y0, x1, y1 = self._bounds(box)
            if (x1 - x0 + 1) * (y1 - y0 + 1) > 4096:
                self.large.append(i)
                continue
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    self.grid[x, y].append(i)

    def _bounds(self, box):
        return tuple(math.floor(v / self.cell) for v in box)

    def query(self, box, margin=0.0):
        if box is None:
            return []
        margin += 1e-8
        expanded = (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)
        x0, y0, x1, y1 = self._bounds(expanded)
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 4096:
            candidates = range(len(self.boxes))
        else:
            candidates = set(self.large)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    candidates.update(self.grid.get((x, y), ()))
        return sorted(i for i in candidates if self.boxes[i] is not None
                      and _boxes_near(expanded, self.boxes[i]))


class _PolygonIndex:
    """Source-ordered candidates, with exhaustive fallback for unusual bounds."""

    def __init__(self, boxes):
        self.boxes = boxes
        self.index = (_BoxIndex(boxes) if all(math.isfinite(v) and abs(v) < 1e100
                                             for box in boxes for v in box) else None)

    def query(self, box, margin=0.0):
        if (self.index is None or not math.isfinite(margin) or not 0 <= margin < 1e100
                or any(not math.isfinite(v) or abs(v) >= 1e100 for v in box)):
            return range(len(self.boxes))
        return self.index.query(box, margin)


class _TrackSegments:
    """Per-check segment index, retaining the original order within each pair."""

    def __init__(self, segments):
        self.segments = segments
        self.boxes = [_segment_box(a, b) for a, b in segments]
        self.finite = all(math.isfinite(x) and abs(x) < 1e100
                          for segment in segments for point in segment for x in point)
        self.index = None

    def distance(self, other, limit):
        # Only distances that can produce a clearance finding need an exact
        # minimum. Retain the complete min for exceptional arithmetic.
        if not self.finite or not other.finite or not math.isfinite(limit) or not 0 <= limit < 1e100:
            return min((_segment_distance(a, b, c, d)
                        for a, b in self.segments for c, d in other.segments), default=float("inf"))
        if len(self.segments) == len(other.segments) == 1:
            # Native LINE pairs need no grid allocation/query. The exact same
            # predicate still decides every pair within the clearance bound.
            if _box_distance(self.boxes[0], other.boxes[0]) > limit + 1e-8:
                return float("inf")
            return _segment_distance(*self.segments[0], *other.segments[0])
        if other.index is None:
            other.index = _BoxIndex(other.boxes)
        distance = float("inf")
        for (a, b), box in zip(self.segments, self.boxes, strict=True):
            for i in other.index.query(box, min(limit, distance)):
                c, d = other.segments[i]
                distance = min(distance, _segment_distance(a, b, c, d))
        return distance


def _pad_box(pad):
    if pad.polygon:
        return _polygon_box([pad.polygon])
    # Enclose every legacy shape, including rotated rectangles, ellipses and
    # missing-dimension defaults used by _pad_distance.
    radius = math.hypot(pad.width or 0.5, pad.height or 0.5) / 2
    x, y = pad.xy
    return x - radius, y - radius, x + radius, y + radius


def _hole_candidate_indices(grid, gx, gy):
    return sorted(
        index
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        for index in grid.get((gx + dx, gy + dy), ())
    )


_COPPER_LAYERS = {1, 2, 12, *range(15, 47)}


def _has_pad_drill(pad):
    hole = getattr(pad, "hole", None)
    return hole is not None and hole > 0


def _layers_overlap(a, b):
    if a == b:
        return a in _COPPER_LAYERS
    if a == 12:
        return b in _COPPER_LAYERS
    if b == 12:
        return a in _COPPER_LAYERS
    return False


def _polygon_name(poly, index):
    return f"{poly.kind}:{poly.source_id}" if poly.source_id is not None else f"{poly.kind}:{index}"


# Shared only within a synchronous repair transaction. Polygon geometry is not
# changed by supported repairs; standalone checks rebuild after caller edits.
_fill_geometry_cache = ContextVar("fill_geometry_cache", default=None)


def _prepared_copper(value):
    cache = _fill_geometry_cache.get()
    if cache is not None and id(value) in cache:
        return cache[id(value)][1]
    result = _PreparedCopper(_copper_rings(value))
    if cache is not None:
        cache[id(value)] = value, result
    return result


class _PreparedCopper:
    """Indexes select candidates; the legacy predicates decide every result."""

    def __init__(self, rings):
        self.rings = rings
        self.box = _polygon_box(rings)
        self.edges = _ring_segments(rings)
        self.boxes = [_segment_box(a, b) for a, b in self.edges]
        self.rows = defaultdict(list)
        self.long = []
        self.index = None
        self.vertex_index = None
        self.distance_index = None
        self.finite = all(math.isfinite(x) and abs(x) < 1e100
                          for edge in self.edges for point in edge for x in point)
        if self.finite:
            for i, box in enumerate(self.boxes):
                lo, hi = math.floor((box[1] - 1e-8) / 2), math.floor((box[3] + 1e-8) / 2)
                if hi - lo > 4096:
                    self.long.append(i)
                else:
                    for row in range(lo, hi + 1):
                        self.rows[row].append(i)

    def inside(self, point):
        if not self.finite or not all(math.isfinite(x) and abs(x) < 1e100 for x in point):
            return _inside(point, self.rings)
        x, y = point
        if self.box is None or not _boxes_near(self.box, (x, y, x, y), 1e-8):
            return False
        inside = False
        for i in (*self.rows.get(math.floor(y / 2), ()), *self.long):
            a, b = self.edges[i]
            box = self.boxes[i]
            if (box[0] - 1e-8 <= x <= box[2] + 1e-8
                    and box[1] - 1e-8 <= y <= box[3] + 1e-8
                    and _point_segment(point, a, b) < 1e-8):
                return True
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                inside = not inside
        return inside

    def _vertex_inside(self, other):
        # Any contained vertex must pass inside's expanded envelope test. Index
        # only large fills; small regions are cheaper to scan directly. Keep
        # every ring vertex (including closing/repeated points) and use the
        # original predicate for all candidates, including hole boundaries.
        if len(self.edges) < 64:
            return any(other.inside(p) for ring in self.rings for p in ring)
        if self.vertex_index is None:
            self.vertices = [p for ring in self.rings for p in ring]
            self.vertex_index = _BoxIndex([(*p, *p) for p in self.vertices])
        return any(other.inside(self.vertices[i]) for i in self.vertex_index.query(other.box))

    def touches(self, other):
        """Exactly the legacy polygon distance <= 1e-9, without its minimum."""
        if not self.rings or not other.rings:
            return False
        if not self.finite or not other.finite:
            return _polygon_distance(self.rings, other.rings, self.box, other.box) <= 1e-9
        if _boxes_near(self.box, other.box):
            if self._vertex_inside(other) or other._vertex_inside(self):
                return True
        if other.index is None:
            other.index = _BoxIndex(other.boxes)
        for (a, b), box in zip(self.edges, self.boxes, strict=True):
            for i in other.index.query(box, 1e-8):
                c, d = other.edges[i]
                if _segment_distance(a, b, c, d) <= 1e-9:
                    return True
        return False

    def point_distance(self, point):
        if self.inside(point):
            return 0.0
        if (len(self.edges) >= 32 and self.finite
                and all(math.isfinite(x) and abs(x) < 1e100 for x in point)):
            if self.distance_index is None:
                self.distance_index = _SegmentTree(self.edges, self.boxes)
            return self.distance_index.nearest(point, point, point=True)[1]
        best = float("inf")
        box = (*point, *point)
        for (a, b), bound in zip(self.edges, self.boxes, strict=True):
            if self.finite and _box_distance(box, bound) > best + 1e-8:
                continue
            best = min(best, _point_segment(point, a, b))
        return best

    def segment_distance(self, a, b):
        cache = _fill_geometry_cache.get()
        if cache is None:
            return self._segment_distance(a, b)
        # Query coordinates may be mutable lists. Snapshot them so edits made
        # by subsequent repair trials cannot reuse the old distance.
        key = ('copper_segment', self, tuple(a), tuple(b))
        if key not in cache:
            cache[key] = self._segment_distance(a, b)
        return cache[key]

    def distance(self, other):
        cache = _fill_geometry_cache.get()
        key = ('copper_pair', self, other)
        if cache is None:
            return _polygon_distance(self.rings, other.rings, self.box, other.box)
        if key not in cache:
            cache[key] = _polygon_distance(self.rings, other.rings, self.box, other.box)
        return cache[key]

    def _segment_distance(self, a, b):
        if not self.finite:
            return _segment_polygon_distance(a, b, self.rings)
        if self.inside(a) or self.inside(b):
            return 0.0
        if (len(self.edges) >= 32
                and all(math.isfinite(x) and abs(x) < 1e100 for p in (a, b) for x in p)):
            if self.distance_index is None:
                self.distance_index = _SegmentTree(self.edges, self.boxes)
            return self.distance_index.nearest(a, b)[1]
        return _nearest_segment(a, b, self.edges, self.boxes)[1]


@lru_cache(maxsize=16)
def _outline_prepared(coordinates):
    """Coordinate keys observe caller edits across repeated local checks."""
    return _PreparedCopper(coordinates)


def _polygon_anchor(rings):
    box = _polygon_box(rings)
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else None


def _copper_rings(value):
    """Accept only normalized numeric point rings, never native path tokens."""

    def point(p):
        return isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)

    if not isinstance(value, (list, tuple)) or not value:
        return []
    if point(value[0]):
        value = [value]
    rings = []
    for ring in value:
        if not isinstance(ring, (list, tuple)) or len(ring) < 3 or not all(point(p) for p in ring):
            return []
        ring = list(ring)
        if tuple(ring[-1]) != tuple(ring[0]):
            ring.append(ring[0])
        rings.append(ring)
    return rings


def _outline_chains(paths):
    """Join either chain end within 1e-6 mm; retain real gaps and source paths."""
    pending = [list(p) for p in paths if len(p) > 1]
    rings, unclosed = [], []
    while pending:
        p = pending.pop()
        while math.dist(p[0], p[-1]) > 1e-6:
            for _i, q in enumerate(pending):
                if math.dist(p[-1], q[0]) < 1e-6:
                    break
                if math.dist(p[-1], q[-1]) < 1e-6:
                    q = q[::-1]
                    break
                # An open chain may start in the middle of the supplied
                # fragments. Grow its head too, independent of path ordering.
                if math.dist(p[0], q[-1]) < 1e-6:
                    p = p[::-1]
                    q = q[::-1]
                    break
                if math.dist(p[0], q[0]) < 1e-6:
                    p = p[::-1]
                    break
            else:
                break
            p.extend(q[1:])
            pending.pop(_i)
        if math.dist(p[0], p[-1]) < 1e-6:
            rings.append(p)
        else:
            unclosed.append(p)
    return rings, unclosed


def _outline_rings(paths):
    # Closed cutouts alone cannot establish board material when the outer
    # boundary is incomplete. Never infer containment from a partial subset.
    rings, unclosed = _outline_chains(paths)
    return [] if unclosed else rings


def _pad_distance(point, pad):
    """Distance to pad copper; missing dimensions use the legacy approximation."""
    if pad.polygon:
        return point_polygon_distance(point, pad.polygon)
    w, h = pad.width or 0.5, pad.height or 0.5
    dx, dy = point[0] - pad.xy[0], point[1] - pad.xy[1]
    angle = math.radians(getattr(pad, "rotation_degrees", 0))
    x = abs(dx * math.cos(angle) + dy * math.sin(angle))
    y = abs(-dx * math.sin(angle) + dy * math.cos(angle))
    if pad.shape in ("RECT", "RECTANGLE"):
        return math.hypot(max(0, x - w / 2), max(0, y - h / 2))
    if pad.shape in ("OVAL", "OBLONG", "ROUND"):
        if w >= h:
            return max(0, math.hypot(max(0, x - (w - h) / 2), y) - h / 2)
        return max(0, math.hypot(x, max(0, y - (h - w) / 2)) - w / 2)
    if abs(w - h) < 1e-9:
        return max(0, math.hypot(x, y) - w / 2)
    if (x / (w / 2)) ** 2 + (y / (h / 2)) ** 2 <= 1:
        return 0.0
    # Convex ellipse: nearest point found by bisection of the Lagrange multiplier.
    a, b = w / 2, h / 2
    lo, hi = 0.0, max(a * x, b * y)
    for _ in range(45):
        m = (lo + hi) / 2
        if (a * x / (m + a * a)) ** 2 + (b * y / (m + b * b)) ** 2 > 1:
            lo = m
        else:
            hi = m
    return math.hypot(x - a * a * x / (hi + a * a), y - b * b * y / (hi + b * b))


def _same_net(a, b):
    return bool(a) and a == b


# The rule file historically stores every limit in ``threshold_mm``, including
# the acute-angle heuristic whose value is degrees.  Keep the spatial index
# tied to limits that are actually expressed as a distance.  Unknown rules
# continue to default to millimetres for backwards compatibility; a rule can
# explicitly set ``unit``/``threshold_unit`` when it uses another unit.
_NON_DISTANCE_UNITS = {"deg", "degree", "degrees", "angle", "rad", "radian", "radians", "°"}


def _is_distance_rule(rule):
    kind = str(rule.get("kind", "")).lower()
    unit = str(rule.get("unit", rule.get("threshold_unit", "mm"))).lower()
    return kind not in {"acute_angle", "angle"} and unit not in _NON_DISTANCE_UNITS


def _grid_cell_size(rules, tracks=()):
    """Return a bounded spatial-index cell size in millimetres.

    The grid is used for track proximity and connectivity.  A distance limit
    plus the largest track width gives enough room for the object envelopes;
    the angle heuristic is deliberately excluded because its numeric value is
    measured in degrees, not millimetres.
    """
    distance_limit = _grid_distance_limit(rules)
    max_width = max((float(t.width or 0.0) for t in tracks), default=0.0)
    return max(0.5, distance_limit + max_width)


def _grid_distance_limit(rules):
    return max((float(r.get("threshold_mm", 0.0)) for r in rules.values() if _is_distance_rule(r)), default=0.0)


def resolve_profile(board, profile=None, layers=2):
    """Resolve board-aware auto selection once; explicit profiles always win."""
    from dfm_agent.parser.common import copper_layer_count

    count = copper_layer_count(board)
    if profile not in (None, "auto"):
        if profile not in ("2layer", "4layer", "6layer"):
            raise ValueError("unknown profile")
        return profile, "user", count
    # Retain the legacy layers argument when explicitly selected by API callers.
    if profile is None and layers != 2:
        return resolve_profile(board, f"{layers}layer")
    tier = 2 if count <= 2 else 4 if count <= 4 else 6
    return f"{tier}layer", f"auto(检测到{count}层)", count


recommendation_source = ContextVar("recommendation_source", default="serviceguide")


@contextmanager
def recommendation_policy(source="serviceguide"):
    """Keep all nested checks, repair gates and report reloads on one policy."""
    if source not in ("serviceguide", "capability"):
        raise ValueError("unknown recommendation source")
    token = recommendation_source.set(source)
    try:
        yield
    finally:
        recommendation_source.reset(token)


def load_rules(
    rules_path=None, layers=2, copper="1oz", profile=None, edge="cnc", process="standard", recommend_source=None
):
    recommend_source = recommendation_source.get() if recommend_source is None else recommend_source
    if recommend_source not in ("serviceguide", "capability"):
        raise ValueError("unknown recommendation source")
    if profile not in (None, "auto"):
        if profile not in ("2layer", "4layer", "6layer"):
            raise ValueError("unknown profile")
        layers = int(profile[0])
    if edge not in ("cnc", "vcut"):
        raise ValueError("unknown edge process")
    if process not in ("standard", "fpc"):
        raise ValueError("unknown board process")
    path = Path(rules_path) if rules_path else Path(__file__).with_name("jlc_default.json")
    config = json.loads(path.read_text(encoding="utf-8"))
    fpc = None
    if process == "fpc":
        fpc = json.loads(Path(__file__).with_name("fpc.json").read_text(encoding="utf-8"))
        if copper.lower() not in fpc["supported_copper"]:
            raise ValueError(f"FPC 工艺不支持铜厚参数：{copper}")
    selected = []
    for original in config["rules"]:
        if layers not in original["layers"] or original["copper"] not in ("any", copper):
            continue
        r = dict(original)
        r["threshold_mm"] = r.get("profile_thresholds_mm", {}).get(f"{layers}layer", r["threshold_mm"])
        r["threshold_mm"] = r.get("copper_thresholds_mm", {}).get(copper.lower(), r["threshold_mm"])
        r["threshold_mm"] = r.get("edge_thresholds_mm", {}).get(edge, r["threshold_mm"])
        r["limit_mm"] = r.get("profile_limits_mm", {}).get(f"{layers}layer", r.get("limit_mm"))
        copper_limit = r.get("copper_limits_mm", {}).get(copper.lower(), r["limit_mm"])
        if isinstance(copper_limit, dict):
            copper_limit = copper_limit.get(f"{layers}layer")
        r["limit_mm"] = r.get("edge_limits_mm", {}).get(edge, copper_limit)
        if copper.lower() not in r.get("limit_copper", [copper.lower()]):
            r["limit_mm"] = None
        if "min_diameter_mm" in r:
            r["min_diameter_mm"] = r.get("profile_min_diameters_mm", {}).get(f"{layers}layer", r["min_diameter_mm"])
        if fpc is not None:
            # Process overrides are resolved independently: unknown FPC capabilities
            # must never fall back to rigid-board limits or diameter constraints.
            r["limit_mm"] = None
            r.pop("limit_min_diameter_mm", None)
            r.pop("limit_note", None)
            override = fpc["overrides"].get(r["id"], {})
            r.update(override)
            for field, key in (("threshold_mm", "profile_thresholds_mm"),
                               ("limit_mm", "profile_limits_mm"),
                               ("limit_min_diameter_mm", "profile_limit_min_diameters_mm")):
                value = override.get(key, {})
                if field in r or value:
                    r[field] = value.get(f"{layers}layer", r.get(field))
            r["threshold_mm"] = override.get("copper_thresholds_mm", {}).get(copper.lower(), r["threshold_mm"])
            r["limit_mm"] = override.get("copper_limits_mm", {}).get(copper.lower(), r["limit_mm"])
            if override:
                r["source_url"] = fpc["source_url"]
                r["limit_source_url"] = fpc["source_url"]
            if r["kind"] in ("track_width", "clearance"):
                # Preserve the existing recommendation citation; capability evidence
                # comes from the user-verified Chinese FPC table.
                r["source_url"] = "https://jlcpcb.com/pcb-fabrication/flexible-pcb"
        # Only opt in where this rule has explicit data for this rigid-board
        # profile. Never infer missing capabilities or override FPC guidance.
        if process == "standard" and recommend_source != "serviceguide":
            alternative = r.get("recommendation_sources", {}).get(recommend_source, {})
            value = alternative.get("profile_thresholds_mm", {}).get(f"{layers}layer")
            if value is not None:
                r["threshold_mm"] = value
                r["source_url"] = alternative["source_url"]
        if r["limit_mm"] is None:
            r["limit_source_url"] = None
        selected.append(r)
    if fpc is not None:
        selected.extend(dict(rule) for rule in fpc["extra_rules"])
    return layers, selected


def _classify(item, rule, measured=None, tolerance=1e-6):
    """Add capability evidence without changing recommendation-based membership."""
    limit = rule.get("limit_mm")
    measured = item.get("measured_mm") if measured is None else measured
    below = limit is not None and measured is not None and measured < limit - tolerance
    item.update(
        tier="below_limit" if below else "below_recommended",
        severity="error" if below else "warning",
        limit=limit,
        limit_mm=limit,
        limit_source_url=rule.get("limit_source_url") if limit is not None else None,
    )
    if rule.get("limit_min_diameter_mm") is not None:
        item["limit_min_diameter_mm"] = rule["limit_min_diameter_mm"]
    if below:
        consequence = "低于加工极限，嘉立创无法常规生产。"
    elif limit is not None:
        consequence = "低于推荐值，未低于加工极限。"
    else:
        consequence = "低于推荐值；无独立加工极限依据，需人工复核。"
    note = rule.get("limit_note", "")
    # The printing consequence applies below the capability value, not merely
    # below the larger recommended stroke width.
    if not below and rule.get("kind") in ("silk_width", "silk_height", "silk_pad"):
        note = ""
    item["consequence"] = consequence + note


def check(
    board, rules_path=None, layers=2, copper="1oz", profile=None, edge="cnc", process="standard", heuristics=False,
    net_canonicalize=None, *, post_processors=None
):
    """Check geometry, then run explicit PostProcessor objects or the scoped pipeline."""
    from dfm_agent.net_identity import NetIdentity, canonicalization

    source_board = board
    post_processors = get_post_processors(post_processors)
    identity = NetIdentity(board)
    normalize = canonicalization.get() if net_canonicalize is None else net_canonicalize
    if normalize:
        board = identity.checking_board(board)
    profile, profile_source, detected_count = resolve_profile(board, profile, layers)
    layers, selected = load_rules(rules_path, layers, copper, profile, edge, process)
    violations = []
    rules = {r["kind"]: r for r in selected}
    if "keepout_violation" in rules:
        from dfm_agent.rules.keepout import violations as keepout_violations

        violations.extend(keepout_violations(board, rules["keepout_violation"]))
    # General numeric tolerance is 1e-6 mm (one nanometre).
    tolerance_mm = 1e-6

    def add(rule, obj, measured, location, approximation=None, comparison_tolerance_mm=tolerance_mm, **evidence):
        if measured < rule["threshold_mm"] - comparison_tolerance_mm:
            item = {
                "rule_id": rule["id"],
                "severity": rule["severity"],
                "object": obj,
                "measured_mm": round(measured, 6),
                "threshold_mm": rule["threshold_mm"],
                "location": location,
                "source": rule["source_url"],
            }
            if approximation:
                item["approximation"] = approximation
            item.update(evidence)
            _classify(item, rule, measured, comparison_tolerance_mm)
            violations.append(item)

    # Uniform grid limits pairwise geometry work to nearby objects.  Do not let
    # the acute-angle value (90 degrees) determine a millimetre cell size.
    # Expand indexed envelopes by the distance limit so objects straddling a
    # cell boundary are still considered; the cell itself also reflects the
    # largest track width.
    grid_margin = _grid_distance_limit(rules)
    cell = _grid_cell_size(rules, board.tracks)

    def cells(box):
        x0, y0, x1, y1 = box
        for x in range(math.floor(x0 / cell), math.floor(x1 / cell) + 1):
            for y in range(math.floor(y0 / cell), math.floor(y1 / cell) + 1):
                yield (x, y)

    track_boxes = []
    for track in board.tracks:
        box = _polygon_box([track.points])
        radius = track.width / 2
        track_boxes.append((box[0] - radius, box[1] - radius,
                            box[2] + radius, box[3] + radius) if box else None)
    track_index = _BoxIndex(track_boxes)
    pad_boxes = [_pad_box(pad) for pad in board.pads]
    pad_index = _BoxIndex(pad_boxes)
    pad_rings = [_copper_rings(pad.polygon) if pad.polygon else [] for pad in board.pads]
    via_boxes = [(v.xy[0] - v.diameter / 2, v.xy[1] - v.diameter / 2,
                  v.xy[0] + v.diameter / 2, v.xy[1] + v.diameter / 2) for v in board.vias]
    via_index = _BoxIndex(via_boxes)
    tracks = []
    grid = defaultdict(list)
    closed_rings, unclosed = _outline_chains(board.board_outline)
    outline_rings = [] if unclosed else closed_rings
    outline_geometry = _outline_prepared(tuple(tuple(map(tuple, ring)) for ring in outline_rings))
    if unclosed:
        violations.append({
            "rule_id": "unclosed_board_outline",
            "severity": "error",
            "object": "board_outline",
            "tier": "invalid_geometry",
            "measured_mm": None,
            "threshold_mm": None,
            "limit": None,
            "limit_mm": None,
            "limit_source_url": None,
            "consequence": "板框未闭合；板内外检查不完整，需修复源板框后复检，不能据此认定设计通过。",
            "source": "board_outline",
            "location": unclosed[0][0],
            "open_chain_count": len(unclosed),
            "closed_ring_count": len(closed_rings),
            "open_chain_endpoints_mm": [[p[0], p[-1]] for p in unclosed],
            "message": "板框未闭合，无法确定板内外；仅检查到已知板边的距离，请修复板框后重新检查",
        })
    edges = [(a, b) for poly in board.board_outline for a, b in zip(poly, poly[1:], strict=False)]
    edge_boxes = [_segment_box(a, b) for a, b in edges]
    edge_limit = rules.get("edge_clearance", {}).get("threshold_mm", 0.0)
    edge_grid = defaultdict(list)
    if "edge_clearance" in rules:
        for edge_index, box in enumerate(edge_boxes):
            expanded = (box[0] - edge_limit, box[1] - edge_limit, box[2] + edge_limit, box[3] + edge_limit)
            for c in cells(expanded):
                edge_grid[c].append(edge_index)
    for i, t in enumerate(board.tracks):
        segs = list(zip(t.points, t.points[1:], strict=False))
        tracks.append(segs)
        if len(t.points) >= 2 and t.width:
            box = (
                min(p[0] for p in t.points) - t.width / 2 - grid_margin,
                min(p[1] for p in t.points) - t.width / 2 - grid_margin,
                max(p[0] for p in t.points) + t.width / 2 + grid_margin,
                max(p[1] for p in t.points) + t.width / 2 + grid_margin,
            )
            for c in cells(box):
                grid[c].append(i)
        if "track_width" in rules:
            add(rules["track_width"], f"track:{i}", t.width, t.points[0] if t.points else None)
        if "edge_clearance" in rules and t.layer in (1, 2, *range(15, 47)):
            outside = outline_rings and any(not outline_geometry.inside(p) for p in t.points)
            if outside:
                dist = (
                    _boundary_distance(segs, edges, edge_boxes)
                    - t.width / 2
                )
            else:
                # Only edge segments within the clearance plus half-width can
                # affect either the edge rule or the outside-board result.
                dist = float("inf")
                radius = edge_limit + t.width / 2
                for a, b in segs:
                    box = _segment_box(a, b)
                    expanded = (box[0] - radius, box[1] - radius, box[2] + radius, box[3] + radius)
                    candidates = {index for c in cells(expanded) for index in edge_grid.get(c, ())}
                    for edge_index in candidates:
                        p, q = edges[edge_index]
                        edge_box = edge_boxes[edge_index]
                        lower_bound = _box_distance(box, edge_box)
                        if lower_bound < min(radius, dist):
                            dist = min(dist, _segment_distance(a, b, p, q))
                dist -= t.width / 2
            if outside or dist < 0:
                violations.append(
                    {
                        "rule_id": "outside_board",
                        "severity": "error",
                        "object": f"track:{i}",
                        "measured_mm": round(-abs(dist), 6),
                        "threshold_mm": 0,
                        "location": t.points[0] if t.points else None,
                        "source": "board_outline",
                    }
                )
            else:
                add(rules["edge_clearance"], f"track:{i}", dist, t.points[0] if t.points else None)
    polygons = []
    for i, poly in enumerate(board.copper_polygons):
        poly_rings = _copper_rings(poly.rings)
        box = _polygon_box(poly_rings)
        if poly_rings and box:
            polygons.append((i, poly, poly_rings, box, _polygon_name(poly, i)))
    polygon_index = _PolygonIndex([entry[3] for entry in polygons])
    if "edge_clearance" in rules and edges:
        for _i, _poly, poly_rings, _box, name in polygons:
            outside = bool(outline_rings) and any(
                not outline_geometry.inside(point) for ring in poly_rings for point in ring
            )
            if outside:
                dist = _boundary_distance(_ring_segments(poly_rings), edges, edge_boxes)
            else:
                # Most fill boundary segments are far from the board edge. Their
                # axis-aligned boxes prove they cannot violate the edge limit,
                # avoiding millions of full segment-distance calculations.
                limit = rules["edge_clearance"]["threshold_mm"]
                dist = float("inf")
                for a, b in _ring_segments(poly_rings):
                    seg_box = _segment_box(a, b)
                    expanded = (seg_box[0] - limit, seg_box[1] - limit, seg_box[2] + limit, seg_box[3] + limit)
                    candidate_indices = {index for c in cells(expanded) for index in edge_grid.get(c, ())}
                    for edge_index in candidate_indices:
                        p, q = edges[edge_index]
                        edge_box = edge_boxes[edge_index]
                        lower_bound = _box_distance(seg_box, edge_box)
                        if lower_bound < min(limit, dist):
                            dist = min(dist, _segment_distance(a, b, p, q))
            if outside:
                violations.append(
                    {
                        "rule_id": "outside_board",
                        "severity": "error",
                        "object": name,
                        "measured_mm": round(-abs(dist), 6),
                        "threshold_mm": 0,
                        "location": _polygon_anchor(poly_rings),
                        "source": "board_outline",
                    }
                )
            else:
                add(rules["edge_clearance"], name, dist, _polygon_anchor(poly_rings))
    if "clearance" in rules:
        segment_geometry = [_TrackSegments(segments) for segments in tracks]
        pairs = set()
        for ids in grid.values():
            for a in ids:
                for b in ids:
                    if a < b:
                        pairs.add((a, b))
        for i, j in pairs:
            a, b = board.tracks[i], board.tracks[j]
            if a.layer == b.layer and a.net != b.net:
                if (not a.net or not b.net) and any(math.dist(p, q) <= 1e-6 for p in a.points for q in b.points):
                    continue
                d = (
                    segment_geometry[i].distance(
                        segment_geometry[j], rules["clearance"]["threshold_mm"] + (a.width + b.width) / 2,
                    )
                    - (a.width + b.width) / 2
                )
                # Native coordinates may be rounded to 0.0001 mil. Two endpoint
                # errors plus width quantization can exceed 1e-6 mm, even for
                # an exact nominal gap. Ten nanometres bounds that round-trip
                # noise without relaxing the manufacturing limit (in mm).
                add(
                    rules["clearance"], f"track:{i}/track:{j}", d, a.points[0] if a.points else None,
                    comparison_tolerance_mm=1e-5,
                )
        for ti, t in enumerate(board.tracks):
            if len(t.points) < 2 or not t.width:
                continue
            track_box = (
                min(p[0] for p in t.points) - t.width / 2 - grid_margin,
                min(p[1] for p in t.points) - t.width / 2 - grid_margin,
                max(p[0] for p in t.points) + t.width / 2 + grid_margin,
                max(p[1] for p in t.points) + t.width / 2 + grid_margin,
            )
            for polygon_position in polygon_index.query(track_box):
                _pi, poly, _poly_rings, poly_box, name = polygons[polygon_position]
                if (
                    not _layers_overlap(t.layer, poly.layer)
                    or _same_net(t.net, poly.net)
                    or not _boxes_near(track_box, poly_box)
                ):
                    continue
                d = (
                    min((_prepared_copper(poly.rings).segment_distance(a, b) for a, b in tracks[ti]),
                        default=float("inf"))
                    - t.width / 2
                )
                add(rules["clearance"], f"track:{ti}/{name}", d, t.points[0] if t.points else None)
        for pos, (_i, poly, a_rings, a_box, a_name) in enumerate(polygons):
            for polygon_position in polygon_index.query(a_box, grid_margin):
                if polygon_position >= pos:
                    break
                _j, other, b_rings, b_box, b_name = polygons[polygon_position]
                if (
                    not _layers_overlap(poly.layer, other.layer)
                    or _same_net(poly.net, other.net)
                    or not _boxes_near(a_box, b_box, grid_margin)
                ):
                    continue
                if _box_distance(a_box, b_box) >= rules["clearance"]["threshold_mm"]:
                    continue
                d = _prepared_copper(poly.rings).distance(_prepared_copper(other.rings))
                add(rules["clearance"], f"{b_name}/{a_name}", d, _polygon_anchor(a_rings))
    if "clearance" in rules:
        from .manufacturing import _pad_core, _pad_gap

        pad_cores = [_pad_core(p) for p in board.pads]

        # Only pads with supplied copper outlines opt in to these pairs. Pads
        # without polygon data retain the historical rule coverage/geometry.
        for pi, pad in enumerate(board.pads):
            if not pad.polygon:
                continue
            rings = pad_rings[pi]
            box = _polygon_box(rings)
            for ti in track_index.query(box, rules["clearance"]["threshold_mm"]):
                track = board.tracks[ti]
                if not _layers_overlap(pad.layer, track.layer) or _same_net(pad.net, track.net):
                    continue
                distance = min(
                    (_segment_polygon_distance(a, b, rings) for a, b in tracks[ti]), default=float("inf")
                ) - track.width / 2
                add(rules["clearance"], f"pad:{pi}/track:{ti}", distance, pad.xy)
            for pj in pad_index.query(box, rules["clearance"]["threshold_mm"]):
                other = board.pads[pj]
                if (
                    pj == pi or (other.polygon and pj < pi)
                    or not _layers_overlap(pad.layer, other.layer) or _same_net(pad.net, other.net)
                    or pad_cores[pj] is None
                ):
                    continue
                add(rules["clearance"], f"pad:{pi}/pad:{pj}",
                    _pad_gap(pad, other, pad_cores[pi], pad_cores[pj]), pad.xy)
            for polygon_position in polygon_index.query(box, grid_margin):
                _i, poly, other_rings, other_box, name = polygons[polygon_position]
                if (
                    not _layers_overlap(pad.layer, poly.layer) or _same_net(pad.net, poly.net)
                    or not _boxes_near(box, other_box, grid_margin)
                ):
                    continue
                distance = _polygon_distance(rings, other_rings, box, other_box)
                add(rules["clearance"], f"pad:{pi}/{name}", distance, pad.xy)
            for vi in via_index.query(box, rules["clearance"]["threshold_mm"]):
                via = board.vias[vi]
                if (via.layer is not None and not _layers_overlap(pad.layer, via.layer)) or _same_net(pad.net, via.net):
                    continue
                distance = _pad_distance(via.xy, pad) - via.diameter / 2
                add(rules["clearance"], f"pad:{pi}/via:{vi}", distance, pad.xy)
    # Drill-to-drill uses center distance less radii; via and through-hole pads have separate thresholds.
    from .drill import physical_holes

    holes = physical_holes(board)
    for i, v in enumerate(board.vias):
        if "via_hole" in rules:
            add(rules["via_hole"], f"via:{i}", v.hole, v.xy)
        if "via_ring" in rules:
            rule = dict(rules["via_ring"])
            if "min_diameter_mm" in rule:
                rule["threshold_mm"] = max(rule.get("min_annular_ring_mm", 0.0),
                                           (rule["min_diameter_mm"] - v.hole) / 2)
            if rule.get("limit_min_diameter_mm") is not None and rule.get("limit_mm") is not None:
                rule["limit_mm"] = max(rule["limit_mm"], (rule["limit_min_diameter_mm"] - v.hole) / 2)
            add(rule, f"via:{i}", (v.diameter - v.hole) / 2, v.xy)
    spacing_limits = [rules[k]["threshold_mm"] for k in ("via_hole_spacing", "pth_hole_spacing") if k in rules]
    if spacing_limits and holes:
        # Every violating pair has center distance below threshold + the sum
        # of its radii. A cell at least this large means such a pair can only
        # occupy the same or one of the eight adjacent cells.
        max_diameter = max(2 * radius for _, radius, _, _ in holes)
        hole_cell = max(0.5, max(spacing_limits) + max_diameter + 1e-6)
        hole_grid = defaultdict(list)
        for i, (xy, rad, kind, index) in enumerate(holes):
            gx, gy = math.floor(xy[0] / hole_cell), math.floor(xy[1] / hole_cell)
            candidates = _hole_candidate_indices(hole_grid, gx, gy)
            for j in candidates:
                other_xy, other_rad, other_kind, other_index = holes[j]
                key = "via_hole_spacing" if kind == other_kind == "via" else "pth_hole_spacing"
                if key in rules:
                    add(
                        rules[key],
                        f"{kind}:{index}/{other_kind}:{other_index}",
                        math.dist(xy, other_xy) - rad - other_rad,
                        xy,
                        approximation=(
                            "circular drill model; slot geometry unavailable" if "pad" in (kind, other_kind) else None
                        ),
                        objects=[
                            {"object_id": f"{kind}:{index}", "location": xy, "hole_diameter_mm": 2 * rad},
                            {
                                "object_id": f"{other_kind}:{other_index}",
                                "location": other_xy,
                                "hole_diameter_mm": 2 * other_rad,
                            },
                        ],
                    )
            hole_grid[(gx, gy)].append(i)
    if "pth_ring" in rules:
        for i, p in enumerate(board.pads):
            if _has_pad_drill(p) and p.width and p.height and getattr(p, "plated", True) is not False:
                add(
                    rules["pth_ring"],
                    f"pad:{i}",
                    (min(p.width, p.height) - p.hole) / 2,
                    p.xy,
                    "minimum pad dimension approximation; slot orientation unavailable",
                )
    if "via_track" in rules:
        for vi, via in enumerate(board.vias):
            for ti in track_index.query(via_boxes[vi], rules["via_track"]["threshold_mm"]):
                track = board.tracks[ti]
                if via.net and track.net and via.net != track.net:
                    gap = min((_point_segment(via.xy, a, b) for a, b in tracks[ti]), default=float("inf"))
                    gap -= (via.diameter + track.width) / 2
                    add(rules["via_track"], f"via:{vi}/track:{ti}", gap, via.xy)
    if "pad_track" in rules:
        for pi, p in enumerate(board.pads):
            for ti in track_index.query(pad_boxes[pi], rules["pad_track"]["threshold_mm"]):
                t = board.tracks[ti]
                if p.net and t.net and p.net != t.net and (p.layer == t.layer or p.layer == 12):
                    if p.polygon:
                        rings = pad_rings[pi]
                        d = min(
                            (_segment_polygon_distance(a, b, rings) for a, b in tracks[ti]),
                            default=float("inf"),
                        ) - t.width / 2
                    else:
                        # Sample the segment near its projection onto the pad center.
                        d = (
                            min(
                                (
                                    _pad_distance((a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])), p)
                                    for a, b in tracks[ti]
                                    for u in [
                                        max(
                                            0.0,
                                            min(
                                                1.0,
                                                ((p.xy[0] - a[0]) * (b[0] - a[0]) + (p.xy[1] - a[1]) * (b[1] - a[1]))
                                                / max(1e-30, math.dist(a, b) ** 2),
                                            ),
                                        )
                                    ]
                                ),
                                default=float("inf"),
                            )
                            - t.width / 2
                        )
                    add(
                        rules["pad_track"],
                        f"pad:{pi}/track:{ti}",
                        d,
                        p.xy,
                        None if p.polygon else "pad shape and nearest center projection approximation",
                    )
    if "silk_pad" in rules:
        for xi, x in enumerate(board.texts):
            if x.layer not in (3, 4):
                continue
            for pi in pad_index.query((x.xy[0], x.xy[1], x.xy[0], x.xy[1]),
                                      rules["silk_pad"]["threshold_mm"] + (x.width or 0) / 2):
                p = board.pads[pi]
                if p.layer in (x.layer - 2, 12):
                    if x.width is None or x.height is None:
                        continue
                    # Only the anchor stroke is known; full glyph geometry is unavailable.
                    d = _pad_distance(x.xy, p) - x.width / 2
                    add(
                        rules["silk_pad"],
                        f"text:{xi}/pad:{pi}",
                        max(0.0, d),
                        x.xy,
                        "text anchor stroke only; glyph extent, alignment and rotation unavailable; incomplete screen",
                    )
    via_edge_tree = None
    if "via_edge" in rules and board.vias and len(edges) >= 32:
        via_edge_tree = _cached_segment_tree(tuple((a[0], a[1], b[0], b[1]) for a, b in edges))
    for i, v in enumerate(board.vias):
        if "via_edge" in rules:
            d = _point_boundary_distance(v.xy, edges, edge_boxes, via_edge_tree) - v.diameter / 2
            add(rules["via_edge"], f"via:{i}", d, v.xy)
    if "isolated_track" in rules:

        fill_groups = defaultdict(list)
        for pour in board.pours:
            fills = pour.get("fill_points", [])
            if pour.get("filled", True):
                fills = [pour.get("points", pour.get("path", []))]
            fill_groups[pour.get("layer")].append((pour.get("net"), fills))

        def connected(point, t, ti):
            for j in grid.get((math.floor(point[0] / cell), math.floor(point[1] / cell)), []):
                other = board.tracks[j]
                if (
                    j != ti
                    and other.layer == t.layer
                    and _same_net(t.net, other.net)
                    and any(_point_segment(point, a, b) <= (t.width + other.width) / 2 + 1e-6 for a, b in tracks[j])
                ):
                    return True
            if any(
                p.layer in (t.layer, 12)
                and _same_net(t.net, p.net)
                and p.width
                and p.height
                and _pad_distance(point, p) <= t.width / 2 + 1e-6
                for pi in pad_index.query((*point, *point), t.width / 2 + 1e-6)
                for p in [board.pads[pi]]
            ):
                return True
            if any(
                v.layer in (None, 12, t.layer)
                and _same_net(t.net, v.net)
                and math.dist(point, v.xy) <= (v.diameter + t.width) / 2 + 1e-6
                for vi in via_index.query((*point, *point), t.width / 2 + 1e-6)
                for v in [board.vias[vi]]
            ):
                return True
            for net, fills in fill_groups.get(t.layer, ()):
                if _same_net(t.net, net) and any(_prepared_copper(fill).inside(point) for fill in fills):
                    return True
            if any(
                _layers_overlap(t.layer, poly.layer) and _same_net(t.net, poly.net) and _inside(point, rings)
                for _, poly, rings, _, _ in polygons
            ):
                return True
            return False

        for i, t in enumerate(board.tracks):
            if (
                len(t.points) == 2
                and math.dist(*t.points) < 1
                and not any(connected(p, t, i) for p in (t.points[0], t.points[-1]))
            ):
                add(rules["isolated_track"], f"track:{i}", math.dist(*t.points), t.points[0])
    for i, t in enumerate(board.texts):
        if t.layer not in (3, 4):
            continue
        if t.width is not None and "silk_width" in rules:
            add(rules["silk_width"], f"text:{i}", t.width, t.xy)
        if t.height is not None and "silk_height" in rules:
            add(rules["silk_height"], f"text:{i}", t.height, t.xy)
    from .drill import violations as drill_violations
    from .manufacturing import violations as manufacturing_violations

    violations.extend(drill_violations(board, rules))
    violations.extend(manufacturing_violations(board, rules))
    definitions = {r["id"]: r for r in selected}
    for item in violations:
        if "tier" not in item:
            _classify(item, definitions.get(item["rule_id"], {}))
    for item in violations:
        identity.annotate(item)
    result = {
        "net_table_status": identity.status,
        "net_name_conflicts": identity.conflicts,
        "net_canonicalize": bool(normalize),
        "units": "mm",
        "layers": layers,
        "copper": copper,
        "profile": f"{layers}layer",
        "profile_source": profile_source,
        "detected_copper_layer_count": detected_count,
        "edge": edge,
        "process": process,
        "violations": violations,
    }
    if heuristics:
        from .acute_angle import check_acute_angles

        # Keep optional screening separate from manufacturing violation counts.
        params = {**rules.get("acute_angle", {}), "severity": "warning"}
        result["heuristics"] = check_acute_angles(board, params)
        for item in result["heuristics"]:
            _classify(item, {})
    if profile_source != "user" and detected_count > 6:
        result["layer_notice"] = f"检测到{detected_count}层，超过6层，按6layer阈值检查；请按实际叠层人工复核"
    result.update(fpc_hint(board, process))
    result["violations"] = process_findings(
        source_board, result["violations"], rules, process, edge, post_processors=post_processors
    )
    return result
