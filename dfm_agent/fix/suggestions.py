"""Read-only geometric advice. Coordinates use the parser's unmodified axes."""

import math
from copy import copy
from functools import lru_cache
from itertools import product

from dfm_agent.rules.engine import (
    _inside,
    _outline_rings,
    _point_segment,
    _ring_segments,
    load_rules,
    resolve_profile,
)

from .accept_moves import (
    CLEARANCE_MOVE_RULES,
    _clearance_pair,
    _track_reference_gap,
    clearance_anchor_reason,
    edge_margin,
)
from .quantization import CLEARANCE_MARGIN_MM, coordinate_mm

MIL_MM = 0.0254


def _memoized_gap(track, reference, copper):
    """Reuse identical trials only within one read-only movement search."""
    @lru_cache(maxsize=4096)
    def evaluate(points):
        probe = type(track)(track.width, track.layer, track.net, list(points))
        return _track_reference_gap(probe, reference, copper)

    def gap(points):
        return evaluate(tuple(tuple(p) for p in points))

    return gap


def _moved_track_view(board, updates):
    """Read-only trial context; copy only the tracks whose points change."""
    candidate = copy(board)
    candidate.tracks = list(board.tracks)
    for target, points in updates.items():
        index = int(target.split(":")[1])
        track = copy(board.tracks[index])
        track.points = [tuple(p) for p in points]
        candidate.tracks[index] = track
    return candidate


def _object(board, target):
    kind, index = target.split(":")
    return getattr(board, {"via": "vias", "pad": "pads", "track": "tracks"}[kind])[int(index)]


def _projection(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-30)))
    return a[0] + t * dx, a[1] + t * dy


def _rounded(value, direction=0):
    """Six decimal places, directed away from the offending geometry."""
    nearest = round(value, 6)
    if abs(value - nearest) < 1e-12:
        return nearest or 0.0
    scaled = value * 1_000_000
    value = (math.ceil(scaled) if direction > 0 else math.floor(scaled)) / 1_000_000 if direction else nearest
    return value or 0.0


def _rounded_geometry(points, delta, valid, unit):
    # Validate both ways users may apply the advice: the displayed delta and
    # the displayed destinations. Rounding each coordinate can change a segment.
    if not all(math.isfinite(x) for p in [*points, delta] for x in p):
        raise ValueError("几何包含非有限数值")
    base = [round(x / unit, 6) for x in delta]
    candidates = sorted(product(range(-2, 3), repeat=2),
                        key=lambda offset: (
                            sum(abs(offset[i]) for i in range(2) if delta[i] == 0),
                            math.hypot(*(base[i] + offset[i] * 1e-6 for i in range(2))),
                            sum(abs(base[i] + offset[i] * 1e-6) for i in range(2)),
                        ))
    for offset in candidates:
        shift = [_rounded(base[i] + offset[i] * 1e-6) for i in range(2)]
        translated = [[p[i] + shift[i] * unit for i in range(2)] for p in points]
        destinations = [[_rounded(p[i] / unit, shift[i]) for i in range(2)] for p in translated]
        if valid(translated) and valid([[x * unit for x in p] for p in destinations]):
            return shift, destinations
    raise ValueError("六位小数网格内无法证明安全平移，请在编辑器中人工调整并复检")


def _move(target, obj, delta, valid):
    points = obj.points if hasattr(obj, "points") else [obj.xy]
    delta_mm, destinations = _rounded_geometry(points, delta, valid, 1.0)
    delta_mil, destinations_mil = _rounded_geometry(points, delta, valid, MIL_MM)
    return {
        "target": target,
        "delta_mm": delta_mm,
        "delta_mil": delta_mil,
        "from_mm": [[x or 0.0 for x in p] for p in points],
        "target_mm": destinations,
        "target_mil": destinations_mil,
    }


