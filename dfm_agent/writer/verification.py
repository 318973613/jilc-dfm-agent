"""Item-level writeback rejection and bounded restaging from the original."""

import math
from functools import wraps

from dfm_agent.fix.planner import gate_reason, new_violations
from dfm_agent.fix.silk_move import (
    HEIGHT_MOVE_ACTION,
    MOVE_ACTION,
    evaluate_height_move,
    evaluate_text_move,
    text_move_reason,
)
from dfm_agent.fix.track_neck import ACTION as NECK_ACTION
from dfm_agent.fix.track_neck import RULES as NECK_RULES
from dfm_agent.fix.track_neck import neck_reason
from dfm_agent.fix.via_clearance import clearance_transaction, verify_written_vias
from dfm_agent.fix.via_hole import ACTION, hole_reason
from dfm_agent.rules.engine import load_rules, resolve_profile


class _RejectedItems(ValueError):
    def __init__(self, key, failures):
        self.key = key
        self.failures = failures
        super().__init__("；".join(reason for _, reason in failures))


def retry_writeback(write):
    @wraps(write)
    @clearance_transaction
    def wrapped(source, output, board_results, **options):
        pairs = list(board_results)
        rejected = {}
        for attempt in range(4):  # Initial write plus at most three retries.
            try:
                published = write(source, output, pairs, **options)
            except _RejectedItems as exc:
                for action, reason in exc.failures:
                    action.update(status="manual_review", reason=reason)
                    rejected.setdefault(exc.key, []).append(
                        {"target": action["target"], "action": action["action"], "reason": reason}
                    )
                if attempt == 3 or not any(
                    a.get("status") == "applied"
                    for _, result in pairs
                    for a in result["verification"]["actions"]
                ):
                    for board, result in pairs:
                        key = (board.pcb_index, str(board.pcb_id))
                        result["writeback"] = {"output": None, "manual_actions": rejected.get(key, [])}
                    raise ValueError(f"写回复检失败，未发布副本（最多重试 3 轮）：{exc}") from exc
                continue
            for board, result in pairs:
                key = (board.pcb_index, str(board.pcb_id))
                result["writeback"]["manual_actions"].extend(rejected.get(key, []))
            return published
        raise AssertionError("unreachable")

    return wrapped


