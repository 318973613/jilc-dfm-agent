"""V3 caches use 10 mil dimensions; parent PCB primitives use mil."""

import json
import math
import zipfile

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.parser.epru import decode_text
from dfm_agent.rules.engine import check


def _record(kind, ident, value):
    return json.dumps(dict(type=kind, id=ident)) + '||' + json.dumps(value) + '|'


def _document(uid="board", offset=0):
    return '\n'.join([
        _record("DOCHEAD", "head", dict(docType="PCB", uuid=uid)),
        _record("POUR", "pour", dict(netName="GND", layerId=1,
                                    path=["R", offset + 1000, -1000, 1000, 1000, 0, 0])),
        _record("POURED", '["POURED","pour"]', dict(pourFill=[
            dict(id="solid", fill=True, strokeWidth=1,
                 path=[[offset / 10 + 110, -110, "L", offset / 10 + 190, -110,
                        offset / 10 + 190, -190, offset / 10 + 110, -190, offset / 10 + 110, -110]]),
            dict(id="stroke", fill=False, strokeWidth=2,
                 path=[[offset / 10 + 120, -120, "L", offset / 10 + 180, -120]]),
        ])),
        _record("POURED", '["POURED","missing"]', dict(pourFill=[
            dict(id="orphan", fill=True, strokeWidth=0, path=[[0, 0, "L", 1, 1, 0, 0]])])),
    ])


@pytest.mark.parametrize("container", ["epru", "epcb2", "epro2", "folder"])
def test_cache_scale_across_v3_containers(tmp_path, container):
    text = _document()
    path = tmp_path / ("project." + container)
    if container == "epro2":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("project2.json", "{}")
            archive.writestr("project.epru", text)
    elif container == "folder":
        path.mkdir()
        (path / "pcb").mkdir()
        (path / "pcb" / "board.epcb2").write_text(text)
    else:
        path.write_text(text)
    board, = parse_all(path)
    pour, = board.pours
    assert pour["points"][0][0] == pytest.approx((25.4, -25.4))
    assert len(pour["fill_points"]) == 1
    assert pour["fill_points"][0][0][0] == pytest.approx((27.94, -27.94))
    solid, stroke = pour["fill_geometry"]
    assert solid["stroke_width"] == pytest.approx(0.254)
    assert solid["fill"] is True
    assert stroke["stroke_width"] == pytest.approx(0.508)
    assert stroke["fill"] is False
    assert stroke["points"][0][-1] == pytest.approx((45.72, -30.48))


def test_cache_stays_with_its_parent_pcb():
    boards = decode_text(_document("one") + '\n' + _document("two", offset=3000))
    assert len(boards) == 2
    assert boards[0].pours[0]["fill_points"][0][0][0] == pytest.approx((27.94, -27.94))
    assert boards[1].pours[0]["fill_points"][0][0][0] == pytest.approx((104.14, -27.94))


def test_cache_arc_angle_is_not_a_length():
    text = _document() + '\n' + _record("POURED", '["POURED","pour"]', dict(pourFill=[
        dict(id="arc", fill=True, strokeWidth=0,
             path=[[100, 0, "ARC", 90, 0, 100, "L", 0, 0, 100, 0]]),
        dict(id="circle", fill=False, strokeWidth=1, path=[["CIRCLE", 150, -150, 10]]),
    ]))
    pour = decode_text(text)[0].pours[0]
    arc = pour["fill_points"][-1][0]
    assert len(arc) == 93
    assert arc[45] == pytest.approx((25.4 / math.sqrt(2), 25.4 / math.sqrt(2)))
    circle = pour["fill_geometry"][-1]["points"][0]
    assert circle[0] == pytest.approx((40.64, -38.1))
    assert circle[180] == pytest.approx((35.56, -38.1))


def test_correct_cache_connects_same_net_track():
    text = _document() + '\n' + _record("LINE", "short", dict(
        netName="GND", layerId=1, startX=1500, startY=-1500, endX=1510, endY=-1500, width=10))
    board = decode_text(text)[0]
    result = check(board)
    assert not any(v["rule_id"] == "isolated_short_trace" for v in result["violations"])
    # Reproduce the former scale error to show the behavioral regression.
    pour = board.pours[0]
    pour["fill_points"] = [[[(x / 10, y / 10) for x, y in ring] for ring in fill]
                           for fill in pour["fill_points"]]
    assert any(v["rule_id"] == "isolated_short_trace" for v in check(board)["violations"])
