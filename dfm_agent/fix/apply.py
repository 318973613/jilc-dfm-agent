from copy import copy, deepcopy

from dfm_agent.fix.planner import (
    LIMIT_REASON,
    SILK_ACTIONS,
    _CheckedPlan,
    _geometry_copy_memo,
    _pad_resize_has_clearance,
    gate_reason,
    new_violations,
    validate_limit,
)
from dfm_agent.models import Track, Via
from dfm_agent.rules.engine import check, load_rules, resolve_profile

from .cli_options import resolve_tier
from .incremental import IncrementalCheck, connectivity, resized
from .quantization import planned_mm
from .silk_move import (
    HEIGHT_MOVE_ACTION,
    MOVE_ACTION,
    evaluate_height_move,
    evaluate_text_move,
    propose_height_move,
    propose_text_move,
    silk_move_is_valid,
    text_move_reason,
)
from .track_neck import ACTION as NECK_ACTION
from .track_neck import RISK, evaluate_neck, neck_reason
from .via_clearance import clearance_transaction, via_resize_reason
from .via_hole import ACTION, evaluate_hole, hole_reason


def _copy_board(board):
    """Fast-copy plain track/via records; deepcopy everything else as before."""
    memo = _geometry_copy_memo(board)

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
            immutable(value) or (key == "points" and type(value) is list and all(immutable(point) for point in value))
            for key, value in values.items()
        ):
            continue
        cloned = copy(obj)
        memo[id(obj)] = cloned
        if type(obj) is Track:
            # Preserve aliases while isolating the mutable point collection.
            cloned.points = memo.setdefault(id(obj.points), obj.points.copy())
    return deepcopy(board, memo)


