"""Explicitly confirmed edge moves, with conservative electrical proof."""

import math
from copy import deepcopy
from itertools import combinations

from dfm_agent.rules.engine import (
    _inside,
    _layers_overlap,
    _outline_rings,
    _pad_distance,
    _point_segment,
    _ring_segments,
    _segment_distance,
    _segment_polygon_distance,
)
from dfm_agent.rules.manufacturing import _pad_core

from .quantization import CLEARANCE_MARGIN_MM, coordinate_mm

CLEARANCE_MOVE_RULES = {"min_clearance", "pad_track_clearance"}
EDGE_RULES = {'copper_to_board_edge', 'drill_to_board_edge'}


def edge_margin(obj, kind, thresholds):
    """Required centre-to-edge distance, shared by advice and the strict gate."""
    copper = thresholds.get('copper_to_board_edge', 0)
    if kind == 'track':
        return obj.width / 2 + copper
    return max(obj.diameter / 2 + max(copper, thresholds.get('via_board_edge', 0)),
               obj.hole / 2 + max(copper, thresholds.get('drill_to_board_edge', 0)))


def selection(value):
    if value is None or value is False:
        return set()
    if value is True or value == '':
        return None
    targets = set(value.split(',')) if isinstance(value, str) else set(value)
    for target in targets:
        kind, index = target.split(':')
        if kind not in {'track', 'via'} or not index.isdecimal():
            raise ValueError('--accept-moves 仅支持 track:N,via:N（从 0 开始）')
    return targets


def nodes(board):
    result = {}
    for i, t in enumerate(board.tracks):
        for j in {0, len(t.points) - 1} if t.points else ():
            result['track', i, 0 if j == 0 else 1] = (t.net, t.layer, t.points[j])
    for i, v in enumerate(board.vias):
        result['via', i, 0] = (v.net, None, v.xy)
    for i, p in enumerate(board.pads):
        result['pad', i, 0] = (p.net, None if p.hole else p.layer, p.xy)
    return result


def linked(a, b):
    return (bool(a[0]) and a[0] == b[0] and (a[1] is None or b[1] is None or a[1] == b[1])
            and math.dist(a[2], b[2]) <= 1e-6)


def topology(board):
    items = list(nodes(board).items())
    # Keep the legacy predicate for coordinates unsafe to index. The bound also
    # leaves ample floating-point precision for adjacent-cell lookup.
    if any(not math.isfinite(v) or abs(v) > 1e9 for _, p in items for v in p[2]):
        return {(a, b) for (a, p), (b, q) in combinations(items, 2) if linked(p, q)}

    buckets = {}
    result = set()
    for b, q in items:
        net = q[0]
        if not net:
            continue
        x, y = (math.floor(v / 2e-6) for v in q[2])
        # A cell is twice the link radius; every possible link is in this cell
        # or a neighbour. Leave layer handling (including None) to linked.
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for a, p in buckets.get((net, x + dx, y + dy), ()):
                    if linked(p, q):
                        result.add((a, b))
        # Earlier nodes are always first, matching combinations' pair direction.
        buckets.setdefault((net, x, y), []).append((b, q))
    return result


def moved_board(board, updates):
    candidate = deepcopy(board)
    for target, points in updates.items():
        kind, index = target.split(':')
        obj = getattr(candidate, 'tracks' if kind == 'track' else 'vias')[int(index)]
        if kind == 'track':
            obj.points = [tuple(p) for p in points]
        else:
            obj.xy = tuple(points[0])
    return candidate


def _indexed(objects, raw):
    if not raw.isdecimal() or int(raw) >= len(objects):
        raise ValueError("间距参考对象不存在")
    return objects[int(raw)]


