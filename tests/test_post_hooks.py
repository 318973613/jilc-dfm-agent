"""Explicit engine hooks must work across aliases, policies and safety rechecks."""

import asyncio
import json
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.incremental import IncrementalCheck, resized
from dfm_agent.models import Board, Pad, Text, Track
from dfm_agent.rules import engine
from dfm_agent.rules.castellated import castellated_policy, post_processors
from dfm_agent.rules.engine import PostProcessor, check, get_post_processors, post_processor_policy


def marker(name):
    def process(board, findings, rules, process, edge):
        return [*findings, dict(rule_id=name, object="board", measured_mm=None, threshold_mm=None)]
    return PostProcessor(process)


def half_board():
    pad = Pad("N", 12, (0, 5), "ROUND", 1.05, 1.05, .75)
    pad.plated, pad.hole_shape = True, "ROUND"
    return Board(pads=[pad], tracks=[Track(.08, 1, "T", [(3, 5), (5, 5)])],
                 texts=[Text(3, (6, 6), "T", .08, .5)],
                 board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]])


def test_no_hooks_preserves_complete_report():
    board = half_board()
    expected = check(board)
    assert check(board, post_processors=()) == expected
    with post_processor_policy((marker("scoped"),)):
        assert check(board, post_processors=()) == expected
    assert check(board) == expected


def test_hooks_run_once_in_order_after_classification_with_resolved_rules(tmp_path):
    board = half_board()
    snapshot = deepcopy(vars(board))
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": [{"kind": "track_width", "id": "custom_width", "threshold_mm": .2,
                                         "severity": "warning", "source_url": "custom",
                                         "layers": [2, 4, 6], "copper": "any"}]}))
    _, selected = engine.load_rules(path, profile="2layer", edge="vcut", process="fpc")
    expected_rules = {r["kind"]: r for r in selected}
    seen = []

    def first(original, findings, rules, process, edge):
        assert original is board
        assert rules == expected_rules
        assert rules["track_width"]["id"] == "custom_width"
        assert findings and all("tier" in v for v in findings)
        seen.append((process, edge))
        return [dict(v, hook_seen=True) for v in findings]

    def second(original, findings, rules, process, edge):
        assert all(v["hook_seen"] for v in findings)
        seen.append("second")
        return findings[:1]

    result = check(board, path, profile="auto", edge="vcut", process="fpc", heuristics=True,
                   post_processors=(PostProcessor(first), PostProcessor(second)))
    assert len(result["violations"]) == 1
    assert result["profile"] == "2layer" and result["heuristics"] == []
    assert seen == [("fpc", "vcut"), "second"]
    assert vars(board) == snapshot


def test_scope_restores_on_hook_exception_and_does_not_replace_aliases():
    from dfm_agent.fix import planner

    aliases = engine.check, planner.check, IncrementalCheck.recheck
    outer = marker("outer")

    def fail(*args):
        raise RuntimeError("hook failed")

    with post_processor_policy((outer,)):
        with pytest.raises(RuntimeError, match="hook failed"), post_processor_policy((PostProcessor(fail),)):
            check(Board())
        assert check(Board())["violations"][0]["rule_id"] == "outer"
        assert get_post_processors() == (outer,)
    assert get_post_processors() == ()
    assert aliases == (engine.check, planner.check, IncrementalCheck.recheck)
    assert check(Board())["violations"] == []


def test_contexts_are_isolated_between_async_tasks():
    async def worker(name):
        with post_processor_policy((marker(name),)):
            await asyncio.sleep(0)
            return check(Board())["violations"][0]["rule_id"]

    async def run():
        return await asyncio.gather(worker("one"), worker("two"))

    assert asyncio.run(run()) == ["one", "two"]
    assert get_post_processors() == ()


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("edge", ["cnc", "vcut"])
def test_explicit_half_hole_hooks_equal_scoped_workflow(enabled, edge):
    board = half_board()
    expected = check(board, edge=edge, post_processors=post_processors(enabled))
    with castellated_policy(enabled):
        assert check(board, edge=edge) == expected
        with castellated_policy(not enabled):
            assert check(board, edge=edge) == check(board, edge=edge, post_processors=post_processors(not enabled))
        assert check(board, edge=edge) == expected
    assert not any(v["rule_id"].startswith("castellated_") for v in check(board)["violations"])


