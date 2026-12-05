"""Conservative shortest translations for estimated silk geometry."""

import math

from dfm_agent.rules.engine import _outline_rings
from dfm_agent.rules.manufacturing import text_box


def _geometry(board, target):
    kind, raw_index = target.split(":", 1)
    index = int(raw_index)
    if kind == "text":
        obj = board.texts[index]
        if obj.layer not in (3, 4):
            raise ValueError("目标不是顶层或底层丝印文字")
        box = text_box(obj)
        if box is None:
            raise ValueError("缺少可用文字尺寸，无法估算丝印包围盒")
        x0, y0, x1, y1 = box
        return [obj], [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 0.0
    if kind == "track":
        obj = board.tracks[index]
        if obj.layer not in (3, 4) or len(obj.points) < 2:
            raise ValueError("目标不是可平移的丝印 LINE 线段")
        return [obj], obj.points, obj.width / 2
    raise ValueError("目标不是可平移的丝印对象")


def _constraints(board, target, margin):
    rings = _outline_rings(board.board_outline)
    if len(rings) != 1:
        raise ValueError("板框缺失或包含多轮廓/挖孔，无法证明安全平移")
    ring = rings[0]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
    if abs(area) < 1e-12:
        raise ValueError("板框面积为零")
    _objects, points, radius = _geometry(board, target)
    required = margin + radius
    result = []
    sign = 1 if area > 0 else -1
    for a, b in zip(ring, ring[1:], strict=False):
        length = math.dist(a, b)
        if length < 1e-12:
            continue
        nx, ny = sign * (a[1] - b[1]) / length, sign * (b[0] - a[0]) / length
        if any(nx * (p[0] - a[0]) + ny * (p[1] - a[1]) < -1e-8 for p in ring):
            raise ValueError("凹板框暂不支持可靠的最短平移")
        bound = max(required + 1e-6 - nx * (p[0] - a[0]) - ny * (p[1] - a[1]) for p in points)
        result.append((nx, ny, bound))
    if len(result) < 3:
        raise ValueError("板框几何不足，无法证明安全平移")
    return result


def needs_silk_move(board, target):
    """Whether the target geometry crosses the board outline, ignoring silk margin."""
    constraints = _constraints(board, target, 0.0)
    return any(bound > 1e-6 for _nx, _ny, bound in constraints)


def silk_translation(board, target, margin):
    """Return the minimum Euclidean delta that puts all geometry inside margin."""
    constraints = _constraints(board, target, margin)
    candidates = [(0.0, 0.0)]
    for nx, ny, bound in constraints:
        candidates.append((nx * bound, ny * bound))
    for i, (nx, ny, bound) in enumerate(constraints):
        for mx, my, other in constraints[:i]:
            det = nx * my - ny * mx
            if abs(det) > 1e-12:
                candidates.append(((bound * my - ny * other) / det, (nx * other - bound * mx) / det))
    feasible = [
        (dx, dy)
        for dx, dy in candidates
        if all(nx * dx + ny * dy >= bound - 1e-10 for nx, ny, bound in constraints)
    ]
    if not feasible:
        raise ValueError("对象尺寸与板框边距约束无可行平移")
    dx, dy = min(feasible, key=lambda delta: math.hypot(*delta))
    return [round(dx, 6), round(dy, 6)]


def silk_move_is_valid(board, target, margin):
    try:
        constraints = _constraints(board, target, margin)
    except (IndexError, ValueError, TypeError):
        return False
    return all(bound <= 1e-7 for _nx, _ny, bound in constraints)


def apply_translation(board, target, delta):
    kind, raw_index = target.split(":", 1)
    index = int(raw_index)
    dx, dy = delta
    if not all(math.isfinite(v) for v in (dx, dy)):
        raise ValueError("平移向量不是有限数值")
    if kind == "text":
        obj = board.texts[index]
        obj.xy = (obj.xy[0] + dx, obj.xy[1] + dy)
    elif kind == "track":
        obj = board.tracks[index]
        obj.points = [(x + dx, y + dy) for x, y in obj.points]
    else:
        raise ValueError("目标不是可平移的丝印对象")