def _convex_ring(ring):
    points = list(ring)
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(set(points)) < 3:
        return False
    if not all(math.isfinite(v) for p in points for v in p):
        return False
    crosses = [
        (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        for a, b in zip(points, points[1:] + points[:1], strict=True) for p in points
    ]
    return any(abs(v) > 1e-12 for v in crosses) and (
        all(v >= -1e-12 for v in crosses) or all(v <= 1e-12 for v in crosses)
    )


def _clearance_pair(board, violation):
    """Return the movable track index and fixed copper descriptor for a pair."""
    parts = violation["object"].split("/")
    if len(parts) != 2:
        raise ValueError("间距对象不是可证明的两对象组合")
    tracks = [part for part in parts if part.startswith("track:")]
    if len(tracks) == 2 and parts[0].startswith("track:") and parts[1].startswith("track:"):
        target = parts[0]
    elif len(tracks) == 1:
        target = tracks[0]
    else:
        raise ValueError("仅支持走线段与一个固定异网铜对象的间距建议")
    index = int(target.split(":")[1])
    if index < 0 or index >= len(board.tracks):
        raise ValueError("间距走线目标不存在")
    reference = parts[1] if parts[0] == target else parts[0]
    kind, raw = reference.split(":", 1)
    if kind == "track":
        obj = _indexed(board.tracks, raw)
        if int(raw) == index:
            raise ValueError("间距对象不能是同一走线")
    elif kind == "pad":
        obj = _indexed(board.pads, raw)
    elif kind == "via":
        obj = _indexed(board.vias, raw)
    else:
        matches = [
            (i, poly) for i, poly in enumerate(board.copper_polygons)
            if reference in {f"{poly.kind}:{poly.source_id}", f"{poly.kind}:{i}"}
        ]
        if len(matches) != 1:
            raise ValueError("铜多边形对象无法唯一定位")
        _i, obj = matches[0]
    if kind == "track" and len(obj.points) != 2:
        raise ValueError("固定参考走线为折线，无法证明最短垂直平移")
    if kind not in {"track", "pad", "via"} and (
        len(obj.rings) != 1 or not _convex_ring(obj.rings[0])
    ):
        raise ValueError("固定铜轮廓非单个凸多边形，无法证明最短垂直平移")
    if kind == "pad" and obj.polygon and not _convex_ring(obj.polygon):
        raise ValueError("焊盘轮廓非凸多边形，无法证明最短垂直平移")
    track = board.tracks[index]
    if len(track.points) != 2 or math.dist(*track.points) <= 1e-12:
        raise ValueError("仅支持非零长度的两端点直线段；折线请人工处理")
    if not track.net or not getattr(obj, "net", None) or track.net == obj.net:
        raise ValueError("缺少不同网络，无法证明目标为异网铜间距")
    if kind == "track" and not _layers_overlap(track.layer, obj.layer):
        raise ValueError("走线层不重叠，不适用该间距模型")
    if kind == "pad" and not (obj.layer == track.layer or obj.layer == 12):
        raise ValueError("焊盘层与走线层不重叠")
    if kind == "via" and obj.layer is not None and not _layers_overlap(track.layer, obj.layer):
        raise ValueError("过孔层与走线层不重叠")
    if kind not in {"track", "pad", "via"} and not _layers_overlap(track.layer, obj.layer):
        raise ValueError("铜多边形层与走线层不重叠")
    return index, reference, obj


def _track_reference_gap(track, reference, obj):
    if len(track.points) != 2:
        return min(_track_reference_gap(type(track)(track.width, track.layer, track.net, [a, b]), reference, obj)
                   for a, b in zip(track.points, track.points[1:], strict=False))
    a, b = track.points
    kind = reference.split(":", 1)[0]
    if kind == "track":
        return min(
            (_segment_distance(a, b, c, d) for c, d in zip(obj.points, obj.points[1:], strict=False)),
            default=float("inf"),
        ) - (track.width + obj.width) / 2
    if kind == "via":
        return min(_point_segment(obj.xy, a, b) for a, b in zip(track.points, track.points[1:], strict=False)) \
            - (track.width + obj.diameter) / 2
    if kind == "pad":
        core = _pad_core(obj)
        if core is None:
            raise ValueError("焊盘形状缺少可靠铜轮廓，无法证明最小间距")
        points, radius = core
        if len(points) > 2:
            distance = _segment_polygon_distance(a, b, [points])
        else:
            distance = min(_segment_distance(a, b, p, q) for p, q in zip(points, points[1:], strict=False))
        return distance - radius - track.width / 2
    rings = [list(ring) for ring in obj.rings]
    if not rings:
        raise ValueError("铜多边形没有可用轮廓")
    return min(_segment_polygon_distance(a, b, rings) for a, b in zip(track.points, track.points[1:], strict=False)) \
        - track.width / 2


def clearance_move_reason(board, candidate, suggestion, selected):
    """Independently enforce the advised pair's clearance plus writeback margin."""
    if suggestion.get("rule_id") not in CLEARANCE_MOVE_RULES:
        return None
    try:
        index, reference, _ = _clearance_pair(board, {"object": suggestion["object"]})
        after = candidate.tracks[index]
        chain_indices = suggestion.get("move", {}).get("chain_indices") or suggestion.get("jog_indices")
        if chain_indices is not None:
            reason = jog_chain_reason(board, candidate, chain_indices)
        elif len(after.points) != 2:
            reason = jog_reason(board, candidate, index)
        else:
            reason = None
        if reason:
            return reason
        if chain_indices is not None or len(after.points) != 2:
            reason = jog_copper_reason(candidate, index, selected, chain_indices)
            if reason:
                return reason
        required_rule = next((r for r in selected if r["id"] == suggestion["rule_id"]), None)
        if required_rule is None:
            return "间距闸门：当前规则配置缺少目标阈值"
        # Resolve the fixed copper from the current candidate, while retaining
        # the original straight target for pair validation.
        from copy import copy

        references = copy(candidate)
        references.tracks = list(candidate.tracks)
        references.tracks[index] = board.tracks[index]
        _i, _reference, obj = _clearance_pair(references, {"object": suggestion["object"]})
        chain_indices = suggestion.get("move", {}).get("chain_indices") or suggestion.get("jog_indices")
        gap = (min(_track_reference_gap(candidate.tracks[ti], reference, obj) for ti in chain_indices)
               if chain_indices is not None else _track_reference_gap(after, reference, obj))
        if not math.isfinite(gap) or gap < required_rule["threshold_mm"] + CLEARANCE_MARGIN_MM - 1e-9:
            return "间距闸门：目标铜间距未达到推荐阈值及 0.001 mm 量化余量"
        return None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        return f"间距闸门：{exc}"


def clearance_anchor_reason(board, index):
    """Return a reason when either endpoint is electrically attached to fixed copper."""
    track = board.tracks[index]
    if len(track.points) != 2:
        return "连通性闸门：仅支持两端点直线段"
    for endpoint in track.points:
        for pad in board.pads:
            if (track.net and track.net == pad.net and (pad.layer == track.layer or pad.layer == 12)
                    and _pad_distance(endpoint, pad) <= track.width / 2 + 1e-6):
                return "连通性闸门：端点连接固定焊盘，不能平移该段"
        for via in board.vias:
            if (track.net and track.net == via.net and (via.layer is None or _layers_overlap(track.layer, via.layer))
                    and math.dist(endpoint, via.xy) <= (track.width + via.diameter) / 2 + 1e-6):
                return "连通性闸门：端点连接固定过孔，不能平移该段"
        for ti, other in enumerate(board.tracks):
            if ti == index or not track.net or track.net != other.net or not _layers_overlap(track.layer, other.layer):
                continue
            if any(_point_segment(endpoint, a, b) <= (track.width + other.width) / 2 + 1e-6
                   for a, b in zip(other.points, other.points[1:], strict=False)):
                return "连通性闸门：端点连接其他同网走线，无法单独平移该段"
        for poly in board.copper_polygons:
            if (track.net and track.net == poly.net and _layers_overlap(track.layer, poly.layer)
                    and poly.rings and min(_segment_polygon_distance(endpoint, endpoint, [ring])
                                           for ring in poly.rings) <= track.width / 2 + 1e-6):
                return "连通性闸门：端点连接固定同网铜多边形，无法平移该段"
    # Endpoint coincidence alone cannot prove contacts through segment interiors.
    references = [
        (f"track:{i}", obj) for i, obj in enumerate(board.tracks) if i != index
        and _layers_overlap(track.layer, obj.layer)
    ] + [
        (f"pad:{i}", obj) for i, obj in enumerate(board.pads) if obj.layer in (track.layer, 12)
    ] + [
        (f"via:{i}", obj) for i, obj in enumerate(board.vias)
        if obj.layer is None or _layers_overlap(track.layer, obj.layer)
    ] + [
        (f"{obj.kind}:{i}", obj) for i, obj in enumerate(board.copper_polygons)
        if _layers_overlap(track.layer, obj.layer)
    ]
    for reference, obj in references:
        if not track.net or track.net != obj.net:
            continue
        try:
            gap = _track_reference_gap(track, reference, obj)
        except ValueError:
            return "连通性闸门：固定同网铜轮廓未知，无法证明独立平移"
        if not math.isfinite(gap) or gap <= 1e-6:
            return "连通性闸门：线段内部连接固定同网铜对象，无法独立平移"
    return None


def _propose_clearance_track(board, suggestion, target, index, delta):
    """Move one unanchored straight segment; never translate pads or vias."""
    if suggestion.get("move", {}).get("mode") != "clearance_track":
        raise ValueError("间距闸门：建议缺少受限走线位移标记")
    reason = clearance_anchor_reason(board, index)
    if reason:
        raise ValueError(reason)
    track = board.tracks[index]
    if any(not math.isfinite(v) for v in delta):
        raise ValueError("间距闸门：位移向量无效")
    points = [tuple(coordinate_mm(p[i] + delta[i]) for i in range(2)) for p in track.points]
    candidate = moved_board(board, {target: points})
    if topology(board) != topology(candidate):
        raise ValueError("连通性闸门：位移改变端点拓扑")
    reason = clearance_anchor_reason(candidate, index)
    if reason:
        raise ValueError("连通性闸门：移动后连接固定同网铜对象")
    return candidate, {target: points}


def propose(board, suggestion):
    target = suggestion['move']['target']
    kind, raw = target.split(':')
    index = int(raw)
    if kind not in {'track', 'via'} or index < 0:
        raise ValueError('仅支持走线或过孔位移')
    obj = getattr(board, 'tracks' if kind == 'track' else 'vias')[index]
    points = obj.points if kind == 'track' else [obj.xy]
    if points != [tuple(p) for p in suggestion['move']['from_mm']]:
        raise ValueError('建议生成后坐标已变化，需重新计算建议')
    delta = suggestion['move']['delta_mm']
    if len(delta) != 2 or not all(math.isfinite(v) for v in delta):
        raise ValueError('位移向量无效')
    if suggestion.get("rule_id") in CLEARANCE_MOVE_RULES:
        if kind != "track":
            raise ValueError("间距闸门：焊盘和过孔固定，不允许移动")
        index, pair_reference, _ = _clearance_pair(board, {"object": suggestion["object"]})
        if target != f"track:{index}" or suggestion["move"].get("reference_object") != pair_reference:
            raise ValueError("间距闸门：移动目标与原始违规对象不一致")
        if suggestion["move"].get("mode") == "clearance_jog":
            chain_updates = suggestion["move"].get("chain_target_mm")
            if chain_updates:
                updates = {}
                chain_indices = suggestion["move"].get("chain_indices", [])
                if target not in chain_updates or any(
                    name not in {f"track:{i}" for i in chain_indices} for name in chain_updates
                ):
                    raise ValueError("jog 闸门：链路目标与拆段对象不一致")
                chain_from = suggestion["move"].get("chain_from_mm", {})
                for changed_target, destinations in chain_updates.items():
                    changed_kind, raw_index = changed_target.split(":")
                    changed_index = int(raw_index)
                    if changed_kind != "track" or changed_index < 0 or changed_index >= len(board.tracks):
                        raise ValueError("jog 闸门：链路目标无效")
                    source_points = [tuple(p) for p in board.tracks[changed_index].points]
                    if source_points != [tuple(p) for p in chain_from[changed_target]]:
                        raise ValueError("建议生成后链路坐标已变化，需重新计算建议")
                    if len(destinations) < 2:
                        raise ValueError("jog 闸门：链路拆段坐标不足")
                    points = [tuple(coordinate_mm(v) for v in p) for p in destinations]
                    # Fixed endpoints must retain the exact parsed coordinates.
                    # Internal shared vertices are quantized together instead.
                    for endpoint in (0, -1):
                        if tuple(destinations[endpoint]) == source_points[endpoint]:
                            points[endpoint] = source_points[endpoint]
                    updates[changed_target] = points
                candidate = moved_board(board, updates)
                reason = jog_chain_reason(board, candidate, suggestion["move"].get("chain_indices", []))
                if reason:
                    raise ValueError(reason)
                return candidate, updates
            points = suggestion["move"]["target_mm"]
            if tuple(points[0]) != tuple(obj.points[0]) or tuple(points[-1]) != tuple(obj.points[-1]):
                raise ValueError("jog 闸门：端点坐标改变")
            points = [tuple(coordinate_mm(v) for v in p) for p in points]
            points[0], points[-1] = obj.points[0], obj.points[-1]
            candidate = moved_board(board, {target: points})
            reason = jog_reason(board, candidate, index)
            if reason:
                raise ValueError(reason)
            return candidate, {target: points}
        if abs(delta[0]) > 1e-12 or abs(delta[1]) <= 1e-12:
            raise ValueError("间距闸门：只允许非零垂直平移")
        return _propose_clearance_track(board, suggestion, target, index, delta)
    ns = nodes(board)
    moving = {key for key in ns if key[:2] == (kind, index)}
    while True:
        expanded = moving | {b for a in moving for b in ns if linked(ns[a], ns[b])}
        if expanded == moving:
            break
        moving = expanded
    if any(key[0] == 'pad' for key in moving):
        raise ValueError('连通性闸门：端点连接固定焊盘，不能安全移动')
    # Contacts with pad copper or segment interiors cannot be proved by endpoint
    # coincidence. Refuse them instead of silently breaking those connections.
    for key in moving:
        net, layer, point = ns[key]
        for pad in board.pads:
            if net and pad.net == net and (pad.hole or layer is None or pad.layer == layer):
                if _pad_distance(point, pad) <= 1e-6:
                    raise ValueError('连通性闸门：与固定焊盘铜连接')
        for ti, track in enumerate(board.tracks):
            if key[:2] == ('track', ti) or not net or track.net != net:
                continue
            if layer is not None and track.layer != layer:
                continue
            if any(_point_segment(point, a, b) <= 1e-6
                   for a, b in zip(track.points, track.points[1:], strict=False)):
                if not any(linked(ns[key], ns[k]) for k in ns if k[:2] == ('track', ti)):
                    raise ValueError('连通性闸门：连接走线内部，无法证明端点拓扑')
    updates = {}
    for k, i, j in moving:
        name = f'{k}:{i}'
        source = board.tracks[i].points if k == 'track' else [board.vias[i].xy]
        updates.setdefault(name, [tuple(p) for p in source])
        updates[name][j] = tuple(coordinate_mm(source[j][axis] + delta[axis]) for axis in range(2))
    if kind == 'track':
        updates[target] = [tuple(coordinate_mm(p[a] + delta[a]) for a in range(2)) for p in points]
    candidate = moved_board(board, updates)
    if topology(board) != topology(candidate):
        raise ValueError('连通性闸门：移动后同网连接拓扑改变')
    return candidate, updates


def edge_reason(board, updates, selected):
    rings = _outline_rings(board.board_outline)
    if len(rings) != 1:
        return '板框闸门：缺少单一闭合板框'
    ring = rings[0]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
    if abs(area) < 1e-12:
        return '板框闸门：板框面积为零'
    sign = 1 if area > 0 else -1
    if any(sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) < -1e-8
           for a, b in _ring_segments(rings) for p in ring):
        return '板框闸门：凹板框无法证明完整线段安全'
    thresholds = {r['id']: r['threshold_mm'] for r in selected}
    for target, points in updates.items():
        kind, raw = target.split(':')
        obj = getattr(board, 'tracks' if kind == 'track' else 'vias')[int(raw)]
        margin = edge_margin(obj, kind, thresholds)
        for p in points:
            if not _inside(p, rings) or min(_point_segment(p, a, b) for a, b in _ring_segments(rings)) < margin - 1e-9:
                return f'板框闸门：{target} 出板框或到板边未满足阈值'
    return None


