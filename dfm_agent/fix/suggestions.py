"""Read-only geometric advice. Coordinates use the parser's unmodified axes."""

import math

from dfm_agent.rules.engine import _inside, _outline_rings, _point_segment, _ring_segments

MIL_MM = 0.0254


def _object(board, target):
    kind, index = target.split(":")
    return getattr(board, {"via": "vias", "pad": "pads", "track": "tracks"}[kind])[int(index)]


def _projection(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-30)))
    return a[0] + t * dx, a[1] + t * dy


def _move(target, obj, delta):
    points = obj.points if hasattr(obj, "points") else [obj.xy]
    destinations = [[p[0] + delta[0], p[1] + delta[1]] for p in points]
    return {
        "target": target,
        "delta_mm": list(delta),
        "delta_mil": [x / MIL_MM for x in delta],
        "from_mm": [list(p) for p in points],
        "target_mm": destinations,
        "target_mil": [[x / MIL_MM for x in p] for p in destinations],
    }


def _edge_move(board, violation):
    target = violation["object"]
    obj = _object(board, target)
    rings = _outline_rings(board.board_outline)
    if len(rings) != 1:
        raise ValueError("板框缺失、未闭合或包含多轮廓/挖孔，无法证明最小平移")
    ring = rings[0]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
    if abs(area) < 1e-12:
        raise ValueError("板框面积为零")
    points = obj.points if hasattr(obj, "points") else [obj.xy]
    if not points:
        raise ValueError("对象没有可用坐标")
    radius = obj.width / 2 if hasattr(obj, "points") else obj.hole / 2
    margin = radius + violation["threshold_mm"] + 1e-9
    constraints = []
    for a, b in _ring_segments(rings):
        length = math.dist(a, b)
        if length < 1e-12:
            continue
        sign = 1 if area > 0 else -1
        nx, ny = sign * (a[1] - b[1]) / length, sign * (b[0] - a[0]) / length
        if any(nx * (p[0] - a[0]) + ny * (p[1] - a[1]) < -1e-8 for p in ring):
            raise ValueError("凹板框暂不支持可靠的最小平移，请在编辑器中局部重布线")
        bound = max(margin - nx * (p[0] - a[0]) - ny * (p[1] - a[1]) for p in points)
        constraints.append((nx, ny, bound))
    candidates = [(0.0, 0.0)] + [(nx * c, ny * c) for nx, ny, c in constraints]
    for i, (nx, ny, c) in enumerate(constraints):
        for mx, my, d in constraints[:i]:
            det = nx * my - ny * mx
            if abs(det) > 1e-12:
                candidates.append(((c * my - ny * d) / det, (nx * d - c * mx) / det))
    feasible = [p for p in candidates if all(nx * p[0] + ny * p[1] >= c - 1e-10 for nx, ny, c in constraints)]
    if not feasible:
        raise ValueError("对象尺寸与板框约束无可行平移，需缩短走线或调整布局")
    delta = min(feasible, key=lambda p: math.hypot(*p))
    move = _move(target, obj, delta)
    if hasattr(obj, "points"):
        edges = _ring_segments(rings)
        move["outside_points"] = [
            {"point_index": i, "endpoint": "start" if i == 0 else "end" if i == len(points) - 1 else "vertex",
             "position_mm": list(p), "outside_distance_mm": min(_point_segment(p, a, b) for a, b in edges)}
            for i, p in enumerate(points) if not _inside(p, rings)
        ]
    return move


