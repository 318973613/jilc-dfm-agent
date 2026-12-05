"""Explicitly confirmed edge moves, with conservative electrical proof."""

import math
from copy import deepcopy
from itertools import combinations

from dfm_agent.rules.engine import _inside, _outline_rings, _pad_distance, _point_segment, _ring_segments

from .quantization import coordinate_mm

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
            result['track', i, j] = (t.net, t.layer, t.points[j])
    for i, v in enumerate(board.vias):
        result['via', i, 0] = (v.net, None, v.xy)
    for i, p in enumerate(board.pads):
        result['pad', i, 0] = (p.net, None if p.hole else p.layer, p.xy)
    return result


def linked(a, b):
    return (bool(a[0]) and a[0] == b[0] and (a[1] is None or b[1] is None or a[1] == b[1])
            and math.dist(a[2], b[2]) <= 1e-6)


def topology(board):
    return {(a, b) for (a, p), (b, q) in combinations(nodes(board).items(), 2) if linked(p, q) }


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