def _jog_geometry_reason(old_points, new_points):
    if len(old_points) != 2 or len(new_points) != 6:
        return "jog 闸门：必须为两端固定的五段折线"
    if new_points[0] != old_points[0] or new_points[-1] != old_points[-1]:
        return "jog 闸门：端点坐标改变"
    if any(not math.isfinite(v) for p in new_points for v in p):
        return "jog 闸门：非有限坐标"
    length = math.dist(*old_points)
    if length <= 1e-12:
        return "jog 闸门：原始走线长度为零"
    ux, uy = ((old_points[1][i] - old_points[0][i]) / length for i in range(2))
    local = [((p[0]-old_points[0][0])*ux + (p[1]-old_points[0][1])*uy,
              -(p[0]-old_points[0][0])*uy + (p[1]-old_points[0][1])*ux) for p in new_points]
    if any(b[0] - a[0] <= 1e-9 for a, b in zip(local, local[1:], strict=False)):
        return "jog 闸门：折线倒退或退化"
    tol = 1e-8
    if (abs(local[1][1]) > tol or abs(local[4][1]) > tol
            or abs(local[2][1] - local[3][1]) > tol or abs(local[2][1]) <= tol
            or any(abs((local[b][0]-local[a][0]) - abs(local[b][1]-local[a][1])) > tol
                   for a, b in ((1, 2), (3, 4)))):
        return "jog 闸门：过渡段不是 45° 斜接"
    return None