def validate_written(key, before, after, actions, check, rule_for_action, options):
    """Collect attributable failures; structural/unattributable errors fail closed."""
    rules, layers, copper, profile, edge, process = options
    report = check(after, rules, layers, copper, profile=profile, edge=edge, process=process)
    baseline = check(before, rules, layers, copper, profile=profile, edge=edge, process=process)
    failures = {}
    from dfm_agent.fix.accept_moves import (
        CLEARANCE_MOVE_RULES,
        clearance_anchor_reason,
        clearance_move_reason,
        edge_reason,
        jog_chain_reason,
        jog_reason,
        topology,
    )

    move_actions = [a for a in actions if a["action"] == "move"]
    if move_actions:
        resolved = resolve_profile(after, profile, layers)[0]
        _, selected = load_rules(rules, layers, copper, resolved, edge, process)
        for action in move_actions:
            reason = edge_reason(after, action["after"], selected)
            if action.get("rule_id") in CLEARANCE_MOVE_RULES:
                reason = reason or clearance_move_reason(
                    before, after,
                    {"object": action.get("source_object", ""), "rule_id": action["rule_id"],
                     "jog_indices": action.get("jog_indices")}, selected,
                )
                if not reason:
                    index = int(action["target"].split(":")[1])
                    if action.get("move_mode") == "clearance_jog":
                        reason = (jog_chain_reason(before, after, action["jog_indices"])
                                  if action.get("jog_indices") else jog_reason(before, after, index))
                    else:
                        reason = clearance_anchor_reason(before, index) or clearance_anchor_reason(after, index)
            if topology(before) != topology(after):
                reason = "连通性闸门：写回后拓扑改变"
            for target, points in action["after"].items():
                kind, index = target.split(":")
                obj = getattr(after, "tracks" if kind == "track" else "vias")[int(index)]
                actual = obj.points if kind == "track" else [obj.xy]
                if len(actual) != len(points) or any(math.dist(a, b) > 1e-9
                                                     for a, b in zip(actual, points, strict=True)):
                    reason = "写回复检坐标与计划不符"
            if reason:
                failures[id(action)] = (action, action["rule_id"] + "：" + reason)

    def reject(action, reason):
        rule = ((action.get("rule_id") if action["action"] in (NECK_ACTION, MOVE_ACTION, "move") else None)
                or rule_for_action[action["action"]])
        failures[id(action)] = (action, f"{rule}：{reason}")

    added = new_violations(baseline["violations"], report["violations"])
    for finding in added:
        involved = [a for a in actions
                    if set(a["after"] if a["action"] == "move" else [a["target"]])
                    .intersection(finding["object"].split("/"))]
        if not involved:
            # A remote finding cannot safely be assigned to an arbitrary action.
            raise ValueError(gate_reason([finding]))
        for action in involved:
            reject(action, gate_reason([finding]))
    for action in actions:
        if action["action"] == HEIGHT_MOVE_ACTION:
            resolved = resolve_profile(after, profile, layers)[0]
            _, selected = load_rules(rules, layers, copper, resolved, edge, process)
            reason = None
            thresholds = {r["id"]: r["threshold_mm"] for r in selected}
            reason = reason or text_move_reason(after, action["target"],
                                               thresholds.get("silk_on_board_edge", .1),
                                               thresholds.get("silk_pad_overlap", .15))
            index = int(action["target"].split(":")[1])
            # Replay preceding text size/move actions too: the native bbox must
            # agree with the same complete in-memory text transaction history.
            from copy import deepcopy

            from dfm_agent.fix.incremental import resized
            from dfm_agent.fix.silk_move import apply_translation

            model = deepcopy(before)
            for item in actions:
                if not item["target"].startswith("text:"):
                    continue
                if item["action"] == HEIGHT_MOVE_ACTION:
                    model, _, why = evaluate_height_move(model, item, selected,
                                                        (rules, layers, copper, resolved, edge, process),
                                                        baseline["violations"])
                    reason = reason or why
                elif item["action"] == MOVE_ACTION:
                    apply_translation(model, item["target"], item["after"])
                elif item["action"] in ("increase_silk_width", "increase_silk_height", "translate_silk"):
                    model = resized(model, item)
            actual, wanted = after.texts[index], model.texts[index]
            def values(t):
                return [*t.xy, t.height, t.width, *(t.bbox_mm or [])]
            a, b = values(actual), values(wanted)
            if len(a) != len(b) or any(x is None or y is None or abs(x-y) > 1e-9
                                       for x, y in zip(a, b, strict=True)):
                reason = "写回复检文字高度/坐标/bbox 与内存模型不符"
            if reason:
                reject(action, "写回复检：" + reason)
        if action["action"] == MOVE_ACTION:
            resolved = resolve_profile(after, profile, layers)[0]
            _, selected = load_rules(rules, layers, copper, resolved, edge, process)
            _, _, reason = evaluate_text_move(before, action, selected,
                                             (rules, layers, copper, resolved, edge, process), baseline["violations"])
            thresholds = {r["id"]: r["threshold_mm"] for r in selected}
            reason = reason or text_move_reason(after, action["target"],
                                               thresholds.get("silk_on_board_edge", .1),
                                               thresholds.get("silk_pad_overlap", .15))
            index = int(action["target"].split(":")[1])
            expected_xy = before.texts[index].xy
            for item in actions:
                if item["target"] != action["target"]:
                    continue
                if item["action"] in (MOVE_ACTION, "translate_silk", HEIGHT_MOVE_ACTION):
                    delta = item["after"]["delta"] if item["action"] == HEIGHT_MOVE_ACTION else item["after"]
                    expected_xy = tuple(a+b for a, b in zip(expected_xy, delta, strict=True))
            if any(abs(a - b) > 1e-9 for a, b in zip(after.texts[index].xy, expected_xy, strict=True)):
                reason = "写回复检文字坐标与计划不符"
            if reason:
                reject(action, "写回复检：" + reason)
        if action["action"] == NECK_ACTION:
            resolved = resolve_profile(after, profile, layers)[0]
            _, selected = load_rules(rules, layers, copper, resolved, edge, process)
            reason = neck_reason(before, after, int(action["target"].split(":")[1]), selected)
            if reason:
                reject(action, "写回复检：" + reason)
            if any(v["rule_id"] in NECK_RULES and action["target"] in v["object"].split("/")
                   for v in report["violations"]):
                reject(action, "写回复检该段仍有间距违规")
        if action["action"] == ACTION:
            resolved = resolve_profile(after, profile, layers)[0]
            _, selected = load_rules(rules, layers, copper, resolved, edge, process)
            reason = hole_reason(before, after, int(action["target"].split(":")[1]), selected)
            if reason:
                reject(action, "写回复检：" + reason)
        try:
            verify_written_vias(after, before, [action], rules, layers, copper, profile, edge, process)
        except ValueError as exc:
            reject(action, str(exc))
        expected = action.get("rule_id") if action["action"] == "move" else rule_for_action[action["action"]]
        remaining = next(
            (v for v in report["violations"]
             if v["rule_id"] == expected and (
                 v["object"] == action.get("source_object", action["target"])
                 or action["target"] in v["object"].split("/"))),
            None,
        )
        if remaining is not None:
            reason = f"写回复检未消除目标违规：{action['target']} / {expected}"
            if "measured_mm" not in remaining:
                raise ValueError(reason + "；复检缺少测量值，无法定位安全回退")
            reject(action, reason)
    if failures:
        raise _RejectedItems(key, list(failures.values()))
    return report


def attach_verified_report(result, report):
    """Expose the published subset's counts, including items rejected on reparse."""
    result["verification"].update(
        violations_after=len(report["violations"]), remaining_violations=report["violations"]
    )
