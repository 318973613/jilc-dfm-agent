"""Conservative shortest translations for estimated silk geometry."""

import math
from contextvars import ContextVar
from functools import lru_cache, wraps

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


def _constraints(board, target, margin, envelope=None):
    return list(_constraint_values(board, target, margin, envelope))


def _constraint_values(board, target, margin, envelope=None):
    cache = _pad_obstacles.get()
    key = ('outline', id(board.board_outline))
    frame = cache.get(key) if cache is not None else None
    if frame is None:
        rings = _outline_rings(board.board_outline)
        if len(rings) != 1:
            raise ValueError("板框缺失或包含多轮廓/挖孔，无法证明安全平移")
        ring = rings[0]
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
        if abs(area) < 1e-12:
            raise ValueError("板框面积为零")
        frame = board.board_outline, tuple(tuple(p) for p in ring), 1 if area > 0 else -1
        if cache is not None:
            cache[key] = frame
    if envelope is None:
        _objects, points, radius = _geometry(board, target)
    else:
        x0, y0, x1, y1 = envelope
        points, radius = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 0.0
    required = margin + radius
    # Key by coordinates, not object identity: candidate boards share outlines,
    # but standalone callers may edit any path/point between invocations.
    planes, error = _convex_planes(frame[1], frame[2])
    if error:
        raise ValueError(error)
    if len(planes) < 3:
        raise ValueError("板框几何不足，无法证明安全平移")
    finite_envelope = (envelope is not None and x0 <= x1 and y0 <= y1
                       and all(math.isfinite(v) for v in envelope))
    for a, nx, ny in planes:
        if finite_envelope and math.isfinite(nx) and math.isfinite(ny):
            # The same corner maximizes the original left-to-right arithmetic
            # by monotonicity; keep its operations rather than reassociating.
            x = x0 if nx >= 0 else x1
            y = y0 if ny >= 0 else y1
            bound = required + 1e-6 - nx * (x - a[0]) - ny * (y - a[1])
        else:
            bound = max(required + 1e-6 - nx * (p[0] - a[0]) - ny * (p[1] - a[1]) for p in points)
        yield nx, ny, bound


@lru_cache(maxsize=16)
def _convex_planes(ring, sign):
    """Reuse the full legacy convexity proof without changing edge precision.

    Keep the original arithmetic, tolerance and order, including zero edges.
    Bounded immutable keys observe edits and cannot retain mutable boards.
    """
    result = []
    for a, b in zip(ring, ring[1:], strict=False):
        length = math.dist(a, b)
        if length < 1e-12:
            continue
        nx, ny = sign * (a[1] - b[1]) / length, sign * (b[0] - a[0]) / length
        if any(nx * (p[0] - a[0]) + ny * (p[1] - a[1]) < -1e-8 for p in ring):
            return (), "凹板框暂不支持可靠的最短平移"
        result.append((a, nx, ny))
    return tuple(result), None


def needs_silk_move(board, target):
    """Whether the target geometry crosses the board outline, ignoring silk margin."""
    constraints = _constraints(board, target, 0.0)
    return any(bound > 1e-6 for _nx, _ny, bound in constraints)


def silk_translation(board, target, margin):
    """Return a rounded shortest delta that retains the original margin proof."""
    constraints = _constraints(board, target, margin)
    for inset in (0.0, 2e-6):
        # A six-decimal delta can round out of the feasible half-planes. Keep
        # already feasible moves unchanged; otherwise solve slightly inward.
        # 2e-6 exceeds the worst unit-normal rounding error (sqrt(2) * 0.5e-6).
        delta = _shortest_translation([(nx, ny, bound + inset) for nx, ny, bound in constraints])
        rounded = [round(v, 6) for v in delta]
        if all(nx * rounded[0] + ny * rounded[1] >= bound - 1e-10 for nx, ny, bound in constraints):
            return rounded
    raise ValueError("量化后的平移未达到丝印板边距")


