"""Check reuse must preserve gate decisions and exact project bytes."""

import json
from copy import deepcopy

import pytest

from benchmarks.perf_eprj3 import fix_copy, hashes, make_project
from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.planner import _CheckedPlan
from dfm_agent.models import Board, Track
from dfm_agent.rules.engine import check
from dfm_agent.writer import eprj3


def test_copy_bytes_match_original_full_check_pipeline(tmp_path, monkeypatch):
    source = make_project(tmp_path / "source", 100)
    original = hashes(source)

    def full_targets(board, actions, rules, layers, copper, profile, edge, process):
        return {
            (v["rule_id"], v["object"])
            for v in check(board, rules, layers, copper, profile, edge, process)["violations"]
        }

    with monkeypatch.context() as patch:
        patch.setattr(_CheckedPlan, "initial_report", lambda *args: None)
        patch.setattr(eprj3, "_remaining_targets", full_targets)
        baseline = fix_copy(source, tmp_path / "baseline")
    optimized = fix_copy(source, tmp_path / "optimized")
    assert baseline["verification"] == optimized["verification"]
    assert hashes(tmp_path / "baseline") == hashes(tmp_path / "optimized")
    assert hashes(source) == original


def test_unchanged_plan_avoids_duplicate_initial_check(monkeypatch):
    import dfm_agent.fix.apply as apply

    board = Board(tracks=[Track(0.08, 1, "A", [(0, 0), (2, 0)])])
    proposed = plan(board)
    calls = []

    def measured(*args, **kwargs):
        calls.append(args[0])
        return check(*args, **kwargs)

    monkeypatch.setattr(apply, "check", measured)
    apply_plan(board, proposed)
    assert len(calls) == 1  # Keep the independent final safety check.
    assert json.loads(json.dumps(proposed)) == dict(proposed)


@pytest.mark.parametrize("change", ["geometry", "metadata", "options", "rules"])
def test_stale_initial_report_is_never_reused(tmp_path, change):
    from pathlib import Path

    import dfm_agent.rules.engine as engine

    rule_file = tmp_path / "rules.json"
    rule_file.write_bytes(Path(engine.__file__).with_name("jlc_default.json").read_bytes())
    board = Board(tracks=[Track(0.08, 1, "A", [(0, 0), (2, 0)])])
    proposed = plan(board, str(rule_file))
    options = {"rules_path": str(rule_file)}
    if change == "geometry":
        board.tracks[0].width = 0.3
    elif change == "metadata":
        board.extra = ["changed"]
    elif change == "options":
        options["copper"] = "2oz"
    else:
        config = json.loads(rule_file.read_text())
        for rule in config["rules"]:
            rule["threshold_mm"] *= 2
        rule_file.write_text(json.dumps(config))
    cached_board, cached = apply_plan(board, proposed, **options)
    full_board, full = apply_plan(board, dict(proposed), **options)
    assert cached == full
    assert cached_board.to_dict() == full_board.to_dict()
    assert proposed.initial_report(
        board, (str(rule_file), 2, options.get("copper", "1oz"), None, "cnc", "standard")
    ) is None


def test_writer_target_recheck_uses_global_ids_and_reparsed_dimensions():
    board = Board(tracks=[Track(0.3, 1, "A", [(0, 0), (2, 0)]), Track(0.08, 1, "B", [(0, 4), (2, 4)])])
    actions = [{"target": "track:1", "action": "widen_track"}]
    remaining = eprj3._remaining_targets(board, actions, None, 2, "1oz", None, "cnc", "standard")
    assert ("min_track_width", "track:1") in remaining
    repaired = deepcopy(board)
    repaired.tracks[1].width = 0.3
    assert ("min_track_width", "track:1") not in eprj3._remaining_targets(
        repaired, actions, None, 2, "1oz", None, "cnc", "standard"
    )
