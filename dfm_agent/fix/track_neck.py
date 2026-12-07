"""Width-only necking of one native LINE, including a segment of a route (mm).

The parser retains each native LINE as a separate track, so a connected route
needs no splitting or index remapping. Multi-point tracks are ARC samples, not
native LINE segments; never infer writable segments from those samples.
"""

import math
from copy import copy
from functools import lru_cache

from dfm_agent.rules.engine import (
    _box_distance,
    _layers_overlap,
    _pad_distance,
    _point_segment,
    _prepared_copper,
    _same_net,
    _segment_box,
    _segment_polygon_distance,
    check,
)
from dfm_agent.rules.engine import _segment_distance as _exact_segment_distance
from dfm_agent.rules.manufacturing import _pad_core

from .quantization import CLEARANCE_MARGIN_MM, SCALE_MM, written_mm

ACTION = "neck_track"
RULES = {"pad_track_clearance", "min_clearance"}
RISK = "收窄可能影响载流，需确认"


@lru_cache(maxsize=262144)
def _cached_segment_distance(a, b, c, d):
    return _exact_segment_distance(a, b, c, d)


def _segment_distance(a, b, c, d):
    # Immutable coordinates observe edits; retain the exact predicate and order.
    return _cached_segment_distance(tuple(a), tuple(b), tuple(c), tuple(d))


def necked(board, index, width):
    candidate = copy(board)
    candidate.tracks = list(board.tracks)
    candidate.tracks[index] = copy(board.tracks[index])
    candidate.tracks[index].width = written_mm(width)
    return candidate


def _thresholds(selected):
    values = {r["id"]: r["threshold_mm"] for r in selected}
    if not all(k in values for k in ("min_track_width", "min_clearance", "pad_track_clearance")):
        raise ValueError("缺少推荐线宽或铜间距规则，无法证明收窄安全")
    return values


def _line(board, index):
    if index < 0:
        raise ValueError("走线序号必须非负")
    track = board.tracks[index]
    if (len(track.points) != 2 or math.dist(*track.points) == 0
            or track.layer not in (1, 2, *range(15, 47))):
        raise ValueError("仅支持铜层非零长度原生 LINE 单段；ARC/无原生段映射的多点轨迹保留人工")
    # Invalid/degenerate ARC sweeps can be flattened to just two points too.
    # Only those arcs need comparing; ordinary arcs already failed above.
    if any((not 0 < abs(arc["angle"]) < 360 or math.dist(arc["start"], arc["end"]) < 1e-12)
           and (arc["net"], arc["layer"], arc["start"], arc["end"])
           == (track.net, track.layer, track.points[0], track.points[-1])
           for arc in board.arcs):
        raise ValueError("原生 ARC 即使仅有两点也不支持 LINE 收窄，保留人工")
    if not track.net:
        raise ValueError("走线网络缺失，无法证明连通性")
    if not all(math.isfinite(v) for p in track.points for v in p) or not math.isfinite(track.width):
        raise ValueError("走线尺寸或坐标非有限数")
    return track


