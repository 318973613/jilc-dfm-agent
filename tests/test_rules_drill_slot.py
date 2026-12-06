"""Slot parsing and wall distances, including cases missed by circle grids."""

import json
import math
import zipfile

import pytest

from dfm_agent.models import Board, Pad, Via
from dfm_agent.parser import parse
from dfm_agent.parser.eprj2 import _pad
from dfm_agent.parser.epru import _pad_row
from dfm_agent.rules.drill import capsule
from dfm_agent.rules.engine import check
from tests.fixtures.parser_projects import make_project


def slot(xy=(0, 0), width=4, height=1, angle=0):
    pad = Pad("", 12, xy, hole=min(width, height))
    pad.hole_shape = "SLOT"
    pad.hole_width_mm = width
    pad.hole_height_mm = height
    pad.hole_rotation_degrees = angle
    return pad


def findings(board, rule="pth_hole_spacing"):
    return [v for v in check(board)["violations"] if v["rule_id"] == rule]


@pytest.mark.parametrize("angle", [0, 30, 90, 137])
def test_slot_to_circle_along_axis(angle):
    theta = math.radians(angle)
    xy = (2.4 * math.cos(theta), 2.4 * math.sin(theta))
    board = Board(pads=[slot(angle=angle)], vias=[Via(.4, .8, "", xy)])
    (v,) = findings(board)
    assert v["measured_mm"] == pytest.approx(.2)
    assert v["geometry_model"] == "capsule (segment + radius)"
    assert v["objects"][0]["hole_spine_mm"]
    assert "approximation" not in v


@pytest.mark.parametrize("xy,angle,expected", [((0, 1.2), 0, .2), ((0, 0), 90, -1), ((3.9, 0), 0, -.1)])
def test_slot_slot_parallel_crossing_and_endcaps(xy, angle, expected):
    (v,) = findings(Board(pads=[slot(), slot(xy, angle=angle)]))
    assert v["measured_mm"] == pytest.approx(expected)
    assert "approximation" not in v


def test_long_slot_candidate_and_circle_pairs_are_checked_once():
    board = Board(pads=[slot(width=100), Pad("", 12, (50.2, 0), hole=.4), Pad("", 12, (50.7, 0), hole=.4)])
    v = findings(board)
    assert {x["object"] for x in v} == {"pad:1/pad:0", "pad:2/pad:1"}
    mixed = next(x for x in v if x["object"] == "pad:1/pad:0")
    assert mixed["measured_mm"] == pytest.approx(0)
    assert "slot geometry unavailable" in mixed["approximation"]


@pytest.mark.parametrize("offset,expected", [(0, False), (-.5e-6, False), (-2e-6, True)])
def test_slot_spacing_tolerance(offset, expected):
    board = Board(pads=[slot(), slot((4.45 + offset, 0))])
    assert bool(findings(board)) == expected


