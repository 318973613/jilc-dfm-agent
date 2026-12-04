"""Synthetic V3 archive coverage for the observed ``.epru`` object log."""

import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.cli import stats
from dfm_agent.parser import parse


def _line(kind, value, ident=None):
    head = {"type": kind}
    if ident is not None:
        head["id"] = ident
    return json.dumps(head, separators=(",", ":")) + "||" + json.dumps(value, separators=(",", ":")) + "|"


def _record(kind, ident, value):
    return _line(kind, value, json.dumps([kind, ident], separators=(",", ":")))


def test_v3_attribute_font_dimensions_match_legacy_and_filter_visibility():
    from dfm_agent.parser.eprj2 import decode_documents
    from dfm_agent.parser.epru import _array_record, decode_text
    from dfm_agent.rules.engine import check

    # 45 mil height passes 1 mm; 6 mil stroke passes .15 mm. The pad is
    # .4 mm from the anchor: using height as stroke creates a false overlap.
    attr = dict(
        layerId=3,
        x=0,
        y=0,
        key="Designator",
        value="R1",
        keyVisible=False,
        valueVisible=True,
        fontFamily="default",
        fontSize=45,
        strokeWidth=6,
        angle=90,
    )
    head = dict(type="ATTR", id="a")
    legacy = ["ATTR", "a", 0, "", 3, 0, 0, "Designator", "R1", False, True, "default", 45, 6]
    assert _array_record(head, attr) == legacy
    expected = decode_documents([("pcb", "pcb", "", json.dumps(legacy))], {}, {}, [])[0]
    lines = [
        _line("DOCHEAD", dict(docType="PCB", uuid="pcb")),
        _record("ATTR", "a", attr),
        _record("STRING", "s", dict(layerId=4, x=100, y=0, text="small", fontSize=36, strokeWidth=8)),
        _record("ATTR", "hidden", dict(attr, valueVisible=False)),
        _record("ATTR", "assembly", dict(attr, layerId=9)),
        _record("STRING", "document", dict(layerId=13, text="doc", fontSize=1)),
        _record(
            "PAD", "pad", dict(layerId=1, centerX=25, centerY=0, defaultPad=dict(padType="RECT", width=10, height=10))
        ),
    ]
    board = decode_text("\n".join(lines))[0]
    assert board.texts[0] == expected.texts[0]
    assert len(board.texts) == 2
    assert board.texts[0].width == pytest.approx(0.1524)
    assert board.texts[0].height == pytest.approx(1.143)
    assert [(v["rule_id"], v["object"]) for v in check(board)["violations"]] == [("min_silk_height", "text:1")]


@pytest.mark.parametrize(
    "key_visible,value_visible,text",
    [(True, False, "Designator: "), (False, True, "R2"), (True, True, "Designator: R2"), (False, False, None)],
)
def test_v3_attribute_visible_parts(key_visible, value_visible, text):
    from dfm_agent.parser.epru import decode_text

    lines = [
        _line("DOCHEAD", dict(docType="PCB", uuid="pcb")),
        _record(
            "ATTR",
            "a",
            dict(
                layerId=3,
                x=0,
                y=0,
                key="Designator",
                value="R2",
                keyVisible=key_visible,
                valueVisible=value_visible,
                fontSize=37,
                strokeWidth=6,
            ),
        ),
    ]
    board = decode_text("\n".join(lines))[0]
    assert [t.text for t in board.texts] == ([] if text is None else [text])