def _shortest_translation(constraints):
    candidates = [(0.0, 0.0)]
    for nx, ny, bound in constraints:
        candidates.append((nx * bound, ny * bound))
    for i, (nx, ny, bound) in enumerate(constraints):
        for mx, my, other in constraints[:i]:
            det = nx * my - ny * mx
            if abs(det) > 1e-12:
                candidates.append(((bound * my - ny * other) / det, (nx * other - bound * mx) / det))
    # Candidate order and arithmetic remain unchanged, including first-minimum
    # ties. Once a feasible delta exists, longer/equal candidates cannot win.
    # Check the most restrictive bounds first to reject infeasible intersections
    # without walking hundreds of rounded-outline edges each time.
    ordered = sorted(constraints, key=lambda plane: plane[2], reverse=True)
    best, distance = None, math.inf
    for dx, dy in candidates:
        length = math.hypot(dx, dy)
        if best is not None and length >= distance:
            continue
        for nx, ny, bound in ordered:
            if not nx * dx + ny * dy >= bound - 1e-10:
                break
        else:
            if best is None or length < distance:
                best, distance = (dx, dy), length
    if best is None:
        raise ValueError("对象尺寸与板框边距约束无可行平移")
    return best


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
        if obj.bbox_mm is not None:
            a, b, c, d = obj.bbox_mm
            obj.bbox_mm = [a + dx, b + dy, c + dx, d + dy]
    elif kind == "track":
        obj = board.tracks[index]
        obj.points = [(x + dx, y + dy) for x, y in obj.points]
    else:
        raise ValueError("目标不是可平移的丝印对象")


# Keep the existing outside-board strategy independent of pad-overlap moves.
MOVE_ACTION = "move_silk_text"
MIL_MM = 0.0254
MAX_MOVE_MM = 2.0


def move_candidates():
    """Eight rays on a 1 mil grid, globally ordered by Euclidean distance."""
    directions = ((1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (-1, -1), (1, -1))
    candidates = [(round(x * n * MIL_MM, 10), round(y * n * MIL_MM, 10))
                  for n in range(1, int(MAX_MOVE_MM / MIL_MM) + 1) for x, y in directions
                  if math.hypot(x * n * MIL_MM, y * n * MIL_MM) <= MAX_MOVE_MM]
    return sorted(candidates, key=lambda d: round(math.hypot(*d), 10))


def text_target(target):
    target = target.split("/", 1)[0]
    kind, index = target.split(":")
    if kind != "text" or int(index) < 0:
        raise ValueError("仅支持独立 STRING 或可见 ATTR 文字/位号，不移动封装丝印线条")
    return target


DEFAULT_MASK_EXPANSION_MM = 0.05


def _text_envelope(board, text):
    # Native transforms must come from the parser; legacy mm Boards retain
    # their documented left/baseline model when no parsed bbox is available.
    if text.bbox_mm is not None:
        return text.bbox_mm
    return None if getattr(board, "pcb_index", None) is not None else text_box(text)


def _valid_box(box):
    return (isinstance(box, (list, tuple)) and len(box) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box)
            and box[0] < box[2] and box[1] < box[3])


def _mask_note(board, layer):
    if any((p.layer in (layer - 2, 12) or p.hole) and p.mask_expansion_mm is None for p in board.pads):
        return "；阻焊外扩采用默认值 0.05 mm（mask_expansion_mm=None）"
    return ""


# Candidate boards share read-only pads during one proposal. Discard the cache
# before returning so subsequent proposals always observe caller edits.
_pad_obstacles = ContextVar("silk_move_pad_obstacles", default=None)


