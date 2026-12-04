from copy import deepcopy
from dfm_agent.rules.engine import check


def plan(board, rules_path=None, layers=2, copper="1oz"):
    report = check(board, rules_path, layers, copper)
    actions = []
    for v in report["violations"]:
        item = {"target": v["object"], "before": v["measured_mm"], "after": None, "reason": ""}
        if v["rule_id"] == "min_track_width":
            idx = int(v["object"].split(":")[1]); obj = board.tracks[idx]
            candidate = deepcopy(board); candidate.tracks[idx].width = v["threshold_mm"]
            old = {x["object"]: x["measured_mm"] for x in check(board, rules_path, layers, copper)["violations"] if x["rule_id"] == "min_clearance"}
            new = {x["object"]: x["measured_mm"] for x in check(candidate, rules_path, layers, copper)["violations"] if x["rule_id"] == "min_clearance"}
            if all(key in old and value >= old[key] for key, value in new.items()):
                item.update(action="widen_track", before=obj.width, after=v["threshold_mm"], reason="加宽至规则阈值，试算未增加间距违规")
            else:
                item.update(action="manual_review", reason="加宽试算会增加间距违规")
        elif v["rule_id"] == "min_via_annular_ring":
            idx = int(v["object"].split(":")[1]); obj = board.vias[idx]
            target = obj.hole + 2 * v["threshold_mm"]
            candidate = deepcopy(board); candidate.vias[idx].diameter = target
            old = {x["object"]: x["measured_mm"] for x in check(board, rules_path, layers, copper)["violations"] if x["rule_id"] == "min_clearance"}
            new = {x["object"]: x["measured_mm"] for x in check(candidate, rules_path, layers, copper)["violations"] if x["rule_id"] == "min_clearance"}
            if all(key in old and value >= old[key] for key, value in new.items()):
                item.update(action="increase_via_diameter", before=obj.diameter, after=target, reason="增大至满足焊环阈值，试算未增加间距违规")
            else:
                item.update(action="manual_review", before=obj.diameter, reason="增大外径的间距安全无法证明")
        else:
            item.update(action="manual_review", reason="该违规不在安全自动修复范围")
        actions.append(item)
    return {"actions": actions}
