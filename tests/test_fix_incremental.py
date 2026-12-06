"""Compare complete findings and gate decisions after every candidate trial."""

import json

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.incremental import IncrementalCheck
from dfm_agent.models import Board, CopperPolygon, Pad, Text, Track, Via
from dfm_agent.rules.engine import check


def normalized(findings):
    return sorted(
        json.dumps(dict(v, object="/".join(sorted(v["object"].split("/")))), sort_keys=True) for v in findings
    )


def compare_trials(board, monkeypatch):
    original = IncrementalCheck.recheck
    trials = []

    def audited(self, before, candidate, current, target):
        actual = original(self, before, candidate, current, target)
        full = check(candidate, *self.args)["violations"]
        assert normalized(actual) == normalized(full), target
        trials.append(target)
        return actual

    with monkeypatch.context() as patch:
        patch.setattr(IncrementalCheck, "recheck", audited)
        proposed = plan(board)
        fixed, result = apply_plan(board, proposed)
    assert trials
    # A full-check implementation is an independent oracle for both decisions.
    with monkeypatch.context() as patch:
        patch.setattr(
            IncrementalCheck,
            "recheck",
            lambda self, before, candidate, current, target: check(candidate, *self.args)["violations"],
        )
        full_plan = plan(board)
        full_board, full_result = apply_plan(board, full_plan)
    assert proposed == full_plan
    assert result == full_result
    assert fixed.to_dict() == full_board.to_dict()


def test_bad_board_every_trial_matches_full_check(monkeypatch):
    compare_trials(Board.from_json("tests/fixtures/bad_board.json"), monkeypatch)


def test_quickstart_and_seeded_mutations_every_trial_match_full_check(monkeypatch):
    from benchmarks.mutate import EXAMPLE_ROOT, load_examples, mutate

    if not (EXAMPLE_ROOT / "示例工程_快速入门.eprj2").exists():
        pytest.skip(f"官方示例不存在：{EXAMPLE_ROOT}")
    boards = load_examples()
    compare_trials(boards["quickstart"], monkeypatch)
    for offset, base in enumerate(boards.values()):
        for seed in (20261204, 73):
            board, _ = mutate(base, seed + offset, 3)
            compare_trials(board, monkeypatch)


def test_connectivity_context_and_polygon_indices(monkeypatch):
    board = Board(
        tracks=[
            Track(0.08, 1, "A", [(0, 0), (0.5, 0)]),
            Track(0.08, 1, "A", [(0.5, 0.1), (0.9, 0.1)]),
            Track(0.2, 1, "A", [(0.9, 0.1), (10, 10)]),
        ],
        pads=[Pad("B", 12, (3, 3), "RECT", 0.7, 0.7, 0.5)],
        vias=[Via(0.3, 0.4, "A", (6, 6))],
        texts=[Text(3, (3, 3.7), "T", 0.1, 1)],
        copper_polygons=[
            CopperPolygon("X", 1, [[(50, 50), (51, 50), (51, 51), (50, 50)]]),
            CopperPolygon("B", 1, [[(0, 0.3), (1, 0.3), (1, 0.4), (0, 0.3)]]),
        ],
    )
    compare_trials(board, monkeypatch)


def test_default_unlimited_more_than_nine_actions():
    board = Board(tracks=[Track(0.08, 1, str(i), [(0, i * 3), (1, i * 3)]) for i in range(12)])
    fixed, result = apply_plan(board, plan(board))
    assert len(result["actions"]) == 12
    assert all(a["status"] == "applied" for a in result["actions"])
    assert not check(fixed)["violations"]


@pytest.mark.parametrize("limit", [0, 1, 4])
def test_explicit_budget_and_default_dont_truncate_findings(limit):
    board = Board(tracks=[Track(0.08, 1, str(i), [(0, i * 3), (1, i * 3)]) for i in range(9)])
    proposed = plan(board, max_auto_actions=limit)
    _, result = apply_plan(board, proposed, max_auto_actions=limit)
    assert len(result["actions"]) == 9
    assert sum(a["status"] == "applied" for a in result["actions"]) == limit


@pytest.mark.parametrize("limit", [-1, True, 1.5])
def test_invalid_budget(limit):
    with pytest.raises(ValueError):
        plan(Board(), max_auto_actions=limit)
    with pytest.raises(ValueError):
        apply_plan(Board(), {"actions": []}, max_auto_actions=limit)


def test_candidates_do_not_invoke_full_board_check(monkeypatch):
    import dfm_agent.fix.incremental as incremental

    board = Board(tracks=[Track(0.08, 1, str(i), [(0, i * 10), (1, i * 10)]) for i in range(30)])
    sizes = []
    original = incremental.check

    def measured(local, *args):
        sizes.append(len(local.tracks))
        return original(local, *args)

    monkeypatch.setattr(incremental, "check", measured)
    apply_plan(board, plan(board))
    assert len(sizes) == 60
    assert max(sizes) == 1


def test_empty_track_geometry_still_rechecks_width(monkeypatch):
    compare_trials(Board(tracks=[Track(0.08, 1, "N", [])]), monkeypatch)


def test_empty_baseline_keeps_unrelated_findings():
    board = Board(tracks=[
        Track(0.2, 1, "A", [(0, 0), (2, 0)]),
        Track(0.08, 1, "B", [(20, 0), (22, 0)]),
    ])
    verifier = IncrementalCheck(board)
    actual = verifier.recheck(board, board, [], "track:0")
    assert normalized(actual) == normalized(check(board)["violations"])
    assert any(v["object"] == "track:1" for v in actual)


def test_coordinate_edit_rechecks_non_size_rules_and_old_neighbors():
    from copy import deepcopy

    board = Board(tracks=[
        Track(0.2, 1, "A", [(0, 0), (0.5, 0)]),
        Track(0.2, 1, "A", [(0.5, 0), (0.9, 0)]),
        Track(0.08, 1, "B", [(30, 0), (32, 0)]),
    ])
    board.parser_info = {"regions": [{
        "id": "no-routing", "layer": 1, "prohibit_types": ["TRACK"],
        "rings": [[(9, -1), (12, -1), (12, 1), (9, 1), (9, -1)]],
    }]}
    candidate = deepcopy(board)
    candidate.tracks[0].points = [(10, 0), (11, 0), (10.5, 0.2)]
    current = check(board)["violations"]
    assert current  # Exercise coordinate invalidation with a populated baseline.
    actual = IncrementalCheck(board).recheck(board, candidate, current, "track:0")
    full = check(candidate)["violations"]
    assert normalized(actual) == normalized(full)
    assert any(v["rule_id"] == "isolated_short_trace" and v["object"] == "track:1" for v in full)
    assert any(v["rule_id"] == "keepout_violation" for v in full)
