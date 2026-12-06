"""Half-hole recognition must prove geometry before replacing ordinary checks."""

import json
import subprocess
import sys
from copy import deepcopy
from types import SimpleNamespace

import pytest

from dfm_agent.models import Board, Pad
from dfm_agent.rules.castellated import candidates, castellated_policy, process_violations
from dfm_agent.rules.engine import check, load_rules

OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]


def pad(xy=(0, 5), hole=0.75, plated=True, shape="ROUND"):
    p = Pad("N", 12, xy, "ROUND", hole + .3, hole + .3, hole)
    p.plated = plated
    p.hole_shape = shape
    return p


def run(board, enabled=False, process="standard"):
    _, definitions = load_rules()
    rules = {r["kind"]: r for r in definitions}
    with castellated_policy(False):
        original = check(board)["violations"]
    with castellated_policy(enabled):
        return process_violations(board, original, rules, process)


def test_defaults_only_add_hint_and_never_mutate_geometry():
    board = Board(pads=[pad()], board_outline=OUTLINE)
    original = deepcopy(vars(board.pads[0]))
    findings = run(board)
    ordinary = [v for v in findings if v["rule_id"] in ("min_pth_annular_ring", "drill_to_board_edge")]
    assert len(ordinary) == 2
    assert all("--process-option castellated" in v["hint"] for v in ordinary)
    assert vars(board.pads[0]) == original


@pytest.mark.parametrize("xy,plated,shape", [((.1, 5), True, "ROUND"), ((0, 5), False, "ROUND"),
                                            ((0, 5), None, "ROUND"), ((0, 5), True, "UNKNOWN"),
                                            ((-1, 5), True, "ROUND"), ((0, 0), True, "ROUND")])
def test_uncertain_geometry_is_never_exempted(xy, plated, shape):
    board = Board(pads=[pad(xy, plated=plated, shape=shape)], board_outline=OUTLINE)
    assert not candidates(board)
    assert not any(v["rule_id"] == "castellated_hole_review" for v in run(board, True))


def test_open_outline_and_cutout_are_not_outer_half_holes():
    board = Board(pads=[pad()], board_outline=[[(0, 0), (0, 10)]])
    assert not candidates(board)
    board.board_outline = OUTLINE + [[(3, 3), (6, 3), (6, 6), (3, 6), (3, 3)]]
    board.pads = [pad((3, 4.5))]
    assert not candidates(board)


def test_slot_spine_crosses_edge_but_wall_only_intersection_does_not():
    p = pad((.1, 5), shape="SLOT")
    p.hole_width_mm, p.hole_height_mm, p.hole_rotation_degrees = 1.2, .75, 0
    board = Board(pads=[p], board_outline=OUTLINE)
    assert candidates(board)
    p.xy = (.3, 5)  # spine ends at .075; hole wall crosses, spine does not
    assert not candidates(board)


def test_offset_drill_uses_hole_center():
    p = pad((1, 5))
    p.hole_xy = (0, 5)
    assert candidates(Board(pads=[p], board_outline=OUTLINE))


@pytest.mark.parametrize("diameter,replaced", [(.5, True), (.5 - .5e-6, True), (.5 - 2e-6, False), (.3, False)])
def test_minimum_diameter_and_tolerance(diameter, replaced):
    board = Board(pads=[pad(hole=diameter)], board_outline=OUTLINE)
    findings = run(board, True)
    review = next(v for v in findings if v["rule_id"] == "castellated_hole_review")
    assert review["ordinary_checks_replaced"] is replaced
    assert any(v["rule_id"] == "drill_to_board_edge" for v in findings) is not replaced
    assert review["checks"][0]["status"] == ("pass" if replaced else "fail")


def test_spacing_is_wall_gap_and_retained_ring_has_own_source():
    board = Board(pads=[pad((0, 4)), pad((0, 5))], board_outline=OUTLINE)
    findings = [v for v in run(board, True) if v["rule_id"] == "castellated_hole_review"]
    assert len(findings) == 2
    for review in findings:
        checks = {c["parameter"]: c for c in review["checks"]}
        assert checks["hole_edge_spacing"]["measured_mm"] == pytest.approx(.25)
        assert checks["hole_edge_spacing"]["status"] == "fail"
        assert checks["retained_annular_ring"]["status"] == "fail"
        assert checks["retained_annular_ring"]["source"].endswith('server_guide_4068.html')
        assert review["tier"] == "process_review"


def test_policy_resets_and_fpc_keeps_ordinary_checks():
    assert not any(v["rule_id"] == "castellated_hole_review" for v in run(Board(pads=[pad()])))
    board = Board(pads=[pad()], board_outline=OUTLINE)
    review = next(v for v in run(board, True, "fpc") if v["rule_id"] == "castellated_hole_review")
    assert not review["ordinary_checks_replaced"]
    assert review["checks"] == []
    assert any(v["rule_id"] == "drill_to_board_edge" for v in run(board))


def test_cli_process_option_registered():
    p = subprocess.run([sys.executable, '-m', 'dfm_agent', 'check', '--help'],
                       capture_output=True, text=True, check=True)
    assert '--process-option' in p.stdout and 'castellated' in p.stdout
    _, rules = load_rules()
    rule = next(r for r in rules if r['kind'] == 'drill_edge')['castellated']
    assert json.dumps(rule) and rule['parameters']['min_hole_diameter_mm'] == .5


def test_cli_check_default_hints_and_enabled_replacement():
    from dfm_agent.cli import _check_board

    board = Board(pads=[pad(hole=0.5)], board_outline=OUTLINE)

    def args(option):
        return SimpleNamespace(
            rules=None, layers=2, copper="1oz", profile="auto", edge="cnc", process="standard",
            heuristics=False, tier="all", process_option=option, project="test.eprj2",
        )
    ordinary = _check_board(board, args(None))["violations"]
    assert len(ordinary) == 2
    assert all("hint" in item for item in ordinary)
    enabled = _check_board(board, args("castellated"))["violations"]
    assert len(enabled) == 1 and enabled[0]["rule_id"] == "castellated_hole_review"


def test_outside_center_keeps_ordinary_checks_despite_crossing_spine():
    p = pad((-.1, 5), shape="SLOT")
    p.hole_width_mm, p.hole_height_mm, p.hole_rotation_degrees = 1.2, .75, 0
    board = Board(pads=[p], board_outline=OUTLINE)
    assert candidates(board)
    findings = run(board, True)
    assert {v["rule_id"] for v in findings} >= {
        "drill_to_board_edge", "min_pth_annular_ring", "castellated_hole_review",
    }
    review = next(v for v in findings if v["rule_id"] == "castellated_hole_review")
    assert not review["ordinary_checks_replaced"]
    assert any(c["parameter"] == "outside_center_special_design" for c in review["checks"])
