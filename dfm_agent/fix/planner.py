import math
from copy import deepcopy

from dfm_agent.rules.engine import check, get_post_processors, load_rules, resolve_profile

from .cli_options import resolve_tier
from .incremental import IncrementalCheck, connectivity, resized
from .pad_clearance import pad_resize_has_clearance as _pad_resize_has_clearance
from .quantization import planned_mm
from .silk_move import needs_silk_move, propose_height_move, propose_text_move, silk_move_is_valid, silk_translation
from .suggestions import manual_suggestions
from .track_neck import RULES as NECK_RULES
from .track_neck import propose_neck
from .via_clearance import clearance_transaction, via_resize_reason
from .via_hole import ACTION, evaluate_hole, hole_dimensions

# None means unlimited; explicit budgets count rejected trials too.
MAX_AUTO_ACTIONS = None
SILK_ACTIONS = {"min_silk_width": "increase_silk_width", "min_silk_height": "increase_silk_height"}
AUTO_RULES = {
    "min_via_hole",
    "min_track_width",
    "min_via_annular_ring",
    "min_pth_annular_ring",
    "silk_outside_board",
    "silk_pad_overlap",
    "silk_on_board_edge",
} | SILK_ACTIONS.keys() | NECK_RULES
LIMIT_REASON = "用户指定自动试算上限已达到，需人工复核；未执行候选变更"


_MANUAL_REASONS = {
    "min_clearance": "走线间距修复需要重新布线，不做自动修改",
    "pad_track_clearance": "焊盘与走线间距修复需要移动焊盘或重新布线，需人工复核网络",
    "min_via_hole": "增大孔径会改变焊环及钻孔间距，需人工选择过孔规格",
    "via_hole_spacing": "钻孔间距修复需要移动过孔并重新布线",
    "pth_hole_spacing": "插件孔间距修复需要调整器件或封装",
    "solder_mask_bridge": "阻焊桥修复需要调整阻焊开窗或焊盘，需人工确认焊接工艺",
    "silk_on_board_edge": "丝印靠近板边，需人工确认标识位置和可读性",
    "silk_pad_overlap": "丝印与焊盘重叠，需人工移动标识并确认可读性",
    "keepout_violation": "禁布区内存在图元，需人工确认禁布用途并移动或重新布线",
    "copper_to_board_edge": "铜到板边距离不足，需人工调整铜或板框并复核电气连接",
    "drill_to_board_edge": "孔到板边距离不足，需人工移动孔并复核连接与机械安装",
    "via_board_edge": "过孔到板边距离不足，需人工移动过孔并重新布线",
    "outside_board": "铜图元越出板框，需人工调整板框或重新布线",
    "acute_trace_angle": "锐角修复需要重新布线并复核连接",
    "isolated_short_trace": "孤立短线可能是设计意图，删除或连接前需人工确认网络",
}


def manual_reason(rule_id):
    return rule_id + "：" + _MANUAL_REASONS.get(rule_id, "尚无可验证的自动修改策略，需人工检查该规则对应图元")


def _geometry_copy_memo(board):
    """Copy mutable coordinate lists once; numeric tuples are immutable.

    Preseed only exact builtins, leaving subclasses and unusual caller data to
    deepcopy. Sharing between geometry fields is retained by its common memo.
    """
    memo = {}
    visited = set()

    def seed(points):
        if type(points) is not list or id(points) in visited:
            return
        visited.add(id(points))
        if all(
            type(p) is tuple and all(type(v) in (int, float) for v in p) for p in points
        ):
            memo.setdefault(id(points), points.copy())
        else:
            # Native POUR points and fill_points contain lists of rings.
            # Seed only numeric leaves; deepcopy still owns the containers,
            # cycles, subclasses and arbitrary caller-provided values.
            for child in points:
                seed(child)

    for points in board.board_outline:
        seed(points)
    for polygon in board.copper_polygons:
        for points in polygon.rings:
            seed(points)
    for pour in board.pours:
        for key in ("points", "path"):
            seed(pour.get(key))
        for points in pour.get("fill_points") or ():
            seed(points)
    return memo


