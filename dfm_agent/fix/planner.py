from copy import deepcopy
import math
from dfm_agent.rules.engine import check, load_rules


def _point_segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / (dx*dx + dy*dy)))
    return math.dist(p, (a[0] + t*dx, a[1] + t*dy))


def _pad_resize_has_clearance(board, index, width, height, clearance):
    """Conservative circular-envelope gate for enlarging a PTH pad."""
    pad = board.pads[index]
    pad_radius = math.hypot(width / 2, height / 2)
    for other in board.pads:
        if other is pad or (pad.net and other.net and pad.net == other.net):
            continue
        other_width, other_height = other.width or .5, other.height or .5
        other_radius = math.hypot(other_width / 2, other_height / 2)
        if math.dist(pad.xy, other.xy) - pad_radius - other_radius < clearance - 1e-9:
            return False
    for via in board.vias:
        if pad.net and via.net and pad.net == via.net:
            continue
        if math.dist(pad.xy, via.xy) - pad_radius - via.diameter / 2 < clearance - 1e-9:
            return False
    for track in board.tracks:
        if pad.net and track.net and pad.net == track.net:
            continue
        distance = min((_point_segment_distance(pad.xy, a, b)
                        for a, b in zip(track.points, track.points[1:])), default=float("inf"))
        if distance - pad_radius - track.width / 2 < clearance - 1e-9:
            return False
    for pour in board.pours:
        if pad.net and pour.get("net") and pad.net == pour.get("net"):
            continue
        if pad.layer == 12 or pour.get("layer") == pad.layer:
            # A pour boundary is not enough to prove the resized pad keeps
            # clearance from the actual filled copper.
            return False
    return True


def plan(board, rules_path=None, layers=2, copper="1oz", profile=None, edge="cnc"):
    report = check(board, rules_path, layers, copper, profile=profile, edge=edge)
    actions = []
    for v in report["violations"]:
        item = {"target": v["object"], "before": v["measured_mm"], "after": None, "reason": ""}
        if v["rule_id"] == "min_track_width":
            idx = int(v["object"].split(":")[1]); obj = board.tracks[idx]
            candidate = deepcopy(board); candidate.tracks[idx].width = v["threshold_mm"]
            old = {x["object"]: x["measured_mm"] for x in check(board, rules_path, layers, copper, profile, edge)["violations"] if x["rule_id"] == "min_clearance"}
            new = {x["object"]: x["measured_mm"] for x in check(candidate, rules_path, layers, copper, profile, edge)["violations"] if x["rule_id"] == "min_clearance"}
            if all(key in old and value >= old[key] for key, value in new.items()):
                item.update(action="widen_track", before=obj.width, after=v["threshold_mm"], reason="加宽至规则阈值，试算未增加间距违规")
            else:
                item.update(action="manual_review", reason="加宽试算会增加间距违规")
        elif v["rule_id"] == "min_via_annular_ring":
            idx = int(v["object"].split(":")[1]); obj = board.vias[idx]
            target = obj.hole + 2 * v["threshold_mm"]
            candidate = deepcopy(board); candidate.vias[idx].diameter = target
            old = {x["object"]: x["measured_mm"] for x in check(board, rules_path, layers, copper, profile, edge)["violations"] if x["rule_id"] == "min_clearance"}
            new = {x["object"]: x["measured_mm"] for x in check(candidate, rules_path, layers, copper, profile, edge)["violations"] if x["rule_id"] == "min_clearance"}
            if all(key in old and value >= old[key] for key, value in new.items()):
                item.update(action="increase_via_diameter", before=obj.diameter, after=target, reason="增大至满足焊环阈值，试算未增加间距违规")
            else:
                item.update(action="manual_review", before=obj.diameter, reason="增大外径的间距安全无法证明")
        elif v["rule_id"] == "min_pth_annular_ring":
            idx = int(v["object"].split(":")[1]); obj = board.pads[idx]
            if not obj.hole or not obj.width or not obj.height:
                item.update(action="manual_review", suggested_action="increase_pad_size",
                            reason="焊盘尺寸或孔径缺失，建议人工增大焊盘外径并复核邻近铜间距")
            else:
                measured = (min(obj.width, obj.height) - obj.hole) / 2
                delta = max(0.0, v["threshold_mm"] - measured)
                target_width, target_height = obj.width + 2 * delta, obj.height + 2 * delta
                _, selected = load_rules(rules_path, layers, copper, profile, edge)
                clearance = next((r["threshold_mm"] for r in selected if r["id"] == "min_clearance"), 0.0)
                candidate = deepcopy(board)
                candidate.pads[idx].width = target_width
                candidate.pads[idx].height = target_height
                target_remains = any(x["rule_id"] == "min_pth_annular_ring" and x["object"] == v["object"]
                                     for x in check(candidate, rules_path, layers, copper, profile, edge)["violations"])
                safe = _pad_resize_has_clearance(board, idx, target_width, target_height, clearance)
                if safe and not target_remains:
                    item.update(action="increase_pad_size", before=(obj.width, obj.height),
                                after=(target_width, target_height),
                                reason="增大焊盘外径至建议焊环，并通过邻近铜间距保守闸门")
                else:
                    item.update(action="manual_review", suggested_action="increase_pad_size",
                                before=(obj.width, obj.height), after=(target_width, target_height),
                                reason="建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核")
        else:
            item.update(action="manual_review", reason="该违规不在安全自动修复范围")
        actions.append(item)
    return {"actions": actions}