def jog_reason(before, after, index):
    """Validate fixed endpoints, 45 degree ramps and every same-net contact."""
    old, new = before.tracks[index], after.tracks[index]
    if (old.width, old.layer, old.net) != (new.width, new.layer, new.net):
        return "jog 闸门：线宽、层或网络变化"
    reason = _jog_geometry_reason(old.points, new.points)
    if reason:
        return reason
    refs = [(f"track:{i}", o) for i, o in enumerate(before.tracks) if i != index
            and _layers_overlap(old.layer, o.layer)]
    refs += [(f"pad:{i}", o) for i, o in enumerate(before.pads) if o.layer in (old.layer, 12)]
    refs += [(f"via:{i}", o) for i, o in enumerate(before.vias)
             if o.layer is None or _layers_overlap(old.layer, o.layer)]
    refs += [(f"{o.kind}:{i}", o) for i, o in enumerate(before.copper_polygons)
             if _layers_overlap(old.layer, o.layer)]
    for ref, obj in refs:
        if not old.net or old.net != obj.net:
            continue
        try:
            if (_track_reference_gap(old, ref, obj) <= 1e-6) != (_track_reference_gap(new, ref, obj) <= 1e-6):
                return "连通性闸门：jog 改变同网铜接触"
            # Preserve interior branches: all changed copper must be disjoint
            # from same-net objects. Endpoint stubs remain exactly in place.
            middle = type(old)(old.width, old.layer, old.net, new.points[1:5])
            removed = type(old)(old.width, old.layer, old.net, [new.points[1], new.points[4]])
            if min(_track_reference_gap(middle, ref, obj), _track_reference_gap(removed, ref, obj)) <= 1e-6:
                return "连通性闸门：折线区间连接固定同网铜，需人工重布线"
        except ValueError:
            return "连通性闸门：同网铜轮廓未知"
    if topology(before) != topology(after):
        return "连通性闸门：jog 改变端点拓扑"
    return None