class _CheckedPlan(dict):
    """Carry the initial check to apply without changing the serialized plan.

    Callers may edit boards, plans, or rule files between planning and applying.
    Cache only the report, and validate all check inputs before reusing it.
    """

    def __init__(self, result, board, report, args):
        super().__init__(result)
        self._board = deepcopy(vars(board), _geometry_copy_memo(board))
        self._report = deepcopy(report)
        self._context = self._check_context(board, args)
        self._post_processors = get_post_processors()

    @staticmethod
    def _check_context(board, args):
        path, layers, copper, profile, edge, process = args
        profile = resolve_profile(board, profile, layers)[0]
        return load_rules(path, layers, copper, profile, edge, process)

    def initial_report(self, board, args):
        if (vars(board) == self._board and self._check_context(board, args) == self._context
                and get_post_processors() == self._post_processors):
            return deepcopy(self._report)
        return None


def validate_limit(max_auto_actions):
    if max_auto_actions is not None and (
        isinstance(max_auto_actions, bool) or not isinstance(max_auto_actions, int) or max_auto_actions < 0
    ):
        raise ValueError("max_auto_actions must be a nonnegative integer or None")


def _point_segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def new_violations(before, after):
    """Compare rule/object identities, rather than only total finding counts."""
    known = {(v["rule_id"], v["object"]): v for v in before}
    result = []
    for v in after:
        old = known.get((v["rule_id"], v["object"]))
        rank = {"below_recommended": 1, "below_limit": 2}
        if old is None or rank.get(v.get("tier"), 0) > rank.get(old.get("tier"), 0):
            result.append(v)
    return result


def gate_reason(findings):
    return "整板复检新增违规，需人工复核：" + ", ".join(f"{v['rule_id']} ({v['object']})" for v in findings)


@clearance_transaction
def plan(
    board,
    rules_path=None,
    layers=2,
    copper="1oz",
    profile=None,
    edge="cnc",
    process="standard",
    max_auto_actions=None,
    _report=None,
    tier=None,
):
    return _plan(
        board, rules_path, layers, copper, profile, edge, process, max_auto_actions, _report, tier,
        include_suggestions=True,
    )


@clearance_transaction
def plan_actions(
    board,
    rules_path=None,
    layers=2,
    copper="1oz",
    profile=None,
    edge="cnc",
    process="standard",
    max_auto_actions=None,
    _report=None,
    tier=None,
):
    """Plan ordinary repairs without unused pre-repair move advice.

    Only for callers that will not accept manual moves from this plan. The
    actions and checked initial report are identical to those returned by plan;
    the independent application gates and final audit are still required.
    """
    return _plan(
        board, rules_path, layers, copper, profile, edge, process, max_auto_actions, _report, tier,
        include_suggestions=False,
    )


