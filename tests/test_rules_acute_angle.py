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


@pytest.mark.parametrize("branches", [1, 3])
def test_t_and_star_junctions_do_not_report(branches):
    board = angle_board(45)
    # Even a short third branch must count toward endpoint connectivity.
    board.tracks.extend(Track(0.2, 1, "N", [(0, 0), (-0.01, -i)]) for i in range(branches))

    assert check_acute_angles(board) == []
    assert check_acute_angles(board, {"min_length_width_ratio": 0}) == []


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("length", [0.1, 0.3, 0.399999])
def test_short_segments_on_either_trace_do_not_report(index, length):
    board = angle_board(45)
    x, y = board.tracks[index].points[-1]
    board.tracks[index].points[-1] = (x * length, y * length)

    assert check_acute_angles(board) == []
    assert len(check_acute_angles(board, {"min_length_width_ratio": 0})) == 1


def test_length_filter_uses_each_trace_width_and_is_configurable():
    board = angle_board(45)
    board.tracks[1].width = 0.6

    assert check_acute_angles(board) == []
    assert len(check_acute_angles(board, {"acute_angle": {"min_length_width_ratio": 1}})) == 1


def test_segment_exactly_twice_width_still_reports_real_acute_angle():
    board = angle_board(45)
    board.tracks[0].points[-1] = (0.4, 0)

    assert len(check_acute_angles(board)) == 1


def test_short_endpoint_segment_in_long_polyline_does_not_report():
    board = angle_board(45)
    board.tracks[0].points = [(0, 0), (0, 0), (0.1, 0), (10, 0)]

    assert check_acute_angles(board) == []


@pytest.mark.parametrize("net,layer", [("OTHER", 1), ("N", 2)])
def test_other_net_or_layer_does_not_change_connection_count(net, layer):
    board = angle_board(45)
    board.tracks.append(Track(0.2, layer, net, [(0, 0), (-1, 0)]))

    assert len(check_acute_angles(board)) == 1


def test_nearby_branch_within_endpoint_tolerance_suppresses_junction():
    board = angle_board(45)
    # Straddles spatial index cells; endpoint matching must keep its tolerance.
    board.tracks.append(Track(0.2, 1, "N", [(-0.5e-6, 0), (-1, 0)]))

    assert check_acute_angles(board) == []


def test_fieldtest_floating_point_right_angle_does_not_report():
    vertex = (31.850330, 5.194554)
    board = Board(tracks=[
        Track(0.1524, 2, "+2.5V", [vertex, (31.723330, 5.321554)]),
        Track(0.381, 2, "+2.5V", [vertex, (32.485330, 5.829554)]),
    ])

    # Disable the length filter to isolate the numerical regression.
    assert check_acute_angles(board, {"min_length_width_ratio": 0}) == []
    assert len(check_acute_angles(board, {
        "min_length_width_ratio": 0, "angle_tolerance_degrees": 0,
    })) == 1


@pytest.mark.parametrize("option", ["min_length_width_ratio", "angle_tolerance_deg", "angle_tolerance_degrees"])
@pytest.mark.parametrize("value", [-1, math.inf, math.nan])
def test_filter_settings_must_be_finite_and_non_negative(option, value):
    with pytest.raises(ValueError):
        check_acute_angles(angle_board(45), {option: value})


@pytest.mark.parametrize("reverse_points", [False, True])
@pytest.mark.parametrize("reverse_tracks", [False, True])
@pytest.mark.parametrize(
    "tracks, angle, still_reports_without_tolerance",
    [
        (
            [
                Track(0.3048, 1, "ILK_GATE", [(23.368, -8.55749876), (23.368, -10.287)]),
                Track(0.3048, 1, "ILK_GATE", [(23.368, -8.55749876), (21.2575013, -8.5575013)]),
            ],
            89.999931,
            True,
        ),
        (
            [
                Track(0.1524, 1, "AGND", [(24.20688072, -6.95735972), (24.20688072, -8.10133)]),
                Track(0.127, 1, "AGND", [(24.19076442, -5.87723742), (24.20688072, -8.10133)]),
            ],
            0.415171,
            False,
        ),
    ],
)
def test_fieldtest_review_false_positives(
    tracks, angle, still_reports_without_tolerance, reverse_points, reverse_tracks
):
    # DualBoard PCB 1:347/423 and PCB 2:21/2011, from the review table.
    board = Board(tracks=[Track(t.width, t.layer, t.net, list(t.points)) for t in tracks])
    if reverse_points:
        for track in board.tracks:
            track.points.reverse()
    if reverse_tracks:
        board.tracks.reverse()
    first, second = board.tracks
    common = next(point for point in first.points if point in second.points)
    rays = [next((x - common[0], y - common[1]) for x, y in t.points if (x, y) != common) for t in board.tracks]
    dot = sum(a * b for a, b in zip(*rays, strict=True))
    measured = math.degrees(math.acos(dot / math.prod(math.hypot(*ray) for ray in rays)))
    assert measured == pytest.approx(angle, abs=1e-6)
    assert check_acute_angles(board) == []
    assert len(check_acute_angles(board, {"angle_tolerance_deg": 0})) == int(still_reports_without_tolerance)


@pytest.mark.parametrize(
    "width, layer, net, points, angle",
    [
        (0.2032, 2, "3V3", [
            [(4.659884, -28.448), (4.659884, -29.718)],
            [(4.20888414, -28.89899986), (4.659884, -28.448)],
        ], 45),
        (0.1524, 1, "-2.5V", [
            [(31.724092, 6.415024), (32.004, 6.135116)],
            [(32.004, 6.135116), (32.004, 6.770116)],
        ], 45),
        (0.127, 15, "AGND", [
            [(15.6810202, -5.9557666), (15.72133, -8.10133)],
            [(15.72133, -8.10133), (14.70533, -8.10133)],
        ], 88.923681),
    ],
)
def test_fieldtest_review_real_acute_angles_still_report(width, layer, net, points, angle):
    board = Board(tracks=[Track(width, layer, net, ends) for ends in points])

    (finding,) = check_acute_angles(board)

    assert finding["angle_degrees"] == pytest.approx(angle, abs=1e-6)


@pytest.mark.parametrize("angle, count", [(89.989, 1), (89.99, 0), (89.999931, 0), (90, 0)])
def test_default_angle_tolerance_boundary(angle, count):
    assert len(check_acute_angles(angle_board(angle))) == count


def test_angle_tolerance_is_configurable_with_legacy_alias_and_nested_settings():
    board = angle_board(89.5)

    assert check_acute_angles(board, {"acute_angle": {"angle_tolerance_deg": 1}}) == []
    assert check_acute_angles(board, {"angle_tolerance_degrees": 1}) == []
    assert len(check_acute_angles(board, {"angle_tolerance_deg": 0, "angle_tolerance_degrees": 1})) == 1


@pytest.mark.parametrize("angle", [0, 0.4])
def test_overlap_uses_common_length_and_both_half_widths(angle):
    board = angle_board(angle)
    board.tracks[0].width = 0.001
    board.tracks[1].width = 0.02
    x, y = board.tracks[1].points[-1]
    board.tracks[1].points[-1] = (100 * x, 100 * y)

    assert check_acute_angles(board) == []


def test_nearly_parallel_traces_that_separate_still_report():
    board = angle_board(0.4)
    for track in board.tracks:
        track.points[-1] = tuple(100 * value for value in track.points[-1])

    assert len(check_acute_angles(board)) == 1
