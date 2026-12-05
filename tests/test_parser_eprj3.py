import json
from pathlib import Path

import pytest

from dfm_agent.cli import stats
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check


def make_eprj3_dfm_fixture(root: Path) -> Path:
    """Build a small MIT-template-shaped EPRJ3 project with known DFM issues.

    The record framing and fields are a minimal rewrite of the official
    easyeda-eprj3-skill template/format reference (MIT, 2026-12-04); no vendor
    files are copied into the repository or retained outside pytest's tmp dir.
    """
    root.mkdir(parents=True, exist_ok=True)
    pcb_dir = root / "pcb"
    pcb_dir.mkdir()
    uuid = "0123456789abcdef"
    (root / "fixture.eprj3").write_text(
        json.dumps(
            {
                "format": "folder",
                "profile": {"pcbs": {uuid: {"uuid": uuid, "title": "DFM fixture"}}},
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    net = {
        "netType": None,
        "specialColor": None,
        "retLine": True,
        "differentialName": None,
        "isPositiveNet": False,
        "equalLengthGroupName": None,
    }
    preference = {
        "startTrackWidthFollowLast": False,
        "lastTrackWidth": 10,
        "startViaSizeFollowLast": False,
        "lastViaInnerDiameter": 12.0078,
        "lastViaDiameter": 24.0158,
        "snap": True,
        "routingMode": "SURROUND",
        "routingCorner": "L45",
        "removeLoop": True,
        "rotatingObject": False,
        "trackFollow": False,
        "stretchTrackMinCorner": 1,
        "preferenceConfig": {},
        "realTimeUpdateUnusedLayers": False,
        "unusedPadRange": "VIA",
        "pathOptimization4BePushed": "SINGLE",
    }
    rows = [
        ({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "f66d416ec14b6489", "uuid": uuid,
            "updateTime": 1, "version": "1", "editVersion": "2.3.0", "user": {}}),
        ({"type": "META", "ticket": 2, "id": "META"}, {"title": "DFM fixture", "parent": "", "source": "",
            "board": "69a6820c0a846d2c", "zIndex": None}),
        ({"type": "CANVAS", "ticket": 3, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil",
            "gridXSize": 5, "gridYSize": 5, "snapXSize": 5, "snapYSize": 5, "altSnapXSize": 1,
            "altSnapYSize": 1, "gridType": "GRID", "multiGridType": "NONE", "multiGridRatio": 5,
            "highlightValue": 0.5, "layerBrightness": "NORMAL"}),
        ({"type": "LAYER", "ticket": 4, "id": '["LAYER",1]'}, {"layerId": 1, "layerType": "TOP",
            "layerName": "Top Layer", "use": True, "show": True, "locked": False, "activeColor": "#ff0000",
            "activateTransparency": 1, "inactiveColor": "#7f0000", "inactiveTransparency": 1}),
        ({"type": "NET", "ticket": 5, "id": '["NET",""]'}, net),
        ({"type": "NET", "ticket": 6, "id": '["NET","N1"]'}, net),
        ({"type": "NET", "ticket": 7, "id": '["NET","N2"]'}, net),
        ({"type": "PREFERENCE", "ticket": 8, "id": "PREFERENCE"}, preference),
        ({"type": "POLY", "ticket": 9, "id": "outline"}, {"partitionId": "", "groupId": 0, "netName": "",
            "layerId": 11, "width": 10, "path": ["R", 0, 0, 4000, 3000, 0, 0], "locked": False,
            "zIndex": -1, "polyType": "BOARD_OUTLINE"}),
        ({"type": "LINE", "ticket": 10, "id": "line-narrow"}, {"partitionId": "", "groupId": 0,
            "netName": "N1", "layerId": 1, "startX": 100, "startY": 100, "endX": 1000, "endY": 100,
            "width": 2, "locked": False, "zIndex": -1}),
        ({"type": "LINE", "ticket": 11, "id": "line-near"}, {"partitionId": "", "groupId": 0,
            "netName": "N2", "layerId": 1, "startX": 2000, "startY": 100, "endX": 2800, "endY": 100,
            "width": 10, "locked": False, "zIndex": -1}),
        ({"type": "LINE", "ticket": 12, "id": "line-close-a"}, {"partitionId": "", "groupId": 0,
            "netName": "N2", "layerId": 1, "startX": 100, "startY": 200, "endX": 1000, "endY": 200,
            "width": 10, "locked": False, "zIndex": -1}),
        ({"type": "LINE", "ticket": 13, "id": "line-close-b"}, {"partitionId": "", "groupId": 0,
            "netName": "N3", "layerId": 1, "startX": 100, "startY": 206, "endX": 1000, "endY": 206,
            "width": 10, "locked": False, "zIndex": -1}),
        ({"type": "VIA", "ticket": 14, "id": "via-small-ring"}, {"partitionId": "", "groupId": 0,
            "netName": "N1", "ruleName": "viaSize", "centerX": 1500, "centerY": 1000, "holeDiameter": 12,
            "viaDiameter": 13, "viaType": "NORMAL", "topSolderExpansion": None, "bottomSolderExpansion": None,
            "unusedInnerLayers": [], "locked": False, "zIndex": -1}),
    ]
    text = "\n".join(
        json.dumps(head, separators=(",", ":")) + "||" + json.dumps(body, separators=(",", ":")) + "|"
        for head, body in rows
    ) + "\n"
    (pcb_dir / "fixture.epcb2").write_text(text, encoding="utf-8")
    (root / "opaque.bin").write_bytes(b"keep\x00exactly\r\n")
    (root / "schematic").mkdir()
    (root / "schematic" / "untouched.txt").write_bytes(b"schematic\r\n")
    return root


def _record(kind, ident, body, ticket=1):
    return json.dumps({"type": kind, "ticket": ticket, "id": ident}) + "||" + json.dumps(body) + "|"


def test_realistic_epcb2_container_is_decoded(tmp_path):
    root = tmp_path / "demo.eprj3"
    (root / "pcb").mkdir(parents=True)
    pcb_uuid = "0123456789abcdef"
    (root / "demo.eprj3").write_text(
        json.dumps(
            {
                "format": "folder",
                "profile": {"pcbs": {pcb_uuid: {"uuid": pcb_uuid, "title": "主板"}}},
            }
        ),
        encoding="utf-8",
    )
    (root / "pcb" / "主板.epcb2").write_text(
        "\n".join(
            [
                _record("DOCHEAD", "ignored", {"docType": "PCB", "uuid": pcb_uuid}),
                _record("META", "META", {"title": "container-title"}, 2),
                _record(
                    "POLY",
                    "outline",
                    {"layerId": 11, "width": 10, "path": ["R", 0, 500, 1000, 500, 0, 0]},
                    3,
                ),
                _record(
                    "LINE",
                    "track",
                    {
                        "netName": "N1",
                        "layerId": 1,
                        "startX": 100,
                        "startY": 100,
                        "endX": 300,
                        "endY": 100,
                        "width": 10,
                    },
                    4,
                ),
            ]
        ),
        encoding="utf-8",
    )

    boards = parse_all(root)

    assert len(boards) == 1
    assert boards[0].pcb_name == "主板"
    assert len(boards[0].tracks) == 1
    assert boards[0].tracks[0].net == "N1"
    assert len(boards[0].board_outline) == 1
    assert max(x for x, _ in boards[0].board_outline[0]) == 25.4
    assert parse_all(root / "demo.eprj3")[0].pcb_name == "主板"
    assert parse_all(root / "pcb" / "主板.epcb2")[0].pcb_id == pcb_uuid


def test_generated_eprj3_fixture_contains_the_expected_dfm_findings(tmp_path):
    root = make_eprj3_dfm_fixture(tmp_path / "input")
    board = parse_all(root)[0]
    findings = {(item["rule_id"], item["object"]) for item in check(board)["violations"]}

    assert board.pcb_name == "DFM fixture"
    assert len(board.tracks) == 4 and len(board.vias) == 1
    assert ("min_track_width", "track:0") in findings
    assert ("min_via_annular_ring", "via:0") in findings
    assert any(rule == "min_clearance" for rule, _ in findings)


@pytest.mark.parametrize("entry", ["directory", "index", "container"])
def test_official_blank_template_shape(tmp_path, entry):
    """Independently rewrite only the observed blank-template structure in tmp."""
    uid = "blank-board"
    index = tmp_path / "blank.eprj3"
    index.write_text(
        json.dumps({"format": "folder", "profile": {"pcbs": {uid: {"title": "Blank"}}}}),
        encoding="utf-8",
    )
    # Like the official templates, the container can sit beside the index;
    # DOCHEAD has neither an id nor a ticket. No third-party file is loaded.
    container = tmp_path / "blank.epcb2"
    container.write_text(
        "\n".join(
            [
                json.dumps({"type": "DOCHEAD"}) + "||" + json.dumps({"docType": "PCB", "uuid": uid}) + "|",
                _record("META", "META", {"title": "Blank"}),
                _record("LAYER", '["LAYER",1]', {"layerType": "TOP", "use": True}),
                _record("LAYER", '["LAYER",2]', {"layerType": "BOTTOM", "use": True}),
                _record("POLY", "edge", {"layerId": 11, "path": ["R", 0, 0, 700, 400, 0, 0]}),
                _record("D3_ATTRIBUTE", "D3_ATTRIBUTE", {"boardColor": "green"}),
            ]
        ) + "\n",
        encoding="utf-8",
    )
    source = {"directory": tmp_path, "index": index, "container": container}[entry]

    with pytest.warns(UserWarning, match="D3_ATTRIBUTE"):
        boards = parse_all(source)

    assert len(boards) == 1
    board = boards[0]
    assert board.pcb_name == "Blank"
    assert stats(board)["counts"] == {"tracks": 0, "vias": 0, "pads": 0, "texts": 0, "board_outline": 1}
    assert max(x for x, _ in board.board_outline[0]) == pytest.approx(17.78)
    assert min(y for _, y in board.board_outline[0]) == pytest.approx(-10.16)
    assert board.parser_info["unknown_primitives"] == {"D3_ATTRIBUTE": 1}
    result = check(board, profile="auto")
    assert result["profile"] == "2layer"
    assert result["profile_source"] == "auto(检测到2层)"
    assert result["violations"] == []