def _plan(
    board,
    rules_path=None,
    layers=2,
    copper="1oz",
    profile=None,
    edge="cnc",
    process="standard",
    max_auto_actions=None,
    _report=None,
    tier=None,
    *,
    include_suggestions,
):
    tier = resolve_tier(tier)
    profile = resolve_profile(board, profile, layers)[0]
    validate_limit(max_auto_actions)
    report = (
        _report
        if _report is not None
        else check(board, rules_path, layers, copper, profile=profile, edge=edge, process=process)
    )
    violations = list(report["violations"])
    # Silk LINE primitives are represented as tracks, but the rule engine's
    # outside-board estimate currently covers text envelopes only.
    for index, track in enumerate(board.tracks):
        if track.layer in (3, 4):
            target = f"track:{index}"
            try:
                if needs_silk_move(board, target):
                    violations.append(
                        {
                            "rule_id": "silk_outside_board",
                            "object": target,
                            "measured_mm": None,
                            "threshold_mm": 0.0,
                        }
                    )
            except (IndexError, ValueError, TypeError):
                # Leave malformed/unsupported geometry for manual review only
                # when the regular checker already reports an actionable item.
                continue
    verifier = IncrementalCheck(board, rules_path, layers, copper, profile, edge, process)
    _, selected = load_rules(rules_path, layers, copper, profile, edge, process)
    silk_margin = next((r["threshold_mm"] for r in selected if r["id"] == "silk_on_board_edge"), 0.1)
    network = connectivity(board)
    old = {v["object"]: v["measured_mm"] for v in report["violations"] if v["rule_id"] == "min_clearance"}
    actions = []
    attempted = deferred = 0
    tier_rank = {"below_limit": 0, "below_recommended": 1}
    violations.sort(key=lambda v: tier_rank.get(v.get("tier", "below_recommended"), 1))
    for v in violations:
        item = {
            "rule_id": v["rule_id"],
            "target": v["object"],
            "before": v["measured_mm"],
            "after": None,
            "reason": "",
            "tier": v.get("tier", "below_recommended"),
        }
        if tier == "limit" and v.get("tier") != "below_limit":
            item.update(action="manual_review", reason=v["rule_id"] + "：保守模式 --tier limit：推荐级项不自动修复")
            actions.append(item)
            continue
        if v["rule_id"] in AUTO_RULES:
            if max_auto_actions is not None and attempted >= max_auto_actions:
                item.update(action="manual_review", reason=v["rule_id"] + "：" + LIMIT_REASON)
                actions.append(item)
                deferred += 1
                continue
            attempted += 1
        if v["rule_id"] in NECK_RULES:
            item.update(propose_neck(board, v, selected,
                                     (rules_path, layers, copper, profile, edge, process), report["violations"]))
        elif v["rule_id"] in ("silk_pad_overlap", "silk_on_board_edge"):
            try:
                item.update(propose_text_move(board, v, selected,
                            (rules_path, layers, copper, profile, edge, process), report["violations"]))
            except (IndexError, ValueError, TypeError) as exc:
                item.update(action="manual_review", reason=f"无法安全平移文字：{exc}")
        elif v["rule_id"] == "silk_outside_board":
            try:
                delta = silk_translation(board, v["object"], silk_margin)
                candidate = resized(board, {"action": "translate_silk", "target": v["object"], "after": delta})
                # Recompute all rules affected by this mark, retaining the
                # unchanged copper findings. Application keeps a full audit.
                after = verifier.recheck_silk_move(candidate, report["violations"], v["object"])
                added = new_violations(report["violations"], after)
                remains = not silk_move_is_valid(candidate, v["object"], silk_margin)
                if added or remains:
                    reason = gate_reason(added) if added else "平移后仍未达到丝印板边距"
                    item.update(action="manual_review", reason=reason)
                else:
                    item.update(
                        action="translate_silk",
                        after=delta,
                        reason="最短向量移入板框并留足丝印板边距；整板复检通过",
                    )
            except (IndexError, ValueError, TypeError) as exc:
                item.update(action="manual_review", reason=f"无法安全自动平移：{exc}")
        elif v["rule_id"] in SILK_ACTIONS:
            kind = SILK_ACTIONS[v["rule_id"]]
            candidate = resized(board, dict(action=kind, target=v["object"], after=v["threshold_mm"]))
            after = verifier.recheck(board, candidate, report["violations"], v["object"])
            added = new_violations(report["violations"], after)
            remains = any(x["rule_id"] == v["rule_id"] and x["object"] == v["object"] for x in after)
            if added or remains:
                item.update(
                    action="manual_review", reason=gate_reason(added) if added else "目标违规未消除，需人工复核"
                )
                if kind == "increase_silk_height" and board.texts[int(v["object"].split(":")[1])].bbox_mm:
                    try:
                        item.update(propose_height_move(board, v, selected,
                                    (rules_path, layers, copper, profile, edge, process), report["violations"]))
                    except (IndexError, ValueError, TypeError) as exc:
                        item.update(action="manual_review", reason=f"无法安全联合增高：{exc}")
            else:
                item.update(action=kind, after=v["threshold_mm"], reason="放大至规则阈值，整板复检未新增违规")
        elif v["rule_id"] == "min_track_width":
            idx = int(v["object"].split(":")[1])
            obj = board.tracks[idx]
            candidate = resized(board, dict(action="widen_track", target=v["object"], after=v["threshold_mm"]))
            new = {
                x["object"]: x["measured_mm"]
                for x in verifier.recheck(board, candidate, report["violations"], v["object"])
                if x["rule_id"] == "min_clearance"
            }
            if connectivity(candidate) == network and all(
                key in old and value >= old[key] for key, value in new.items()
            ):
                item.update(
                    action="widen_track",
                    before=obj.width,
                    after=v["threshold_mm"],
                    reason="加宽至规则阈值，试算未增加间距违规",
                )
            else:
                item.update(action="manual_review", reason="加宽试算会增加间距违规")
        elif v["rule_id"] == "min_via_hole":
            idx = int(v["object"].split(":")[1])
            dimensions = None
            try:
                dimensions = hole_dimensions(board, idx, selected)
                trial = dict(action=ACTION, target=v["object"], after=dimensions)
                _, _, reason = evaluate_hole(
                    board, trial, selected, (rules_path, layers, copper, profile, edge, process), report["violations"]
                )
            except (IndexError, ValueError, KeyError, TypeError) as exc:
                reason = f"无法证明增孔安全：{exc}"
            item.update(
                action="manual_review" if reason else ACTION,
                suggested_action=ACTION,
                before={"hole": board.vias[idx].hole, "diameter": board.vias[idx].diameter},
                after=dimensions,
                reason=reason or "孔径及焊环达到当前档位阈值；孔间距、异网铜和板边闸门及整板复检通过",
            )
        elif v["rule_id"] == "min_via_annular_ring":
            idx = int(v["object"].split(":")[1])
            obj = board.vias[idx]
            target = planned_mm(board, obj.hole + 2 * v["threshold_mm"])
            candidate = resized(board, dict(action="increase_via_diameter", target=v["object"], after=target))
            after = verifier.recheck(board, candidate, report["violations"], v["object"])
            added = new_violations(report["violations"], after)
            reason = via_resize_reason(board, idx, target, selected)
            remains = any(x["rule_id"] == v["rule_id"] and x["object"] == v["object"] for x in after)
            item.update(before=obj.diameter, suggested_action="increase_via_diameter")
            if not reason and not added and not remains and connectivity(candidate) == network:
                item.update(
                    action="increase_via_diameter",
                    after=target,
                    reason="增大至推荐焊环；异网铜及板边间距闸门通过，复检未新增违规",
                )
            else:
                item.update(
                    action="manual_review",
                    reason=reason or (gate_reason(added) if added else "目标未消除或连通性安全无法证明"),
                )
        elif v["rule_id"] == "min_pth_annular_ring":
            idx = int(v["object"].split(":")[1])
            obj = board.pads[idx]
            if not obj.hole or not obj.width or not obj.height:
                item.update(
                    action="manual_review",
                    suggested_action="increase_pad_size",
                    reason="焊盘尺寸或孔径缺失，建议人工增大焊盘外径并复核邻近铜间距",
                )
            else:
                measured = (min(obj.width, obj.height) - obj.hole) / 2
                delta = max(0.0, v["threshold_mm"] - measured)
                target_width, target_height = obj.width + 2 * delta, obj.height + 2 * delta
                _, selected = load_rules(rules_path, layers, copper, profile, edge, process)
                clearance = next((r["threshold_mm"] for r in selected if r["id"] == "min_clearance"), 0.0)
                candidate = resized(
                    board, dict(action="increase_pad_size", target=v["object"], after=(target_width, target_height))
                )
                target_remains = any(
                    x["rule_id"] == "min_pth_annular_ring" and x["object"] == v["object"]
                    for x in verifier.recheck(board, candidate, report["violations"], v["object"])
                )
                safe = _pad_resize_has_clearance(board, idx, target_width, target_height, clearance)
                if safe and not target_remains and connectivity(candidate) == network:
                    item.update(
                        action="increase_pad_size",
                        before=(obj.width, obj.height),
                        after=(target_width, target_height),
                        reason="增大焊盘外径至建议焊环，并通过邻近铜间距保守闸门",
                    )
                else:
                    item.update(
                        action="manual_review",
                        suggested_action="increase_pad_size",
                        before=(obj.width, obj.height),
                        after=(target_width, target_height),
                        reason="建议增大焊盘外径；邻近铜间距闸门未通过，需人工复核",
                    )
        else:
            item.update(action="manual_review", reason=manual_reason(v["rule_id"]))
        if not item["reason"].startswith(v["rule_id"] + "："):
            item["reason"] = v["rule_id"] + "：" + item["reason"]
        actions.append(item)
    result = {"actions": actions,
              "manual_suggestions": (manual_suggestions(board, report["violations"], actions, selected)
                                     if include_suggestions else [])}
    if deferred:
        result["auto_trial_limit"] = max_auto_actions
        result["deferred_actions"] = deferred
    return _CheckedPlan(result, board, report, (rules_path, layers, copper, profile, edge, process))