def _obstacle_transaction(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _pad_obstacles.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _pad_obstacles.reset(token)
    return wrapped


def _pad_obstacle(pad, i):
    from dfm_agent.rules.manufacturing import _pad_core

    expansion = getattr(pad, "mask_expansion_mm", None)
    if expansion is None:
        expansion = DEFAULT_MASK_EXPANSION_MM
    if (not isinstance(expansion, (int, float)) or isinstance(expansion, bool)
            or not math.isfinite(expansion) or expansion < 0):
        return None, f"pad:{i} 阻焊开窗/外扩量无效"
    core = _pad_core(pad)
    if core is None:
        return None, f"pad:{i} 焊盘轮廓未知"
    points, radius = core
    if (not points or not math.isfinite(radius) or radius < 0
            or not all(math.isfinite(v) for p in points for v in p)):
        return None, f"pad:{i} 焊盘轮廓无效"
    pad_box = (min(x for x, y in points) - radius - expansion,
               min(y for x, y in points) - radius - expansion,
               max(x for x, y in points) + radius + expansion,
               max(y for x, y in points) + radius + expansion)
    if not _valid_box(pad_box):
        return None, f"pad:{i} 焊盘轮廓无效"
    return pad_box, None


def _cached_pad_obstacle(pad, i):
    cache = _pad_obstacles.get()
    if cache is None:
        return _pad_obstacle(pad, i)
    key = (id(pad), i)
    if key not in cache:
        cache[key] = pad, _pad_obstacle(pad, i)
    return cache[key][1]


def _near_pad_obstacles(board, layer, box, margin):
    """Proposal-local broad phase; invalid pads still gate in source order."""
    from dfm_agent.rules.engine import _BoxIndex

    cache = _pad_obstacles.get()
    if cache is None or not math.isfinite(margin) or margin < 0:
        return enumerate(board.pads)
    key = ('index', id(board.pads), layer)
    if key not in cache:
        boxes, invalid = [], []
        for i, pad in enumerate(board.pads):
            bounds = None
            if pad.layer in (layer - 2, 12) or pad.hole:
                bounds, reason = _cached_pad_obstacle(pad, i)
                if reason:
                    invalid.append(i)
            boxes.append(bounds)
        cache[key] = board.pads, _BoxIndex(boxes), invalid
    pads, index, invalid = cache[key]
    return ((i, pads[i]) for i in sorted(set(index.query(box, margin)).union(invalid)))


def text_move_reason(board, target, margin, pad_margin):
    """Gate the entire approximate parsed bbox, including mask expansion."""
    from dfm_agent.rules.engine import _box_distance

    target = text_target(target)
    index = int(target.split(":")[1])
    text = board.texts[index]
    if text.layer not in (3, 4):
        return "目标不是丝印文字"
    box = _text_envelope(board, text)
    if not _valid_box(box):
        return "文字包围盒 bbox_mm 缺失或无效"
    constraints = _constraint_values(board, target, margin, envelope=box)
    if any(bound > 1e-7 for _nx, _ny, bound in constraints):
        return "候选出板或丝印板边距不足"
    for i, pad in _near_pad_obstacles(board, text.layer, box, pad_margin + .001):
        if pad.layer not in (text.layer - 2, 12) and not pad.hole:
            continue
        pad_box, reason = _cached_pad_obstacle(pad, i)
        if reason:
            return reason
        if _box_distance(box, pad_box) < pad_margin + 0.001:
            return f"候选压焊盘/阻焊开窗 pad:{i} 或间距不足" + _mask_note(board, text.layer)
    for i, other in enumerate(board.texts):
        if i == index or other.layer != text.layer:
            continue
        other_box = _text_envelope(board, other)
        if not _valid_box(other_box):
            return f"其它丝印 text:{i} 包围盒 bbox_mm 缺失或无效"
        if _box_distance(box, other_box) <= 0.001:
            return f"候选与其它丝印文字 text:{i} 重叠"
    # LINE/ARC tracks and retained area envelopes on silk / solder-mask layers.
    # Use AABBs rather than anchor or centreline distances (fail conservatively).
    for i, track in enumerate(board.tracks):
        if track.layer not in (text.layer, text.layer + 2):
            continue
        if (not track.points or not math.isfinite(track.width) or track.width < 0
                or not all(math.isfinite(v) for p in track.points for v in p)):
            return f"track:{i} 丝印/阻焊开窗轮廓无效"
        radius = track.width / 2
        obstacle = (min(p[0] for p in track.points) - radius, min(p[1] for p in track.points) - radius,
                    max(p[0] for p in track.points) + radius, max(p[1] for p in track.points) + radius)
        gap = pad_margin + .001 if track.layer == text.layer + 2 else .001
        if _box_distance(box, obstacle) <= gap:
            return f"候选与其它丝印/阻焊开窗 track:{i} 重叠或间距不足"
    for i, polygon in enumerate(board.copper_polygons):
        if polygon.layer not in (text.layer, text.layer + 2):
            continue
        points = [p for ring in polygon.rings for p in ring]
        if not points or not all(math.isfinite(v) for p in points for v in p):
            return f"polygon:{i} 丝印/阻焊开窗轮廓无效"
        obstacle = (min(p[0] for p in points), min(p[1] for p in points),
                    max(p[0] for p in points), max(p[1] for p in points))
        gap = pad_margin + .001 if polygon.layer == text.layer + 2 else .001
        if _box_distance(box, obstacle) <= gap:
            return f"候选与其它丝印/阻焊开窗 polygon:{i} 重叠或间距不足"
    info = getattr(board, "parser_info", {})
    images = info.get("image_envelopes", [])
    unknown_v3 = sum(n for k, n in info.get("unknown_primitives", {}).items()
                     if k.endswith("V3_UNSUPPORTED_IMAGE"))
    if (board.silkscreen_images + unknown_v3 > len(images)
            or any(not image.get("known") or not _valid_box(image.get("bbox_mm")) for image in images)):
        return "其它丝印图片包围盒缺失或未知"
    for image in images:
        if image["layer"] == text.layer and _box_distance(box, image["bbox_mm"]) <= .001:
            return f"候选与其它丝印图片 {image['source_id']} 重叠"
    return None


def evaluate_text_move(board, action, selected, options, baseline, *, _quantize=False):
    """Validate external/stale plans too, before changing any working geometry."""
    from copy import copy, deepcopy

    from dfm_agent.rules.engine import check

    from .planner import gate_reason, new_violations

    target = text_target(action["target"])
    dx, dy = action["after"]
    if (not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (dx, dy))
            or not 0 < math.hypot(dx, dy) <= MAX_MOVE_MM + 1e-9
            or not (abs(dx) < 1e-9 or abs(dy) < 1e-9 or abs(abs(dx) - abs(dy)) < 1e-9)
            or any(abs(v / MIL_MM - round(v / MIL_MM)) > 1e-7 for v in (dx, dy))):
        return board, baseline, "平移须为 8 方向、1 mil 量化且长度不超过 2 mm"
    obj = board.texts[int(target.split(":")[1])]
    if "origin" in action and tuple(action["origin"]) != tuple(obj.xy):
        return board, baseline, "原位置已变化，平移计划失效，需重新规划"
    # Translation changes only this text's anchor and bbox. Keep the rest of
    # the board as read-only context for the gates and full engine check;
    # copying all copper/parsed source data for every grid point is prohibitive.
    candidate = copy(board)
    candidate.texts = list(board.texts)
    candidate.texts[int(target.split(":")[1])] = deepcopy(obj)
    apply_translation(candidate, target, (dx, dy))
    if _quantize and getattr(board, "pcb_index", None) is not None:
        from .quantization import coordinate_mm

        moved = candidate.texts[int(target.split(":")[1])]
        xy = tuple(coordinate_mm(v) for v in moved.xy)
        apply_translation(candidate, target, tuple(a-b for a, b in zip(xy, moved.xy, strict=True)))
    thresholds = {r["id"]: r["threshold_mm"] for r in selected}
    reason = text_move_reason(candidate, target, thresholds.get("silk_on_board_edge", .1),
                              thresholds.get("silk_pad_overlap", .15))
    if reason:
        return candidate, baseline, reason
    rules, layers, copper, profile, edge, process = options
    after = check(candidate, rules, layers, copper, profile, edge, process)["violations"]
    added = new_violations(baseline, after)
    rule = action.get("rule_id", "silk_pad_overlap")
    remains = any(v["rule_id"] == rule and target in v["object"].split("/") for v in after)
    return candidate, after, gate_reason(added) if added else f"目标 {rule} 未消除" if remains else None