def test_slot_edge_cutout_crossing_and_outside():
    outer = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    cutout = [(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]
    board = Board(board_outline=[outer, cutout], pads=[
        slot((2.2, 2)), slot((3, 5)), slot((-3, 2)), slot((8, 8), width=1, height=1),
    ])
    v = findings(board, "drill_to_board_edge")
    assert [x["object"] for x in v] == ["pad:0", "pad:1", "pad:2"]
    assert [x["measured_mm"] for x in v] == pytest.approx([.2, -.5, -2])
    assert all("slot geometry unavailable" not in x["approximation"] for x in v)


def test_incomplete_slot_keeps_circle_fallback():
    pad = slot((.2, 2))
    del pad.hole_height_mm
    assert capsule(pad) == (pad.xy, pad.xy, .5)
    (v,) = findings(Board(pads=[pad, Pad("", 12, (.8, 2), hole=.4)]))
    assert v["measured_mm"] == pytest.approx(-.1)
    assert "slot geometry unavailable" in v["approximation"]


def row():
    return ["PAD", "slot", 0, "", 12, "1", 100, 200, 30,
            ["SLOT", 100, 20], ["OVAL", 120, 40], [], 10, -20, 15]


@pytest.mark.parametrize("bottom,expected", [(False, 105), (True, 15)])
def test_parser_hole_relative_angle_component_rotation_and_mirror(bottom, expected):
    component = ["COMPONENT", "c", 0, 2 if bottom else 1, 500, 600, 60]
    pad = _pad(row(), component)
    assert pad.hole_rotation_degrees == expected
    assert pad.hole_width_mm == 2.54
    assert pad.hole_height_mm == .508
    assert pad.hole_xy != pad.xy
    a, b, radius = capsule(pad)
    assert math.dist(a, b) == pytest.approx(2.032)
    assert radius == .254


@pytest.mark.parametrize("suffix", [".eprj2", ".epro", ".epro2", ".eprj3", ".epru", ".v3.epro2"])
def test_slot_survives_all_project_containers(tmp_path, suffix):
    project = tmp_path / ("slot" + suffix)
    if suffix == ".eprj2":
        make_project(project, [("PCB", [row()])])
    elif suffix in (".epro", ".epro2"):
        with zipfile.ZipFile(project, "w") as z:
            z.writestr("project.json", json.dumps({"pcbs": {"pcb": "PCB"}}))
            z.writestr("PCB/pcb.epcb", '\n'.join(json.dumps(r) for r in [["DOCTYPE", "PCB"], row()]))
    else:
        value = dict(layerId=12, centerX=100, centerY=200, padAngle=30, relativeAngle=15,
                     padOffsetX=10, padOffsetY=-20, hole=dict(holeType="SLOT", width=100, height=20),
                     defaultPad=dict(padType="OVAL", width=120, height=40))
        text = '\n'.join(json.dumps(h) + '||' + json.dumps(v) + '|' for h, v in [
            (dict(type="DOCHEAD"), dict(docType="PCB", uuid="pcb")),
            (dict(type="PAD", id="slot"), value),
        ])
        if suffix == ".epru":
            project.write_text(text)
        elif suffix == ".v3.epro2":
            with zipfile.ZipFile(project, "w") as z:
                z.writestr("project2.json", "{}")
                z.writestr("project.epru", text)
        else:
            project.mkdir()
            (project / "pcb").mkdir()
            (project / "slot.eprj3").write_text(json.dumps(dict(format="folder", profile=dict(
                pcbs=dict(pcb=dict(uuid="pcb", title="PCB"))))))
            (project / "pcb/PCB.epcb2").write_text(text)
        assert _pad_row(dict(id="slot"), value)[9] == ["SLOT", 100, 20]
    pad = parse(project).pads[0]
    assert pad.hole_width_mm == 2.54
    assert pad.hole_height_mm == .508
    assert pad.hole_rotation_degrees == 45
    assert pad.hole_xy == pytest.approx((2.794, 4.572))


def test_height_major_and_offset_spine():
    pad = slot(width=1, height=5, angle=30)
    pad.hole_xy = (10, 20)
    a, b, radius = capsule(pad)
    assert radius == .5
    assert a == pytest.approx((11, 20 - math.sqrt(3)))
    assert b == pytest.approx((9, 20 + math.sqrt(3)))


@pytest.mark.parametrize("offset,expected", [(0, False), (-.5e-6, False), (-2e-6, True)])
def test_rotated_slot_edge_tolerance(offset, expected):
    # A 45-degree spine ends sqrt(2) nearer the left edge than its center.
    pad = slot((math.sqrt(2) + .5 + .3 + offset, 5), width=5, angle=45)
    outline = [[(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]]
    assert bool(findings(Board(pads=[pad], board_outline=outline), "drill_to_board_edge")) == expected


def test_slot_alias_dedup_keeps_first_source_and_board_unchanged():
    import copy

    from dfm_agent.parser.eprj2 import decode_documents

    first = row()
    duplicate = copy.deepcopy(first)
    duplicate[1] = "alias"
    neighbour = copy.deepcopy(first)
    neighbour[1] = "neighbour"
    neighbour[7] += 25
    board = decode_documents([("pcb", "PCB", "", '\n'.join(map(json.dumps, [first, duplicate, neighbour])))],
                             {}, {}, [])[0]
    before = copy.deepcopy(vars(board))
    (v,) = findings(board)
    assert v["object"] == "pad:2/pad:0"
    assert vars(board) == before


@pytest.mark.parametrize("shape", ["ROUND", "RECT", "ROUND_RECT"])
def test_unsupported_non_slot_shapes_keep_circular_model(shape):
    pad = slot()
    pad.hole_shape = shape
    assert capsule(pad) == (pad.xy, pad.xy, .5)
