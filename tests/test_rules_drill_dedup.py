"""Native identity must survive parsing before drill-only normalization."""

import copy
import json

import pytest

from dfm_agent.models import Board, Via
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.parser.epru import _array_record
from dfm_agent.rules.drill import physical_holes
from dfm_agent.rules.engine import check

VIA = ["VIA", "a", 0, "N", "", 0, 0, 10, 20, 0, None, None, 0]
PAD = ["PAD", "a", 0, "N", 12, "1", 0, 0, 0, ["ROUND", 10, 10], ["ELLIPSE", 20, 20]]


def decode(*records):
    text = "\n".join(json.dumps(r) for r in records)
    return decode_documents([("pcb", "pcb", "", text)], {}, {}, [])[0]


def spacing(board):
    return [v for v in check(board)["violations"] if v["rule_id"] in ("via_hole_spacing", "pth_hole_spacing")]


@pytest.mark.parametrize("row", [VIA, PAD])
def test_native_aliases_use_first_ids_and_preserve_neighbour_evidence(row):
    duplicate = copy.deepcopy(row)
    duplicate[1] = "b"
    neighbour = copy.deepcopy(row)
    neighbour[1] = "c"
    neighbour[5 if row[0] == "VIA" else 6] = 15
    board = decode(row, duplicate, neighbour)
    original = copy.deepcopy(vars(board))
    (v,) = spacing(board)
    kind = row[0].lower()
    assert v["object"] == f"{kind}:2/{kind}:0"
    assert v["measured_mm"] == pytest.approx(0.127)
    assert [o["object_id"] for o in v["objects"]] == [f"{kind}:2", f"{kind}:0"]
    assert vars(board) == original


@pytest.mark.parametrize("field", range(2, len(VIA)))
def test_every_native_via_attribute_difference_keeps_real_holes(field):
    other = copy.deepcopy(VIA)
    other[1] = "b"
    other[field] = {2: 1, 3: "OTHER", 4: 2, 5: 1e-10, 6: 1e-10, 7: 11, 8: 21,
                    9: 1, 10: [1, 2], 11: False, 12: 1}[field]
    board = decode(VIA, other)
    assert len(physical_holes(board)) == 2
    assert len(spacing(board)) == 1


@pytest.mark.parametrize("change", ["shape", "axis", "angle", "layer", "net", "tail"])
def test_pad_native_hole_geometry_and_unknown_fields_are_not_lost(change):
    other = copy.deepcopy(PAD)
    other[1] = "b"
    if change == "shape":
        other[9][0] = "SLOT"
    elif change == "axis":
        other[9][2] = 11  # Same scalar minimum drill diameter.
    elif change == "angle":
        other[8] = 45
    elif change == "layer":
        other[4] = 1
    elif change == "net":
        other[3] = "OTHER"
    else:
        other.append({"plated": False, "span": [1, 2]})
    assert len(spacing(decode(PAD, other))) == 1


@pytest.mark.parametrize("kind", ["VIA", "PAD"])
@pytest.mark.parametrize("field", ["layerId", "startLayer", "endLayer", "plated", "hole", "unknown"])
def test_v3_adapter_preserves_all_source_identity_attributes(kind, field):
    value = dict(netName="N", layerId=12, centerX=0, centerY=0, holeDiameter=10, viaDiameter=20,
                 hole=dict(holeType="ROUND", width=10, height=10),
                 defaultPad=dict(padType="ELLIPSE", width=20, height=20))
    other = copy.deepcopy(value)
    other[field] = {"layerId": 1, "startLayer": 1, "endLayer": 2, "plated": False,
                    "hole": dict(holeType="SLOT", width=10, height=11), "unknown": {"span": [1, 2]}}[field]
    a = _array_record(dict(type=kind, id="a"), value)
    alias = _array_record(dict(type=kind, id="alias"), value)
    b = _array_record(dict(type=kind, id="b"), other)
    assert len(physical_holes(decode(a, alias))) == 1
    assert len(spacing(decode(a, b))) == 1


def test_unknown_identity_cross_kind_and_runtime_changes_do_not_merge():
    assert len(spacing(Board(vias=[Via(.254, .508, "N", (0, 0)) for _ in range(2)]))) == 1
    assert len(spacing(decode(VIA, PAD))) == 1
    board = decode(VIA, [*VIA[:1], "b", *VIA[2:]])
    board.vias[1].layer = 2
    assert len(spacing(board)) == 1
    board.vias[1].layer = None
    board.vias[1].xy = (1e-12, 0)
    assert len(spacing(board)) == 1


def test_edge_alias_normalization_does_not_suppress_other_rule_families():
    row = copy.deepcopy(VIA)
    row[8] = 12  # Undersized annular ring on both original objects.
    board = decode(row, [*row[:1], "b", *row[2:]])
    board.board_outline = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]
    violations = check(board)["violations"]
    assert [v["object"] for v in violations if v["rule_id"] == "drill_to_board_edge"] == ["via:0"]
    assert len([v for v in violations if v["rule_id"] == "min_via_annular_ring"]) == 2