@_obstacle_transaction
def propose_text_move(board, finding, selected, options, baseline):
    target = text_target(finding["object"])
    # Missing geometry cannot become known by trying more displacements.
    note = _mask_note(board, board.texts[int(target.split(":")[1])].layer)
    initial_reason = text_move_reason(board, target, 0, 0)
    if initial_reason and any(s in initial_reason for s in ("缺失", "未知", "无效")):
        return dict(action="manual_review", reason=initial_reason + note)
    reasons = set()
    for delta in move_candidates():
        action = dict(action=MOVE_ACTION, rule_id=finding.get("rule_id", "silk_pad_overlap"),
                      target=target, after=list(delta),
                      origin=list(board.texts[int(target.split(":")[1])].xy))
        _, _, reason = evaluate_text_move(board, action, selected, options, baseline)
        if not reason:
            return dict(action, source_object=finding["object"],
                        reason="8 方向 mil 网格最近安全位移；焊盘/阻焊、板边、其它丝印及整板复检通过"
                        "（文字 bbox 为近似值）"
                        + note)
        reasons.add(reason)
    return dict(action="manual_review", reason="2 mm 内无安全候选：" + "；".join(sorted(reasons))
                + note)


HEIGHT_MOVE_ACTION = "increase_silk_height_move"