def _collapse_collinear(points):
    result = []
    for point in points:
        if result and math.dist(result[-1], point) <= 1e-9:
            continue
        while len(result) >= 2:
            a, b = result[-2:]
            ab = (b[0] - a[0], b[1] - a[1])
            bp = (point[0] - b[0], point[1] - b[1])
            if abs(ab[0] * bp[1] - ab[1] * bp[0]) <= 1e-8 and ab[0] * bp[0] + ab[1] * bp[1] >= 0:
                result.pop()
            else:
                break
        result.append(point)
    return result


def jog_chain_reason(before, after, indices):
    """Validate one collinear logical chain after its native LINEs are edited."""
    indices = list(indices or [])
    if len(indices) < 2 or len(set(indices)) != len(indices):
        return "jog 闸门：同网链路身份无效"
    if any(type(i) is not int or i < 0 or i >= len(before.tracks)
           or i >= len(after.tracks) for i in indices):
        return "jog 闸门：同网链路身份无效"
    tracks = [before.tracks[i] for i in indices]
    target = tracks[0]
    if any(len(t.points) != 2 or math.dist(*t.points) <= 1e-12
           or (t.width, t.layer, t.net) != (target.width, target.layer, target.net)
           for t in tracks) or not target.net:
        return "jog 闸门：链路仅支持同网同层同宽非零直线"
    if any((before.tracks[i].width, before.tracks[i].layer, before.tracks[i].net)
           != (after.tracks[i].width, after.tracks[i].layer, after.tracks[i].net) for i in indices):
        return "jog 闸门：线宽、层或网络变化"
    a, b = target.points
    length = math.dist(a, b)
    ux, uy = ((b[k] - a[k]) / length for k in range(2))
    ordered = sorted(indices, key=lambda i: min((p[0] - a[0]) * ux + (p[1] - a[1]) * uy
                                                 for p in before.tracks[i].points))
    old_route, new_route = [], []
    for i in ordered:
        old_points = before.tracks[i].points
        new_points = after.tracks[i].points
        if len(old_points) != 2 or len(new_points) < 2:
            return "jog 闸门：链路仅支持直线 LINE 拆段"
        if (old_points[1][0] - old_points[0][0]) * ux + (old_points[1][1] - old_points[0][1]) * uy < 0:
            old_points = list(reversed(old_points))
            new_points = list(reversed(new_points))
        if old_route and (math.dist(old_route[-1], old_points[0]) > 1e-6
                          or math.dist(new_route[-1], new_points[0]) > 1e-6):
            return "连通性闸门：链内部共享顶点不再重合"
        if any((q[0]-p[0])*ux + (q[1]-p[1])*uy <= 1e-9
               for p, q in zip(new_points, new_points[1:], strict=False)):
            return "jog 闸门：折线倒退或退化"
        old_route.extend(old_points if not old_route else old_points[1:])
        new_route.extend(new_points if not new_route else new_points[1:])
    old_route = _collapse_collinear(old_route)
    new_route = _collapse_collinear(new_route)
    if len(old_route) != 2:
        return "jog 闸门：同网链路并非单一直线"
    reason = _jog_geometry_reason(old_route, new_route)
    if reason:
        return reason
    chain_set = set(indices)
    old_obj = type(target)(target.width, target.layer, target.net, old_route)
    new_obj = type(target)(target.width, target.layer, target.net, new_route)
    refs = [(f"track:{i}", o) for i, o in enumerate(before.tracks) if i not in chain_set
            and _layers_overlap(target.layer, o.layer)]
    refs += [(f"pad:{i}", o) for i, o in enumerate(before.pads) if o.layer in (target.layer, 12)]
    refs += [(f"via:{i}", o) for i, o in enumerate(before.vias)
             if o.layer is None or _layers_overlap(target.layer, o.layer)]
    refs += [(f"{o.kind}:{i}", o) for i, o in enumerate(before.copper_polygons)
             if _layers_overlap(target.layer, o.layer)]
    for ref, obj in refs:
        if not target.net or target.net != obj.net:
            continue
        try:
            if (_track_reference_gap(old_obj, ref, obj) <= 1e-6) != (_track_reference_gap(new_obj, ref, obj) <= 1e-6):
                return "连通性闸门：jog 改变同网铜接触"
            middle = type(target)(target.width, target.layer, target.net, new_route[1:5])
            removed = type(target)(target.width, target.layer, target.net, [new_route[1], new_route[4]])
            if min(_track_reference_gap(middle, ref, obj), _track_reference_gap(removed, ref, obj)) <= 1e-6:
                return "连通性闸门：折线区间连接固定同网铜，需人工重布线"
        except ValueError:
            return "连通性闸门：同网铜轮廓未知"
    if topology(before) != topology(after):
        return "连通性闸门：jog 改变端点拓扑"
    return None


