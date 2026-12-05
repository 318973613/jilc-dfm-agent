from copy import copy, deepcopy

from dfm_agent.fix.planner import (
    LIMIT_REASON,
    SILK_ACTIONS,
    _CheckedPlan,
    _pad_resize_has_clearance,
    gate_reason,
    new_violations,
    validate_limit,
)
from dfm_agent.models import Track, Via
from dfm_agent.rules.engine import check, load_rules

from .incremental import IncrementalCheck, connectivity, resized
from .silk_move import silk_move_is_valid


def _copy_board(board):
    """Fast-copy plain track/via records; deepcopy everything else as before."""
    memo = {}

    def immutable(value):
        return type(value) in (str, int, float, bool, type(None)) or (
            type(value) is tuple and all(type(item) in (int, float) for item in value)
        )

    for obj in (*board.tracks, *board.vias):
        if type(obj) not in (Track, Via) or id(obj) in memo:
            continue
        if type(obj) is Track and type(obj.points) is not list:
            continue
        values = vars(obj)
        if not all(
            immutable(value)
            or (key == "points" and type(value) is list and all(immutable(point) for point in value))
            for key, value in values.items()
        ):
            continue
        cloned = copy(obj)
        memo[id(obj)] = cloned
        if type(obj) is Track:
            # Preserve aliases while isolating the mutable point collection.
            cloned.points = memo.setdefault(id(obj.points), obj.points.copy())
    return deepcopy(board, memo)


def apply_plan(
    board,
    fix_plan,
    rules_path=None,
    layers=2,
    copper="1oz",
    profile=None,
    edge="cnc",
    process="standard",
    max_auto_actions=None,
    _report=None,
):
    validate_limit(max_auto_actions)
    working = _copy_board(board)
    if _report is None and isinstance(fix_plan, _CheckedPlan):
        _report = fix_plan.initial_report(board, (rules_path, layers, copper, profile, edge, process))
    initial = (_report if _report is not None else check(board, rules_path, layers, copper, profile, edge, process))[
        "violations"
    ]
    verifier = IncrementalCheck(board, rules_path, layers, copper, profile, edge, process)
    _, selected = load_rules(rules_path, layers, copper, profile, edge, process)
    silk_margin = next((r["threshold_mm"] for r in selected if r["id"] == "silk_on_board_edge"), 0.1)
    network = connectivity(board)
    current = initial
    results = []
    attempted = 0
    for action in fix_plan["actions"]:
        result = dict(action)
        kind = action["action"]
        if kind == "manual_review":
            result["status"] = "manual_review"
            results.append(result)
            continue
        if max_auto_actions is not None and attempted >= max_auto_actions:
            result.update(status="manual_review", reason=LIMIT_REASON)
            results.append(result)
            continue
        attempted += 1
        target = action["target"]
        try:
            typ, number = target.split(":")
            idx = int(number)
            candidate = resized(working, action)
            before = current
            after = (
                check(candidate, rules_path, layers, copper, profile=profile, edge=edge, process=process)["violations"]
                if kind == "translate_silk"
                else verifier.recheck(working, candidate, current, target)
            )
            baseline = {v["object"]: v["measured_mm"] for v in before if v["rule_id"] == "min_clearance"}
            new_clearance = [
                v
                for v in after
                if v["rule_id"] == "min_clearance"
                and (v["object"] not in baseline or v["measured_mm"] < baseline[v["object"]])
            ]
            remaining_rules = {
                "widen_track": "min_track_width",
                "increase_via_diameter": "min_via_annular_ring",
                "increase_pad_size": "min_pth_annular_ring",
                **{action: rule for rule, action in SILK_ACTIONS.items()},
            }
            remaining_target = any(v["rule_id"] == remaining_rules.get(kind) and v["object"] == target for v in after)
            silk_gate = kind != "translate_silk" or silk_move_is_valid(candidate, target, silk_margin)
            pad_gate = True
            if kind == "increase_pad_size":
                # Use the selected clearance rule even when no violation was reported.
                from dfm_agent.rules.engine import load_rules as _load_rules

                _, selected = _load_rules(rules_path, layers, copper, profile, edge, process)
                pad_gate = _pad_resize_has_clearance(
                    working,
                    idx,
                    *action["after"],
                    next((r["threshold_mm"] for r in selected if r["id"] == "min_clearance"), 0.0),
                )
            added = new_violations(before, after)
            if (
                not added
                and len(after) <= len(before)
                and not new_clearance
                and not remaining_target
                and pad_gate
                and silk_gate
                and (kind == "translate_silk" or connectivity(candidate) == network)
            ):
                verifier.accept(candidate, target)
                current = after
                working = candidate
                result["status"] = "applied"
            else:
                result["status"] = "rolled_back"
                result["reason"] = gate_reason(added) if added else (
                    "验证闸门失败：目标未消除或间距/连通性安全无法证明"
                )
                if kind in SILK_ACTIONS.values() or kind == "translate_silk":
                    result["status"] = "manual_review"
        except (IndexError, ValueError, KeyError, TypeError):
            result["status"] = "rolled_back"
            result["reason"] = "动作目标无效"
        results.append(result)
    final = check(working, rules_path, layers, copper, profile, edge, process)["violations"]
    added = new_violations(initial, final)
    if added:
        # Independent final audit is authoritative, even if a local recheck missed a rule.
        working = _copy_board(board)
        final = initial
        for result in results:
            if result["status"] == "applied":
                result.update(status="manual_review", reason=gate_reason(added))
    return working, {
        "actions": results,
        "violations_before": len(initial),
        "violations_after": len(final),
        "network_unchanged": connectivity(board) == connectivity(working),
        "remaining_violations": final,
    }


def board_connectivity(board):
    return ([(t.net, tuple(map(tuple, t.points))) for t in board.tracks], [(v.net, tuple(v.xy)) for v in board.vias])
