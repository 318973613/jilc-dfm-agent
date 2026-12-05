"""Real pad outlines: board coordinates, concavity, contact and legacy fallback."""

from copy import deepcopy

import pytest

from dfm_agent.models import Board, CopperPolygon, Pad, Text, Track, Via
from dfm_agent.rules.engine import _copper_rings, _polygon_distance, _segment_polygon_distance, check
from dfm_agent.rules.manufacturing import _pad_gap


@pytest.fixture(params=["rotated", "concave"])
def geometry(request):
    if request.param == "rotated":
        # A square rotated 45 degrees; polygon is already in board space.
        return Pad("A", 1, (0, 0), "POLY", 4, 4,
                   polygon=[(0, 2), (2, 0), (0, -2), (-2, 0)], rotation_degrees=45), (1.3, 1.3), (1.05, 1.05)
    # The pad center/bounding box is in the empty notch of an L, not copper.
    return Pad("A", 1, (2, 2), "POLY", 4, 4,
               polygon=[(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]), (2, 2), (1.1, 2)


def findings(board, rule):
    return [v for v in check(board)["violations"] if v["rule_id"] == rule]


@pytest.mark.parametrize("rule", ["pad_track_clearance", "min_clearance", "silk_pad_overlap"])
def test_polygon_avoids_envelope_false_positive_but_keeps_real_violation(geometry, rule):
    pad, safe, near = geometry

    def board_at(point):
        if rule == "silk_pad_overlap":
            return Board(pads=[pad], texts=[Text(3, point, "R", .1, 1)])
        return Board(pads=[pad], tracks=[Track(.1, 1, "B", [point, (point[0], point[1] + .05)])])

    assert not findings(board_at(safe), rule)
    hit, = findings(board_at(near), rule)
    expected = (0.1 / 2**.5 if pad.rotation_degrees else .1) - .05
    assert hit["measured_mm"] == pytest.approx(expected, abs=1e-6)
    if rule != "silk_pad_overlap":
        assert "approximation" not in hit
    else:
        assert "glyph" in hit["approximation"]
    # Confirm that these safe cases really triggered the former approximation.
    legacy = board_at(safe)
    legacy.pads = [deepcopy(pad)]
    legacy.pads[0].polygon = []
    if rule == "min_clearance":
        assert not findings(legacy, rule)  # This checkout had no pad pairs.
    else:
        assert findings(legacy, rule)


@pytest.mark.parametrize("partner", ["pad", "polygon", "via"])
def test_min_clearance_polygon_partners(geometry, partner):
    pad, safe, near = geometry
    for point, expected in [(safe, False), (near, True)]:
        x, y = point
        square = [(x-.025, y-.025), (x+.025, y-.025), (x+.025, y+.025), (x-.025, y+.025)]
        board = Board(pads=[pad])
        if partner == "pad":
            board.pads.append(Pad("B", 1, point, "POLY", .05, .05, polygon=square))
        elif partner == "polygon":
            board.copper_polygons.append(CopperPolygon("B", 1, [square]))
        else:
            board.vias.append(Via(.02, .1, "B", point, 1))
        assert bool(findings(board, "min_clearance")) == expected
        if partner == "pad":
            # Pair ordering must not alter geometry or duplicate findings.
            board.pads.reverse()
            assert len(findings(board, "min_clearance")) == int(expected)


@pytest.mark.parametrize("shape", ["RECT", "ROUND", "OVAL"])
def test_polygon_gap_to_analytic_pad_in_concave_notch(shape):
    pad = Pad("A", 1, (2, 2), "POLY", 4, 4,
              polygon=[(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)])
    other = Pad("B", 1, (2, 2), shape, .2, .2)
    assert _pad_gap(pad, other) == pytest.approx(.9)
    assert not findings(Board(pads=[pad, other]), "min_clearance")
    other.xy = (1.15, 2)
    assert _pad_gap(pad, other) == pytest.approx(.05)
    assert findings(Board(pads=[pad, other]), "min_clearance")[0]["measured_mm"] == pytest.approx(.05)


@pytest.mark.parametrize("closed", [False, True])
def test_concave_segments_containment_crossing_and_closing_edge(closed):
    outline = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]
    rings = _copper_rings(outline + ([outline[0]] if closed else []))
    assert _segment_polygon_distance((2, 2), (3, 2), rings) == pytest.approx(1)
    assert _segment_polygon_distance((.5, 2), (.5, 3), rings) == 0  # contained
    assert _segment_polygon_distance((-1, 2), (2, 2), rings) == 0  # crosses closing edge
    assert _segment_polygon_distance((-1, 4), (0, 4), rings) == 0  # touches vertex
    inner = _copper_rings([(.2, 2), (.8, 2), (.8, 3), (.2, 3)])
    assert _polygon_distance(rings, inner) == _polygon_distance(inner, rings) == 0
    # Intersections without either polygon containing the other's vertices.
    horizontal = _copper_rings([(-2, -.1), (2, -.1), (2, .1), (-2, .1)])
    vertical = _copper_rings([(-.1, -2), (.1, -2), (.1, 2), (-.1, 2)])
    assert _polygon_distance(horizontal, vertical) == 0


@pytest.mark.parametrize("partner", ["track", "pad", "polygon", "via"])
@pytest.mark.parametrize("exemption", ["net", "layer"])
def test_polygon_clearance_net_and_layer_exemptions(partner, exemption):
    pad = Pad("A", 1, (0, 0), "POLY", 1, 1, polygon=[(-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)])
    net, layer = ("A", 1) if exemption == "net" else ("B", 2)
    board = Board(pads=[pad])
    if partner == "track":
        board.tracks = [Track(.1, layer, net, [(0, 0), (1, 0)])]
    elif partner == "pad":
        board.pads.append(Pad(net, layer, (0, 0), "RECT", .1, .1))
    elif partner == "polygon":
        board.copper_polygons = [CopperPolygon(net, layer, [[(0, 0), (.1, 0), (.1, .1)]])]
    else:
        board.vias = [Via(.1, .3, net, (0, 0), layer)]
    assert not findings(board, "min_clearance")
    assert not findings(board, "pad_track_clearance")


@pytest.mark.parametrize("gap,expected", [(.127, False), (.127-.5e-6, False), (.127-2e-6, True), (0, True)])
def test_polygon_track_threshold_and_missing_dimensions(gap, expected):
    # A non-central edge, no pad dimensions, reversed winding and a closed ring.
    pad = Pad("A", 12, (99, 99), "POLY", polygon=[(0, 0), (0, 1), (1, 1), (1, 0), (0, 0)])
    x = 1 + .05 + gap
    board = Board(pads=[pad], tracks=[Track(.1, 2, "B", [(x, .2), (x, .8)])])
    for rule in ("pad_track_clearance", "min_clearance"):
        hits = findings(board, rule)
        assert bool(hits) == expected
        if expected:
            assert hits[0]["measured_mm"] == pytest.approx(gap, abs=1e-6)


def test_no_polygon_keeps_existing_min_clearance_coverage():
    board = Board(pads=[Pad("A", 1, (0, 0), "RECT", 1, 1), Pad("B", 1, (0, 0), "RECT", 1, 1)],
                  tracks=[Track(.1, 1, "B", [(0, 0), (1, 0)])])
    assert findings(board, "pad_track_clearance")
    assert not findings(board, "min_clearance")
