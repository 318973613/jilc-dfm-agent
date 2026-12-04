import json
import subprocess
import sys

import pytest

from dfm_agent.models import Board, Pad, Text, Track, Via
from dfm_agent.rules.engine import check, load_rules


@pytest.mark.parametrize(
    "profile,width,hole,diameter",
    [("2layer", 0.127, 0.3, 0.5), ("4layer", 0.09, 0.2, 0.45), ("6layer", 0.09, 0.2, 0.45)],
)
def test_profile_limits_and_exact_boundaries(profile, width, hole, diameter):
    b = Board(tracks=[Track(width, 1, "A", [(0, 0), (2, 0)])], vias=[Via(hole, diameter, "A", (5, 5))])
    assert not check(b, profile=profile)["violations"]
    b.tracks[0].width -= 0.001
    b.vias[0].diameter -= 0.001
    b.vias[0].hole -= 0.001
    ids = {v["rule_id"] for v in check(b, profile=profile)["violations"]}
    assert {"min_track_width", "min_via_hole", "min_via_annular_ring"} <= ids
    # Larger drills still require the absolute minimum outer diameter.
    b.vias = [Via(hole + 0.1, diameter - 0.01, "A", (5, 5))]
    assert "min_via_annular_ring" in {v["rule_id"] for v in check(b, profile=profile)["violations"]}


def test_via_hole_threshold_has_one_micrometre_conversion_tolerance():
    for hole in (0.3, 0.3 - 0.5e-6):
        ids = {v["rule_id"] for v in check(Board(vias=[Via(hole, 0.8, "A", (0, 0))]))["violations"]}
        assert "min_via_hole" not in ids
    ids = {v["rule_id"] for v in check(Board(vias=[Via(0.3 - 1.1e-6, 0.8, "A", (0, 0))]))["violations"]}
    assert "min_via_hole" in ids


def test_clearance_and_copper_override():
    b = Board(tracks=[Track(0.1, 1, "A", [(0, 0), (2, 0)]), Track(0.1, 1, "B", [(0, 0.2), (2, 0.2)])])
    assert "min_clearance" in {v["rule_id"] for v in check(b)["violations"]}
    assert not check(b, profile="4layer")["violations"]
    _, rules = load_rules(profile="6layer", copper="2oz")
    assert all(r["threshold_mm"] == 0.2 for r in rules if r["kind"] in ("track_width", "clearance"))


@pytest.mark.parametrize("edge,expected", [("cnc", False), ("vcut", True)])
def test_edge_process_for_tracks_and_vias(edge, expected):
    b = Board(
        board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
        tracks=[Track(0.2, 1, "A", [(0.45, 2), (0.45, 4)])],
        vias=[Via(0.3, 0.5, "A", (0.60, 6))],
    )
    ids = {v["rule_id"] for v in check(b, edge=edge)["violations"]}
    assert ("copper_to_board_edge" in ids) == expected
    assert ("via_board_edge" in ids) == expected


def test_all_hole_pair_types_and_boundaries():
    for kind in ("via", "mixed", "pad"):

        def board(gap, kind=kind):
            a, b = (0, 0), (0.3 + gap, 0)
            if kind == "via":
                return Board(vias=[Via(0.3, 0.5, "", a), Via(0.3, 0.5, "", b)])
            if kind == "mixed":
                return Board(vias=[Via(0.3, 0.5, "", a)], pads=[Pad("", 12, b, hole=0.3)])
            return Board(pads=[Pad("", 12, a, hole=0.3), Pad("", 12, b, hole=0.3)])

        limit = 0.254 if kind == "via" else 0.45
        rule = "via_hole_spacing" if kind == "via" else "pth_hole_spacing"
        assert rule not in {v["rule_id"] for v in check(board(limit))["violations"]}
        assert rule in {v["rule_id"] for v in check(board(limit - 0.001))["violations"]}


def test_pth_ring_and_silk_proximity():
    b = Board(pads=[Pad("", 1, (0, 0), "RECT", 1, 1, 0.5)], texts=[Text(3, (0.65, 0), "R", 0.15, 1)])
    v = check(b)["violations"]
    assert "min_pth_annular_ring" not in {x["rule_id"] for x in v}
    assert any(x["rule_id"] == "silk_pad_overlap" and 0 < x["measured_mm"] < 0.15 and "approximation" in x for x in v)
    b.pads[0].width = 0.99
    assert "min_pth_annular_ring" in {v["rule_id"] for v in check(b)["violations"]}


def test_zero_diameter_pad_hole_is_not_a_drill():
    # The parser normalizes format-specific empty-hole markers to zero.
    board = Board(
        pads=[
            Pad("", 1, (0, 0), "RECT", 0.2, 0.2, 0),
            Pad("", 1, (0.1, 0), "RECT", 0.2, 0.2, 0),
        ]
    )
    ids = {v["rule_id"] for v in check(board)["violations"]}
    assert "pth_hole_spacing" not in ids
    assert "min_pth_annular_ring" not in ids


def test_npth_pad_does_not_use_plated_annular_ring_rule():
    pad = Pad("", 1, (0, 0), "RECT", 0.3, 0.3, 0.2)
    pad.plated = False
    ids = {v["rule_id"] for v in check(Board(pads=[pad]))["violations"]}
    assert "min_pth_annular_ring" not in ids


def test_cli_profile_and_edge():
    p = subprocess.run(
        [
            sys.executable,
            "-m",
            "dfm_agent",
            "check",
            "tests/fixtures/bad_board.json",
            "--profile",
            "6layer",
            "--edge",
            "vcut",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads(p.stdout)
    assert report["layers"] == 6 and report["profile"] == "6layer" and report["edge"] == "vcut"
