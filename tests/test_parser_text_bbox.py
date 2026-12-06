"""Text bounds and mask-opening data are parser metadata only."""

import json

import pytest

from dfm_agent.models import Board
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.parser.epru import decode_text


def _v3(kind, ident, value):
    head = json.dumps({"type": kind, "id": ident}, separators=(",", ":"))
    payload = json.dumps(value, separators=(",", ":"))
    return f"{head}||{payload}|"


def test_legacy_text_bbox_uses_origin_rotation_mirror_and_stroke():
    row = ["STRING", "s", 0, 3, 100, -50, "AB", "default", 40, 4, 0, 0, 3, 90, 0, 0, True]
    board, = decode_documents([("pcb", "pcb", "", json.dumps(row))], {}, {}, [])

    text, = board.texts
    assert text.bbox_mm == pytest.approx([2.4892, -1.3208, 3.6068, 0.2032])
    assert text.width == pytest.approx(4 * 0.0254)
    assert text.height == pytest.approx(40 * 0.0254)


def test_v3_text_bbox_uses_named_center_alignment_and_visible_attr():
    source = "\n".join(
        [
            _v3("DOCHEAD", "doc", {"docType": "PCB", "uuid": "pcb"}),
            _v3(
                "STRING",
                "s",
                {
                    "layerId": 3, "x": 0, "y": 0, "text": "AB", "fontSize": 40,
                    "strokeWidth": 6, "origin": "CENTER_MIDDLE", "angle": 90, "mirror": True,
                },
            ),
            _v3(
                "ATTR",
                "a",
                {
                    "layerId": 4, "x": 100, "y": 200, "key": "Designator", "value": "R1",
                    "keyVisible": False, "valueVisible": True, "fontSize": 40, "strokeWidth": 6,
                    "origin": "RIGHT_TOP", "angle": 0, "mirror": False,
                },
            ),
            _v3(
                "ATTR",
                "hidden",
                {
                    "layerId": 3, "x": 0, "y": 0, "key": "Designator", "value": "R2",
                    "keyVisible": False, "valueVisible": False, "fontSize": 40, "strokeWidth": 6,
                },
            ),
        ]
    )
    board, = decode_text(source)

    assert [text.text for text in board.texts] == ["AB", "R1"]
    assert board.texts[0].bbox_mm == pytest.approx([-0.5842, -0.7874, 0.5842, 0.7874])
    assert board.texts[1].bbox_mm is not None
    assert board.texts[1].bbox_mm == pytest.approx([2.4638, 3.9878, 4.0386, 5.1562])
    restored = Board.from_json(board.to_json())
    assert restored.texts[0].bbox_mm == pytest.approx(board.texts[0].bbox_mm)


def test_mask_expansion_old_array_and_v3_fields_are_mm_and_roundtrip():
    legacy_pad = [
        "PAD", "p", 0, "N", 1, "1", 100, 200, 0, ["ROUND", 0, 0], ["RECT", 40, 30],
        [], 0, 0, 0, 1, 0, 2, 3,
    ]
    old, = decode_documents([("pcb", "pcb", "", json.dumps(legacy_pad))], {}, {}, [])
    assert old.pads[0].mask_expansion_mm == pytest.approx(3 * 0.0254)

    source = "\n".join(
        [
            _v3("DOCHEAD", "doc", {"docType": "PCB", "uuid": "pcb"}),
            _v3(
                "PAD",
                "p",
                {
                    "layerId": 1, "centerX": 0, "centerY": 0, "padAngle": 0,
                    "hole": {"holeType": "ROUND", "width": 0, "height": 0},
                    "defaultPad": {"padType": "RECT", "width": 40, "height": 30},
                    "topSolderExpansion": 2, "bottomSolderExpansion": 4,
                },
            ),
            _v3(
                "PAD",
                "unknown",
                {
                    "layerId": 1, "centerX": 100, "centerY": 0, "padAngle": 0,
                    "hole": {"holeType": "ROUND", "width": 0, "height": 0},
                    "defaultPad": {"padType": "RECT", "width": 40, "height": 30},
                },
            ),
        ]
    )
    board, = decode_text(source)
    assert board.pads[0].mask_expansion_mm == pytest.approx(4 * 0.0254)
    assert board.pads[1].mask_expansion_mm is None

    restored = Board.from_json(board.to_json())
    assert restored.pads[0].mask_expansion_mm == pytest.approx(board.pads[0].mask_expansion_mm)
    assert restored.texts == board.texts


def test_old_board_json_defaults_new_optional_parser_fields_to_none():
    board = Board.from_dict(
        {
            "pads": [{"net": "", "layer": 1, "xy": [0, 0]}],
            "texts": [{"layer": 3, "xy": [0, 0], "text": "A"}],
        }
    )
    assert board.pads[0].mask_expansion_mm is None
    assert board.texts[0].bbox_mm is None
