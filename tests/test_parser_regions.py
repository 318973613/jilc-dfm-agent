import json

import pytest

from dfm_agent.parser.common import ProjectError
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.parser.epru import decode_text


def decode(rows):
    return decode_documents([("p", "p", "", "\n".join(map(json.dumps, rows)))], {}, {}, [])[0]


@pytest.mark.parametrize(
    "types,expected",
    [
        ([1], ["FILL", "TRACK"]),
        ([2, 3], ["COMPONENT", "VIA"]),
        ([4], ["COPPER", "INNER"]),
        ([5, 6, 7, 8], ["COPPER", "FILL", "INNER", "TRACK"]),
        (["TRACK", "COPPER"], ["COPPER", "TRACK"]),
        ([], []),
    ],
)
def test_region_array_types_and_hand_scaled_polygon(types, expected):
    board = decode([["REGION", "r", 0, 12, 0.2, types, [["R", 100, 200, 100, 50]]]])
    region = board.parser_info["regions"][0]
    assert region["id"] == "r" and region["layer"] == 12
    assert region["prohibit_types"] == expected
    assert region["rings"][0][0] == pytest.approx((2.54, 5.08))
    assert region["rings"][0][2] == pytest.approx((5.08, 3.81))
    assert "REGION" not in board.parser_info["unknown_primitives"]


def test_v3_region_agrees_with_legacy_and_retains_unknown_types():
    path = [[0, 0, "L", 100, 0, 100, 100]]
    legacy = decode([["REGION", "r", 0, 1, 0.2, ["TRACK", "FUTURE"], path]])
    text = "\n".join(
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"p"}|',
            json.dumps(dict(type="REGION", id="r"))
            + "||"
            + json.dumps(dict(layerId=1, width=0.2, prohibitType=["TRACK", "FUTURE"], path=path))
            + "|",
        ]
    )
    actual = decode_text(text)[0]
    assert actual.parser_info["regions"] == legacy.parser_info["regions"]
    region = actual.parser_info["regions"][0]
    assert region["unknown_types"] == ["FUTURE"]
    assert region["rings"][0][-1] == region["rings"][0][0]


@pytest.mark.parametrize(
    "row",
    [
        ["REGION", "r"],
        ["REGION", "r", 0, 1, 0.2, 5, [[0, 0, 1, 1, 2, 2]]],
        ["REGION", "r", 0, 1, 0.2, [5], [[0, 0]]],
    ],
)
def test_malformed_region_is_actionable(row):
    with pytest.raises(ProjectError, match="REGION"):
        decode([row])
