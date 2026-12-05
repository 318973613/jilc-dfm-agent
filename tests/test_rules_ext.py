import random
import time

import pytest

from dfm_agent.models import Board, CopperPolygon, Pad, Text, Track, Via
from dfm_agent.rules.engine import check


def ids(board):
    return {v["rule_id"] for v in check(board)["violations"]}


def test_via_spacing_positive_and_negative():
    assert "via_hole_spacing" in ids(Board(vias=[Via(0.2, 0.4, "", (0, 0)), Via(0.2, 0.4, "", (0.35, 0))]))
    assert "via_hole_spacing" not in ids(Board(vias=[Via(0.2, 0.4, "", (0, 0)), Via(0.2, 0.4, "", (1, 0))]))


def test_pad_track_clearance_positive_and_negative():
    assert "pad_track_clearance" in ids(
        Board(pads=[Pad("A", 1, (0, 0))], tracks=[Track(0.2, 1, "B", [(0, 0.3), (2, 0.3)])])
    )
    assert "pad_track_clearance" not in ids(
        Board(pads=[Pad("A", 1, (0, 0))], tracks=[Track(0.2, 1, "B", [(0, 2), (2, 2)])])
    )


def test_silkscreen_pad_overlap_positive_and_negative():
    assert "silk_pad_overlap" in ids(Board(pads=[Pad("", 1, (0, 0))], texts=[Text(3, (0, 0), "R1", 1, 1)]))
    assert "silk_pad_overlap" not in ids(Board(pads=[Pad("", 1, (0, 0))], texts=[Text(3, (3, 3), "R1", 1, 1)]))


def test_via_edge_positive_and_negative():
    outline = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]
    assert "via_board_edge" in ids(Board(vias=[Via(0.2, 0.4, "", (0.3, 5))], board_outline=outline))
    assert "via_board_edge" not in ids(Board(vias=[Via(0.2, 0.4, "", (2, 5))], board_outline=outline))


def test_acute_angle_not_in_default_violations():
    # 旧版把 135° 内角（45° 折线）误报为锐角；锐角检查已改为 --heuristics 可选启发式。
    assert "acute_trace_angle" not in ids(Board(tracks=[Track(0.2, 1, "N", [(0, 0), (1, 0), (1.5, 0.5)])]))
    assert "acute_trace_angle" not in ids(Board(tracks=[Track(0.2, 1, "N", [(0, 0), (1, 0), (1, 1)])]))


def test_isolated_trace_positive_and_negative():
    assert "isolated_short_trace" in ids(Board(tracks=[Track(0.2, 1, "N", [(0, 0), (0.5, 0)])]))
    assert "isolated_short_trace" not in ids(Board(tracks=[Track(0.2, 1, "N", [(0, 0), (2, 0)])]))


def test_grid_2000_track_performance():
    rng = random.Random(17)
    tracks = [
        Track(0.15, 1, str(i % 2), [(i * 3.0, rng.random() * 100), (i * 3.0 + 1, rng.random() * 100)])
        for i in range(2000)
    ]
    start = time.perf_counter()
    check(Board(tracks=tracks))
    elapsed = time.perf_counter() - start
    assert elapsed < 3