def _copper(board, index, thresholds, *, minimum=False):
    """Yield exact centerline-to-copper distances and applicable recommendations."""
    track = _line(board, index)
    a, b = track.points
    clearance = thresholds["min_clearance"]
    best = math.inf
    target_box = _segment_box(a, b)
    bounded = all(abs(v) < 1e100 for p in (a, b) for v in p)

    def relevant(layer, net):
        return (layer is None or _layers_overlap(track.layer, layer)) and not _same_net(track.net, net)

    for i, other in enumerate(board.tracks):
        if i != index and relevant(other.layer, other.net):
            if len(other.points) < 2:
                raise ValueError(f"track:{i} 几何缺失")
            distance = None
            if (minimum and bounded and math.isfinite(best) and math.isfinite(other.width)
                    and all(math.isfinite(v) and abs(v) < 1e100 for p in other.points for v in p)):
                box = (_segment_box(*other.points) if len(other.points) == 2 else
                       (min(p[0] for p in other.points), min(p[1] for p in other.points),
                        max(p[0] for p in other.points), max(p[1] for p in other.points)))
                lower = _box_distance(target_box, box) - other.width / 2
                # Only the minimum cap and first negative distance are consumed
                # by propose_neck. A strict lower bound preserves both exactly.
                if lower > max(0., best) + 1e-8:
                    distance = math.inf
            if distance is None:
                distance = min(_segment_distance(a, b, c, d)
                               for c, d in zip(other.points, other.points[1:], strict=False)) - other.width / 2
            best = min(best, distance)
            yield distance, clearance, f"track:{i}"
    for i, pad in enumerate(board.pads):
        if not relevant(pad.layer, pad.net):
            continue
        core = _pad_core(pad)
        if core is None:
            raise ValueError(f"pad:{i} 焊盘形状或尺寸缺失，无法证明间距")
        points, radius = core
        distance = (_segment_polygon_distance(a, b, [points]) if len(points) > 2
                    else _segment_distance(a, b, *points)) - radius
        yield distance, max(clearance, thresholds["pad_track_clearance"]), f"pad:{i}"
    for i, via in enumerate(board.vias):
        if relevant(via.layer, via.net):
            yield _point_segment(via.xy, a, b) - via.diameter / 2, clearance, f"via:{i}"
    polygons = [(p.layer, p.net, p.rings, f"polygon:{i}") for i, p in enumerate(board.copper_polygons)]
    for i, pour in enumerate(board.pours):
        if relevant(pour.get("layer"), pour.get("net")):
            if not pour.get("fill_points"):
                raise ValueError(f"pour:{i} 异网铺铜缺少填充缓存，无法证明间距")
            polygons.extend((pour.get("layer"), pour.get("net"), fill, f"pour:{i}")
                            for fill in pour["fill_points"])
    for layer, net, value, label in polygons:
        if relevant(layer, net):
            copper = _prepared_copper(value)
            if not copper.rings:
                raise ValueError(f"{label} 铜填充几何缺失")
            yield copper.segment_distance(a, b), clearance, label


def _connections(before, after, index):
    old, new = before.tracks[index], after.tracks[index]
    a, b = old.points
    # Retain every same-net copper contact, including mid-segment T junctions.
    anchors = [False, False]
    for pad in after.pads:
        if not _same_net(old.net, pad.net) or not _layers_overlap(old.layer, pad.layer):
            continue
        core = _pad_core(pad)
        if core is None:
            return "同网焊盘几何缺失，无法证明连通性"
        points, radius = core
        distance = max(0, (_segment_polygon_distance(a, b, [points]) if len(points) > 2
                           else _segment_distance(a, b, *points)) - radius)
        if distance <= old.width / 2 and distance > new.width / 2:
            return "收窄会丢失同网焊盘铜接触"
        for j, point in enumerate((a, b)):
            if _pad_distance(point, pad) <= 1e-10:
                anchors[j] = True
            elif _pad_distance(point, pad) <= old.width / 2:
                return "端点未落在同网焊盘铜内，无法证明收窄连通性"
    for via in after.vias:
        if not _same_net(old.net, via.net) or (via.layer is not None and not _layers_overlap(old.layer, via.layer)):
            continue
        distance = _point_segment(via.xy, a, b) - via.diameter / 2
        if distance <= old.width / 2 and distance > new.width / 2:
            return "收窄会丢失同网过孔铜接触"
        for j, point in enumerate((a, b)):
            if math.dist(point, via.xy) <= via.diameter / 2:
                anchors[j] = True
            elif math.dist(point, via.xy) <= (via.diameter + old.width) / 2:
                return "端点未落在同网过孔铜内，无法证明收窄连通性"
    for i, other in enumerate(after.tracks):
        if i == index or not _same_net(old.net, other.net) or not _layers_overlap(old.layer, other.layer):
            continue
        segments = list(zip(other.points, other.points[1:], strict=False))
        distance = min((_segment_distance(a, b, c, d) for c, d in segments), default=float("inf"))
        if distance <= (old.width + other.width) / 2 and distance > (new.width + other.width) / 2:
            return f"收窄会断开同网 track:{i} 铜接触"
        for j, point in enumerate((a, b)):
            if any(_point_segment(point, c, d) <= 1e-10 for c, d in segments):
                anchors[j] = True
    if not all(anchors):
        return "端点缺少同网焊盘/过孔铜内或走线中心线锚点，连通性无法证明"
    if before.copper_polygons or before.pours:
        # Copper fills can supply electrical connections not represented by the
        # centerline signature. Refuse same-net fills rather than infer topology.
        if any(_same_net(old.net, p.net) and _layers_overlap(old.layer, p.layer)
               for p in before.copper_polygons) or any(
            _same_net(old.net, p.get("net")) and (p.get("layer") is None or _layers_overlap(old.layer, p["layer"]))
            for p in before.pours
        ):
            return "同网铺铜连接无法独立证明，需人工复核"
    return None