def _spacing_move(board, violation):
    first, second = violation["object"].split("/")
    a, b = _object(board, first), _object(board, second)
    threshold = violation["threshold_mm"]
    if not hasattr(a, "points") and not hasattr(b, "points") and hasattr(a, "hole") and hasattr(b, "hole"):
        dx, dy = a.xy[0] - b.xy[0], a.xy[1] - b.xy[1]
        distance = math.hypot(dx, dy)
        if distance < 1e-12:
            raise ValueError("两孔中心重合，最小移动方向不唯一，需人工选择布线方向")
        length = max(0, threshold + (a.hole + b.hole) / 2 - distance)
        return _move(first, a, (dx * length / distance, dy * length / distance)), second
    if first.startswith("pad:") and hasattr(b, "points") and len(b.points) == 2:
        if a.shape not in {"RECT", "RECTANGLE"} or not a.width or not a.height:
            raise ValueError("焊盘形状或尺寸不足，无法确定最小元件位移")
        u, v = b.points
        horizontal = abs(u[1] - v[1]) < 1e-12
        vertical = abs(u[0] - v[0]) < 1e-12
        axis = 1 if horizontal else 0
        if not (horizontal or vertical) or not min(u[1-axis], v[1-axis]) <= a.xy[1-axis] <= max(
            u[1-axis], v[1-axis]
        ):
            raise ValueError("焊盘不在轴向走线投影内，需人工选择元件重布方向")
        offset = a.xy[axis] - u[axis]
        if abs(offset) < 1e-12:
            raise ValueError("焊盘中心位于走线上，最短移动方向不唯一")
        radius = (a.height if horizontal else a.width) / 2
        length = max(0, threshold + b.width / 2 + radius - abs(offset))
        delta = [0.0, 0.0]
        delta[axis] = math.copysign(length, offset)
        return _move(first, a, delta), second
    if hasattr(a, "points") and hasattr(b, "points"):
        # Segment pairs yield the shortest separating translation for these
        # parallel tracks; other configurations need a routing decision.
        if len(a.points) != 2 or len(b.points) != 2:
            raise ValueError("多段走线间距需局部重布线，无法确定单一最小平移")
        u, v = a.points[0], a.points[1]
        r, s = b.points[0], b.points[1]
        ax, ay = v[0] - u[0], v[1] - u[1]
        bx, by = s[0] - r[0], s[1] - r[1]
        if abs(ax * by - ay * bx) > 1e-10:
            raise ValueError("非平行走线需人工选择重布线方向")
        pairs = [(p, _projection(p, r, s)) for p in (u, v)]
        pairs += [(_projection(p, u, v), p) for p in (r, s)]
        p, q = min(pairs, key=lambda pair: math.dist(*pair))
        distance = math.dist(p, q)
        if distance < 1e-12:
            raise ValueError("走线相交或重合，需人工选择移动方向")
        length = max(0, threshold + (a.width + b.width) / 2 - distance)
        return _move(first, a, ((p[0] - q[0]) * length / distance, (p[1] - q[1]) * length / distance)), second
    raise ValueError("该对象组合缺少可证明最小平移的几何模型，需移动元件并重布线")


def manual_suggestions(board, violations, actions):
    result = []
    for violation, action in zip(violations, actions, strict=False):
        if action["action"] != "manual_review":
            continue
        item = {"rule_id": violation["rule_id"], "object": violation["object"], "status": "unavailable"}
        try:
            rule = violation["rule_id"]
            if rule in {"outside_board", "copper_to_board_edge", "drill_to_board_edge"}:
                move = _edge_move(board, violation)
                reference = "board_outline"
            elif "/" in violation["object"] and ("spacing" in rule or "clearance" in rule):
                move, reference = _spacing_move(board, violation)
            else:
                raise ValueError(action["reason"] + "；该规则暂无可证明的最小移动模型")
            values = move["delta_mm"] + [x for p in move["target_mm"] for x in p]
            if not all(math.isfinite(x) for x in values):
                raise ValueError("几何包含非有限数值")
            item.update(status="computed", move=move, fixed_reference=reference,
                        reason="基于当前解析几何的最短平移；仅消除本条约束，移动后需复核网络、其他间距及元件关联")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, ZeroDivisionError) as exc:
            item["reason"] = str(exc)
        result.append(item)
    return result


def suggestion_text(item):
    label = f"{item['object']} / {item['rule_id']}"
    if item["status"] != "computed":
        return f"{label}：无法计算：{item['reason']}"
    move = item["move"]
    dx, dy = move["delta_mm"]
    mx, my = move["delta_mil"]
    destinations = "；".join(
        f"点{i} → ({p[0]:.6f}, {p[1]:.6f}) mm / ({q[0]:.6f}, {q[1]:.6f}) mil"
        for i, (p, q) in enumerate(zip(move["target_mm"], move["target_mil"], strict=False))
    )
    outside = "；".join(
        f"点{p['point_index']} ({p['endpoint']}) 越出 {p['outside_distance_mm']:.6f} mm"
        for p in move.get("outside_points", [])
    )
    return (f"{label}：移动 {move['target']}，dx={dx:.6f}, dy={dy:.6f} mm "
            f"/ ({mx:.6f}, {my:.6f}) mil；固定参照 {item['fixed_reference']}；"
            f"{destinations}；{outside}；{item['reason']}")
