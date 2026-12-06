"""Numerical c234/c260 examples; retain approximate sizes, correct placement.

No font paths or client implementation are used here. Expected boxes keep the
parser's 0.7h advance and half-stroke padding, so they are not exact glyph boxes.
"""

import json

import pytest

from dfm_agent.parser.eprj2 import _text_bbox_mm, _text_origin, decode_documents


@pytest.mark.parametrize(
    'layer,mirror,angle,expected',
    [
        (3, False, 90, [-1.1, -0.1, 0.1, 1.5]),
        (3, True, 90, [-0.1, -0.1, 1.1, 1.5]),
        (4, False, 90, [-0.1, -0.1, 1.1, 1.5]),
        (4, True, 90, [-1.1, -0.1, 0.1, 1.5]),
        (4, False, -90, [-1.1, -1.5, 0.1, 0.1]),
        (4, False, 180, [-0.1, -1.1, 1.5, 0.1]),
        (4, True, 0, [-0.1, -0.1, 1.5, 1.1]),
    ],
)
def test_reflection_after_rotation_and_layer_xor(layer, mirror, angle, expected):
    assert _text_bbox_mm(0, 0, 'AB', 1, .2, 3, angle, mirror, layer) == pytest.approx(expected)


@pytest.mark.parametrize('column', ['LEFT', 'CENTER', 'RIGHT'])
@pytest.mark.parametrize('row', ['TOP', 'MIDDLE', 'BOTTOM'])
def test_all_legacy_alignments(column, row):
    index = ['LEFT', 'CENTER', 'RIGHT'].index(column) * 3 + ['TOP', 'MIDDLE', 'BOTTOM'].index(row) + 1
    assert _text_origin(index) == f'{column}_{row}'
    box = _text_bbox_mm(10, 20, 'AB', 1, .2, index, 0, False, 3)
    cx = 10 + {'LEFT': .7, 'CENTER': 0, 'RIGHT': -.7}[column]
    cy = 20 + {'TOP': -.5, 'MIDDLE': 0, 'BOTTOM': .5}[row]
    assert box == pytest.approx([cx - .8, cy - .6, cx + .8, cy + .6])


@pytest.mark.parametrize('kind', ['STRING', 'ATTR'])
@pytest.mark.parametrize('reverse,mirror', [(0, 1), (1, 0)])
def test_legacy_reverse_is_not_mirror(kind, reverse, mirror):
    if kind == 'STRING':
        row = ['STRING', 's', 0, 3, 0, 0, 'AB', 'default', 40, 4, 0, 0, 3, 90, reverse, 0, mirror]
    else:
        row = ['ATTR', 'a', 0, '', 3, 0, 0, 'Designator', 'AB', 0, 1, 'default',
               40, 4, 0, 0, 3, 90, reverse, 0, mirror]
    board, = decode_documents([('pcb', 'pcb', '', json.dumps(row))], {}, {}, [])
    expected = [.0 - .0508, -.0508, 1.0668, 1.4732] if mirror else [-1.0668, -.0508, .0508, 1.4732]
    assert board.texts[0].bbox_mm == pytest.approx(expected)


def test_ra_text50_bottom_minus90_numerical_sample():
    # c260 analysis.json: f2-10 PCB1 text:50, reference x=152.929635..154.498662.
    # Transform must extend left of the anchor; width/height approximation stays.
    box = _text_bbox_mm(154.4986623, -56.1555519, '3V3', 1.143, .254, 'LEFT_BOTTOM', -90, False, 4)
    assert box == pytest.approx([153.2286623, -58.6828519, 154.6256623, -56.0285519])


def test_default_text0_numerical_sample():
    # c234 f1-01 PCB1 text:0: keep the existing top, unrotated placement.
    box = _text_bbox_mm(8.636, -19.558, 'RST DIO', .9144, .2032, 'LEFT_BOTTOM', 0, False, 3)
    assert box == pytest.approx([8.5344, -19.6596, 13.21816, -18.542])


@pytest.mark.parametrize(
    'xy,text,height,stroke,angle,expected',
    [
        ((20.701, -12.827), 'BAT', .9906, .2032, -270,
         [20.5994, -12.9286, 21.7932, -10.64514]),
        ((15.113, -13.589), 'J401', .9398, .1524, -540,
         [15.0368, -14.605, 17.82064, -13.5128]),
        ((32.893, -9.652), 'U19', .9398, .1524, -90,
         [31.877, -11.70178, 32.9692, -9.5758]),
    ],
)
def test_default_bottom_quadrant_samples(xy, text, height, stroke, angle, expected):
    # c234 original default records, preserving their negative/full-turn angles.
    assert _text_bbox_mm(*xy, text, height, stroke, 'LEFT_BOTTOM', angle, False, 4) == pytest.approx(expected)