def test_v3_archive_decodes_outline_tracks_vias_pads_and_component_transform(tmp_path):
    records = [
        _line("DOCHEAD", {"docType": "PCB", "uuid": "pcb-1", "title": "V3 board"}),
        *[
            _record("LAYER", str(layer), {"layerType": "COPPER", "layerName": name, "use": True})
            for layer, name in [(1, "Top"), (2, "Bottom"), (15, "In1"), (16, "In2")]
        ],
        _record("POLY", "outline", {"layerId": 11, "path": ["R", 0, 0, 1000, 500]}),
        _record(
            "LINE",
            "trace",
            {"netName": "N1", "layerId": 1, "startX": 10, "startY": 20, "endX": 110, "endY": 20, "width": 10},
        ),
        _record("VIA", "via", {"netName": "N1", "centerX": 200, "centerY": 300, "holeDiameter": 8, "viaDiameter": 16}),
        _record(
            "PAD",
            "free-pad",
            {
                "netName": "GND",
                "layerId": 1,
                "num": "X",
                "centerX": 300,
                "centerY": 400,
                "padAngle": 0,
                "hole": {"holeType": "ROUND", "width": 0, "height": 0},
                "defaultPad": {"padType": "RECT", "width": 30, "height": 20},
                "plated": True,
            },
        ),
        _record("COMPONENT", "cmp1", {"layerId": 2, "x": 1000, "y": 2000, "angle": 90}),
        _record(
            "ATTR",
            "attr1",
            {
                "parentId": "cmp1",
                "layerId": 3,
                "key": "Footprint",
                "value": "fp-1",
                "keyVisible": False,
                "valueVisible": False,
            },
        ),
        _line("PAD_NET", {"padNet": "SIG"}, json.dumps(["PAD_NET", "cmp1", "1"], separators=(",", ":"))),
    ]
    footprint = [
        _line("DOCHEAD", {"docType": "FOOTPRINT", "uuid": "fp-1"}),
        _record(
            "PAD",
            "local-pad",
            {
                "netName": "",
                "layerId": 1,
                "num": "1",
                "centerX": 100,
                "centerY": 50,
                "padAngle": 0,
                "hole": {"holeType": "ROUND", "width": 0, "height": 0},
                "defaultPad": {"padType": "RECT", "width": 40, "height": 20},
                "plated": True,
            },
        ),
    ]
    path = tmp_path / "synthetic.epro2"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("project2.json", json.dumps({"version": 3}))
        archive.writestr("board.epru", "\n".join(records + footprint))

    board = parse(path)
    assert board.pcb_id == "pcb-1"
    assert len(board.board_outline) == 1
    assert [coordinate for point in board.board_outline[0] for coordinate in point] == pytest.approx(
        [0, 0, 25.4, 0, 25.4, -12.7, 0, -12.7, 0, 0]
    )
    assert len(board.tracks) == 1
    assert board.tracks[0].net == "N1"
    assert board.tracks[0].width == pytest.approx(0.254)
    assert len(board.vias) == 1
    assert (board.vias[0].hole, board.vias[0].diameter) == pytest.approx((0.2032, 0.4064))
    assert len(board.pads) == 2
    assert board.pads[0].xy == pytest.approx((7.62, 10.16))
    assert board.pads[0].net == "GND"
    # Bottom-side mirror, then 90-degree rotation and board placement.
    assert board.pads[1].xy == pytest.approx((26.67, 53.34))
    assert board.pads[1].layer == 2
    assert board.pads[1].net == "SIG"
    summary = stats(board)
    assert summary["copper_layer_count"] == 4
    assert summary["layer_notice"] == "检测到4层，建议 --profile 4layer"
    checked = subprocess.run(
        [sys.executable, "-m", "dfm_agent.parser", "check", str(path)], capture_output=True, text=True, check=True
    )
    check_result = json.loads(checked.stdout)["pcbs"][0]["result"]
    assert check_result["detected_copper_layer_count"] == 4
    assert check_result["profile"] == "4layer"
    assert check_result["profile_source"] == "auto(检测到4层)"


def test_v3_pad_drill_fields_are_mils_and_four_copper_layers_are_counted(tmp_path):
    import json

    from dfm_agent.parser.epru import decode_text
    from dfm_agent.rules.engine import check

    layers = [
        _record("LAYER", str(layer), {"layerType": "SIGNAL", "layerName": f"Cu{layer}", "use": True})
        for layer in (1, 2, 15, 16)
    ]
    pad = _record(
        "PAD",
        "smt",
        {
            "layerId": 1,
            "num": "1",
            "centerX": 100,
            "centerY": 200,
            "padAngle": 0,
            "hole": {"holeType": "ROUND", "width": 0.03937, "height": 0.03937},
            "defaultPad": {"padType": "RECT", "width": 31.496, "height": 11.811},
            "plated": True,
        },
    )
    nearby_pad = _record(
        "PAD",
        "smt-neighbor",
        {
            "layerId": 1,
            "num": "2",
            "centerX": 101,
            "centerY": 200,
            "padAngle": 0,
            "hole": {"holeType": "ROUND", "width": 0.03937, "height": 0.03937},
            "defaultPad": {"padType": "RECT", "width": 31.496, "height": 11.811},
            "plated": True,
        },
    )
    board = decode_text(
        "\n".join(
            [
                _line("DOCHEAD", {"docType": "PCB", "uuid": "four-layer"}),
                *layers,
                pad,
                nearby_pad,
            ]
        )
    )[0]

    assert board.parser_info["copper_layer_count"] == 4
    assert board.parser_info["copper_layer_ids"] == [1, 2, 15, 16]
    assert (board.pads[0].hole, board.pads[0].width, board.pads[0].height) == pytest.approx((0, 0.8, 0.3), abs=3e-6)
    assert board.pads[0].plated is True
    # Supply the rule exercised by this assertion so local rule edits cannot
    # change the parser regression's result.
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "id": "min_pth_annular_ring",
                        "kind": "pth_ring",
                        "threshold_mm": 0.25,
                        "severity": "warning",
                        "source_url": "test",
                        "layers": [4],
                        "copper": "any",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    ids = {v["rule_id"] for v in check(board, rules_path=rules_path, profile="4layer")["violations"]}
    assert "min_pth_annular_ring" not in ids
    assert board.pads[1].hole == 0
    assert "pth_hole_spacing" not in ids