def test_isolated_endpoint_inside_pad_via_and_actual_copper():
    track = Track(0.1, 1, "N", [(0, 0), (0.5, 0)])
    for extra in [
        dict(pads=[Pad("N", 1, (0.2, 0), "RECT", 0.6, 0.4)]),
        dict(vias=[Via(0.2, 0.6, "N", (0.2, 0))]),
        dict(pours=[dict(net="N", layer=1, points=[(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)])]),
        dict(
            pours=[dict(net="N", layer=1, filled=False, fill_points=[[[(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]]])]
        ),
    ]:
        assert "isolated_short_trace" not in ids(Board(tracks=[track], **extra))
    assert "isolated_short_trace" in ids(Board(tracks=[track], pads=[Pad("OTHER", 1, (0, 0), "RECT", 1, 1)]))
    assert "isolated_short_trace" in ids(Board(tracks=[track], pads=[Pad("N", 2, (0, 0), "RECT", 1, 1)]))


def test_pour_hole_and_unfilled_boundary_do_not_connect():
    outer = [(-2, -2), (2, -2), (2, 2), (-2, 2), (-2, -2)]
    hole = [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
    track = Track(0.1, 1, "N", [(0, 0), (0.5, 0)])
    for pour in [dict(net="N", layer=1, points=[outer, hole]), dict(net="N", layer=1, filled=False, points=outer)]:
        assert "isolated_short_trace" in ids(Board(tracks=[track], pours=[pour]))


def test_short_trace_endpoint_on_segment_interior_connects():
    b = Board(tracks=[Track(0.1, 1, "N", [(0, 0), (0.5, 0)]), Track(0.1, 1, "N", [(0, -2), (0, 2)])])
    assert "isolated_short_trace" not in ids(b)


def test_board_edge_disconnected_outlines_and_outside_detection():
    left = [(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]
    right = [(10, 0), (14, 0), (14, 4), (10, 4), (10, 0)]
    b = Board(board_outline=[left, right], tracks=[Track(0.2, 1, "N", [(11, 1), (13, 1)])])
    assert not {"outside_board", "copper_to_board_edge"} & ids(b)
    b.tracks = [Track(0.2, 1, "N", [(5, 1), (7, 1)])]
    assert "outside_board" in ids(b)
    b.tracks = [Track(0.2, 1, "N", [(0.3, 1), (0.3, 3)])]
    v = [v for v in check(b)["violations"] if v["rule_id"] == "copper_to_board_edge"]
    assert len(v) == 1 and abs(v[0]["measured_mm"] - 0.2) < 1e-8


def test_only_silkscreen_layers_use_verified_font_thresholds():
    b = Board(
        texts=[
            Text(13, (100, 100), "doc", 0.01, 0),
            Text(1, (0, 0), "copper", 0.01, 0),
            Text(3, (0, 0), "small", 0.14, 0.9),
            Text(4, (0, 0), "exact", 0.15, 1),
        ]
    )
    v = check(b)["violations"]
    assert [x["rule_id"] for x in v] == ["min_silk_width", "min_silk_height"]
    assert all(x["object"] == "text:2" and x["source"] == "https://www.jlc.com/portal/1/serviceGuide" for x in v)


def test_unknown_native_pour_path_is_not_connection_evidence():
    b = Board(
        tracks=[Track(0.1, 1, "N", [(0, 0), (0.5, 0)])], pours=[dict(net="N", layer=1, path=["R", -1, 1, 2, 2, 0, 0])]
    )
    assert "isolated_short_trace" in ids(b)


def test_track_polygon_clearance_matches_hand_calculation_and_same_net_exemption():
    square = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    polygon = CopperPolygon("FILL_NET", 1, [square], source_id="fill-a")
    board = Board(copper_polygons=[polygon], tracks=[Track(0.1, 1, "TRACE_NET", [(-1, 1.1), (2, 1.1)])])
    findings = [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]
    assert len(findings) == 1
    assert findings[0]["object"] == "track:0/fill:fill-a"
    assert findings[0]["measured_mm"] == pytest.approx(0.05)
    board.tracks[0].net = "FILL_NET"
    assert not [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]


def test_polygon_polygon_clearance_and_same_net_exemption():
    first = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    second = [(1.1, 0), (2.1, 0), (2.1, 1), (1.1, 1), (1.1, 0)]
    board = Board(
        copper_polygons=[
            CopperPolygon("A", 1, [first], source_id="a"),
            CopperPolygon("B", 1, [second], kind="teardrop", source_id="b"),
        ]
    )
    findings = [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]
    assert len(findings) == 1
    assert findings[0]["object"] == "fill:a/teardrop:b"
    assert findings[0]["measured_mm"] == pytest.approx(0.1)
    board.copper_polygons[1].net = "A"
    assert not [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]


def test_polygon_board_edge_clearance_and_outside_detection():
    outline = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]
    inside = [(0.2, 2), (1, 2), (1, 3), (0.2, 3), (0.2, 2)]
    board = Board(board_outline=outline, copper_polygons=[CopperPolygon("N", 1, [inside], source_id="edge")])
    edge = [v for v in check(board)["violations"] if v["rule_id"] == "copper_to_board_edge"]
    assert len(edge) == 1 and edge[0]["object"] == "fill:edge"
    assert edge[0]["measured_mm"] == pytest.approx(0.2)
    outside = [(-0.5, 2), (1, 2), (1, 3), (-0.5, 3), (-0.5, 2)]
    board.copper_polygons = [CopperPolygon("N", 1, [outside], source_id="outside")]
    assert any(v["rule_id"] == "outside_board" and v["object"] == "fill:outside" for v in check(board)["violations"])


def test_polygon_provides_same_net_short_trace_connectivity():
    square = [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]
    board = Board(
        tracks=[Track(0.1, 1, "N", [(0, 0), (0.5, 0)])],
        copper_polygons=[CopperPolygon("N", 1, [square], kind="teardrop")],
    )
    assert "isolated_short_trace" not in ids(board)
