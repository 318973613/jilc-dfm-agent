from copy import deepcopy
from dfm_agent.rules.engine import check


def apply_plan(board, fix_plan, rules_path=None, layers=2, copper="1oz"):
    working = deepcopy(board); initial = check(board, rules_path, layers, copper)["violations"]
    results = []
    for action in fix_plan["actions"]:
        result = dict(action); kind = action["action"]
        if kind == "manual_review":
            result["status"] = "manual_review"; results.append(result); continue
        candidate = deepcopy(working); target = action["target"]
        try:
            typ, number = target.split(":"); idx = int(number)
            if kind == "widen_track": candidate.tracks[idx].width = action["after"]
            elif kind == "increase_via_diameter": candidate.vias[idx].diameter = action["after"]
            before = check(working, rules_path, layers, copper)["violations"]
            after = check(candidate, rules_path, layers, copper)["violations"]
            baseline = {v["object"]: v["measured_mm"] for v in before if v["rule_id"] == "min_clearance"}
            new_clearance = [v for v in after if v["rule_id"] == "min_clearance" and
                             (v["object"] not in baseline or v["measured_mm"] < baseline[v["object"]])]
            remaining_target = any(v["rule_id"] in ("min_track_width", "min_via_annular_ring") and v["object"] == target for v in after)
            if len(after) <= len(before) and not new_clearance and not remaining_target:
                working = candidate; result["status"] = "applied"
            else:
                result["status"] = "rolled_back"; result["reason"] = "验证闸门失败：违规未减少/目标未消除/新增间距违规"
        except (IndexError, ValueError, KeyError):
            result["status"] = "rolled_back"; result["reason"] = "动作目标无效"
        results.append(result)
    final = check(working, rules_path, layers, copper)["violations"]
    return working, {"actions": results, "violations_before": len(initial), "violations_after": len(final), "network_unchanged": board_connectivity(board) == board_connectivity(working), "remaining_violations": final}


def board_connectivity(board):
    return ([(t.net, tuple(map(tuple,t.points))) for t in board.tracks], [(v.net,tuple(v.xy)) for v in board.vias])