@clearance_transaction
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
    tier=None,
    accept_moves=None,
):
    from .accept_moves import (
        CLEARANCE_MOVE_RULES,
        EDGE_RULES,
        clearance_move_reason,
        edge_reason,
        propose,
        selection,
        topology,
    )

    accepted = selection(accept_moves)
    tier = resolve_tier(tier)
    profile = resolve_profile(board, profile, layers)[0]
    validate_limit(max_auto_actions)
    working = _copy_board(board)
    if _report is None and isinstance(fix_plan, _CheckedPlan):
        _report = fix_plan.initial_report(board, (rules_path, layers, copper, profile, edge, process))
    refresh_text_moves = isinstance(fix_plan, _CheckedPlan) and _report is not None
    initial = (_report if _report is not None else check(board, rules_path, layers, copper, profile, edge, process))[
        "violations"
    ]
    verifier = IncrementalCheck(board, rules_path, layers, copper, profile, edge, process)
    _, selected = load_rules(rules_path, layers, copper, profile, edge, process)
    silk_margin = next((r["threshold_mm"] for r in selected if r["id"] == "silk_on_board_edge"), 0.1)
    current = initial
    results = []
    attempted = 0
    # Resolve dimensions first. Every text move then sees refreshed obstacles;
    # combined repairs go last and never inherit a separate move of that mark.
    combined_targets = {a["target"] for a in fix_plan["actions"] if a["action"] == HEIGHT_MOVE_ACTION}
    ordered = sorted(fix_plan["actions"], key=lambda a: {MOVE_ACTION: 1, HEIGHT_MOVE_ACTION: 2}.get(a["action"], 0))
    for action in ordered:
        result = dict(action)
        kind = action["action"]
        if kind == MOVE_ACTION and action["target"] in combined_targets:
            result.update(status="manual_review", reason="同一文字由增高和平移联合事务统一处理")
            results.append(result)
            continue
        if kind == "manual_review":
            result["status"] = "manual_review"
            results.append(result)
            continue
        if tier == "limit" and not any(
            v["object"] == action.get("source_object", action["target"])
            and v.get("tier") == "below_limit"
            and v["rule_id"]
            == {
                MOVE_ACTION: action.get("rule_id", "silk_pad_overlap"),
                HEIGHT_MOVE_ACTION: "min_silk_height",
                NECK_ACTION: action.get("rule_id"),
                ACTION: "min_via_hole",
                "widen_track": "min_track_width",
                "increase_via_diameter": "min_via_annular_ring",
                "increase_pad_size": "min_pth_annular_ring",
                "increase_silk_width": "min_silk_width",
                "increase_silk_height": "min_silk_height",
                "translate_silk": "silk_outside_board",
            }.get(kind)
            for v in current
        ):
            result.update(status="manual_review", reason="保守模式 --tier limit：推荐级项不自动修复")
            results.append(result)
            continue
        if max_auto_actions is not None and attempted >= max_auto_actions:
            result.update(status="manual_review", reason=LIMIT_REASON)
            results.append(result)
            continue
        attempted += 1
        target = action["target"]
        try:
            if kind in (MOVE_ACTION, HEIGHT_MOVE_ACTION):
                evaluator = evaluate_height_move if kind == HEIGHT_MOVE_ACTION else evaluate_text_move
                candidate, after, reason = evaluator(
                    working, action, selected, (rules_path, layers, copper, profile, edge, process), current
                )
                if reason and refresh_text_moves:
                    finding = ({"object": target, "rule_id": "min_silk_height",
                                "threshold_mm": action["after"]["height"]}
                               if kind == HEIGHT_MOVE_ACTION else {
                                   "object": action.get("source_object", target),
                                   "rule_id": action.get("rule_id", "silk_pad_overlap"),
                               })
                    proposer = propose_height_move if kind == HEIGHT_MOVE_ACTION else propose_text_move
                    renewed = proposer(working, finding, selected,
                                       (rules_path, layers, copper, profile, edge, process), current)
                    if renewed["action"] != "manual_review":
                        action = dict(action, **renewed)
                        result.update(renewed)
                        candidate, after, reason = evaluator(
                            working, action, selected, (rules_path, layers, copper, profile, edge, process), current
                        )
                    else:
                        reason = renewed["reason"]
                if reason:
                    result.update(status="manual_review", reason=reason)
                else:
                    verifier.accept(candidate, target)
                    current, working = after, candidate
                    result["status"] = "applied"
                results.append(result)
                continue
            if kind == NECK_ACTION:
                candidate, after, reason = evaluate_neck(
                    working, action, selected, (rules_path, layers, copper, profile, edge, process), current
                )
                if reason:
                    result.update(status="manual_review", reason=reason)
                else:
                    verifier.accept(candidate, target)
                    current, working = after, candidate
                    result.update(status="applied", after=candidate.tracks[int(target.split(":")[1])].width)
                    if RISK not in result.get("reason", ""):
                        result["reason"] = result.get("reason", "") + "；" + RISK
                results.append(result)
                continue
            if kind == ACTION:
                candidate, after, reason = evaluate_hole(
                    working, action, selected, (rules_path, layers, copper, profile, edge, process), current
                )
                if reason:
                    result.update(status="manual_review", reason="min_via_hole：" + reason)
                else:
                    verifier.accept(candidate, target)
                    current, working = after, candidate
                    result.update(status="applied", after={
                        "hole": candidate.vias[int(target.split(":")[1])].hole,
                        "diameter": candidate.vias[int(target.split(":")[1])].diameter,
                    })
                results.append(result)
                continue
            if kind == "increase_via_diameter":
                action = dict(action, after=planned_mm(board, action["after"]))
                result["after"] = action["after"]
            typ, number = target.split(":")
            idx = int(number)
            candidate = resized(working, action)
            before = current
            after = (
                verifier.recheck_silk_move(candidate, current, target)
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
            via_reason = (
                via_resize_reason(working, idx, action["after"], selected) if kind == "increase_via_diameter" else None
            )
            added = new_violations(before, after)
            if (
                not added
                and len(after) <= len(before)
                and not new_clearance
                and not remaining_target
                and not via_reason
                and pad_gate
                and silk_gate
                and (kind == "translate_silk" or connectivity(candidate) == connectivity(working))
            ):
                verifier.accept(candidate, target)
                current = after
                working = candidate
                result["status"] = "applied"
            else:
                result["status"] = "rolled_back"
                result["reason"] = via_reason or (
                    gate_reason(added) if added else ("验证闸门失败：目标未消除或间距/连通性安全无法证明")
                )
                if kind in SILK_ACTIONS.values() or kind in ("translate_silk", "increase_via_diameter"):
                    result["status"] = "manual_review"
        except (IndexError, ValueError, KeyError, TypeError) as exc:
            result["status"] = ("manual_review" if kind in (NECK_ACTION, MOVE_ACTION, HEIGHT_MOVE_ACTION)
                                else "rolled_back")
            result["reason"] = (f"丝印文字平移动作无效：{exc}" if kind in (MOVE_ACTION, HEIGHT_MOVE_ACTION) else
                                f"收窄动作无效：{exc}" if kind == NECK_ACTION else "动作目标无效")
        results.append(result)
    if accepted is None or accepted:
        for suggestion in fix_plan.get("manual_suggestions", []):
            target = suggestion.get("object")
            if (suggestion.get("status") != "computed"
                    or suggestion.get("rule_id") not in EDGE_RULES | CLEARANCE_MOVE_RULES
                    or (accepted is not None and suggestion["move"]["target"] not in accepted)):
                continue
            result = next((r for r in results if r["target"] == target
                           and r.get("rule_id") == suggestion["rule_id"]), None)
            if result is None:
                continue
            try:
                if max_auto_actions is not None and attempted >= max_auto_actions:
                    raise ValueError(LIMIT_REASON)
                attempted += 1
                candidate, updates = propose(working, suggestion)
                reason = (edge_reason(candidate, updates, selected)
                          or clearance_move_reason(working, candidate, suggestion, selected))
                if reason:
                    raise ValueError(reason)
                after = verifier.recheck_moves(candidate)
                added_moves = new_violations(current, after)
                if added_moves:
                    raise ValueError(gate_reason(added_moves))
                if any(v["object"] == target and v["rule_id"] == suggestion["rule_id"] for v in after):
                    raise ValueError("位移未消除目标违规")
                if suggestion["rule_id"] in CLEARANCE_MOVE_RULES:
                    result.update(source_object=target, target=suggestion["move"]["target"])
                result.update(action="move", status="applied", after=updates,
                              move_mode=suggestion["move"].get("mode"),
                              jog_indices=suggestion["move"].get("chain_indices"),
                              reason="用户已确认建议位移；连通性、板框及复检闸门通过")
                working, current = candidate, after
                for changed in updates:
                    verifier.accept(working, changed)
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                result.update(status="manual_review", reason=str(exc))
    final = check(working, rules_path, layers, copper, profile, edge, process)["violations"]
    added = new_violations(initial, final)
    final_via_reason = next(
        (
            reason
            for result in results
            if result["status"] == "applied" and result["action"] == "increase_via_diameter"
            if (
                reason := via_resize_reason(
                    working,
                    int(result["target"].split(":")[1]),
                    result["after"],
                    selected,
                    board.vias[int(result["target"].split(":")[1])].diameter,
                )
            )
        ),
        None,
    )
    final_hole_reason = next((reason for result in results
                             if result["status"] == "applied" and result["action"] == ACTION
                             if (reason := hole_reason(board, working, int(result["target"].split(":")[1]), selected))),
                            None)
    final_neck_reason = next((reason for result in results
                              if result["status"] == "applied" and result["action"] == NECK_ACTION
                              if (reason := neck_reason(
                                  board, working, int(result["target"].split(":")[1]), selected))),
                             None)
    final_silk_reason = next((reason for result in results
                              if result["status"] == "applied" and result["action"] in (MOVE_ACTION, HEIGHT_MOVE_ACTION)
                              if (reason := text_move_reason(
                                  working, result["target"], silk_margin,
                                  next((r["threshold_mm"] for r in selected if r["id"] == "silk_pad_overlap"), .15)))),
                             None)
    final_move_reason = next((reason for result in results
                              if result["status"] == "applied" and result["action"] == "move"
                              if (reason := clearance_move_reason(
                                  board, working,
                                  {"object": result.get("source_object", result["target"]),
                                   "rule_id": result["rule_id"],
                                   "jog_indices": result.get("jog_indices")}, selected))), None)
    if added or final_via_reason or final_hole_reason or final_neck_reason or final_silk_reason or final_move_reason:
        # Independent final audit is authoritative, even if a local recheck missed a rule.
        working = _copy_board(board)
        final = initial
        for result in results:
            if result["status"] == "applied":
                result.update(
                    status="manual_review",
                    reason=(final_move_reason or final_silk_reason or final_neck_reason or final_hole_reason
                            or final_via_reason or gate_reason(added))
                )
    action_rules = {
        HEIGHT_MOVE_ACTION: "min_silk_height",
        MOVE_ACTION: "silk_pad_overlap",
        ACTION: "min_via_hole",
        "widen_track": "min_track_width",
        "increase_via_diameter": "min_via_annular_ring",
        "increase_pad_size": "min_pth_annular_ring",
        "translate_silk": "silk_outside_board",
        **{action: rule for rule, action in SILK_ACTIONS.items()},
    }
    for result in results:
        rule = result.get("rule_id") or action_rules.get(result["action"])
        if rule and result["status"] in ("manual_review", "rolled_back"):
            reason = result.get("reason", "需人工复核")
            if not reason.startswith(rule + "："):
                result["reason"] = rule + "：" + reason
    # Deliberate, validated drill changes preserve electrical identity. All
    # coordinates, nets, layers and unrelated holes must still match exactly.
    expected = _copy_board(board)
    for result in results:
        if result["status"] == "applied" and result["action"] == ACTION:
            index = int(result["target"].split(":")[1])
            expected.vias[index].hole = working.vias[index].hole
    return working, {
        "actions": results,
        "violations_before": len(initial),
        "violations_after": len(final),
        "network_unchanged": (topology(expected) == topology(working) if any(
            r["action"] == "move" and r["status"] == "applied" for r in results
        ) else connectivity(expected) == connectivity(working)),
        "remaining_violations": final,
    }


def board_connectivity(board):
    return ([(t.net, tuple(map(tuple, t.points))) for t in board.tracks], [(v.net, tuple(v.xy)) for v in board.vias])