def jog_copper_reason(board, index, selected, indices=None):
    """No part of the new route may violate any foreign copper clearance."""
    indices = list(indices or [index])
    tracks = [board.tracks[i] for i in indices]
    track = board.tracks[index]
    thresholds = {r['id']: r['threshold_mm'] for r in selected}
    refs = [(f'track:{i}', o, 'min_clearance') for i, o in enumerate(board.tracks)
            if i != index and _layers_overlap(track.layer, o.layer)]
    refs += [(f'via:{i}', o, 'min_clearance') for i, o in enumerate(board.vias)
             if o.layer is None or _layers_overlap(track.layer, o.layer)]
    refs += [(f'pad:{i}', o, 'pad_track_clearance') for i, o in enumerate(board.pads)
             if o.layer in (track.layer, 12)]
    refs += [(f'{o.kind}:{i}', o, 'min_clearance') for i, o in enumerate(board.copper_polygons)
             if _layers_overlap(track.layer, o.layer)]
    for ref, obj, rule in refs:
        if obj.net == track.net or rule not in thresholds:
            continue
        try:
            gap = min(_track_reference_gap(candidate, ref, obj) for candidate in tracks)
            if not math.isfinite(gap) or gap < thresholds[rule] - 1e-9:
                return f'jog 闸门：插入后仍与 {ref} 存在 {rule} 冲突'
        except ValueError:
            return f'jog 闸门：无法证明 {ref} 的铜间距'
    return None
