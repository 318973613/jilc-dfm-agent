"""Small constructed geometry; no public project data is embedded here."""

import math

import pytest

from dfm_agent.parser.eprj2 import SCALE_MM, _pad
from dfm_agent.parser.epru import _array_record
from dfm_agent.rules.engine import _pad_distance
from dfm_agent.rules.manufacturing import _pad_gap


@pytest.mark.parametrize('side,expected', [(1, 75), (2, 15)])
def test_pad_rotation_composes_with_component_mirror(side, expected):
    row = ['PAD', 'p', 0, 'N', 1, '1', 0, 0, 30, None, ['RECT', 80, 20]]
    pad = _pad(row, ['COMPONENT', 'c', 0, side, 0, 0, 45])
    assert pad.rotation_degrees == expected
    angle = math.radians(expected)
    assert _pad_distance((0.8 * math.cos(angle), 0.8 * math.sin(angle)), pad) == pytest.approx(0)
    assert _pad_distance((-math.sin(angle), math.cos(angle)), pad) == pytest.approx(1 - 10 * SCALE_MM)


def test_rotated_pad_bridge_gap_uses_local_edges():
    row = ['PAD', 'p', 0, 'A', 1, '1', 0, 0, 45, None, ['RECT', 40, 10]]
    first = _pad(row)
    row = list(row)
    row[3], row[6], row[7] = 'B', 35, -35
    second = _pad(row)
    # Center separation along the short axis, minus the two half-heights.
    assert _pad_gap(first, second) == pytest.approx((35 * math.sqrt(2) - 10) * SCALE_MM)


def test_v3_arc_explicit_endpoints_and_sweep_mapping():
    value = dict(netName='N', layerId=1, startX=0, startY=0, endX=10, endY=10, angle=90, width=6)
    assert _array_record(dict(type='ARC', id='a'), value) == ['ARC', 'a', 0, 'N', 1, 0, 0, 10, 10, 90, 6]
    assert _array_record(dict(type='ARC', id='a'), {}) == ['V3_UNSUPPORTED_ARC']
