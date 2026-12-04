import pytest

from dfm_agent.models import Board, Pad, Text
from dfm_agent.rules.engine import check


NEW = {'solder_mask_bridge', 'silk_outside_board', 'silk_on_board_edge'}
OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]


def findings(board, **kwargs):
    return [v for v in check(board, **kwargs)['violations'] if v['rule_id'] in NEW]


@pytest.mark.parametrize('shape', ['RECT', 'ROUND', 'OVAL'])
def test_bridge_hand_calculation(shape):
    # Two 1mm pads at pitch 1.08: copper gap = 1.08 - .5 - .5 = .08.
    b = Board(pads=[Pad('A', 1, (0, 0), shape, 1, 1),
                    Pad('B', 1, (1.08, 0), shape, 1, 1)])
    v, = findings(b)
    assert v['measured_mm'] == pytest.approx(.08)
    assert v['severity'] == 'warning' and v['object'] == 'pad:0/pad:1'
    assert v['source'] == 'https://www.jlc.com/portal/1/serviceGuide'
    assert '阻焊桥可能无法保留' in v['message']
    assert 'approximation' in v


@pytest.mark.parametrize('gap,expected', [(.1, False), (.1-.5e-6, False),
                                         (.1-2e-6, True), (.12, False)])
def test_bridge_threshold_tolerance_and_copper(gap, expected):
    b = Board(pads=[Pad('A', 2, (0, 0), 'RECT', 1, 1),
                    Pad('B', 2, (1+gap, 0), 'RECT', 1, 1)])
    assert bool(findings(b)) == expected
    assert findings(b, copper='2oz')[0]['threshold_mm'] == .13


@pytest.mark.parametrize('change', ['same_net', 'unknown_net', 'other_layer', 'hole', 'missing', 'custom'])
def test_bridge_exclusions(change):
    a, b = Pad('A', 1, (0, 0), 'RECT', 1, 1), Pad('B', 1, (1.05, 0), 'RECT', 1, 1)
    if change == 'same_net': b.net = 'A'
    if change == 'unknown_net': b.net = ''
    if change == 'other_layer': b.layer = 2
    if change == 'hole': b.hole = .2
    if change == 'missing': b.width = None
    if change == 'custom': b.shape = 'CUSTOM'
    assert not findings(Board(pads=[a, b]))


def test_diagonal_rectangles_and_oblong_capsules():
    # Separated unit squares: sqrt(.06**2 + .08**2) = .10 exactly.
    b = Board(pads=[Pad('A', 1, (0, 0), 'RECT', 1, 1),
                    Pad('B', 1, (1.06, 1.08), 'RECT', 1, 1)])
    assert not findings(b)
    b.pads[1].xy = (1.03, 1.04)
    assert findings(b)[0]['measured_mm'] == pytest.approx(.05)
    # Horizontal capsule core ends .5 from center; endcap radius .5.
    b.pads = [Pad('A', 1, (0, 0), 'OVAL', 2, 1),
              Pad('B', 1, (2.08, 0), 'OVAL', 2, 1)]
    assert findings(b)[0]['measured_mm'] == pytest.approx(.08)


@pytest.mark.parametrize('x,rule,distance', [(9.5, 'silk_outside_board', 0),
                                            (9.2, 'silk_on_board_edge', .1),
                                            (9.1, None, None), (2, None, None)])
def test_text_bbox_hand_calculation(x, rule, distance):
    # One ASCII glyph h=1, stroke=.2: bbox [x-.1, 1.9, x+.7, 3.1].
    b = Board(texts=[Text(3, (x, 2), 'R', .2, 1)], board_outline=OUTLINE)
    v = findings(b)
    if rule is None:
        assert not v
    else:
        item, = v
        assert item['rule_id'] == rule and item['severity'] == 'warning'
        assert item['measured_mm'] == pytest.approx(distance)
        assert item['bbox_mm'] == pytest.approx([x-.1, 1.9, x+.7, 3.1])
        assert 'approximation' in item
        if rule == 'silk_on_board_edge': assert item['source'] == '经验值'


def test_text_both_sides_crossing_edge_and_empty_geometry():
    for layer in (3, 4):
        b = Board(texts=[Text(layer, (10.5, 2), 'R', .2, 1)], board_outline=OUTLINE)
        assert findings(b)[0]['measured_mm'] == pytest.approx(-.4)
    for text in [Text(13, (11, 2), 'R', .2, 1), Text(1, (11, 2), 'R', .2, 1),
                 Text(3, (11, 2), '', .2, 1), Text(3, (11, 2), 'R', .2, None)]:
        assert not findings(Board(texts=[text], board_outline=OUTLINE))
    assert not findings(Board(texts=[Text(3, (11, 2), 'R', .2, 1)]))


def test_concavity_hole_and_disconnected_board_islands():
    # Box x=2..8,y=4..5 spans a notch despite all four corners being inside.
    notch = [(0, 0), (10, 0), (10, 10), (6, 10), (6, 3),
             (4, 3), (4, 10), (0, 10), (0, 0)]
    t = Text(3, (2, 4), 'ABCDEFGHIJ', 0, 1)
    assert findings(Board(texts=[t], board_outline=[notch]))[0]['rule_id'] == 'silk_outside_board'
    hole = [(4, 4.2), (5, 4.2), (5, 4.8), (4, 4.8), (4, 4.2)]
    assert findings(Board(texts=[t], board_outline=OUTLINE+[hole]))[0]['rule_id'] == 'silk_outside_board'
    island = [(20, 0), (30, 0), (30, 10), (20, 10), (20, 0)]
    assert not findings(Board(texts=[Text(4, (22, 2), 'R', .2, 1)], board_outline=OUTLINE+[island]))


def test_board_edge_exact_contact_and_open_outline():
    b = Board(texts=[Text(3, (.1, 2), 'R', .2, 1)], board_outline=OUTLINE)
    assert findings(b)[0]['rule_id'] == 'silk_on_board_edge'
    b.board_outline = [[(0, 0), (10, 0)]]  # No closed board: skip screening.
    assert not findings(b)