def neck_reason(before, after, index, selected):
    """Reprove actual written width and all copper contacts; return a manual reason."""
    try:
        old, new = _line(before, index), _line(after, index)
        thresholds = _thresholds(selected)
        if not 0 < new.width < old.width:
            return "收窄线宽必须为有限正数且小于当前线宽"
        if min(new.width, written_mm(new.width)) < thresholds["min_track_width"]:
            return f"收窄后线宽 {new.width:.9g} mm 低于推荐 min_track_width {thresholds['min_track_width']:g} mm"
        if (old.net, old.layer, old.points) != (new.net, new.layer, new.points):
            return "几何或网络身份改变，拒绝收窄"
        for distance, threshold, label in _copper(after, index, thresholds):
            gap = distance - max(new.width, written_mm(new.width)) / 2
            if gap < threshold + CLEARANCE_MARGIN_MM - 1e-12:
                return f"收窄后与异网 {label} 间距 {gap:.9g} mm 未达到推荐 {threshold:g} mm + 1µm"
        return _connections(before, after, index)
    except (ValueError, IndexError, TypeError, KeyError) as exc:
        return str(exc)


def evaluate_neck(board, action, selected, args, current):
    from .planner import new_violations

    target, number = action["target"].split(":")
    if target != "track" or int(number) < 0:
        raise ValueError("收窄目标必须是 track")
    index = int(number)
    candidate = necked(board, index, action["after"])
    reason = neck_reason(board, candidate, index, selected)
    if reason:
        return candidate, current, reason
    after = check(candidate, *args)["violations"]
    added = new_violations(current, after)
    if added:
        return candidate, current, "整板复检新增违规：" + ", ".join(v["rule_id"] for v in added)
    if any(v["rule_id"] in RULES and action["target"] in v["object"].split("/") for v in after):
        return candidate, current, "收窄后该段仍有间距违规"
    return candidate, after, None


def propose_neck(board, finding, selected, args, current):
    parts = finding["object"].split("/")
    if len(parts) != 2 or not all(p.startswith(("track:", "pad:")) for p in parts):
        return dict(action="manual_review", reason="仅支持走线-走线/走线-焊盘间距的整段 LINE 收窄")
    failures = []
    for target in parts:
        if not target.startswith("track:"):
            continue
        try:
            index = int(target.split(":")[1])
            track = _line(board, index)
            thresholds = _thresholds(selected)
            copper = list(_copper(board, index, thresholds, minimum=True))
            overlap = next((label for distance, _, label in copper if distance < -1e-12), None)
            if overlap:
                raise ValueError(
                    f"与邻近异网 {overlap} 铜已重叠（间距为负，所需线宽为非正数），收窄无法解决，需重新布线"
                )
            cap = min(2 * (d - threshold - CLEARANCE_MARGIN_MM)
                      for d, threshold, _ in copper)
            if cap <= 0:
                raise ValueError(f"所需收窄将得到非正数线宽 {cap:.9g} mm，无法仅靠收窄消除间距违规")
            # Round downward at the writer's 12-decimal mil precision. One extra
            # native quantum protects binary division at the rounding boundary.
            width = written_mm(math.floor(cap / SCALE_MM * 1e12 - 1) / 1e12 * SCALE_MM) if cap > 0 else cap
            if not math.isfinite(width) or not 0 < width < track.width:
                raise ValueError(
                    f"所需收窄线宽量化后为 {width:.9g} mm，无法得到小于当前线宽 "
                    f"{track.width:.9g} mm 的有限正数"
                )
            action = dict(action=ACTION, target=target, source_object=finding["object"],
                          before=track.width, after=width)
            _, _, reason = evaluate_neck(board, action, selected, args, current)
            if not reason:
                return dict(action, reason="原生 LINE 单段仅收窄线宽至推荐间距 + 1µm（折线其它段不变）；"
                            "铜间距、线宽和连通闸门通过；" + RISK)
            failures.append(f"{target}：{reason}")
        except (ValueError, IndexError, TypeError, KeyError) as exc:
            failures.append(f"{target}：{exc}")
    return dict(action="manual_review", reason="；".join(failures) or "无可收窄走线")
