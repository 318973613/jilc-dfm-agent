"""Constructed native POLY/POLYGON paths; no external project is required."""

import json
import math
import sqlite3
import zipfile

import pytest

from dfm_agent.models import Board, point_polygon_distance
from dfm_agent.parser import parse_all
from dfm_agent.parser.common import ProjectError
from dfm_agent.parser.eprj2 import SCALE_MM, _pad
from tests.fixtures.parser_projects import make_project
from tests.test_parser_epru import _line, _record

# An asymmetric concave L, at a nonzero pad center. Native path positions
# already include pad rotation; it is NOT a polygon around (0, 0).
PATH = [100, 20, 'L', 140, 20, 140, 30, 110, 30, 110, 60, 100, 60]
POINTS = [(100, 20), (140, 20), (140, 30), (110, 30), (110, 60), (100, 60)]


def _scaled(points):
    return [(x * SCALE_MM, y * SCALE_MM) for x, y in points]


@pytest.mark.parametrize('angle', [0, 30, 90, 180, 270])
@pytest.mark.parametrize('side', [1, 2])
def test_native_polygon_composes_footprint_transform_once(angle, side):
    # Simulate an editor rotating the pad around its center, including the
    # vertices in its stored path. Reapplying PAD[8] must not rotate it twice.
    a = math.radians(37)
    points = [(100 + (x - 100) * math.cos(a) - (y - 20) * math.sin(a),
               20 + (x - 100) * math.sin(a) + (y - 20) * math.cos(a)) for x, y in POINTS]
    path = [v for xy in points for v in xy]
    path.insert(2, 'L')
    row = ['PAD', 'p', 0, 'X', 1, '1', 100, 20, 37, None, ['POLY', path]]
    component = ['COMPONENT', 'c', 0, side, 500, -300, angle]
    pad = _pad(row, component)
    b = math.radians(angle)
    expected = []
    for x, y in points + points[:1]:
        y *= -1 if side == 2 else 1
        expected.append(((500 + x * math.cos(b) - y * math.sin(b)) * SCALE_MM,
                         (-300 + x * math.sin(b) + y * math.cos(b)) * SCALE_MM))
    for actual, wanted in zip(pad.polygon, expected, strict=True):
        assert actual == pytest.approx(wanted)
    assert pad.layer == side
    assert pad.width is pad.height is None  # Do not invent rectangle dimensions.
    assert pad.component == 'c'


@pytest.mark.parametrize('format_name', ['eprj2', 'epro', 'epro2'])
def test_polygon_native_containers_and_json_roundtrip(tmp_path, format_name):
    row = ['PAD', 'p', 0, 'X', 1, '1', 100, 20, 90, None, ['POLY', PATH]]
    component = ['COMPONENT', 'c', 0, 2, 500, -300, 90]
    pcb = [['DOCTYPE', 'PCB'], component,
           ['ATTR', 'a', 0, 'c', 13, 0, 0, 'Footprint', 'fp', False, False],
           ['PAD_NET', 'c', '1', 'SIGNAL']]
    footprint = [['DOCTYPE', 'FOOTPRINT'], row]
    source = tmp_path / ('polygon.' + format_name)
    dumps = lambda rs: '\n'.join(json.dumps(r) for r in rs)  # noqa: E731
    if format_name == 'eprj2':
        make_project(source, [('PCB', pcb)])
        with sqlite3.connect(source) as db:
            db.execute('CREATE TABLE components (uuid TEXT, docType INTEGER, dataStr TEXT)')
            db.execute('INSERT INTO components VALUES (?,4,?)', ('fp', dumps(footprint)))
    elif format_name == 'epro':
        with zipfile.ZipFile(source, 'w') as z:
            z.writestr('project.json', json.dumps(dict(pcbs=dict(pcb='PCB'))))
            z.writestr('PCB/pcb.epcb', dumps(pcb))
            z.writestr('FOOTPRINT/fp.efoo', dumps(footprint))
    else:
        log = '\n'.join([
            _line('DOCHEAD', dict(docType='PCB', uuid='pcb')),
            _record('COMPONENT', 'c', dict(layerId=2, x=500, y=-300, angle=90)),
            _record('ATTR', 'a', dict(parentId='c', key='Footprint', value='fp', layerId=13)),
            _line('PAD_NET', dict(padNet='SIGNAL'), json.dumps(['PAD_NET', 'c', '1'])),
            _line('DOCHEAD', dict(docType='FOOTPRINT', uuid='fp')),
            _record('PAD', 'p', dict(layerId=1, num='1', centerX=100, centerY=20,
                                   padAngle=90, relativeAngle=73, padOffsetX=4, padOffsetY=-7,
                                   defaultPad=dict(padType='POLYGON', path=PATH))),
        ])
        with zipfile.ZipFile(source, 'w') as z:
            z.writestr('project2.json', '{}')
            z.writestr('test.epru', log)
    original = source.read_bytes()
    board, = parse_all(source)
    pad, = board.pads
    # Bottom mirror -> 90 degree rotation -> translation, in mil then mm.
    expected = _scaled([(500 + y, -300 + x) for x, y in POINTS + POINTS[:1]])
    for actual, wanted in zip(pad.polygon, expected, strict=True):
        assert actual == pytest.approx(wanted)
    assert pad.net == 'SIGNAL'
    assert pad.layer == 2
    assert pad.shape == 'POLY'
    clone = Board.from_dict(board.to_dict())
    assert clone.pads == board.pads
    assert Board.from_json(board.to_json()).pads == board.pads
    assert source.read_bytes() == original


@pytest.mark.parametrize('closed', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
def test_point_to_concave_polygon_is_not_distance_to_hull(closed, reverse):
    polygon = _scaled(POINTS + (POINTS[:1] if closed else []))
    if reverse:
        polygon.reverse()
    # Notch point lies within the bounding box / convex hull, outside copper.
    assert point_polygon_distance((120 * SCALE_MM, 40 * SCALE_MM), polygon) == pytest.approx(10 * SCALE_MM)
    assert point_polygon_distance((105 * SCALE_MM, 40 * SCALE_MM), polygon) == 0
    assert point_polygon_distance((110 * SCALE_MM, 40 * SCALE_MM), polygon) == pytest.approx(0)
    # Nearest edge is the implicit last -> first edge, not a listed segment.
    assert point_polygon_distance((90 * SCALE_MM, 40 * SCALE_MM), polygon) == pytest.approx(10 * SCALE_MM)
    assert point_polygon_distance((150 * SCALE_MM, 70 * SCALE_MM), polygon) == pytest.approx(math.sqrt(1700) * SCALE_MM)


@pytest.mark.parametrize('path', [[], [0, 0], [0, 0, 1, 1, 2, 2],
                                  [0, 0, 'BEZIER', 1, 2, 3, 4],
                                  [0, 0, float('nan'), 10, 10, 10],
                                  [0, 0, True, 10, 10, 10]])
def test_invalid_polygon_is_not_accepted_as_copper(path):
    with pytest.raises(ProjectError):
        _pad(['PAD', 'p', 0, 'X', 1, '1', 0, 0, 0, None, ['POLY', path]])


def test_old_board_json_without_polygon_or_rotation_remains_readable():
    pad, = Board.from_dict(dict(pads=[dict(net='X', layer=1, xy=[1, 2])])).pads
    assert pad.polygon == []
    assert pad.rotation_degrees == 0
