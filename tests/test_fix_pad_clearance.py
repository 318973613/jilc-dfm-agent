"""PTH resizing uses copper shapes while retaining independent safety gates."""

from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.pad_clearance import pad_resize_has_clearance
from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.rules.engine import check


def board(rotation=0):
    # Enlarged OVAL is 2.1 x 1 mm: its short side leaves .2 mm to
    # the .2 mm track. The former 1.163 mm enclosing radius rejects it.
    return Board(
        pads=[Pad('A', 12, (0, 0), 'OVAL', 2, .9, .5, rotation_degrees=rotation)],
        tracks=[Track(.2, 1, 'B', [(-2, .8), (2, .8)])],
    )


def test_capsule_resize_preserves_positions_and_full_check():
    b = board()
    original = deepcopy(b)
    fixed, result = apply_plan(b, plan(b))
    action = next(a for a in result['actions'] if a['rule_id'] == 'min_pth_annular_ring')
    assert action['action'] == 'increase_pad_size'
    assert action['status'] == 'applied'
    assert result['remaining_violations'] == check(fixed)['violations'] == []
    fixed.pads[0].width, fixed.pads[0].height = 2, .9
    assert fixed == b == original


@pytest.mark.parametrize('obstacle', ['track', 'pad', 'via', 'polygon', 'contained_polygon', 'pour', 'rotation'])
def test_exact_geometry_still_rejects_unsafe_or_unproven(obstacle):
    b = board()
    if obstacle == 'track':
        b.tracks[0].points = [(-2, .7), (2, .7)]
    elif obstacle == 'pad':
        b.pads.append(Pad('B', 1, (0, .7), 'RECT', .3, .2))
    elif obstacle == 'via':
        b.vias = [Via(.1, .2, 'B', (0, .7))]
    elif obstacle in ('polygon', 'contained_polygon'):
        y = .6 if obstacle == 'polygon' else 0
        b.copper_polygons = [CopperPolygon('B', 1, [[(-.1, y), (.1, y), (.1, y+.1), (-.1, y)]])]
    elif obstacle == 'pour':
        b.pours = [dict(net='B', layer=1)]
    else:
        b.pads[0].rotation_degrees = 90
    assert not pad_resize_has_clearance(b, 0, 2.1, 1, .127)
    _, result = apply_plan(b, {'actions': [dict(action='increase_pad_size', target='pad:0', after=(2.1, 1))]})
    assert result['actions'][0]['status'] != 'applied'


def test_stale_plan_rechecks_neighbor_after_planning():
    b = board()
    proposal = plan(b)
    b.vias = [Via(.1, .2, 'B', (0, .7))]
    original = deepcopy(b)
    fixed, result = apply_plan(b, proposal)
    assert fixed == b == original
    assert not any(a['status'] == 'applied' for a in result['actions'])


def test_rotated_rectangle_and_capsule_have_correct_short_side():
    b = board(90)
    b.tracks[0].points = [(.8, -2), (.8, 2)]
    assert pad_resize_has_clearance(b, 0, 2.1, 1, .127)
    b.pads[0].shape = 'RECT'
    assert pad_resize_has_clearance(b, 0, 2.1, 1, .127)
    b.tracks[0].points = [(.7, -2), (.7, 2)]
    assert not pad_resize_has_clearance(b, 0, 2.1, 1, .127)


@pytest.mark.parametrize('width', [-.3, float('nan'), float('inf')])
def test_invalid_neighbor_size_cannot_supply_exact_clearance(width):
    b = board()
    b.pads.append(Pad('B', 1, (0, .55), 'ROUND', width, .3))
    assert not pad_resize_has_clearance(b, 0, 2.1, 1, .127)
