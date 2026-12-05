import json

import pytest

from dfm_agent.models import Board, Pad, Via
from dfm_agent.rules.engine import check, load_rules

OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]


def findings(board, rule_id, **kwargs):
    return [v for v in check(board, **kwargs)["violations"] if v["rule_id"] == rule_id]


@pytest.mark.parametrize("pair", ["via-via", "pad-pad", "via-pad"])
def test_drill_spacing_violation_and_evidence(pair):
    # Unequal diameters .2/.4, centers .4 apart: wall gap = .4-.1-.2 = .1.
    if pair == "via-via":
        board = Board(vias=[Via(0.2, 0.6, "N", (1, 2), 1), Via(0.4, 0.8, "N", (1.4, 2), 2)])
    elif pair == "pad-pad":
        board = Board(pads=[Pad("N", 12, (1, 2), hole=0.2), Pad("N", 12, (1.4, 2), hole=0.4)])
    else:
        board = Board(vias=[Via(0.2, 0.6, "N", (1, 2))], pads=[Pad("N", 12, (1.4, 2), hole=0.4)])
    rule_id = "via_hole_spacing" if pair == "via-via" else "pth_hole_spacing"
    (v,) = findings(board, rule_id)
    assert v["measured_mm"] == pytest.approx(0.1)
    assert v["threshold_mm"] == (0.254 if pair == "via-via" else 0.45)
    assert v["severity"] == "error"
    assert v["source"] == "https://www.jlc.com/portal/1/serviceGuide"
    assert v["location"] == (1.4, 2)
    assert v["object"] == "/".join(o["object_id"] for o in v["objects"])
    assert [o["location"] for o in v["objects"]] == [(1.4, 2), (1, 2)]
    assert [o["hole_diameter_mm"] for o in v["objects"]] == [0.4, 0.2]


@pytest.mark.parametrize("offset,expected", [(0, False), (-0.5e-6, False), (-2e-6, True), (0.1, False)])
@pytest.mark.parametrize("pads", [False, True])
def test_drill_spacing_threshold_and_tolerance(offset, expected, pads):
    threshold = 0.45 if pads else 0.254
    pitch = 0.3 + threshold + offset
    if pads:
        board = Board(pads=[Pad("", 12, (0, 0), hole=0.2), Pad("", 12, (pitch, 0), hole=0.4)])
    else:
        board = Board(vias=[Via(0.2, 0.6, "", (0, 0)), Via(0.4, 0.8, "", (pitch, 0))])
    assert bool(findings(board, "pth_hole_spacing" if pads else "via_hole_spacing")) == expected


@pytest.mark.parametrize("kind", ["via", "pad"])
def test_drill_edge_violation_and_evidence(kind):
    # Center .35 from left edge, hole radius .1: wall gap .25 (copper differs).
    kwargs = {"vias": [Via(0.2, 0.6, "", (0.35, 5))]} if kind == "via" else {
        "pads": [Pad("", 12, (0.35, 5), hole=0.2)]
    }
    (v,) = findings(Board(board_outline=OUTLINE, **kwargs), "drill_to_board_edge")
    assert v["measured_mm"] == pytest.approx(0.25)
    assert v["threshold_mm"] == 0.3
    assert v["location"] == (0.35, 5)
    assert v["object_id"] == v["object"] == f"{kind}:0"
    assert v["hole_diameter_mm"] == 0.2
    assert {tuple(p) for p in v["edge_segment_mm"]} == {(0, 0), (0, 10)}
    assert v["source"] == "approximation:copper_to_board_edge"
    assert "unverified" in v["approximation"] and "待核实" in v["message"]


@pytest.mark.parametrize("kind", ["via", "pad"])
@pytest.mark.parametrize("edge,threshold", [("cnc", 0.3), ("vcut", 0.4)])
@pytest.mark.parametrize("offset,expected", [(0, False), (-0.5e-6, False), (-2e-6, True), (0.2, False)])
def test_drill_edge_threshold_and_tolerance(kind, edge, threshold, offset, expected):
    xy = (threshold + 0.1 + offset, 5)
    board = Board(board_outline=OUTLINE)
    if kind == "via":
        board.vias = [Via(0.2, 0.8, "", xy)]
    else:
        board.pads = [Pad("", 12, xy, hole=0.2)]
    assert bool(findings(board, "drill_to_board_edge", edge=edge)) == expected


def test_drill_edge_reuses_custom_copper_threshold(tmp_path):
    _, rules = load_rules()
    copper_rule = next(r for r in rules if r["kind"] == "edge_clearance")
    copper_rule["threshold_mm"] = 0.65
    copper_rule.pop("edge_thresholds_mm", None)
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    board = Board(board_outline=OUTLINE, vias=[Via(0.2, 0.6, "", (0.6, 5))])
    (v,) = findings(board, "drill_to_board_edge", rules_path=path)
    assert v["threshold_mm"] == 0.65
    assert v["measured_mm"] == 0.5


def test_drill_edge_missing_outline_and_non_drilled_pads():
    board = Board(vias=[Via(0.2, 0.6, "", (0.1, 5))])
    assert not findings(board, "drill_to_board_edge")
    board.board_outline = [[(0, 0), (10, 0)]]
    assert not findings(board, "drill_to_board_edge")
    board.board_outline = OUTLINE
    board.vias = []
    board.pads = [Pad("", 1, (0.1, 5), hole=h) for h in (None, 0, -0.1)]
    assert not findings(board, "drill_to_board_edge")


def test_drill_edge_holes_islands_and_outside():
    cutout = [(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]
    island = [(20, 0), (30, 0), (30, 10), (20, 10), (20, 0)]
    board = Board(
        board_outline=OUTLINE + [cutout, island],
        vias=[Via(0.2, 0.6, "", xy) for xy in [(3.7, 5), (5, 5), (-1, 5), (25, 5)]],
    )
    v = findings(board, "drill_to_board_edge")
    assert [x["object_id"] for x in v] == ["via:0", "via:1", "via:2"]
    assert [x["measured_mm"] for x in v] == pytest.approx([0.2, -1.1, -1.1])
