import math

import pytest

from dfm_agent.models import Board, Track
from dfm_agent.rules.acute_angle import check_acute_angles


def angle_board(degrees, *, net="N", layer=1):
    radians = math.radians(degrees)
    return Board(
        tracks=[
            Track(0.2, layer, net, [(0, 0), (1, 0)]),
            Track(0.2, layer, net, [(0, 0), (math.cos(radians), math.sin(radians))]),
        ]
    )


def test_reports_acute_angle_with_vertex_angle_and_both_trace_ids():
    (finding,) = check_acute_angles(angle_board(60), {})

    assert finding["location"] == finding["vertex"] == (0, 0)
    assert finding["angle_degrees"] == pytest.approx(60)
    assert finding["threshold_degrees"] == 90
    assert finding["track_ids"] == ["track:0", "track:1"]


@pytest.mark.parametrize("degrees", [90, 120])
def test_right_and_obtuse_angles_do_not_report(degrees):
    assert check_acute_angles(angle_board(degrees), {}) == []


def test_different_networks_do_not_report():
    board = angle_board(45)
    board.tracks[1].net = "OTHER"

    assert check_acute_angles(board, {}) == []


def test_threshold_can_be_configured_and_layer_must_match():
    assert check_acute_angles(angle_board(70), {"threshold_degrees": 60}) == []
    board = angle_board(45)
    board.tracks[1].layer = 2

    assert check_acute_angles(board, {"threshold_degrees": 60}) == []


def test_unknown_networks_and_non_endpoint_crossings_do_not_report():
    unknown = angle_board(45, net="")
    crossing = Board(
        tracks=[
            Track(0.2, 1, "N", [(-1, 0), (1, 0)]),
            Track(0.2, 1, "N", [(0, -1), (0, 1)]),
        ]
    )

    assert check_acute_angles(unknown, {}) == []
    assert check_acute_angles(crossing, {}) == []


def test_threshold_validation():
    with pytest.raises(ValueError):
        check_acute_angles(angle_board(45), {"threshold_degrees": 0})
