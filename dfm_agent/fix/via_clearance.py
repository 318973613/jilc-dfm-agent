"""Conservative copper and outline proof for a via diameter increase (mm)."""

import math
from contextvars import ContextVar
from functools import lru_cache, wraps

from dfm_agent.models import point_polygon_distance
from dfm_agent.rules.engine import (
    _box_distance,
    _BoxIndex,
    _fill_geometry_cache,
    _layers_overlap,
    _outline_rings,
    _pad_distance,
    _point_boundary_distance,
    _point_segment,
    _prepared_copper,
    _PreparedCopper,
    _ring_segments,
    _same_net,
    _segment_box,
    _SegmentTree,
)

from .quantization import CLEARANCE_MARGIN_MM, written_mm

# Scoped to one synchronous plan/apply/write transaction. Supported repairs never
# mutate polygon/pour geometry; no cache survives to hide caller edits later.
_geometry_cache = ContextVar("via_clearance_geometry", default=None)


def clearance_transaction(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _geometry_cache.set({})
        fill_token = _fill_geometry_cache.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _fill_geometry_cache.reset(fill_token)
            _geometry_cache.reset(token)
    return wrapped


def _geometry(value):
    cache = _geometry_cache.get()
    if cache is not None and id(value) in cache:
        return cache[id(value)][1]
    prepared = _prepared_copper(value)
    result = prepared.rings, prepared.box, prepared.edges
    if cache is not None:
        cache[id(value)] = value, result
    return result


def _polygon_point_distance(value, point, limit=None):
    def evaluate():
        copper = _prepared_copper(value)
        if (limit is None or not math.isfinite(limit) or not 0 <= limit < 1e100
                or not copper.finite or len(copper.edges) < 32
                or any(not math.isfinite(v) or abs(v) >= 1e100 for v in point)):
            return copper.point_distance(point)
        if copper.inside(point):
            return 0.0
        if copper.index is None:
            copper.index = _BoxIndex(copper.boxes)
        # Omitted edges are strictly beyond the failure radius. Every distance
        # that can appear in a failure message still gets its exact minimum.
        return min((_point_segment(point, *copper.edges[i])
                    for i in copper.index.query((*point, *point), limit + 1e-8)), default=math.inf)

    cache = _geometry_cache.get()
    if cache is None:
        return evaluate()
    key = ('point', id(value), tuple(point), limit)
    if key not in cache:
        cache[key] = value, evaluate()
    return cache[key][1]


def _near_polygons(board, point, margin):
    """Retain source order and every unproven/exceptional polygon."""
    cache = _geometry_cache.get()
    polygons = board.copper_polygons
    if (cache is None or len(polygons) < 32 or not math.isfinite(margin) or not 0 <= margin < 1e100
            or any(not math.isfinite(v) or abs(v) >= 1e100 for v in point)):
        return enumerate(polygons)
    # Index only geometry already visited by the ordered proof. Preparing all
    # fills eagerly would do extra work before an early failure (and can be
    # much more expensive than that failure).
    known = [cache.get(id(p.rings)) for p in polygons]
    if not any(known):
        return enumerate(polygons)
    key = ('polygons', tuple((id(p.rings), id(entry)) for p, entry in zip(polygons, known, strict=True)))
    if key not in cache:
        boxes, invalid = [], []
        for i, entry in enumerate(known):
            rings, box, _ = entry[1] if entry is not None else ([], None, [])
            if not rings or box is None or any(not math.isfinite(v) or abs(v) >= 1e100 for v in box):
                invalid.append(i)
                box = None
            boxes.append(box)
        cache[key] = [p.rings for p in polygons], _BoxIndex(boxes), invalid
    _, index, invalid = cache[key]
    candidates = sorted(set(index.query((*point, *point), margin + 1e-9)).union(invalid))
    return ((i, polygons[i]) for i in candidates)


@lru_cache(maxsize=4)
def _track_index(snapshot):
    """Coordinate/width keys observe edits, including mutations within a transaction."""
    boxes = []
    for width, points in snapshot:
        if (not math.isfinite(width) or width < 0 or width >= 1e100
                or any(not math.isfinite(v) or abs(v) >= 1e100 for p in points for v in p)):
            return None
        radius = width / 2
        boxes.append((min(p[0] for p in points) - radius, min(p[1] for p in points) - radius,
                      max(p[0] for p in points) + radius, max(p[1] for p in points) + radius)
                     if len(points) >= 2 else None)
    return _BoxIndex(boxes)


def _near_tracks(board, point, margin):
    if not math.isfinite(margin) or not 0 <= margin < 1e100 or any(
            not math.isfinite(v) or abs(v) >= 1e100 for v in point):
        return enumerate(board.tracks)
    snapshot = tuple((t.width, tuple(map(tuple, t.points))) for t in board.tracks)
    index = _track_index(snapshot)
    if index is None:
        return enumerate(board.tracks)
    # Keep original source order so the first failure and its text are identical.
    return ((i, board.tracks[i]) for i in index.query((*point, *point), margin + 1e-8))


@lru_cache(maxsize=16)
def _outline_geometry(outline):
    rings = _outline_rings(outline)
    edges = _ring_segments(rings or outline)
    boxes = [_segment_box(a, b) for a, b in edges]
    return rings, edges, boxes, _SegmentTree(edges, boxes), _PreparedCopper(rings)


def via_resize_reason(board, index, diameter, selected, original_diameter=None):
    """Return the first failed proof, or None; never infer fill from a pour outline."""
    via = board.vias[index]
    radius = written_mm(diameter) / 2
    original_diameter = via.diameter if original_diameter is None else original_diameter
    thresholds = {r["kind"]: r["threshold_mm"] for r in selected}
    clearance = thresholds.get("clearance")
    if clearance is None:
        return "缺少铜间距规则，无法证明过孔扩径安全"

    def overlap(layer):
        return layer is None or (
            layer in (1, 2, 12, *range(15, 47)) and (via.layer is None or _layers_overlap(via.layer, layer))
        )

    def failure(distance, threshold, label):
        if distance < threshold + CLEARANCE_MARGIN_MM:
            comparison = (
                f"{distance:.6g} < {threshold:.6g} mm"
                if distance < threshold
                else f"{distance:.6g} mm 未留足推荐值 {threshold:.6g} mm 之外的余量"
            )
            return f"增大后与 {label} 间距 {comparison}（写回量化安全余量 {CLEARANCE_MARGIN_MM:g} mm）"
        return None

    for i, track in _near_tracks(board, via.xy, radius + clearance + CLEARANCE_MARGIN_MM):
        if not overlap(track.layer) or _same_net(via.net, track.net):
            continue
        distance = min(
            (_point_segment(via.xy, a, b) for a, b in zip(track.points, track.points[1:], strict=False)),
            default=float("inf"),
        )
        reason = failure(distance - radius - track.width / 2, clearance, f"net {track.net or '未知'} 走线 track:{i}")
        if reason:
            return reason
    unproven = []
    for i, pad in enumerate(board.pads):
        if not overlap(pad.layer) or _same_net(via.net, pad.net):
            continue
        if pad.polygon:
            distance = point_polygon_distance(via.xy, pad.polygon)
        elif pad.shape in ("POLY", "POLYGON") or not pad.width or not pad.height:
            unproven.append(f"net {pad.net or '未知'} 焊盘 pad:{i} 尺寸缺失，无法证明扩径间距")
            continue
        else:
            # Unsupported shapes use an enclosing circle, including corners.
            distance = (
                _pad_distance(via.xy, pad)
                if pad.shape in ("RECT", "RECTANGLE", "ROUND", "OVAL", "OBLONG")
                else math.dist(via.xy, pad.xy) - math.hypot(pad.width, pad.height) / 2
            )
        reason = failure(distance - radius, clearance, f"net {pad.net or '未知'} 焊盘 pad:{i}")
        if reason:
            return reason
    for i, other in enumerate(board.vias):
        if i == index or not overlap(other.layer) or _same_net(via.net, other.net):
            continue
        reason = failure(
            math.dist(via.xy, other.xy) - radius - other.diameter / 2,
            clearance,
            f"net {other.net or '未知'} 过孔 via:{i}",
        )
        if reason:
            return reason

    def polygon_reason(value, label):
        rings, box, _ = _geometry(value)
        if not rings:
            return f"{label} 填充几何缺失，无法证明扩径间距"
        # Distance to the enclosing box is a lower bound, including holes.
        # Strict extra slack keeps floating point boundary cases on the exact path.
        if box is not None and _box_distance((*via.xy, *via.xy), box) > radius + clearance + CLEARANCE_MARGIN_MM + 1e-9:
            return None
        distance = _polygon_point_distance(value, via.xy, radius + clearance + CLEARANCE_MARGIN_MM)
        return failure(distance - radius, clearance, label)

    for i, poly in _near_polygons(board, via.xy, radius + clearance + CLEARANCE_MARGIN_MM):
        if overlap(poly.layer) and not _same_net(via.net, poly.net):
            reason = polygon_reason(poly.rings, f"net {poly.net or '未知'} 铺铜 polygon:{i}")
            if reason:
                return reason
    for i, pour in enumerate(board.pours):
        if not overlap(pour.get("layer")) or _same_net(via.net, pour.get("net")):
            continue
        label = f"net {pour.get('net') or '未知'} 铺铜 pour:{i}"
        fills = pour.get("fill_points")
        if not fills:
            return f"{label} 缺少填充缓存，无法证明扩径间距"
        for fill in fills:
            reason = polygon_reason(fill, label)
            if reason:
                return reason
    # Immutable snapshots observe standalone callers editing outline points.
    rings, edges, boxes, tree, prepared = _outline_geometry(
        tuple(tuple(map(tuple, path)) for path in board.board_outline))
    if edges:
        distance = _point_boundary_distance(via.xy, edges, boxes, tree)
        distance = distance if not rings or prepared.inside(via.xy) else -distance
        for rule in selected:
            if rule["kind"] not in ("via_edge", "edge_clearance"):
                continue
            threshold = rule["threshold_mm"]
            limit = rule.get("limit_mm")

            def tier(gap, threshold=threshold, limit=limit):
                if gap >= threshold - 1e-6:
                    return 0
                return 2 if limit is not None and gap < limit - 1e-6 else 1

            # Preserve an existing edge finding only when no new tier is added.
            # In particular, warning -> error must be rejected too.
            if tier(distance - radius) > tier(distance - original_diameter / 2):
                return failure(distance - radius, threshold, "板边")
    return unproven[0] if unproven else None


def verify_written_vias(board, before, actions, rules, layers, copper, profile, edge, process):
    """Reprove clearance using reparsed sizes before a writer publishes a copy."""
    from dfm_agent.rules.engine import load_rules, resolve_profile

    actions = [a for a in actions if a["action"] == "increase_via_diameter"]
    if not actions:
        return
    profile = resolve_profile(board, profile, layers)[0]
    _, selected = load_rules(rules, layers, copper, profile, edge, process)
    for action in actions:
        index = int(action["target"].split(":")[1])
        reason = via_resize_reason(board, index, board.vias[index].diameter, selected, before.vias[index].diameter)
        if reason:
            raise ValueError(f"写回复检过孔间距未通过：{action['target']}；{reason}")
