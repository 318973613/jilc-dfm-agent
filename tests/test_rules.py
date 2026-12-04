import pytest

from dfm_agent.models import Board, Track
from dfm_agent.rules.engine import _grid_cell_size, check
from tests.fixtures.boards import clearance_board, ring_board, width_board


def test_track_width_flags_below_threshold_but_accepts_exact():
    violations = check(width_board())["violations"]
    assert [v["rule_id"] for v in violations] == ["min_track_width"]


def test_via_annular_ring_insufficient():
    assert any(v["rule_id"] == "min_via_annular_ring" for v in check(ring_board())["violations"])


def test_clearance_different_nets_only():
    violations = [v for v in check(clearance_board())["violations"] if v["rule_id"] == "min_clearance"]
    assert len(violations) == 1
    assert violations[0]["measured_mm"] == pytest.approx(0.05)


def test_shared_endpoint_with_unknown_net_is_not_reported():
    board = Board(
        tracks=[
            Track(0.2, 2, "", [(0, 0), (1, 0)]),
            Track(0.2, 2, "N1", [(1, 0), (1, 1)]),
        ]
    )
    assert not [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]


def test_track_beyond_outline_is_labeled_outside_board():
    board = Board(
        tracks=[Track(0.2, 1, "N", [(0, 0), (1, 0)])], board_outline=[[(0, 0.05), (1, 0.05), (1, 1), (0, 1), (0, 0.05)]]
    )
    violations = check(board)["violations"]
    assert violations[0]["rule_id"] == "outside_board"
    assert violations[0]["measured_mm"] < 0


def test_spatial_grid_cell_size_ignores_angle_threshold():
    rules = {
        "clearance": {"kind": "clearance", "threshold_mm": 0.127},
        "acute_angle": {"kind": "acute_angle", "threshold_mm": 90},
    }
    board = Board(tracks=[Track(0.2, 1, "A", [(0, 0), (1, 0)])])
    assert _grid_cell_size(rules, board.tracks) == pytest.approx(0.5)


def test_clearance_candidate_survives_grid_boundary_expansion():
    # The traces sit on opposite sides of a spatial-grid boundary while their
    # copper gap is below the rule limit.
    board = Board(
        tracks=[
            Track(0.2, 1, "A", [(0, 1.05), (1, 1.05)]),
            Track(0.2, 1, "B", [(0, 1.35), (1, 1.35)]),
        ]
    )
    violations = [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]
    assert len(violations) == 1
    assert violations[0]["measured_mm"] == pytest.approx(0.1)