def _edge_move(board, violation, thresholds):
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
    margin = radius + violation["threshold_mm"]
    if target.startswith('via:'):
        # Include both drill wall and copper disc. The extra clearance absorbs
        # displayed mm/mil rounding and native mil writeback quantization.
        margin = max(margin, edge_margin(obj, 'via', thresholds)) + CLEARANCE_MARGIN_MM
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

    def valid(destinations):
        return all(
            nx * (p[0] - a[0]) + ny * (p[1] - a[1]) >= margin
            for a, b in _ring_segments(rings)
            if (length := math.dist(a, b)) >= 1e-12
            for nx, ny in [(sign * (a[1] - b[1]) / length, sign * (b[0] - a[0]) / length)]
            for p in destinations
        )

    move = _move(target, obj, delta, valid)
    if hasattr(obj, "points"):
        edges = _ring_segments(rings)
        move["outside_points"] = [
            {"point_index": i, "endpoint": "start" if i == 0 else "end" if i == len(points) - 1 else "vertex",
             "position_mm": [x or 0.0 for x in p],
             "outside_distance_mm": min(_point_segment(p, a, b) for a, b in edges)}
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
        return _move(first, a, (dx * length / distance, dy * length / distance),
                     lambda points: math.dist(points[0], b.xy) >= threshold + (a.hole + b.hole) / 2), second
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
        return _move(first, a, delta, lambda points: (
            math.copysign(1, offset) * (points[0][axis] - u[axis]) >= threshold + b.width / 2 + radius
        )), second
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
        return _move(first, a, ((p[0] - q[0]) * length / distance, (p[1] - q[1]) * length / distance),
                     lambda points: min(
                         *(_point_segment(point, r, s) for point in points),
                         *(_point_segment(point, *points) for point in (r, s)),
                     ) >= threshold + (a.width + b.width) / 2), second
    raise ValueError("该对象组合缺少可证明最小平移的几何模型，需移动元件并重布线")


def _clearance_track_move(board, violation, threshold, selected=None):
    index, reference, copper = _clearance_pair(board, violation)
    track = board.tracks[index]
    anchor_reason = clearance_anchor_reason(board, index)
    if anchor_reason:
        if selected is None:
            raise ValueError(anchor_reason)
        return _clearance_jog(board, violation, threshold, index, reference, copper, anchor_reason, selected)
    required = threshold + CLEARANCE_MARGIN_MM

    gap = _memoized_gap(track, reference, copper)

    initial_gap = gap(track.points)
    if initial_gap >= required:
        raise ValueError("当前间距已含量化余量，无需建议位移")

    def nearest(sign):
        low, high = 0.0, 1e-6
        for _ in range(80):
            points = [(x, y + sign * high) for x, y in track.points]
            if gap(points) >= required:
                break
            high *= 2
            if high > 100_000:
                raise ValueError("沿垂直方向无法找到满足间距的安全位置")
        else:
            raise ValueError("无法界定垂直平移的安全边界")
        for _ in range(64):
            middle = (low + high) / 2
            points = [(x, y + sign * middle) for x, y in track.points]
            if gap(points) >= required:
                high = middle
            else:
                low = middle
        return sign * high

    choices = sorted((nearest(-1), nearest(1)), key=lambda value: (abs(value), value))
    failure = None
    for dy in choices:
        def valid(points):
            return (gap(points) >= required - 1e-10
                    and gap([tuple(coordinate_mm(v) for v in p) for p in points]) >= required - 1e-10)

        try:
            move = _move(f"track:{index}", track, (0.0, dy), valid)
            move["mode"] = "clearance_track"
            move["reference_object"] = reference
            return move, reference
        except ValueError as exc:
            failure = exc
    raise ValueError(str(failure or "安全量化后无法满足推荐间距"))


def _clearance_jog(board, violation, threshold, index, reference, copper, anchor_reason, selected):
    """Bound the convex conflict interval; keep both endpoint stubs untouched."""
    import json
    import tempfile

    from .accept_moves import edge_reason, jog_copper_reason, jog_reason
    from .incremental import IncrementalCheck
    from .planner import new_violations

    track = board.tracks[index]
    a, b = track.points
    length = math.dist(a, b)
    ux, uy = ((b[i] - a[i]) / length for i in range(2))
    required = threshold + CLEARANCE_MARGIN_MM + 1e-7

    # If the line is part of a simple, collinear same-net chain, plan over the
    # whole chain. This lets a ramp cross an internal LINE vertex while keeping
    # the two terminal pad/via coordinates fixed.
    chain = _collinear_track_chain(board, index)
    if chain and len(chain["indices"]) > 1:
        try:
            return _clearance_chain_jog(
                board, threshold, index, reference, copper, selected, chain, required,
            ), reference
        except ValueError as exc:
            chain_failure = str(exc)
    else:
        chain_failure = None

    def point(t, shift=0):
        return (a[0] + ux*t - uy*shift, a[1] + uy*t + ux*shift)

    gap = _memoized_gap(track, reference, copper)

    def at(t):
        p = point(t)
        return gap([p, p])

    if min(at(0), at(length)) < required:
        raise ValueError(anchor_reason + "；冲突区间离端点太近，放不下 45° 斜段"
                         + (f"；跨顶点方案不可用：{chain_failure}" if chain_failure else ""))
    lo, hi = 0., length
    for _ in range(56):
        x, y = (2*lo+hi)/3, (lo+2*hi)/3
        if at(x) < at(y):
            hi = y
        else:
            lo = x
    centre = (lo+hi)/2
    bounds = []
    for end in (0., length):
        good, bad = end, centre
        for _ in range(56):
            mid = (good+bad)/2
            if at(mid) >= required:
                good = mid
            else:
                bad = mid
        bounds.append(good)
    left, right = bounds
    baseline = None
    failure = "插入后仍冲突，无法证明安全折线"
    for inset, scale, sign in product((0.0, 0.25, 0.5, 0.75, 1.0), (1.0, 1.5, 2.0), (-1, 1)):
        low, high = 0., .001
        for _ in range(32):
            if gap([point(left, sign*high), point(right, sign*high)]) >= required:
                break
            high *= 2
        else:
            continue
        for _ in range(50):
            mid = (low+high)/2
            if gap([point(left, sign*mid), point(right, sign*mid)]) >= required:
                high = mid
            else:
                low = mid
        shift = sign * (high + 1e-7) * scale
        # First try ramps outside the envelope, then move them inward.
        # Inward ramps are only candidates: every quantized segment must
        # still pass the unchanged copper, geometry and connectivity gates.
        ramp = abs(shift)
        start = left - (1 - inset) * ramp
        finish = right + (1 - inset) * ramp
        if start <= 1e-6 or finish >= length - 1e-6 or left + inset*ramp >= right - inset*ramp:
            failure = "冲突区间离端点太近，放不下 45° 斜段"
            continue
        points = [a, point(start), point(left + inset*ramp, shift),
                  point(right - inset*ramp, shift), point(finish), b]
        points = [tuple(coordinate_mm(v) for v in p) for p in points]
        points[0], points[-1] = a, b
        candidate = _moved_track_view(board, {f"track:{index}": points})
        failure = (jog_reason(board, candidate, index)
                   or edge_reason(candidate, {f"track:{index}": points}, selected)
                   or jog_copper_reason(candidate, index, selected))
        if failure:
            continue
        if gap(points) < required-1e-9:
            failure = "插入后仍冲突（含 mil 量化）"
            continue
        # Feed the already resolved rule set into the existing incremental
        # engine. Do not re-resolve user thresholds as default rigid-board rules.
        with tempfile.NamedTemporaryFile(mode="w+", suffix=".json") as config:
            rules = [{k: v for k, v in r.items() if k not in {
                "profile_thresholds_mm", "copper_thresholds_mm", "edge_thresholds_mm",
                "profile_limits_mm", "copper_limits_mm", "edge_limits_mm"
            }} | {"layers": [2], "copper": "any"} for r in selected]
            json.dump({"rules": rules}, config)
            config.flush()
            verifier = IncrementalCheck(board, config.name, 2, "1oz", "2layer", "cnc", "standard")
            if baseline is None:
                baseline = verifier.recheck(board, board, [], f"track:{index}")
            findings = verifier.recheck(board, candidate, baseline, f"track:{index}")
        added = new_violations(baseline, findings)
        # A newly routed segment must not retain any foreign-copper violation,
        # even if that pair already appeared in the baseline.
        added += [
            v for v in _clearance_findings_for_tracks(findings, {index}) if v not in added
        ]
        if added:
            failure = "插入后新增违规：" + ", ".join(v["rule_id"]+"/"+v["object"] for v in added[:3])
            continue
        delta = [-uy*shift, ux*shift]
        return {"target": f"track:{index}", "mode": "clearance_jog", "reference_object": reference,
                "from_mm": list(track.points), "target_mm": points,
                "target_mil": [[v/MIL_MM for v in p] for p in points],
                "delta_mm": delta, "delta_mil": [v/MIL_MM for v in delta]}, reference
    raise ValueError(anchor_reason + "；" + (failure or "插入后仍冲突")
                     + (f"；跨顶点方案不可用：{chain_failure}" if chain_failure else ""))


def _clearance_findings_for_tracks(findings, track_indices):
    """Return spacing findings that still involve a track changed by this jog."""
    changed = {f"track:{index}" for index in track_indices}
    return [
        finding for finding in findings
        if finding["rule_id"] in CLEARANCE_MOVE_RULES
        and changed.intersection(finding["object"].split("/"))
    ]


def _collinear_track_chain(board, index):
    """Find a simple endpoint-linked route between fixed pad/via terminals."""
    from dfm_agent.rules.engine import _segment_polygon_distance

    from .accept_moves import _layers_overlap, _pad_distance

    target = board.tracks[index]
    if len(target.points) != 2 or math.dist(*target.points) <= 1e-12 or not target.net:
        return None
    a, b = target.points
    length = math.dist(a, b)
    ux, uy = ((b[i] - a[i]) / length for i in range(2))

    def terminal(point, track):
        if any(p.net == track.net and (p.layer in (track.layer, 12) or p.hole)
               and _pad_distance(point, p) <= track.width / 2 + 1e-6 for p in board.pads):
            return True
        return any(v.net == track.net and (v.layer is None or _layers_overlap(track.layer, v.layer))
                   and math.dist(point, v.xy) <= (track.width + v.diameter) / 2 + 1e-6
                   for v in board.vias)

    def polygon_contact(point, track):
        return any(poly.net == track.net and _layers_overlap(track.layer, poly.layer) and poly.rings
                   and min(_segment_polygon_distance(point, point, [ring]) for ring in poly.rings)
                   <= track.width / 2 + 1e-6 for poly in board.copper_polygons)

    def endpoint_neighbors(point, self_index):
        found = []
        for ti, other in enumerate(board.tracks):
            if ti == self_index or other.net != target.net or not _layers_overlap(target.layer, other.layer):
                continue
            if len(other.points) != 2:
                return None
            for endpoint, p in enumerate((other.points[0], other.points[1])):
                if math.dist(point, p) <= 1e-6:
                    found.append((ti, endpoint))
            # A same-net branch into the interior cannot be rewritten safely.
            if any(_point_segment(point, p, q) <= (target.width + other.width) / 2 + 1e-6
                   for p, q in zip(other.points, other.points[1:], strict=False)
                   ) and not any(ti == found_ti for found_ti, _ in found):
                return None
        return found

    def walk(endpoint, self_index):
        point = board.tracks[self_index].points[endpoint]
        chain, visited = [], {index}
        while True:
            neighbors = endpoint_neighbors(point, self_index)
            fixed = (terminal(point, board.tracks[self_index])
                     or polygon_contact(point, board.tracks[self_index]))
            if fixed or neighbors is None or len(neighbors) > 1:
                return chain
            if not neighbors:
                return None
            ti, joined_endpoint = neighbors[0]
            if ti in visited:
                return None
            other = board.tracks[ti]
            # The complete source chain must lie on the target's baseline.
            for p in other.points:
                off = -(p[0] - a[0]) * uy + (p[1] - a[1]) * ux
                if abs(off) > 1e-6:
                    return chain  # A fixed third track terminates this chain.
            if other.width != target.width:
                return chain
            visited.add(ti)
            chain.append(ti)
            self_index = ti
            endpoint = 1 - joined_endpoint
            point = other.points[endpoint]

    left = walk(0, index)
    right = walk(1, index)
    if left is None or right is None:
        return None
    indices = set(left) | {index} | set(right)
    intervals = []
    for ti in indices:
        tr = board.tracks[ti]
        if len(tr.points) != 2:
            return None
        values = []
        for p in tr.points:
            t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
            off = -(p[0] - a[0]) * uy + (p[1] - a[1]) * ux
            if abs(off) > 1e-6:
                return None
            values.append(t)
        low, high = sorted(values)
        if high - low <= 1e-9:
            return None
        intervals.append((low, high, ti, values[0] <= values[1]))
    intervals.sort()
    if any(abs(x[1] - y[0]) > 1e-6 for x, y in zip(intervals, intervals[1:], strict=False)):
        return None
    return {"indices": [row[2] for row in intervals], "intervals": intervals,
            "start": intervals[0][0], "end": intervals[-1][1], "axis": (ux, uy),
            "origin": a, "target_length": length}


def _clearance_chain_jog(board, threshold, index, reference, copper, selected, chain, required):
    import json
    import tempfile

    from .accept_moves import edge_reason, jog_chain_reason, jog_copper_reason
    from .incremental import IncrementalCheck
    from .planner import new_violations

    track = board.tracks[index]
    ox, oy = chain["origin"]
    ux, uy = chain["axis"]
    nx, ny = -uy, ux
    lo_chain, hi_chain = chain["start"], chain["end"]

    def point(t, shift=0.0):
        return (ox + ux * t + nx * shift, oy + uy * t + ny * shift)

    gap = _memoized_gap(track, reference, copper)

    def at(t):
        return gap([point(t), point(t)])

    if min(at(lo_chain), at(hi_chain)) < required:
        raise ValueError("链路两端焊盘/过孔固定，端点间距不足")
    low, high = lo_chain, hi_chain
    for _ in range(56):
        x, y = (2 * low + high) / 3, (low + 2 * high) / 3
        if at(x) < at(y):
            high = y
        else:
            low = x
    centre = (low + high) / 2
    bounds = []
    for endpoint in (lo_chain, hi_chain):
        good, bad = endpoint, centre
        for _ in range(56):
            mid = (good + bad) / 2
            if at(mid) >= required:
                good = mid
            else:
                bad = mid
        bounds.append(good)
    left, right = bounds
    baseline = None
    failure = "插入后仍冲突，无法证明安全折线"
    for inset, scale, sign in product((0.0, 0.25, 0.5, 0.75, 1.0), (1.0, 1.5, 2.0), (-1, 1)):
        low_shift, high_shift = 0.0, 0.001
        for _ in range(32):
            if gap([point(left, sign * high_shift), point(right, sign * high_shift)]) >= required:
                break
            high_shift *= 2
        else:
            continue
        for _ in range(50):
            mid = (low_shift + high_shift) / 2
            if gap([point(left, sign * mid), point(right, sign * mid)]) >= required:
                high_shift = mid
            else:
                low_shift = mid
        shift = sign * (high_shift + 1e-7) * scale
        ramp = abs(shift)
        start = left - (1 - inset) * ramp
        finish = right + (1 - inset) * ramp
        if (start <= lo_chain + 1e-6 or finish >= hi_chain - 1e-6
                or left + inset*ramp >= right - inset*ramp):
            failure = "链路长度不足以放置 45° 斜段且保持两端固定"
            continue
        route = [point(lo_chain), point(start), point(left + inset*ramp, shift),
                 point(right - inset*ramp, shift), point(finish), point(hi_chain)]
        route = [tuple(coordinate_mm(v) for v in p) for p in route]
        route[0] = point(lo_chain)
        route[-1] = point(hi_chain)

        def route_point(t, route=route):
            for p, q in zip(route, route[1:], strict=False):
                pt = (p[0] - ox) * ux + (p[1] - oy) * uy
                qt = (q[0] - ox) * ux + (q[1] - oy) * uy
                if pt - 1e-8 <= t <= qt + 1e-8:
                    ratio = max(0.0, min(1.0, (t - pt) / max(qt - pt, 1e-30)))
                    return tuple(coordinate_mm(p[i] + (q[i] - p[i]) * ratio) for i in range(2))
            return route[0] if t <= lo_chain else route[-1]

        updates = {}
        for lo, hi, ti, forward in chain["intervals"]:
            split = [lo, *( (p[0] - ox) * ux + (p[1] - oy) * uy
                            for p in route[1:-1]
                            if lo + 1e-8 < (p[0] - ox) * ux + (p[1] - oy) * uy < hi - 1e-8), hi]
            points = [route_point(t) for t in sorted(split)]
            if not forward:
                points.reverse()
            original = board.tracks[ti].points
            # Preserve unchanged shared vertices exactly as well as terminals.
            for endpoint in (0, -1):
                if math.dist(points[endpoint], original[endpoint]) <= 1e-9:
                    points[endpoint] = original[endpoint]
            if forward:
                if abs(lo - lo_chain) <= 1e-8:
                    points[0] = original[0]
                if abs(hi - hi_chain) <= 1e-8:
                    points[-1] = original[-1]
            else:
                if abs(hi - hi_chain) <= 1e-8:
                    points[0] = original[0]
                if abs(lo - lo_chain) <= 1e-8:
                    points[-1] = original[-1]
            if len(points) != 2 or any(math.dist(p, q) > 1e-9
                                       for p, q in zip((points[0], points[-1]), original, strict=True)):
                updates[f"track:{ti}"] = points
        if f"track:{index}" not in updates:
            failure = "目标冲突段在量化后未发生变化"
            continue
        candidate = _moved_track_view(board, updates)
        failure = (jog_chain_reason(board, candidate, chain["indices"])
                   or edge_reason(candidate, updates, selected)
                   or jog_copper_reason(candidate, index, selected, chain["indices"]))
        if failure:
            continue
        if min(_track_reference_gap(candidate.tracks[ti], reference, copper)
               for ti in chain["indices"]) < required - 1e-9:
            failure = "插入后仍冲突（含 mil 量化）"
            continue
        with tempfile.NamedTemporaryFile(mode="w+", suffix=".json") as config:
            rules = [{k: v for k, v in r.items() if k not in {
                "profile_thresholds_mm", "copper_thresholds_mm", "edge_thresholds_mm",
                "profile_limits_mm", "copper_limits_mm", "edge_limits_mm"
            }} | {"layers": [2], "copper": "any"} for r in selected]
            json.dump({"rules": rules}, config)
            config.flush()
            verifier = IncrementalCheck(board, config.name, 2, "1oz", "2layer", "cnc", "standard")
            if baseline is None:
                baseline = verifier.recheck_moves(board)
            findings = verifier.recheck_moves(candidate)
        added = new_violations(baseline, findings)
        added += [
            v for v in _clearance_findings_for_tracks(findings, chain["indices"]) if v not in added
        ]
        if added:
            failure = "插入后新增违规：" + ", ".join(v["rule_id"] + "/" + v["object"] for v in added[:3])
            continue
        target_points = updates[f"track:{index}"]
        delta = [nx * shift, ny * shift]
        return {"target": f"track:{index}", "mode": "clearance_jog", "reference_object": reference,
                "from_mm": list(track.points), "target_mm": target_points,
                "target_mil": [[v / MIL_MM for v in p] for p in target_points],
                "chain_indices": chain["indices"],
                "chain_from_mm": {name: list(board.tracks[int(name.split(":")[1])].points)
                                  for name in updates},
                "chain_target_mm": updates,
                "delta_mm": delta, "delta_mil": [v / MIL_MM for v in delta]}
    raise ValueError(failure)


def manual_suggestions(board, violations, actions, selected=None):
    # Legacy geometry-only callers retain translation advice. Jog requires
    # an explicit resolved rule set, as provided by the normal planner.
    jog_selected = selected
    if selected is None:
        _, selected = load_rules(profile=resolve_profile(board, None, 2)[0])
    thresholds = {r['id']: r['threshold_mm'] for r in selected}
    result = []
    for violation, action in zip(violations, actions, strict=False):
        if action["action"] != "manual_review":
            continue
        item = {"rule_id": violation["rule_id"], "object": violation["object"], "status": "unavailable"}
        try:
            rule = violation["rule_id"]
            if rule in {"outside_board", "copper_to_board_edge", "drill_to_board_edge"}:
                move = _edge_move(board, violation, thresholds)
                reference = "board_outline"
            elif rule in CLEARANCE_MOVE_RULES and "/" in violation["object"]:
                move, reference = _clearance_track_move(
                    board, violation, thresholds.get(rule, violation["threshold_mm"]), jog_selected
                )
            elif "/" in violation["object"] and "spacing" in rule:
                move, reference = _spacing_move(board, violation)
            else:
                raise ValueError(action["reason"] + "；该规则暂无可证明的最小移动模型")
            values = move["delta_mm"] + [x for p in move["target_mm"] for x in p]
            if not all(math.isfinite(x) for x in values):
                raise ValueError("几何包含非有限数值")
            proof = ("同时满足孔壁与过孔铜盘板边阈值，并保留量化余量"
                     if violation['object'].startswith('via:') and reference == 'board_outline'
                     else f"目标间距达到阈值并增加 {CLEARANCE_MARGIN_MM:.3f} mm mil 量化余量"
                     if rule in CLEARANCE_MOVE_RULES
                     else "仅消除本条约束")
            item.update(status="computed", move=move, fixed_reference=reference,
                        reason=(f"端点固定的 45° 折线避让，原生 mil 量化；{proof}"
                                if move.get("mode") == "clearance_jog" else
                                f"基于当前解析几何的最短平移，按六位小数安全取整；{proof}，移动后需复核网络、其他间距及元件关联"))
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