@pytest.mark.parametrize("method", ["recheck", "recheck_text", "recheck_silk_move", "recheck_moves"])
@pytest.mark.parametrize("enabled,edge", [(True, "cnc"), (False, "vcut"), (True, "vcut")])
def test_full_board_requirement_covers_all_incremental_entries(method, enabled, edge):
    board = half_board()
    hooks = post_processors(enabled)
    current = check(board, edge=edge, post_processors=hooks)["violations"]
    verifier = IncrementalCheck(board, edge=edge, post_processors=hooks)
    candidate = resized(board, dict(action="increase_pad_size", target="pad:0", after=[1.25, 1.25]))
    expected = check(candidate, edge=edge, post_processors=hooks)["violations"]
    if method == "recheck":
        result = verifier.recheck(board, candidate, current, "pad:0")
    elif method == "recheck_moves":
        result = verifier.recheck_moves(candidate)
    else:
        result = getattr(verifier, method)(candidate=candidate, current=current, target="text:0")
    assert result == expected
    if enabled:
        review, = [v for v in result if v["rule_id"] == "castellated_hole_review"]
        ring = next(c for c in review["checks"] if c["parameter"] == "retained_annular_ring")
        assert ring["measured_mm"] == pytest.approx(.25)


def test_generic_hook_defaults_to_full_board_and_captures_invocation_context():
    board = half_board()
    sizes = []

    def observe(candidate, findings, rules, process, edge):
        sizes.append((len(candidate.tracks), len(candidate.pads), len(candidate.texts)))
        return findings

    with post_processor_policy((PostProcessor(observe),)):
        verifier = IncrementalCheck(board)
    current = check(board)["violations"]
    assert verifier.recheck_text(board, current, "text:0") == current
    assert sizes == [(1, 1, 1)]


def test_plan_report_cache_cannot_cross_hook_policies():
    board = half_board()
    with castellated_policy(True):
        proposed = plan(board, max_auto_actions=0)
    with castellated_policy(False):
        fixed, audit = apply_plan(board, proposed, max_auto_actions=0)
        assert audit["violations_before"] == len(check(board)["violations"])
        assert audit["remaining_violations"] == check(fixed)["violations"]
        assert not any(v["rule_id"] == "castellated_hole_review" for v in audit["remaining_violations"])


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("edge", ["cnc", "vcut"])
def test_cli_limit_view_reapplies_hooks_without_losing_process_findings(enabled, edge):
    from types import SimpleNamespace

    from dfm_agent.cli import _check_board

    board = half_board()
    args = SimpleNamespace(rules=None, layers=2, copper="1oz", profile="auto", edge=edge,
                           process="standard", heuristics=False, tier="limit", project="test.eprj2",
                           process_option="castellated" if enabled else None)
    findings = _check_board(board, args)["violations"]
    reviews = [v for v in findings if v["rule_id"] == "castellated_hole_review"]
    conflicts = [v for v in findings if v["rule_id"] == "castellated_requires_cnc"]
    assert len(reviews) == int(enabled)
    assert len(conflicts) == int(edge == "vcut")
    assert all(v["severity"] == "error" for v in conflicts)
    assert all(v.get("tier") == "below_limit" for v in findings
               if not v["rule_id"].startswith("castellated_"))
    assert len({(v["rule_id"], v["object"]) for v in findings}) == len(findings)


def test_castellated_scope_retains_unrelated_hooks_without_duplicate_reviews():
    board = half_board()
    with post_processor_policy((marker("unrelated"),)), castellated_policy(True):
        with castellated_policy(True):
            findings = check(board)["violations"]
        assert sum(v["rule_id"] == "unrelated" for v in findings) == 1
        assert sum(v["rule_id"] == "castellated_hole_review" for v in findings) == 1
        assert len(get_post_processors()) == 2
    assert get_post_processors() == ()
