"""Synthetic V3 images must not prevent copper geometry from being checked."""

import json

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.parser.common import ProjectError


def record(kind, body, ident="item"):
    return json.dumps({"type": kind, "id": ident}) + "||" + json.dumps(body) + "|"


def doc(kind, uid):
    return record("DOCHEAD", {"docType": kind, "uuid": uid})


def image(layer):
    # Minimal synthetic body using the observed V3 property names.
    return {
        "partitionId": "", "groupId": 0, "layerId": layer,
        "startX": 100, "startY": 200, "width": 50, "height": 25,
        "angle": 90, "mirror": False, "path": [], "locked": False, "zIndex": -1,
    }


@pytest.mark.parametrize("entry", ["directory", "index", "container"])
@pytest.mark.parametrize("body", [image(3), image(4), image(1), {}, {"layerId": None, "path": "unknown"}])
def test_v3_images_are_counted_and_warned_without_losing_tracks(tmp_path, entry, body):
    index = tmp_path / "test.eprj3"
    index.write_text('{"format":"folder"}', encoding="utf-8")
    source = tmp_path / "test.epcb2"
    source.write_text(
        "\n".join([
            doc("PCB", "board"),
            record("IMAGE", body, "image-a"),
            record("IMAGE", body, "image-b"),
            record("ELE_PLACEHOLDER", {"dataType": "OBJ", "max": 5}),
            record("LINE", {"layerId": 1, "netName": "N1", "startX": 0,
                            "startY": 0, "endX": 100, "endY": 0, "width": 10}, "track"),
        ]), encoding="utf-8",
    )
    path = {"directory": tmp_path, "index": index, "container": source}[entry]

    with pytest.warns(UserWarning, match="未纳入几何检查.*V3_UNSUPPORTED_IMAGE.*2.*ELE_PLACEHOLDER"):
        board = parse_all(path)[0]

    assert board.parser_info["unknown_primitives"] == {"V3_UNSUPPORTED_IMAGE": 2, "ELE_PLACEHOLDER": 1}
    assert len(board.tracks) == 1
    assert board.tracks[0].net == "N1"
    assert board.tracks[0].width == pytest.approx(0.254)
    assert board.tracks[0].points == [(0, 0), (2.54, 0)]
    assert not board.copper_polygons and not board.texts
    assert board.silkscreen_images == board.parser_info["silkscreen_images"] == 0


@pytest.mark.parametrize("body", [image(4), {}])
def test_v3_footprint_images_use_the_same_warning_path(tmp_path, body):
    source = tmp_path / "test.epcb2"
    source.write_text(
        "\n".join([
            doc("FOOTPRINT", "fp"), record("IMAGE", body),
            doc("PCB", "board"),
            record("COMPONENT", {"layerId": 1, "x": 100, "y": 200, "angle": 0}, "c1"),
            record("ATTR", {"parentId": "c1", "key": "Footprint", "value": "fp"}),
        ]), encoding="utf-8",
    )
    with pytest.warns(UserWarning, match="未纳入几何检查.*footprint:V3_UNSUPPORTED_IMAGE"):
        board = parse_all(source)[0]
    assert board.parser_info["unknown_primitives"] == {"footprint:V3_UNSUPPORTED_IMAGE": 1}
    assert not board.copper_polygons and not board.tracks


def test_ignoring_image_does_not_hide_invalid_copper(tmp_path):
    source = tmp_path / "test.epcb2"
    source.write_text(
        "\n".join([doc("PCB", "board"), record("IMAGE", {}), record("LINE", {"layerId": []})]),
        encoding="utf-8",
    )
    with pytest.raises(ProjectError, match="LINE.*layerId"):
        parse_all(source)
