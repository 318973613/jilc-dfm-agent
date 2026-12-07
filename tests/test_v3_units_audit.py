"""Physical dimensions from V3 schema and fieldtest rounded board outlines."""

import json
import math
import zipfile

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.parser.eprj2 import path_points
from dfm_agent.parser.epru import decode_text


def _record(kind, value, ident="item"):
    return json.dumps({"type": kind, "id": ident}) + "||" + json.dumps(value) + "|"


def _document(kind="POLY", path=None):
    # f2-06 board outline: 30 mm square, 2 mm corners, placed at (3.556, .508) mm.
    path = path if path is not None else ["R", 140, 20, 1181.1024, 1181.1024, 0, 78.7402]
    return "\n".join([
        _record("DOCHEAD", {"docType": "PCB", "uuid": "board"}),
        _record(kind, {"layerId": 11 if kind == "POLY" else 1, "netName": "GND",
                       "width": 1, "path": path, "prohibitType": [1]}),
    ])


def _assert_corner(ring, x, y, width, height, radius):
    assert len(ring) == 365
    assert ring[0] == ring[-1]
    assert min(p[0] for p in ring) == pytest.approx(x)
    assert max(p[0] for p in ring) == pytest.approx(x + width)
    assert min(p[1] for p in ring) == pytest.approx(y - height)
    assert max(p[1] for p in ring) == pytest.approx(y)
    # Midpoint of top-right quarter circle; the sharp corner must be absent.
    cx, cy = x + width - radius, y - radius
    assert ring[45] == pytest.approx((cx + radius / math.sqrt(2), cy + radius / math.sqrt(2)))
    assert min(math.dist(p, (x + width, y)) for p in ring) == pytest.approx(radius * (math.sqrt(2) - 1))


@pytest.mark.parametrize("container", ["epru", "epro2", "eprj3", "epcb2"])
def test_real_two_mm_corner_across_v3_containers(tmp_path, container):
    text = _document()
    path = tmp_path / ("project." + container)
    if container == "epro2":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("project2.json", "{}")
            archive.writestr("project.epru", text)
    elif container == "eprj3":
        path.write_text('{"format":"folder"}')
        (tmp_path / "pcb").mkdir()
        (tmp_path / "pcb" / "board.epcb2").write_text(text)
    else:
        path.write_text(text)
    board, = parse_all(path)
    _assert_corner(board.board_outline[0], 3.556, .508, 1181.1024 * .0254,
                   1181.1024 * .0254, 78.7402 * .0254)


@pytest.mark.parametrize("kind", ["POLY", "FILL", "POUR", "REGION"])
def test_nested_rectangles_preserve_mil_radius(kind):
    board, = decode_text(_document(kind, [["R", 0, 0, 1000, 500, 0, 100]]))
    ring = {
        "POLY": lambda: board.board_outline[0],
        "FILL": lambda: board.copper_polygons[0].rings[0],
        "POUR": lambda: board.pours[0]["points"][0],
        "REGION": lambda: board.parser_info["regions"][0]["rings"][0],
    }[kind]()
    _assert_corner(ring, 0, 0, 25.4, 12.7, 2.54)


def test_rotation_is_degrees_and_zero_radius_stays_sharp():
    board, = decode_text(_document(path=["R", 100, 200, 1000, 500, 90, 100]))
    # Top-right tangent before rotation is (1000, 0) relative to the anchor.
    assert board.board_outline[0][0] == pytest.approx((2.54, 27.94))
    board, = decode_text(_document(path=["R", 0, 0, 1000, 500, 0, 0]))
    assert board.board_outline[0] == [(0, 0), (25.4, 0), (25.4, -12.7), (0, -12.7), (0, 0)]


def test_legacy_rectangle_direction_and_radius_layout_is_unchanged():
    ring, = path_points(["R", 0, 0, 1000, 500, 0, 0, 100])
    _assert_corner(ring, 0, 0, 25.4, 12.7, 2.54)
    reverse, = path_points(["R", 0, 0, 1000, 500, 0, 1, 100])
    assert reverse == list(reversed(ring))