def resize_text(text, *, height=None, width=None):
    """Refresh a parsed transformed bbox without discarding its anchor/rotation.

    The parser's nominal glyph rectangle scales with height. Its symmetric
    stroke padding projects by |cos|+|sin| onto either board axis; recover that
    factor from the sum of both bbox spans. This also preserves mirror/origin.
    """
    old_height, old_width = text.height, text.width or 0
    new_height = text.height if height is None else height
    new_width = old_width if width is None else width
    if text.bbox_mm is not None:
        if not _valid_box(text.bbox_mm) or not old_height or old_height <= 0:
            raise ValueError("文字包围盒或原高度无效")
        lines = text.text.splitlines() or [""]
        nominal = old_height * (max(map(len, lines)) * .7 + len(lines)) + 2 * old_width
        x0, y0, x1, y1 = text.bbox_mm
        projection = (x1 - x0 + y1 - y0) / nominal
        ratio = new_height / old_height
        padding = (new_width - old_width * ratio) * projection / 2
        text.bbox_mm = [text.xy[i % 2] + (v - text.xy[i % 2]) * ratio
                        + (-padding if i < 2 else padding)
                        for i, v in enumerate(text.bbox_mm)]
    text.height, text.width = new_height, new_width


def evaluate_height_move(board, action, selected, options, baseline):
    """One quantized height/anchor transaction, gated before full-board check."""
    from copy import copy

    from .quantization import planned_mm

    target = text_target(action["target"])
    index = int(target.split(":")[1])
    obj = board.texts[index]
    height = action["after"]["height"]
    minimum = next((r["threshold_mm"] for r in selected if r["id"] == "min_silk_height"), 1.)
    if (isinstance(height, bool) or not isinstance(height, (int, float))
            or not math.isfinite(height) or not obj.height or not obj.height < height
            or height < minimum):
        return board, baseline, "增高尺寸无效或未达到规则阈值"
    if not _valid_box(obj.bbox_mm):
        return board, baseline, "联合增高需要有效的解析文字 bbox_mm"
    if "origin" in action and tuple(action["origin"]) != tuple(obj.xy):
        return board, baseline, "原位置已变化，联合计划失效，需重新规划"
    candidate = copy(board)
    candidate.texts = list(board.texts)
    candidate.texts[index] = copy(obj)
    resize_text(candidate.texts[index], height=planned_mm(board, height))
    move = dict(action, action=MOVE_ACTION, after=action["after"]["delta"])
    # Reuse all gates and check only after absolute writer quantization.
    return evaluate_text_move(candidate, move, selected, options, baseline, _quantize=True)


@_obstacle_transaction
def propose_height_move(board, finding, selected, options, baseline):
    target = text_target(finding["object"])
    obj = board.texts[int(target.split(":")[1])]
    if not _valid_box(obj.bbox_mm):
        return dict(action="manual_review", reason="联合增高需要有效的解析文字 bbox_mm")
    reasons = set()
    for delta in move_candidates():
        action = dict(action=HEIGHT_MOVE_ACTION, rule_id="min_silk_height", target=target, origin=list(obj.xy),
                      after=dict(height=finding["threshold_mm"], delta=list(delta)))
        _, _, reason = evaluate_height_move(board, action, selected, options, baseline)
        if not reason:
            return dict(action, reason="增高与 8 方向 1 mil 短距平移同一事务；全部文字安全闸门及整板复检通过"
                        "（文字 bbox 为近似值）" + _mask_note(board, obj.layer))
        reasons.add(reason)
        if any(s in reason for s in ("缺失", "未知", "无效")):
            break
    return dict(action="manual_review", reason="2 mm 内无安全联合候选：" + "；".join(sorted(reasons)))
